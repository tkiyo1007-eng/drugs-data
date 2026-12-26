"""問い合わせ製品の比較ページで、品目全体と包装の予定を混同しない。"""
from pathlib import Path
import unittest

from generate_curated_pages import (
    inquiry_documents, inquiry_outlook, load_manufacturer_notices, load_rows, manufacturer_notice_index,
    product_page,
)


ROOT = Path(__file__).resolve().parents[1]


class InquiryComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {row['YJコード']: row for row in load_rows(ROOT / 'drugs_app_ready.csv')}
        cls.index = manufacturer_notice_index(load_manufacturer_notices(ROOT / 'manufacturer_notices.json'))

    def test_forecast_requires_matching_presentation_and_workbook(self):
        key = "1172014C1055"
        row = dict(self.rows[key], 供給状況="②限定出荷", 代替候補="", **{"解除・解消見込み": "ア. あり"})
        workbook = {"excel_date": "2026-12-25", "url": "https://www.mhlw.go.jp/content/10800000/261225iyakuhinkyoukyu.xlsx",
                    "release_outlooks": {key: "2027年3月頃"}}
        self.assertIn("2027年3月頃", inquiry_outlook(row, "2026-12-25", workbook))
        self.assertNotIn("2027年3月頃", inquiry_outlook(row, "2026-12-24", workbook))
        for change in [dict(商品名="ヒルナミン散50%"), dict(販売メーカー="別会社"), dict(規格="5mg"), dict(供給状況="①通常出荷")]:
            self.assertEqual(inquiry_outlook(dict(row, **change), "2026-12-25", workbook), "")
        row["解除・解消見込み"] = "ウ. 未定"
        self.assertIn("未定", inquiry_outlook(row, "2026-12-25", workbook))
        row["解除・解消見込み"] = "エ. －"
        text = inquiry_outlook(dict(row, 供給状況="⑤供給停止"), "2026-12-25", workbook)
        self.assertIn("解消見込み", text)
        self.assertNotIn("未定", text)

    def test_notice_scope_and_fallback(self):
        key = "2456405D1027"
        row = self.rows[key]
        notices = [n for n in self.index[key] if n["id"] in {
            "shionogi-steroid-limited-followup-202608", "shionogi-steroid-50ampoule-discontinuation-202601"}]
        self.assertEqual(len(notices), 2)
        index = {key: notices}
        docs = inquiry_documents([row], index, {"items": []}, True)
        limitation, withdrawal = docs[key].split("販売中止の案内")
        self.assertIn("10管", limitation)
        self.assertIn("50管", withdrawal)
        self.assertNotIn("10管", withdrawal)
        self.assertIn("在庫消尽予定", withdrawal)
        self.assertNotIn('href=', inquiry_documents([row], index, {}, False)[key])
        self.assertNotIn('href=', inquiry_documents([row], index, None, True)[key])
        self.assertEqual(inquiry_documents([dict(row, 規格="別規格")], index, {}, True), {})
        page, _ = product_page({"slug": "predonine-soluble-10mg", "label": "水溶性プレドニン10mg",
                                "query": "水溶性プレドニン10mg"}, [row], {key}, {}, documents=docs)
        self.assertEqual(page.count('id="productItems"'), 1)
        self.assertIn('href="#productItems"', page)
        for notice in notices:
            self.assertEqual(page.count(f'href="{notice["url"]}"'), 1)
