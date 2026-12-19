"""Package facts remain optional, source-scoped, and separate from dated plans."""
import copy
import json
import unittest
from pathlib import Path

from validate_manufacturer_notices import validate


class PackageSupplyContractTests(unittest.TestCase):
    def fixture(self):
        row = {'YJコード': '1234567F1020', '商品名': '検査用錠１ｍｇ',
               '製造メーカー': 'ファイザー', '販売メーカー': 'ファイザー'}
        document = {'schema_version': 1, 'notices': [{
            'id': 'package-fixture', 'maker': 'ファイザー', 'title': '検査用包装別案内',
            'reason': '検査用理由', 'url': 'https://www.pfizermedicalinformation.jp/fixture.pdf',
            'sha256': 'a' * 64, 'event_type': 'limited', 'announced_at': '2026-09',
            'listed_at': '2026-09-07', 'verified_at': '2026-10-18',
            'targets': [{'yj_code': row['YJコード'], 'product_name': row['商品名'],
                         'scope': 'package', 'packages': [{'package': 'PTP100錠'}]}],
            'alternatives': [], 'cautions': [],
        }]}
        return document, [row]

    def package(self, document):
        return document['notices'][0]['targets'][0]['packages'][0]

    def supply(self):
        return {'status': 'limited', 'status_text': '限定出荷（Aプラス-④）',
                'plans': [{'event': 'stock_depletion', 'timing': '2026年11月'},
                          {'event': 'shipment_resumption', 'timing': '2027年3月頃'}],
                'note': '在庫消尽後に一時供給停止予定。現在の実績は未確認。'}

    def test_legacy_packages_without_supply_remain_valid(self):
        document, rows = self.fixture()
        self.assertEqual(validate(document, rows), [])

    def test_context_cannot_be_used_as_a_shipment_decision(self):
        doc, rows = self.fixture()
        package = self.package(doc)
        package.update(unified_product_code="080132776", supply=self.supply())
        package["supply"]["reference_only"] = True
        self.assertTrue(validate(doc, rows))
        package["supply"] = {"status": "unconfirmed", "plans": [], "reference_only": True,
                             "note": "販売元変更。現在の出荷は未確認。"}
        self.assertEqual(validate(doc, rows), [])
        package["supply"]["sales_end_confirmed"] = True
        self.assertTrue(validate(doc, rows))

    def test_continuation_codes_cannot_duplicate_discontinued_codes(self):
        doc, rows = self.fixture()
        notice = doc["notices"][0]
        notice["event_type"] = "discontinued"
        self.package(doc).update(package="PTP140錠", unified_product_code="080132776")
        ref = {"package": "PTP100錠", "unified_product_code": "080132714", "note": "販売継続包装"}
        notice["targets"][0]["reference_packages"] = [ref]
        self.assertEqual(validate(doc, rows), [])
        ref["unified_product_code"] = "080-13277-6"
        self.assertTrue(validate(doc, rows))

    def test_each_known_status_requires_its_source_text(self):
        document, rows = self.fixture()
        for status, text in [('normal', '通常出荷'), ('limited', '限定出荷'), ('stopped', '供給停止')]:
            with self.subTest(status=status):
                self.package(document)['supply'] = {'status': status, 'status_text': text, 'plans': []}
                self.assertEqual(validate(document, rows), [])
                for bad in [None, '', '  ', 1, []]:
                    self.package(document)['supply']['status_text'] = bad
                    self.assertTrue(validate(document, rows))
                self.package(document)['supply'].pop('status_text')
                self.assertTrue(validate(document, rows))

    def test_unconfirmed_omits_potentially_conflicting_source_status(self):
        document, rows = self.fixture()
        self.package(document)['supply'] = {'status': 'unconfirmed', 'plans': []}
        self.assertEqual(validate(document, rows), [])
        for text in ['通常出荷', '供給停止', '', None]:
            self.package(document)['supply']['status_text'] = text
            self.assertTrue(validate(document, rows))

    def test_invalid_supply_shapes_and_unknown_status_fail_closed(self):
        document, rows = self.fixture()
        for value in [None, [], '', True, {}, {'status': 'available', 'plans': []},
                      {'status': [], 'plans': []}, {'status': True, 'plans': []}]:
            with self.subTest(value=value):
                self.package(document)['supply'] = value
                self.assertTrue(validate(document, rows))

    def test_plans_require_known_event_and_nonempty_timing(self):
        document, rows = self.fixture()
        for value in [None, {}, '', [None], [{}],
                      [{'event': 'available', 'timing': '2026年11月'}],
                      [{'event': [], 'timing': '2026年11月'}],
                      [{'event': 'stock_depletion', 'timing': ''}],
                      [{'event': 'stock_depletion', 'timing': ' '}],
                      [{'event': 'stock_depletion', 'timing': 2026}]]:
            with self.subTest(value=value):
                supply = self.supply(); supply['plans'] = value
                self.package(document)['supply'] = supply
                self.assertTrue(validate(document, rows))
        self.package(document)['supply'] = self.supply()
        self.package(document)['supply'].pop('plans')
        self.assertTrue(validate(document, rows))

    def test_all_supported_plan_events_and_optional_note(self):
        document, rows = self.fixture()
        self.package(document)['supply'] = {'status': 'unconfirmed', 'plans': [
            {'event': event, 'timing': 'メーカー公表の予定'} for event in
            ['stock_depletion', 'shipment_resumption', 'normal_shipment', 'discontinuation']]}
        self.assertEqual(validate(document, rows), [])
        for value in [None, '', ' ', 1, []]:
            self.package(document)['supply']['note'] = value
            self.assertTrue(validate(document, rows))

    def test_elapsed_plan_does_not_rewrite_status_or_input(self):
        document, rows = self.fixture()
        supply = self.supply(); supply['plans'][0]['timing'] = '2020年1月'
        self.package(document)['supply'] = supply
        before = copy.deepcopy(document)
        self.assertEqual(validate(document, rows), [])
        self.assertEqual(document, before)
        self.assertEqual(self.package(document)['supply']['status'], 'limited')

    def test_unknown_listing_date_is_omitted_not_inferred_from_document_month(self):
        document, rows = self.fixture()
        document['notices'][0].pop('listed_at')
        before = copy.deepcopy(document)
        self.assertEqual(validate(document, rows), [])
        self.assertEqual(document, before)
        for value in [None, '', '2026-09', '2026-02-30', True]:
            document['notices'][0]['listed_at'] = value
            self.assertTrue(validate(document, rows))

    def test_manual_notice_guides_legacy_clients_to_original_candidate_page(self):
        # Old clients interpret an empty alternatives array as no candidates in the source.
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'amel-hilnamin-tablets-package-plan-202609')
        self.assertTrue(notice['alternatives'])
        self.assertTrue(all(g['products'] == [] for g in notice['alternatives']))
        self.assertIn('原文2ページ', ' '.join(c for g in notice['alternatives'] for c in g['cautions']))

    def test_december_hilnamin_workbook_separates_tablet_packs_and_plans(self):
        notices = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())['notices']
        notice = next(n for n in notices if n['id'] == 'amel-hilnamin-tablets-current-packs-20261201')
        self.assertEqual(notice['announced_at'], '2026-12-01')
        self.assertEqual(notice['sha256'], '81be3bfdc4cb5161735d78ca83d124e9d00b42ced0eedae3e5cfcffb38e89484')
        actual = {}
        for target in notice['targets']:
            for pack in target['packages']:
                supply = pack['supply']
                plans = {p['event']: p['timing'] for p in supply['plans']}
                actual[(target['yj_code'], pack['package'])] = (supply['status'], plans)
        january = ('stopped', {'shipment_resumption': '2027年1月頃'})
        limited = ('limited', {})
        self.assertEqual(actual, {
            ('1172014F1027', 'PTP100錠'): january,
            ('1172014F1027', 'PTP1000錠'): limited,
            ('1172014F1027', '瓶・バラ1000錠'): ('limited', {
                'stock_depletion': '2026年12月', 'shipment_resumption': '2027年2月頃'}),
            ('1172014F2139', 'PTP100錠'): january,
            ('1172014F2139', '瓶・バラ1000錠'): limited,
            ('1172014F3038', 'PTP100錠'): january,
            ('1172014F3038', '瓶・バラ1000錠'): limited,
        })

    def test_yubera_package_notice_preserves_historical_scope(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'eisai-yubera-package-202602')
        self.assertEqual(notice['announced_at'], '2026-02')
        self.assertEqual(notice['collection_mode'], 'manual')
        target, = notice['targets']
        self.assertEqual(target['yj_code'], '2649805M1026')
        packages = {p['gs1_sales']: p['supply'] for p in target['packages']}
        self.assertEqual(packages['14987028209819']['status'], 'stopped')
        self.assertEqual(packages['14987028209826']['status'], 'limited')
        self.assertTrue(all('現在の包装別状況は未確認' in p['note'] for p in packages.values()))

    def test_kallikrein_packages_preserve_stopped_and_planned_discontinuation(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'sanwa-packages-distribution-list-20261001')
        target = next(t for t in notice['targets'] if t['yj_code'] == '2491001M3044')
        packages = {p['unified_product_code']: p['supply'] for p in target['packages']}
        self.assertEqual(packages['086-151009']['status'], 'stopped')
        for code in ('086-151023', '086-151016'):
            self.assertEqual(packages[code]['status'], 'normal')
            self.assertEqual(packages[code]['plans'], [{'event': 'discontinuation', 'timing': '在庫消尽次第'}])
        self.assertTrue(all('未確認' in p['note'] for p in packages.values()))

    def test_sanwa_tele_and_losarhido_packages_keep_source_scope(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'sanwa-packages-telmisartan-losarhido-20261001')
        self.assertNotIn('2027年3月', ' '.join(notice['cautions']))
        expected = {
            '2149042F1165': {'086-260237': 'normal', '086-260244': 'normal', '086-260251': 'stopped', '086-260268': 'stopped'},
            '2149110F1236': {'086-678506': 'normal', '086-678520': 'stopped'},
        }
        for target in notice['targets']:
            if target['yj_code'] in expected:
                packages = {p['unified_product_code']: p['supply']['status'] for p in target['packages']}
                self.assertEqual(packages, expected.pop(target['yj_code']))
                self.assertTrue(all('未確認' in p['supply']['note'] for p in target['packages']))
        self.assertEqual(expected, {})

    def test_sawai_memantine_future_depletion_is_not_a_current_stop(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'sawai-memantine-od10-package-202610')
        self.assertEqual((notice['announced_at'], notice['listed_at']), ('2026-10', '2026-10-30'))
        target, = notice['targets']
        self.assertEqual(target['yj_code'], '1190018F5150')
        packages = {p['unified_product_code']: p['supply'] for p in target['packages']}
        self.assertEqual(packages['080-113171']['status'], 'limited')
        for code in ('080-113188', '080-113140'):
            self.assertEqual(packages[code]['status'], 'unconfirmed')
            self.assertEqual(packages[code]['plans'], [{'event': 'stock_depletion', 'timing': '2027年1月見込み'}])
            self.assertIn('未確認', packages[code]['note'])

    def test_sawai_stock_plans_preserve_package_dates_as_forecasts(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        expected = {
            '080-210115': '2027年1月見込み', '080-210146': '2027年4月見込み',
            '080-211112': '2026年12月見込み', '080-211143': '2027年7月見込み',
            '080-212119': '2027年2月見込み', '080-308010': '2027年2月見込み',
            '080-308041': '2027年6月見込み',
        }
        for notice in document['notices']:
            if notice['id'] not in ('sawai-irbesartan-package-plan-202610', 'sawai-loratadine-package-plan-202610'):
                continue
            self.assertEqual((notice['announced_at'], notice['listed_at']), ('2026-10', '2026-10-20'))
            for target in notice['targets']:
                for package in target['packages']:
                    supply = package['supply']
                    self.assertEqual(supply['status'], 'limited')
                    self.assertEqual(supply['plans'], [{'event': 'stock_depletion', 'timing': expected.pop(package['unified_product_code'])}])
                    self.assertIn('未確認', supply['note'])
        self.assertEqual(expected, {})

    def test_sawai_candesartan_forecasts_match_each_package(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'sawai-candesartan-package-plan-202610')
        expected = {
            '080-004912': '2027年4月見込み', '080-005117': '2027年5月見込み',
            '080-005124': '2027年5月見込み', '080-005155': '2027年7月見込み',
            '080-005315': '2027年5月見込み', '080-005322': '2027年5月見込み',
            '080-005353': '2027年8月見込み', '080-005414': '2027年4月見込み',
        }
        self.assertEqual({t['yj_code'] for t in notice['targets']}, {'2149040F1239', '2149040F2235', '2149040F3231', '2149040F4238'})
        for target in notice['targets']:
            for package in target['packages']:
                supply = package['supply']
                self.assertEqual(supply['status'], 'limited')
                self.assertEqual(supply['plans'], [{'event': 'stock_depletion', 'timing': expected.pop(package['unified_product_code'])}])
                self.assertIn('未確認', supply['note'])
        self.assertEqual(expected, {})

    def test_maruishi_package_plans_preserve_timing_and_unknowns(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        expected = {
            '211-128302': ('limited', '2026年12月中旬予定'),
            '211-128319': ('unconfirmed', '2026年10月下旬予定'),
            '211-162603': ('limited', '2027年3月予定'),
            '211-162610': ('limited', '2027年5月予定'),
        }
        for notice in document['notices']:
            if notice['id'] not in ('maruishi-monilac-package-plan-202610', 'maruishi-metronidazole-package-plan-202610'):
                continue
            for target in notice['targets']:
                for package in target['packages']:
                    status, timing = expected.pop(package['unified_product_code'])
                    self.assertEqual(package['supply']['status'], status)
                    self.assertEqual(package['supply']['plans'][0], {'event': 'stock_depletion', 'timing': timing})
                    self.assertIn('未確認', package['supply']['note'])
                    if notice['id'] == 'maruishi-monilac-package-plan-202610':
                        self.assertEqual(package['supply']['plans'][1], {'event': 'shipment_resumption', 'timing': '2026年12月下旬予定'})
        self.assertEqual(expected, {})

    def test_bazedoxifene_preserves_package_forecast_and_uncertainty(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'sawai-bazedoxifene-package-202604')
        self.assertEqual((notice['announced_at'], notice['listed_at'], notice['collection_mode']),
                         ('2026-04', '2026-04-08', 'manual'))
        target, = notice['targets']
        self.assertEqual(target['yj_code'], '3999027F1039')
        packages = {p['package']: p['supply'] for p in target['packages']}
        self.assertEqual(set(packages), {'PTP140錠', 'PTP100錠', 'PTP500錠'})
        self.assertEqual(packages['PTP140錠']['plans'], [
            {'event': 'stock_depletion', 'timing': '2026年11月見込み'},
            {'event': 'discontinuation', 'timing': '在庫消尽をもって販売中止予定'}])
        for name, supply in packages.items():
            self.assertEqual(supply['status'], 'unconfirmed')
            self.assertIn('未確認', supply['note'])
            if name != 'PTP140錠':
                self.assertIn('販売継続包装', supply['note'])
                self.assertEqual(supply['plans'], [])

    def test_towa_amaluet_second_strength_remains_package_scoped(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'towa-amaluet2-package-202610')
        self.assertEqual(notice['collection_mode'], 'manual')
        self.assertEqual(notice['announced_at'], '2026-10')
        target, = notice['targets']
        self.assertEqual(target['yj_code'], '2190102F1106')
        package, = target['packages']
        self.assertEqual(package['package'], 'PTP100錠')
        self.assertEqual(package['supply']['status'], 'stopped')
        self.assertIn('未確認', package['supply']['note'])
        self.assertEqual(package['supply']['plans'], [{'event': 'shipment_resumption', 'timing': '未定'}])
        self.assertTrue(any('単剤2剤' in caution for caution in notice['cautions']))
        self.assertTrue(any('2026年9月末で終了' in caution for caution in notice['cautions']))

    def test_manual_mode_does_not_relax_source_and_date_validation(self):
        document, rows = self.fixture()
        notice = document['notices'][0]; notice['collection_mode'] = 'manual'
        self.assertEqual(validate(document, rows), [])
        for field, value in [('collection_mode', 'auto'), ('collection_mode', None),
                             ('url', 'https://example.test/fixture.pdf'), ('sha256', 'bad'),
                             ('verified_at', '2026-10')]:
            broken = copy.deepcopy(document); broken['notices'][0][field] = value
            self.assertTrue(validate(broken, rows))

    def test_reviewed_hilnamin_plans_keep_seven_packages_and_three_tablet_strengths(self):
        document = json.loads((Path(__file__).resolve().parents[1] / 'manufacturer_notices.json').read_text())
        notice = next(n for n in document['notices'] if n['id'] == 'amel-hilnamin-tablets-package-plan-202609')
        self.assertEqual(notice['collection_mode'], 'manual')
        self.assertEqual(notice['event_type'], 'resumption_planned')
        self.assertEqual(notice['announced_at'], '2026-09')
        self.assertEqual(notice['verified_at'], '2026-10-18')
        self.assertNotIn('listed_at', notice)
        self.assertEqual(notice['sha256'], '60eada8c9fa8bb7b2f0789758f173ffc52cb88bdfc80c681baadf0e0453de80b')
        self.assertEqual({t['yj_code'] for t in notice['targets']}, {'1172014F1027', '1172014F2139', '1172014F3038'})
        expected = {
            ('1172014F1027', 'PTP100錠'): ('2026年11月', '14987058682033'),
            ('1172014F1027', 'PTP1000錠'): ('2027年1月', '14987058682118'),
            ('1172014F1027', 'バラ1000錠'): ('2026年12月', '14987058682613'),
            ('1172014F2139', 'PTP100錠'): ('2026年10月', '14987058683030'),
            ('1172014F2139', 'バラ1000錠'): ('2026年11月', '14987058683610'),
            ('1172014F3038', 'PTP100錠'): ('2026年11月', '14987058684037'),
            ('1172014F3038', 'バラ1000錠'): ('2027年2月', '14987058684617'),
        }
        observed = {}
        for target in notice['targets']:
            self.assertEqual(target['source_pages'], [1, 2])
            for package in target['packages']:
                supply = package['supply']
                # The narrative schedules a stop, while both tables use stopped codes.
                # Do not resolve that timing ambiguity into a package status.
                self.assertEqual(supply['status'], 'unconfirmed')
                self.assertNotIn('status_text', supply)
                self.assertIn('実際の停止時点は未確認', supply['note'])
                plans = {p['event']: p['timing'] for p in supply['plans']}
                self.assertEqual(plans['shipment_resumption'], '2027年3月頃')
                observed[(target['yj_code'], package['package'])] = (plans['stock_depletion'], package['gs1_sales'])
        self.assertEqual(observed, expected)


if __name__ == '__main__':
    unittest.main()
