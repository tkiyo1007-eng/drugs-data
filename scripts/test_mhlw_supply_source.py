import datetime as dt
import unittest

from mhlw_supply_source import extract_package_supply_notes, extract_release_outlooks, format_supply_row_date, supply_source_from_page


class MhlwSupplySourceTests(unittest.TestCase):
    TODAY = dt.date(2026, 10, 14)
    URL = "https://www.mhlw.go.jp/content/10800000/001758803.xlsx"

    def test_supply_row_dates_match_the_existing_csv_format(self):
        cases = (
            ("2026年11月30日", "2026/11/30"),
            ("２０２６年４月１日", "2026/04/01"),
            (dt.datetime(2026, 11, 30), "2026/11/30"),
            ((dt.date(2026, 11, 30) - dt.date(1899, 12, 30)).days, "2026/11/30"),
            ("2026/11/30", "2026/11/30"),
            (None, ""),
            ("", ""),
            ("2026年2月30日", "2026年2月30日"),
        )
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(format_supply_row_date(value), expected)

    def test_package_notes_retain_only_an_explicit_single_pack_stop_on_a_normal_row(self):
        header = [""] * 20
        header[15] = "⑯限定出荷の解除見込み／供給停止の解消見込み／販売中止品の在庫消尽時期"
        row = [""] * 20
        row[4], row[11] = "2478003F1031", "①通常出荷"
        for note in ("100錠（PTP）包装のみ出荷停止", "１００錠（ＰＴＰ）包装のみ出荷停止。"):
            row[15] = note
            self.assertEqual({row[4]: note}, extract_package_supply_notes(header, [row]))
        self.assertEqual({}, extract_package_supply_notes(header, [row, row]))
        self.assertEqual({}, extract_package_supply_notes([""] * 20, [row]))
        row[11] = "⑤供給停止"
        self.assertEqual({}, extract_package_supply_notes(header, [row]))
        row[11] = "①通常出荷"
        for note in ("", None, "100錠（PTP）包装のみ出荷停止を解除", "全包装の出荷再開"):
            row[15] = note
            self.assertEqual({}, extract_package_supply_notes(header, [row]))

    def test_release_outlooks_follow_explicit_workbook_values_by_yj(self):
        header = [""] * 20
        header[15] = "⑯限定出荷の解除見込み／\n供給停止の解消見込み／\n販売中止品の在庫消尽時期"
        row = [""] * 20
        row[4], row[5], row[11], row[14] = "2649805M1026", "ユベラ軟膏", "②限定出荷（自社の事情）", "ア. あり"
        for value, expected in (("2027年3月", "2027年3月"), ("2027年４月下旬", "2027年４月下旬"),
                                (dt.datetime(2027, 5, 10), "2027年5月10日"), ("", ""), ("－", ""), ("時期調整中", ""), ("未定（2027年3月に案内予定）", ""),
                                ("解除見込み2026/6/末", "解除見込み2026/6/末"), ("2027-04-01", "2027-04-01"),
                                ("３か月以内", "３か月以内")):
            with self.subTest(value=value):
                row[15] = value
                self.assertEqual({row[4]: expected} if expected else {}, extract_release_outlooks(header, [row]))
        row[15] = "2027年3月"
        other = row.copy()
        other[4], other[5], other[15] = "2359110B1037", "モビコール配合内用剤ＬＤ", "2027年6月頃"
        self.assertEqual({row[4]: "2027年3月", other[4]: "2027年6月頃"},
                         extract_release_outlooks(header, [row, other]))
        other[14], other[15] = "エ. －", "2027年3月在庫消尽見込み"
        self.assertEqual({row[4]: "2027年3月"}, extract_release_outlooks(header, [row, other]))
        self.assertEqual({}, extract_release_outlooks([""] * 20, [row]))
        self.assertEqual({}, extract_release_outlooks(header, [row, row]))
        row[14] = "ウ. 未定"
        self.assertEqual({}, extract_release_outlooks(header, [row]))
        row[14], row[11] = "ア. あり", "⑤供給停止"
        self.assertEqual({row[4]: "2027年3月"}, extract_release_outlooks(header, [row]))
        row[16], row[15] = "D．薬価削除予定", "2027年3月在庫消尽見込み"
        self.assertEqual({}, extract_release_outlooks(header, [row]))
        row[16], row[15] = "C．出荷停止", "原料供給開始後、解消見込"
        self.assertEqual({}, extract_release_outlooks(header, [row]))

    def page(self, label="医療用医薬品供給状況（令和８年10月13日現在）", href=None):
        return f'<a href="{href or self.URL}">{label}</a>'

    def test_numeric_name_uses_explicit_official_anchor_date(self):
        record = supply_source_from_page(self.page(), self.TODAY)
        self.assertEqual(record, {"file": "001758803.xlsx", "url": self.URL, "excel_date": "2026-10-13"})

    def test_relative_url_full_width_digits_nested_label_and_whitespace(self):
        page = self.page("医療用医薬品供給状況（<span>令和８年１０月１３日</span>現在）\n", "/content/10800000/001758803.xlsx")
        self.assertEqual(supply_source_from_page(page, self.TODAY)["url"], self.URL)
        self.assertEqual(supply_source_from_page(page, self.TODAY)["excel_date"], "2026-10-13")

    def test_gregorian_and_first_reiwa_year_are_explicit_supported_dates(self):
        for label, expected in [("医療用医薬品供給状況（2026年10月13日現在）", "2026-10-13"),
                                ("医療用医薬品供給状況（令和元年5月1日現在）", "2019-05-01")]:
            with self.subTest(label=label):
                self.assertEqual(supply_source_from_page(self.page(label), self.TODAY)["excel_date"], expected)

    def test_legacy_filename_remains_supported_without_date_in_label(self):
        page = self.page("供給状況", "/content/10800000/261008iyakuhinkyoukyu.xlsx")
        self.assertEqual(supply_source_from_page(page, self.TODAY)["excel_date"], "2026-10-08")

    def test_legacy_filename_and_explicit_label_must_agree(self):
        href = "/content/10800000/261013iyakuhinkyoukyu.xlsx"
        self.assertEqual(supply_source_from_page(self.page(href=href), self.TODAY)["excel_date"], "2026-10-13")
        with self.assertRaisesRegex(ValueError, "一致しません"):
            supply_source_from_page(self.page(href=href.replace("261013", "261008")), self.TODAY)

    def test_missing_date_is_not_inferred_from_numeric_name_or_today(self):
        with self.assertRaisesRegex(ValueError, "不明"):
            supply_source_from_page(self.page("医療用医薬品供給状況"), self.TODAY)

    def test_invalid_future_and_wrong_era_dates_are_rejected(self):
        for date in ["令和8年2月30日", "令和8年10月15日", "令和0年10月13日", "令和元年4月30日",
                     "2026年13月1日", "令和八年10月13日", "令和8年10月13日・14日"]:
            with self.subTest(date=date), self.assertRaises(ValueError):
                supply_source_from_page(self.page(f"医療用医薬品供給状況（{date}現在）"), self.TODAY)

    def test_legacy_invalid_or_future_filename_is_rejected(self):
        for name in ["260230iyakuhinkyoukyu.xlsx", "261015iyakuhinkyoukyu.xlsx"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                supply_source_from_page(self.page("供給状況", f"/content/10800000/{name}"), self.TODAY)

    def test_date_from_another_paragraph_or_unrelated_anchor_is_not_adopted(self):
        for page in ["<p>令和8年10月13日現在</p>" + self.page("医療用医薬品供給状況"),
                     self.page("別資料（令和8年10月13日現在）")]:
            with self.subTest(page=page), self.assertRaises(ValueError):
                supply_source_from_page(page, self.TODAY)

    def test_two_distinct_workbooks_are_ambiguous_even_if_both_have_dates(self):
        page = self.page() + self.page(href=self.URL.replace("001758803", "001758804"))
        with self.assertRaisesRegex(ValueError, "一意"):
            supply_source_from_page(page, self.TODAY)

    def test_identical_duplicate_link_is_allowed_but_conflicting_date_is_not(self):
        self.assertEqual(supply_source_from_page(self.page() * 2, self.TODAY)["excel_date"], "2026-10-13")
        with self.assertRaisesRegex(ValueError, "複数"):
            supply_source_from_page(self.page() + self.page("医療用医薬品供給状況（令和8年10月12日現在）"), self.TODAY)

    def test_non_official_hosts_schemes_credentials_queries_and_traversal_are_rejected(self):
        for href in [self.URL.replace("https:", "http:"), self.URL.replace("www.mhlw.go.jp", "example.com"),
                     self.URL.replace("www.mhlw.go.jp", "www.mhlw.go.jp.example.com"),
                     self.URL.replace("www.mhlw.go.jp", "user:secret@www.mhlw.go.jp"),
                     self.URL.replace("www.mhlw.go.jp", "www.mhlw.go.jp:invalid"),
                     self.URL.replace("/10800000/", "/10800000/../10800000/"),
                     self.URL.replace("/10800000/", "/10800000/%2e%2e/10800000/"),
                     self.URL.replace("/10800000/", "/10800000/%252e%252e/10800000/"),
                     self.URL + "?file=other", self.URL + "#other", "//example.com/content/10800000/001758803.xlsx",
                     self.URL.replace("/content/", "/other/"), self.URL.replace(".xlsx", ".xlsx/extra"),
                     self.URL.replace("001758803", "unidentified"), self.URL.replace("https://", "https:\\\\")]:
            with self.subTest(href=href), self.assertRaises(ValueError):
                supply_source_from_page(self.page(href=href), self.TODAY)

    def test_missing_incomplete_or_duplicate_href_is_rejected(self):
        for page in ["<p>一覧は未掲載</p>", self.page()[:-4],
                     f'<a href="{self.URL}" href="{self.URL}">医療用医薬品供給状況（令和8年10月13日現在）</a>']:
            with self.subTest(page=page), self.assertRaises(ValueError):
                supply_source_from_page(page, self.TODAY)


if __name__ == "__main__":
    unittest.main()
