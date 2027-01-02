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


class PackageScanRetryTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        self.workbook = "https://www.mhlw.go.jp/content/1/261228iyakuhinkyoukyu.xlsx"
        kenei_pdf = "https://www.kenei-pharm.com/cms/wp-content/uploads/2026/12/latest.pdf"
        self.bodies = {
            audit.MHLW_SUPPLY_PAGE: f'<a href="{self.workbook}">Excel</a>'.encode(),
            self.workbook: b"workbook",
            audit.KENEI_INDEX: f'<a href="{kenei_pdf}">出荷状況一覧表</a>'.encode(),
            audit.KENEI_PRODUCT: "重質酸化マグネシウム<table>販売包装単位 商品コード</table>".encode(),
            kenei_pdf: b"%PDF-1.7",
            **{url: b"%PDF-1.7" for url in audit.PDFS.values()},
        }
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        digest = audit.digest(self.bodies[self.workbook])
        for name, body in {
            "mhlw_source.json": f'{{"excel_date":"2026-12-28","sha256":"{digest}"}}',
            "drugs_app_ready.csv": "YJコード\n",
            "manufacturer_notices.json": '{"notices":[]}',
            "maker_announcement_events.json": '{}',
            "manufacturer_bulletins.json": '{"sources":[]}',
        }.items():
            (self.root / name).write_text(body, encoding="utf-8")

    def scan(self, failures):
        from datetime import date
        from io import BytesIO
        from unittest.mock import Mock, call, patch
        from urllib.error import URLError

        calls = dict.fromkeys(self.bodies, 0)

        def open_source(request, timeout):
            url = request.full_url
            calls[url] += 1
            if calls[url] <= failures.get(url, 0):
                raise URLError(TimeoutError("timed out"))
            response = BytesIO(self.bodies[url])
            response.status = 200
            response.headers = {}
            return response

        # CIにpypdfはないため、PDF形式の検査は残し、本文抽出のみ模擬する。
        pdf = Mock()
        pdf.PdfReader.return_value.pages = [Mock(extract_text=lambda: "供給状況一覧")]
        with patch.dict("sys.modules", pypdf=pdf), patch.object(audit.time, "sleep") as sleep, \
             patch.multiple(audit, ROOT=self.root, urlopen=open_source, jst_today=lambda: date(2027, 1, 2),
                            read_sheet=lambda _: ({}, 1),
                            notice_candidates=lambda *_: {}, index_candidates=lambda *_: {}):
            report = audit.scan()
        self.assertEqual(calls, {url: 2 if url in failures else 1 for url in self.bodies})
        self.assertEqual(sleep.call_args_list, [call(15)] * len(failures))
        return report

    def test_each_source_recovers_independently_without_false_changes(self):
        previous = self.scan({})
        report = self.scan(dict.fromkeys(self.bodies, 1))
        self.assertEqual(report["errors"], {})
        self.assertTrue(report["imported"])
        self.assertEqual(set(report["documents"]), {*audit.PDFS, "健栄製薬", "健栄製薬 製品コード表"})
        changes = audit.compare(report, previous)
        self.assertFalse(any(changes.values()))
        summary = audit.summary(report, changes, previous)
        recovered = [line for line in summary.splitlines() if "再試行で取得" in line]
        self.assertEqual(len(recovered), len(self.bodies))
        for source in ["厚労省", "健栄製薬", "製品コード表", *audit.PDFS]:
            self.assertTrue(any(source in line for line in recovered), source)

    def test_failed_pdf_is_held_while_another_change_is_detected(self):
        previous = self.scan({})
        self.bodies[audit.PDFS["大正製薬"]] += b" updated"
        report = self.scan({audit.PDFS["日本ジェネリック"]: 2})
        self.assertEqual(set(report["errors"]), {"日本ジェネリック"})
        changes = audit.compare(report, previous)
        self.assertEqual([(row["key"], row["kind"]) for row in changes["documents"]], [("大正製薬", "変更")])
        self.assertNotIn("再試行で取得", audit.summary(report, changes, previous))

    def test_invalid_pdf_after_retry_is_not_a_recovery(self):
        target = audit.PDFS["日本ジェネリック"]
        self.bodies[target] = b"<html>Unavailable</html>"
        report = self.scan({target: 1})
        self.assertIn("PDF形式", report["errors"]["日本ジェネリック"])
        self.assertNotIn("日本ジェネリック", report["documents"])
        self.assertNotIn("再試行で取得", audit.summary(report, None, None))
