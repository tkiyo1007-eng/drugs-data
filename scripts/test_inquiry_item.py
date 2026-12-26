"""問い合わせ品目の見込みと、原文が対象とする包装の回帰検査。"""
import unittest
from pathlib import Path

import generate_item_pages as pages
import inquiry_item as inquiry
from inquiry_products import is_inquiry_row


class InquiryItemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.rows = {r["YJコード"]: r for r in pages.load_csv(root / "drugs_app_ready.csv") if is_inquiry_row(r)}
        cls.notices = pages.load_manufacturer_notices(root / "manufacturer_notices.json")

    def documents(self, key, *, changed=False, review=False, trusted=True):
        row = self.rows[key]
        matches = pages.matching_manufacturer_notices(row, self.notices, {})
        if changed:
            latest = max(m["notice"]["announced_at"] for m in matches)
            for match in matches:
                if match["notice"]["announced_at"] == latest:
                    match["source_changed"] = True
        return inquiry.sources(row, matches, trusted, lambda n: review,
                               pages.valid_package_supply, pages.PACKAGE_PLAN_LABELS)

    def test_scope_requires_all_identifiers(self):
        row = self.rows["2456405D1027"]
        self.assertTrue(is_inquiry_row(row))
        for field in ("YJコード", "商品名", "販売メーカー", "製造メーカー", "規格"):
            other = dict(row, **{field: "別製品"})
            self.assertFalse(is_inquiry_row(other))
            self.assertEqual("", inquiry.summary(other, "limited", "2026-12-25", "ウ. 未定", None))

    def test_outlook_needs_source_and_is_not_a_package_date(self):
        fn = inquiry.forecast
        self.assertIn("解除見込み", fn("limited", "ウ. 未定", None))
        self.assertIn("未定", fn("limited", "ウ. 未定", None))
        self.assertNotIn("未定", fn("stopped", "エ. －", None))
        self.assertIn("未確認", fn("stopped", "ア. あり", None))
        period = fn("stopped", "ア. あり", ("2027年6月頃", "https://example.jp/file.xlsx"))
        self.assertIn("2027年6月頃", period)
        self.assertIn("解消見込み", period)
        self.assertIn("file.xlsx", period)
        self.assertEqual("", fn("ok", "ウ. 未定", None))

    def test_only_discontinued_package_in_sales_section(self):
        for key in ("2456405D1027", "2456405D2023"):
            source = self.documents(key)
            supply, sale = source.split("販売中止の案内")
            self.assertIn("10管", supply)
            self.assertNotIn("50管", supply)
            self.assertNotIn("10管", sale)
            self.assertIn("50管", sale)
            self.assertIn("在庫消尽予定", sale)
            self.assertNotIn("在庫消尽済み", sale)
        sale = self.documents("2123014F2228").split("販売中止の案内")[1]
        self.assertNotIn("PTP100錠", sale)
        self.assertIn("PTP1000錠", sale)

    def test_continuing_package_not_in_end_heading_or_search_excerpt(self):
        for key, ending, continuing in (("2456405D1027", "50管", "10管"), ("2456405D2023", "50管", "10管"),
                                       ("2123014F2228", "PTP1000錠", "PTP100錠")):
            row = self.rows[key]
            labels = pages.manufacturer_discontinuation_labels(row, self.notices, {})
            self.assertIn(ending, "".join(labels))
            self.assertNotIn(continuing, "".join(labels))
            _, excerpt = pages.packaged_discontinuation_metadata(row, self.notices, {}, None, True)
            self.assertIn(ending, excerpt)
            self.assertNotIn(continuing, excerpt)

    def test_recheck_does_not_resurrect_older_status(self):
        key = "6141001D1033"
        self.assertIn("1g×500包", self.documents(key))
        for options in (dict(changed=True), dict(review=True), dict(trusted=False)):
            result = self.documents(key, **options)
            self.assertIn("再確認", result)
            self.assertNotIn("1g×500包", result)
            self.assertNotIn('href=', result)

    def test_history_and_release_are_distinct(self):
        source = self.documents("6141001R2053")
        supply, sale = source.split("販売中止の案内")
        self.assertIn("100g（瓶）", supply)
        self.assertIn("限定出荷継続", supply)
        self.assertIn("500g（瓶）", sale)
        self.assertIn("在庫消尽済み", sale)
        self.assertNotIn("100g（瓶）", sale)
        self.assertIn("48枚", self.documents("2482800S1026").split("販売中止の案内")[1])
