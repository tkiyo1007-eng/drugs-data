"""Two addressees of one notice must never result in two X posts."""
import copy
import datetime as dt
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import manufacturer_x_plan as mp
import x_daily_post as xp


class PairedNoticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        root = Path(__file__).resolve().parents[1]
        for name in ('manufacturer_feed_sources.json', 'manufacturer_posting_policy.json'):
            value = json.loads((root / name).read_text())
            if name == 'manufacturer_posting_policy.json':
                value['enabled'] = True
            self.write(name, value)
        self.day = dt.date(2026, 12, 18)
        stamp = '2026-12-18T02:00:00+09:00'
        prefix = 'https://sandoz-jp.cms.sandoz.com/sites/default/files/Media%20Documents/'
        self.pdf = {prefix + 'a.pdf': b'%PDF-clinician', prefix + 'b.pdf': b'%PDF-trade'}
        checks = [dict(maker='サンド', url=url, checked_at=stamp, status='ok', robots_status='ok',
                       sha256=hashlib.sha256(body).hexdigest()) for url, body in self.pdf.items()]
        main, other = checks
        self.n = dict(id='fixture-pair', maker='サンド', url=main['url'], sha256=main['sha256'],
                      listed_at='2026-12-16', verified_at='2026-12-18', event_type='discontinued',
                      targets=[dict(product_name='試験錠', yj_code='1234567F1234')],
                      companion_document=dict(url=other['url'], sha256=other['sha256'], audience='特約店向け'))
        self.b = dict(checked_at=stamp, document_checks=checks, items=[
            dict(url=main['url'], sha256=main['sha256'], review_status='confirmed', document_checked_at=stamp)
        ])

    def write(self, name, obj):
        (self.base / name).write_text(json.dumps(obj), encoding='utf-8')

    def plan(self, posted=()):
        self.write('manufacturer_notices.json', dict(notices=[self.n]))
        self.write('manufacturer_bulletins.json', self.b)
        return mp.build(self.base, dict(posted=posted), self.day, xp.finalize)

    def test_both_same_day_checks_required_even_with_confirmed_item(self):
        self.assertEqual(self.plan()['action'], 'post')
        checks = self.b['document_checks']
        for index in (0, 1):
            self.b['document_checks'] = [checks[index]]
            self.assertEqual(self.plan()['action'], 'skip')
            self.b['document_checks'] = checks + [checks[index]]
            self.assertEqual(self.plan()['action'], 'skip')
            for patch in (dict(robots_status='unavailable'), dict(status='failed'), dict(sha256='0'*64),
                          dict(purpose='revision_only'), dict(checked_at='2026-12-17T14:59:59+00:00')):
                self.b['document_checks'] = copy.deepcopy(checks)
                self.b['document_checks'][index].update(patch)
                self.assertEqual(self.plan()['action'], 'skip')
        self.b['document_checks'] = checks
        self.b['items'][0]['review_status'] = 'needs_review'
        self.assertEqual(self.plan()['action'], 'skip')

    def test_companion_must_be_distinct_and_official(self):
        other = self.n['companion_document']
        for override in (dict(url=self.n['url']), dict(sha256=self.n['sha256']),
                         dict(url='https://other.test/file.pdf'), dict(audience='unknown')):
            self.n['companion_document'] = {**other, **override}
            self.assertEqual(self.plan()['action'], 'skip')

    def test_old_single_document_log_blocks_either_hash(self):
        for doc in (self.n, self.n['companion_document']):
            history = [dict(kind='manufacturer', post_day='2026-12-17', document_key='old:' + doc['sha256'])]
            self.assertIn('配信済み', self.plan(history)['reason'])

    def test_published_page_and_live_content_must_match_both(self):
        plan = self.plan()
        entry = dict(sha256=hashlib.sha256(b'file').hexdigest(), bytes=4)
        manifest = {'files': {name: entry for name in ['manufacturer_notices.json', 'manufacturer_bulletins.json']}}
        hashes = [c['sha256'].encode() for c in self.b['document_checks']]
        resources = {mp.SITE + 'public-data-manifest.json': json.dumps(manifest).encode(),
                     plan['url']: b' '.join(hashes), **self.pdf}
        with mock.patch.object(Path, 'read_bytes', return_value=b'file'):
            mp.verify_published(plan, resources.__getitem__)
            for url in self.pdf:
                with self.assertRaises(ValueError):
                    mp.verify_published(plan, {**resources, url: b'%PDF-replaced'}.__getitem__)
            for sha in hashes:
                with self.assertRaises(ValueError):
                    mp.verify_published(plan, {**resources, plan['url']: sha}.__getitem__)

    def test_reservation_and_post_prevent_later_standalone_copy(self):
        plan = self.plan()
        path, log = self.base / 'plan.json', self.base / 'log.json'
        self.write(path.name, dict(posts=[plan]))
        companion = self.n['companion_document']
        def check_reservation(p):
            self.assertEqual(xp.load_log(p)['posted'][0]['companion_sha256'], companion['sha256'])
        with mock.patch.object(mp, 'build', return_value=plan), mock.patch.object(mp, 'verify_published') as verify, \
                mock.patch.object(mp, 'reserve_remote', side_effect=check_reservation), \
                mock.patch.object(xp, 'load_credentials', return_value=({}, [])), \
                mock.patch.object(xp, 'post_to_x', return_value='fixture') as send:
            with mock.patch('builtins.print'):
                self.assertEqual(xp.main(['post', '--plan', str(path), '--log', str(log)]), 0)
            send.assert_called_once()
            self.assertEqual(verify.call_count, 2)
        self.day += dt.timedelta(days=1)
        stamp = '2026-12-19T02:00:00+09:00'
        self.b['checked_at'] = stamp
        self.b['items'][0].update(url=companion['url'], sha256=companion['sha256'], document_checked_at=stamp)
        self.b['document_checks'] = [dict(self.b['document_checks'][1], checked_at=stamp)]
        self.n.pop('companion_document')
        self.n.update(id='trade-copy', url=companion['url'], sha256=companion['sha256'])
        self.assertEqual(self.plan()['action'], 'post')
        self.assertIn('配信済み', self.plan(xp.load_log(log)['posted'])['reason'])
