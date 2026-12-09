import copy
import csv
import json
import unittest
from pathlib import Path
from generate_item_pages import manufacturer_notices_html, page_html
from validate_manufacturer_notices import validate

ROOT = Path(__file__).resolve().parent.parent

class LtlNeurovitanNoticeTests(unittest.TestCase):
    def test_december_package_scope_production_restart_and_projected_volume(self):
        data = json.loads((ROOT / 'manufacturer_notices.json').read_text(encoding='utf-8'))
        with (ROOT / 'drugs_app_ready.csv').open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        notice = next(n for n in data['notices'] if n['id'] == 'ltl-neurovitan-limited-20261026')
        row = next(r for r in rows if r['YJコード'] == '3179106F1039')
        self.assertEqual(validate(data, rows), [])
        self.assertEqual(notice['collection_mode'], 'manual')
        self.assertEqual([p['package'] for p in notice['targets'][0]['packages']], ['500錠（PTP）', '1000錠（瓶）'])
        self.assertTrue(all(p['supply']['status'] == 'limited' for p in notice['targets'][0]['packages']))
        html = manufacturer_notices_html(row, [notice], catalog_yj_codes={r['YJコード'] for r in rows})
        for word in ('2026-12-07', '2026-12-10', '500錠（PTP）', '1000錠（瓶）', '熊本地震', '10月下旬に生産を再開', '2027年1月下旬', '約80％', '解除時期は未定'):
            self.assertIn(word, html)
        self.assertIn('後続案内を自動追跡していません', html)
        altered = copy.deepcopy(data)
        next(n for n in altered['notices'] if n['id'] == notice['id'])['url'] = 'https://example.com/other.pdf'
        self.assertTrue(any('unofficial URL' in error for error in validate(altered, rows)))

    def test_existing_search_entry_places_reason_outlook_and_original_near_top(self):
        data = json.loads((ROOT / 'manufacturer_notices.json').read_text(encoding='utf-8'))
        with (ROOT / 'drugs_app_ready.csv').open(encoding='utf-8-sig', newline='') as f:
            row = next(r for r in csv.DictReader(f) if r['YJコード'] == '3179106F1039')
        key = row['YJコード']
        notice = next(n for n in data['notices'] if n['id'] == 'ltl-neurovitan-limited-20261026')
        def render(bulletins, *, trusted=True, today='2026-12-10'):
            return page_html(row, key, 'limited', today, [], {key},
                             dataset_date='2026-12-09', supplemental_trusted=trusted,
                             manufacturer_notices=[notice], manufacturer_bulletins=bulletins)
        page = render({'items': []})
        self.assertIn('href="https://kyokyu-navi.jp/items/3179106F1039.html"', page)
        self.assertIn('出荷調整の理由・対象包装', page.split('</title>', 1)[0])
        self.assertIn('熊本地震', page.split('<meta property="og:description"', 1)[0])
        self.assertLess(page.index('厚労省の供給状況'), page.index('id="packageBriefTitle"'))
        brief = page.split('id="packageBriefTitle"', 1)[1].split('</section>', 1)[0]
        for word in ('熊本地震', '500錠（PTP）', '1000錠（瓶）', '2026年12月7日',
                     '解除時期は未定', '2027年1月下旬', '約80％', '解除日ではありません',
                     '受注可否・卸在庫', notice['url']):
            self.assertIn(word, brief)
        self.assertNotIn('2026年11月19日', brief)
        self.assertNotIn('id="trialAlternatives"', page)
        stale = render({'items': [{'url': notice['url'], 'sha256': 'a' * 64}]})
        self.assertNotIn('id="packageBriefTitle"', stale)
        self.assertNotIn('出荷調整の理由・対象包装', stale.split('</title>', 1)[0])
        degraded = render({'items': []}, trusted=False)
        self.assertIn('id="packageBriefTitle"', degraded)
        self.assertIn('出荷調整の理由・対象包装', degraded.split('</title>', 1)[0])
        old = render({'items': []}, trusted=False, today='2026-12-18')
        self.assertNotIn('id="packageBriefTitle"', old)
        in_conflict = render({'items': [{'url': notice['url'], 'sha256': 'a' * 64}]}, trusted=False)
        self.assertNotIn('id="packageBriefTitle"', in_conflict)
        pending = render({'items': [{'url': notice['url'], 'review_status': 'needs_review',
                                     'review_reason': '原典hashの今回確認が未完了。前回内容は保持'}]},
                         trusted=False)
        self.assertNotIn('id="packageBriefTitle"', pending)

    def test_september_wholesale_notice_keeps_its_dates_packages_and_volume_together(self):
        data = json.loads((ROOT / 'manufacturer_notices.json').read_text(encoding='utf-8'))
        with (ROOT / 'drugs_app_ready.csv').open(encoding='utf-8-sig', newline='') as f:
            row = next(r for r in csv.DictReader(f) if r['YJコード'] == '3179106F1039')
        current_id = 'ltl-neurovitan-limited-20261026'
        historical_id = 'ltl-neurovitan-specialist-wholesalers-202609'
        notices = [notice for notice in data['notices'] if notice['id'] in {current_id, historical_id}]
        current, historical = notices
        self.assertEqual((current['id'], historical['id']), (current_id, historical_id))
        self.assertEqual(historical['announced_at'], '2026-09')
        self.assertEqual(historical['listed_at'], '2026-09-16')
        self.assertEqual(historical['effective_at'], '2026-09-28')
        target, = historical['targets']
        self.assertEqual([(p['package'], p['unified_product_code'], p['gs1_sales']) for p in target['packages']], [
            ('500錠（PTP）', '919100228', '(01)14987919100225'),
            ('1000錠（バラ）', '919100211', '(01)14987919100218'),
        ])
        summary = manufacturer_notices_html(row, notices)
        self.assertLess(summary.index(current_id), summary.index(historical_id))
        latest_card, earlier_card = summary.split(historical_id, 1)
        self.assertNotIn('約30％', latest_card)
        self.assertIn('9月16日〜27日に一時停止', earlier_card)
        self.assertIn('9月28日から限定出荷', earlier_card)
        self.assertIn('現在の出荷量・受注・卸在庫は未確認', earlier_card)
        self.assertNotIn(historical_id, manufacturer_notices_html(dict(row, YJコード='3179106F9999'), notices))

if __name__ == '__main__':
    unittest.main()
