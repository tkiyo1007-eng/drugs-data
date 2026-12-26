"""12月の続報が旧版・別規格・参考包装・次回予定と混ざらないことを検証する。"""
import csv
import json
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from build_official_news import maker_news, reviewed_packages
from generate_item_pages import DECEMBER_FOLLOWUPS, reviewed_package_lead
from validate_manufacturer_notices import is_nichiiko_scope

SITE = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 26)


class FollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        all_docs = json.loads((SITE / 'manufacturer_notices.json').read_text(encoding='utf-8'))['notices']
        cls.docs = [d for d in all_docs if d['id'] in DECEMBER_FOLLOWUPS]
        cls.targets = {t['yj_code']: (d, t) for d in cls.docs for t in d['targets']}
        cls.notes = json.loads((SITE / 'official_news_explanations.json').read_text(encoding='utf-8'))
        with (SITE / 'drugs_app_ready.csv').open(encoding='utf-8-sig', newline='') as f:
            cls.items = {r['YJコード']: r for r in csv.DictReader(f) if r['YJコード'] in cls.targets}

    def lead(self, yj, feed=None):
        return reviewed_package_lead(self.items[yj], self.docs, feed or {'status': 'ok'}, DAY.isoformat())

    def test_references_are_excluded_from_delay_and_stop(self):
        for key, codes, ref in [('2189017F3181', {'376111829'}, {'376111805', '376111812'}),
                                ('2189017F4188', {'376111904', '376111928'}, {'376111911'})]:
            doc, target = self.targets[key]
            self.assertEqual({p['unified_product_code'] for p in target['packages']}, codes)
            refs = target['reference_packages']
            self.assertEqual({p['unified_product_code'] for p in refs}, ref)
            self.assertTrue(all('対象外' in p['note'] and 'supply' not in p for p in refs))
            self.assertTrue(is_nichiiko_scope(doc, target, codes, refs))
            self.assertFalse(is_nichiiko_scope(doc, target, ref, refs))
            self.assertFalse(is_nichiiko_scope(doc, dict(target, yj_code='2189017F4196'), codes, refs))
            self.assertIn('2027年1月18日頃', self.lead(key))
        self.assertIn('出荷再開予定', self.lead('2189017F3181'))
        self.assertIn('次回出荷', self.lead('2189017F4188'))
        self.assertNotIn('出荷再開予定', self.lead('2189017F4188'))
        self.assertIn('2027年1月13日頃', self.lead('2325401A3066'))

    def test_plans_do_not_create_current_stops(self):
        with patch('build_official_news.load_manufacturer_bulletins', return_value={'status': 'ok'}):
            data = reviewed_packages(SITE, DAY)
        rows = {r['yj']: r['packages'] for r in data['rows'] if r['id'] in DECEMBER_FOLLOWUPS}
        plans = {r['yj']: r for r in data['upcoming']}
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum(map(len, rows.values())), 13)
        self.assertEqual(set(plans), {'4222400D1024', '4222400D2020', '1190018F4162'})
        self.assertFalse(rows.keys() & plans.keys())
        for yj, r in plans.items():
            self.assertEqual(r['packages'], [])
            self.assertEqual(r['planned_packages'][0]['status'], 'planned_stop')
            self.assertIn('予定', r['planned_packages'][0]['note'])
        for yj, dose in [('4222400D1024', '5'), ('4222400D2020', '50')]:
            self.assertIn('製造終了', self.lead(yj))
            self.assertIn(f'注射液{dose}mg/2mLは2026年12月4日に発売', self.lead(yj))
        self.assertFalse({'4222400A3020', '4222400A4027'} & self.targets.keys())
        self.assertEqual(rows['1190018F7056'][0]['status'], 'stopped')
        self.assertTrue(all(p['status']=='normal' for y in ('1190018F5169','1190018F6165') for p in rows[y]))
        self.assertIn('2026年12月1日', self.lead('4291022F1026'))
        self.assertIn('2027年1月6日', self.lead('6129500D1027'))
        self.assertIn('出荷終了', self.lead('6250019F1365'))
        self.assertEqual(len(rows['7229400D1100']), 2)

    def test_news_uses_one_card_per_document_and_date_kind(self):
        self.assertEqual(len(self.docs), 9)
        self.assertEqual(len(self.targets), 13)
        with patch('build_official_news.load_manufacturer_bulletins', return_value={'status': 'ok'}):
            news = list(maker_news(SITE, self.notes))
        for doc in self.docs:
            hit, = [row for row in news if row['url'] == doc['url']]
            self.assertEqual(hit['summary'], self.notes[doc['url']]['summary'])
            if doc['maker'] == '日医工':
                self.assertEqual(hit['date_label'], '原文確認')
            if doc.get('companion_document'):
                self.assertEqual(hit['companion_url'], doc['companion_document']['url'])
                self.assertNotIn(hit['companion_url'], [r['url'] for r in news])

    def test_changed_or_unavailable_companion_blocks_publication(self):
        notice, _ = self.targets['1190018F4162']
        for doc in [notice, notice['companion_document']]:
            for status in ['ok', 'error']:
                feed = {'status':'partial', 'document_checks':[
                    {'url':doc['url'], 'status':status, 'sha256':'1'*64}]}
                self.assertFalse(self.lead('1190018F4162', feed))
                with patch('build_official_news.load_manufacturer_bulletins', return_value=feed):
                    news = list(maker_news(SITE, self.notes))
                    stream = reviewed_packages(SITE, DAY)
                self.assertNotIn(notice['url'], [r['url'] for r in news])
                self.assertNotIn(notice['url'], [r['url'] for r in stream['rows']+stream['upcoming']])
