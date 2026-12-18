"""One Sandoz listing, two official PDFs, one confirmation and one draft."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from test_sandoz_index_recovery import CMS, DOCS, NOW, PDF, mod, transport
from validate_manufacturer_notices import validate


TRADE_PDF = PDF + b' trade'
TRADE = DOCS + 'trade.pdf'
PRIMARY = DOCS + 'hcp.pdf'
ROW = {'YJコード': '1234567F1020', '商品名': '試験用錠', '製造メーカー': 'サンド', '販売メーカー': 'サンド'}


class SandozCompanionTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_feed_sources.json').read_text())
        self.source = next(s for s in self.config['sources'] if s['id'] == 'sandoz')
        self.config['sources'] = [self.source]
        self.notice = {
            'id': 'paired', 'maker': 'サンド', 'title': '試験用錠 販売中止予定',
            'url': PRIMARY, 'sha256': mod.digest(PDF), 'event_type': 'discontinued',
            'listed_at': '2026-10-14', 'announced_at': '2026-10', 'verified_at': '2026-10-14',
            'reason': '試験用', 'alternatives': [], 'cautions': [],
            'targets': [{'yj_code': ROW['YJコード'], 'product_name': ROW['商品名'],
                         'scope': 'package', 'packages': [{'package': 'PTP500錠'}]}],
            'companion_document': {'url': TRADE, 'sha256': mod.digest(TRADE_PDF), 'audience': '特約店向け'},
        }
        self.registry = {'schema_version': 1, 'notices': [self.notice]}
        self.http = transport()
        self.http.responses[TRADE] = (200, TRADE_PDF, None)

    def collect(self, previous=None):
        return mod.collect(self.config, self.registry, previous, transport=self.http, now=NOW)

    def summary(self, result):
        return ' '.join(mod.source_diagnostics(result, self.registry['notices'], {'サンド': self.source},
                                               NOW.date().isoformat()))

    def test_single_candidate_two_registered_files(self):
        self.assertEqual(validate(self.registry, [ROW]), [])
        result = self.collect()
        self.assertEqual(result['sources'][0]['recent_unregistered_links'], 1)
        self.assertEqual([c['url'] for c in result['document_checks']], [PRIMARY, TRADE])
        self.assertEqual([(i['url'], i['review_status']) for i in result['items']], [(PRIMARY, 'confirmed')])
        self.assertEqual(result['drafts'][0]['notice_ids'], ['paired'])
        self.assertNotIn(TRADE, json.dumps(result['drafts']))
        self.assertIn('登録原文と一致 2本', self.summary(result))
        count = len(self.http.calls)
        again = self.collect(result)
        self.assertEqual(len(self.http.calls), count)
        self.assertEqual(again['document_checks'], result['document_checks'])
        self.assertFalse(again['drafts'])

    def test_mismatch_and_budget_block_confirmation(self):
        self.http.responses[TRADE] = (200, TRADE_PDF + b'changed', None)
        changed = self.collect()
        self.assertIn('原文差し替え・要確認 1本', self.summary(changed))
        self.config['max_document_checks_per_day'] = 1
        capped = self.collect()
        self.assertEqual(len(capped['document_checks']), 1)
        for result in (changed, capped):
            self.assertEqual(result['items'][0]['review_status'], 'needs_review')
            self.assertFalse(result['drafts'])

    def test_robots_required_for_both(self):
        self.http.responses[CMS + '/robots.txt'] = (404, b'', None)
        result = self.collect()
        self.assertFalse(any(url in (PRIMARY, TRADE) for url, _ in self.http.calls))
        self.assertEqual([c['status'] for c in result['document_checks']], ['failed', 'failed'])
        self.assertFalse(result['drafts'])

    def test_invalid_or_reused_companion_rejected_before_network(self):
        for patch in [dict(url=PRIMARY), dict(sha256=mod.digest(PDF)), dict(sha256='bad'),
                      dict(url=DOCS + '../x.pdf'), dict(url=DOCS + 'file.html'),
                      dict(url='https://other.test/a.pdf'), dict(audience='不明')]:
            reg = deepcopy(self.registry)
            reg['notices'][0]['companion_document'].update(patch)
            with self.subTest(patch=patch):
                self.assertTrue(validate(reg, [ROW]))
                with self.assertRaises(mod.CollectionError):
                    mod.collect(self.config, reg, transport=self.http, now=NOW)
        self.registry['notices'].append(dict(self.notice, id='other'))
        self.assertTrue(validate(self.registry, [ROW]))
        with self.assertRaises(mod.CollectionError):
            self.collect()
        self.assertFalse(self.http.calls)
