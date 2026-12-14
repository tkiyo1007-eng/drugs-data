import copy
import unittest

import audit_package_watch as audit


class PackageWatchTests(unittest.TestCase):
    def setUp(self):
        self.header = [None] * 16
        self.header[4:7] = ["⑤YJコード", "⑥品名", "⑦製造販売業者"]
        self.header[11] = "⑫「出荷対応」"
        self.header[15] = "⑯限定出荷の解除見込み／供給停止の解消見込み／販売中止品の在庫消尽時期"
        self.row = [""] * 16
        self.row[4:7] = ["1234567F1234", "テスト錠１０ｍｇ", "Ａ社"]
        self.row[11] = "①通常出荷"
        self.row[15] = "PTP１００錠のみ停止"
        self.normal = {"1234567F1234": ("テスト錠１０ｍｇ", "Ａ社", self.row[15])}
        self.sample = {"schema": 1, "date": "2026-12-11", "checked": "2026-12-12", "imported": True,
                       "errors": {}, "normal": 1, "total": 2,
                       "notes": audit.sheet_candidates(self.normal, "https://www.mhlw.go.jp/a.xlsx"),
                       "notices": {}, "index": {}, "documents": {"資料": {"hash": "abc", "pages": ["a", "b"],
                                                       "detail": "全2ページ", "url": "https://example.com/a.pdf"}}}

    def test_normal_items_only_and_exact_identity(self):
        other = self.row.copy()
        other[4], other[11] = "1234567F1235", "⑤供給停止"
        self.assertEqual(audit.source_rows(iter([self.header, self.row, other])), (self.normal, 2))
        with self.assertRaises(ValueError):
            audit.source_rows(iter([self.header, self.row, self.row]))
        self.header[15] = "別の列"
        with self.assertRaises(ValueError):
            audit.source_rows(iter([self.header, self.row]))

    def test_announcement_keeps_sales_channel_package_and_source_identity(self):
        code = self.row[4]
        products = {code: {"商品名": "テスト錠10mg", "製造メーカー": "A社", "販売メーカー": "B社"}}
        target = {"yj_code": code, "product_name": "テスト錠10mg", "maker": "B社",
                  "packages": [{"package": "PTP100錠", "supply": {"status": "limited"}},
                               {"package": "PTP1000錠", "supply": {"status": "unconfirmed"}}]}
        notice = {"id": "published", "announced_at": "2026-12", "title": "包装別情報",
                  "url": "https://example.com/info", "maker": "B社", "targets": [target]}
        records = audit.notice_candidates([notice], self.normal, products)
        self.assertEqual(len(records), 2)
        self.assertEqual(sum(v["attention"] for v in records.values()), 1)
        self.assertTrue(all(v["match"] == "品名・会社一致" for v in records.values()))
        target["packages"][0]["supply"]["status"] = "normal"
        revised = audit.notice_candidates([notice], self.normal, products)
        changes = list(audit.differences(records, revised, "notices"))
        self.assertEqual(len(changes), 1)
        self.assertIn("限定出荷", changes[0]["before"]["detail"])
        self.assertIn("通常出荷", changes[0]["after"]["detail"])
        target["maker"] = "C社"
        held = audit.notice_candidates([notice], self.normal, products)
        self.assertTrue(all("保留" in v["match"] for v in held.values()))
        target["packages"].append(target["packages"][1])
        with self.assertRaises(ValueError):
            audit.notice_candidates([notice], self.normal, products)

    def test_first_run_not_counted_and_another_workbook_url_not_a_change(self):
        self.assertIsNone(audit.compare(self.sample, None))
        self.assertIn("初回", audit.summary(self.sample, None, None))
        new = copy.deepcopy(self.sample)
        new["notes"][self.row[4]]["url"] += "?rev=2"
        self.assertFalse(any(audit.compare(new, self.sample).values()))

    def test_removed_note_not_resumed_and_later_pdf_page_changed(self):
        new = copy.deepcopy(self.sample)
        new["notes"] = {}
        new["documents"]["資料"]["pages"][1] = "c"
        changes = audit.compare(new, self.sample)
        self.assertEqual(changes["notes"][0]["kind"], "対象外・記載消失")
        self.assertEqual(changes["documents"][0]["changed_pages"], [2])
        summary = audit.summary(new, changes, self.sample)
        self.assertIn("解除を意味しません", summary)
        self.assertIn("変更ページ 2", summary)

    def test_failure_or_older_workbook_cannot_mass_remove_or_replace_baseline(self):
        new = copy.deepcopy(self.sample)
        new.update(date="2026-12-10", notes={}, documents={}, errors={"資料": "通信失敗"})
        changes = audit.compare(new, self.sample)
        self.assertEqual(changes, {"documents": []})
        self.assertIn("厚労省原表", new["errors"])
        self.assertIn("比較を保留", audit.summary(new, changes, self.sample))
        with self.assertRaises(ValueError):
            audit.compare(self.sample, new)

    def test_kenei_link_is_selected_by_title_and_host(self):
        path = "/cms/wp-content/uploads/2026/12/latest.pdf"
        self.assertEqual(audit.kenei_link(f'<a href="{path}"><div>出荷状況一覧表</div></a>'),
                         "https://www.kenei-pharm.com" + path)
        with self.assertRaises(ValueError):
            audit.kenei_link('<a href="https://other.example/latest.pdf">出荷状況一覧表</a>')
        with self.assertRaises(ValueError):
            audit.kenei_codes("お知らせ")

    def test_report_escapes_markup(self):
        self.assertNotIn("[", audit.safe("[誤誘導](url)"))
        self.assertNotIn("<", audit.safe("<script>"))
        self.assertNotIn("](", audit.link({"url": "javascript:alert(0)"}))

    def test_index_allows_multiple_titles_and_ignores_poll_timestamps(self):
        item = {"maker": "Ａ社", "title": "100錠包装の出荷調整", "url": "https://example.com"}
        other = dict(item, title="100錠包装の出荷調整解除")
        feed = {"items": [dict(item, id="one", posted_at="2026-10")]}
        def get(entries):
            return audit.index_candidates({self.row[5]: entries}, feed, self.normal)
        first = get([item, other])
        self.assertEqual(len(first), 2)
        self.assertIn("品目未照合", first["headline/one"]["match"])
        self.assertEqual(first, get([other, dict(item, last_checked="2026-12-01")]))
        self.assertEqual(len(list(audit.differences(first, get([item]), "index"))), 1)
