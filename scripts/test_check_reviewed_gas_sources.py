import unittest
import csv
import json
from pathlib import Path
from check_reviewed_gas_sources import validate


class ReviewedGasSourceTests(unittest.TestCase):
    def setUp(self):
        self.reviewed = {'X00001': {'name': '液化酸素', 'manufacturer': '会社A'}}

    def test_same_identity_and_removed_row(self):
        self.assertEqual([], validate([('X00001', '液化酸素', '会社Ａ')], self.reviewed))
        self.assertEqual([], validate([], self.reviewed))

    def test_changed_name_maker_and_duplicate_stop(self):
        self.assertTrue(validate([('X00001', '液体窒素', '会社A')], self.reviewed))
        self.assertTrue(validate([('X00001', '液化酸素', '会社B')], self.reviewed))
        self.assertTrue(validate([('X00001', '液化酸素', '会社A'), ('X00001', '液化酸素', '会社A')], self.reviewed))

    def test_reviewed_rows_match_published_fields_without_guessing_sellers(self):
        root = Path(__file__).resolve().parent.parent
        reviewed = json.loads((root / 'verified_missing_gas_sellers.json').read_text(encoding='utf-8'))['products']
        self.assertEqual(160, len(reviewed))
        self.assertEqual(97, sum(v.get('exclude_from_limit', True) is True for v in reviewed.values()))
        self.assertEqual(63, sum(v.get('exclude_from_limit', True) is False for v in reviewed.values()))
        verified = {
            'X00008': 'イワサワ',
            'X00017': '江藤酸素',
            'X00023': '鹿児島酸素',
            'X00026': 'カネコ商会',
            'X00030': 'Ｋｉｓｔ',
            'X00040': '京葉帝酸',
            'X00042': 'コイケ酸商',
            'X00045': 'サイサン',
            'X00050': 'サツマ酸素工業',
            'X00054': '山陰酸素工業',
            'X00060': '静岡酸素',
            'X00070': '大和酸素',
            'X00073': '高浜酸素',
            'X00078': '中国アセチレン',
            'X00079': '千代田',
            'X00088': '東邦酸素工業',
            'X00102': 'ババ',
            'X00112': '福岡酸素',
            'X00114': '福豊帝酸',
            'X00115': '藤井商事',
            'X00117': 'フジオックス',
            'X00119': '伏山酸素商会',
            'X00120': '宝山産業',
            'X00122': '北良',
            'X00123': '星医療酸器',
            'X00125': '松山酸素',
            'X00131': '大和サンソ',
            'X00132': '吉住酸素工業',
            'X00135': '和歌山酸素',
            'X00144': '鹿児島酸素',
            'X00148': 'Ｋｉｓｔ',
            'X00160': '大和酸素工業',
            'X00166': '東邦酸素工業',
            'X00170': '福岡酸素',
            'X00172': '星医療酸器',
            'X00231': '静岡酸素',
            'X00293': 'フジオックス',
            'X00376': '静岡酸素',
            'X00402': '松山酸素',
        }
        self.assertEqual(verified, {k: v['verified_seller'] for k, v in reviewed.items()
                                    if 'verified_seller' in v})
        for code in verified:
            self.assertFalse(reviewed[code]['exclude_from_limit'])
            self.assertEqual('2026-12-15', reviewed[code]['seller_verified_on'])
            self.assertTrue(reviewed[code]['seller_source'].startswith('https://'))
        with (root / 'drugs_app_ready.csv').open(encoding='utf-8-sig', newline='') as f:
            rows = {r['YJコード']: r for r in csv.DictReader(f)}
        for code, expected in reviewed.items():
            if code not in rows:  # 原表から消えた製品の削除は許容する。
                continue
            self.assertEqual(rows[code]['商品名'], expected['name'], code)
            self.assertEqual(rows[code]['製造メーカー'], expected['manufacturer'], code)
            self.assertEqual(rows[code]['販売メーカー'], verified.get(code, ''), code)

    def test_review_evidence_records_source_dates_and_hashes(self):
        root = Path(__file__).resolve().parent.parent
        evidence = json.loads((root / 'verified_missing_gas_sellers.json').read_text(encoding='utf-8'))
        self.assertEqual('2026-11-06', evidence['source_date'])
        self.assertRegex(evidence['source_sha256'], r'^[0-9a-f]{64}$')
        documents = evidence['association_document_evidence']
        self.assertEqual({'液体酸素', '酸素', '窒素', '二酸化炭素', '液体窒素'}, {d['kind'] for d in documents})
        self.assertEqual(5, len(documents))
        for document in documents:
            self.assertRegex(document['document_date'], r'^\d{4}-\d{2}-\d{2}$')
            self.assertTrue(document['url'].startswith('https://www.jimga.or.jp/'))
            self.assertRegex(document['sha256'], r'^[0-9a-f]{64}$')
