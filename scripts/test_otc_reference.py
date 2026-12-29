"""OTC類似薬の承認済み出力と、配信データを更新しない境界をオフラインで検査。"""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import build_otc_reference as otc


INDEX_HTML = """
更新日：2026年12月25日
<a href="/content/001786648.pdf">訂正通知</a>
<h2>対象医薬品リスト等</h2>
<a href="/content/001754379.xlsx">別添１</a>
<a href="/content/001786651.xlsx">別添２</a>（令和８年12月25日訂正）
<a href="/content/001754397.xlsx">別添３</a>
<h2>その他</h2>
"""


class OtcReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(otc.OUTPUT.read_bytes())

    def test_reference_contains_all_official_rows_in_source_order(self):
        otc.validate(self.doc)
        rows = self.doc["rows"]
        self.assertEqual(len(rows), 1042)
        self.assertEqual(len(set(r[1] for r in rows)), 1042)
        self.assertEqual(len(set(r[0] for r in rows)), 705)
        self.assertEqual(sum(r[5] == "（統一名）" for r in rows), 88)
        self.assertTrue(all(len(row) == 9 and all(type(x) is str for x in row) for row in rows))
        self.assertEqual(rows[0][:3], ["6250701M1019", "6250701M1019", "アシクロビル５％軟膏"])
        self.assertEqual(rows[2][:2], ["6250701M1019", "6250701M1078"])
        self.assertEqual(rows[1][6:], ["90.6", "22.65", "67.95"])
        self.assertEqual(rows[-1][1], "1190016F1083")
        self.assertEqual(rows[19][4], "１０ｍＬ")
        self.assertEqual(rows[19][6:], ["6.9", "1.7", "5.2"])

    def test_page_matches_checked_reference_and_current_correction(self):
        root = otc.OUTPUT.parent
        page = (root / "index.html").read_text(encoding="utf-8")
        script = (root / "search.js").read_text(encoding="utf-8")
        self.assertTrue((root / "search.css").stat().st_size)
        self.assertIn('href="search.css"', page)
        self.assertIn('src="search.js"', page)
        for url in (otc.INDEX, otc.SOURCE, otc.ANNEX2, otc.CORRECTION + "#page=5",
                    "https://www.mhlw.go.jp/iryouhoken_otc/"):
            self.assertIn(f'href="{url}"', page)
        self.assertNotIn("001754384", page + script)
        self.assertNotIn("花粉症", page + script)
        self.assertEqual(page.count("<li>"), 9)
        self.assertIn("2027-03-01", script)
        for expected in (otc.SOURCE_HASH, otc.ROWS_HASH, otc.VERIFIED, otc.PUBLISHED):
            self.assertIn(expected, script)
        self.assertIn("原表の参考額", page)

    def test_metadata_is_pinned_and_dates_are_distinct(self):
        for field, value in (("schema", True), ("source", otc.ANNEX2), ("sha256", "0" * 64),
                             ("rowsSha256", "0" * 64), ("columns", otc.COLUMNS[::-1]),
                             ("published", otc.VERIFIED), ("verified", otc.PUBLISHED),
                             ("retrieved", "2026-12-24T23:59:59+09:00"),
                             ("retrieved", "2026-12-29T22:00:00Z"),
                             ("retrieved", "2999-01-01T00:00:00+09:00"), ("unreviewed", True)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                otc.validate({**self.doc, field: value})

    def test_bad_codes_mixed_types_missing_values_price_and_content_drift(self):
        for index, value, reason in ((0, "12345", "コード"), (1, "1234567a1111", "コード"),
                                     (1, self.doc["rows"][1][1], "重複"), (2, None, "欠損"),
                                     (4, " ", "欠損"), (6, 60.4, "型"), (7, "15.1001", "書式"),
                                     (8, "45.31", "整合性"), (5, "更新案", "内容")):
            doc = deepcopy(self.doc)
            doc["rows"][0][index] = value
            with self.subTest(column=index), self.assertRaisesRegex(ValueError, reason):
                otc.validate(doc)
        with self.assertRaisesRegex(ValueError, "件数"):
            otc.validate(dict(self.doc, rows=self.doc["rows"][:-1]))

    def test_price_only_normalizes_excel_float_noise(self):
        self.assertEqual(otc.price(67.94999999999999), "67.95")
        self.assertEqual(otc.price(7.999999999999999), "8")
        for invalid in (0, False, None, "8", -1, 10.001, float("nan"), float("inf")):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                otc.price(invalid)

    def test_excel_layout_requires_nine_columns_and_tolerates_empty_formatting(self):
        header = otc.COLUMNS + [None, None]
        row = self.doc["rows"][1][:6] + [90.6, 22.65, 67.94999999999999, None, None]
        def parse(a, b):
            return otc.extract_rows(SimpleNamespace(values=iter([a, b])))
        self.assertEqual(parse(header, row), [self.doc["rows"][1]])
        for a, b in ((header[::-1], row), (header + ["新列"], row),
                     (header, row + ["追加"]), (header, row[:6] + ["=G2/4"] * 3)):
            with self.assertRaises(ValueError):
                parse(a, b)

    def test_correction_removes_one_claim_not_the_whole_icd_code(self):
        headers = ("対象成分", "特別の料金の対象外となる傷病名の例", "請求コード", "ICD10")
        kept = ("フェキソフェナジン塩酸塩", "アレルギー性鼻結膜炎", 8845847, "J301")
        deleted = ("フェキソフェナジン塩酸塩", "花粉症", 4770002, "J301")
        def check(row):
            otc.check_correction(SimpleNamespace(values=iter([headers, row] + [kept] * 4983)))
        check(kept)
        with self.assertRaisesRegex(ValueError, "花粉症"):
            check(deleted)

    def test_replaced_links_revision_date_and_unreviewed_binary_stop_import(self):
        otc.check_index(INDEX_HTML)
        for old in ("001754379", "001786651", "001786648", "2026年12月25日", "令和８年12月25日訂正"):
            with self.subTest(old=old), self.assertRaises(ValueError):
                otc.check_index(INDEX_HTML.replace(old, "変更"))
        for checksum in (otc.SOURCE_HASH, otc.ANNEX2_HASH):
            with self.subTest(checksum=checksum), patch.object(otc, "load_workbook") as wb:
                with self.assertRaisesRegex(ValueError, "再確認"):
                    otc.read_sheet(b"unverified", checksum, [], None)
                wb.assert_not_called()

    def test_check_upstream_never_rewrites_or_retrieves_from_unapproved_links(self):
        with patch.object(otc, "save") as save, patch("builtins.print"), patch.object(otc, "fetch") as fetch:
            self.assertEqual(otc.main(["--check"]), 0)
            fetch.assert_not_called()
            fetch.return_value = INDEX_HTML.replace("001754379", "001999999").encode()
            self.assertNotEqual(otc.main(["--check-upstream"]), 0)
            fetch.assert_called_once_with(otc.INDEX)
            save.assert_not_called()

    def test_atomic_save_and_import_failure_preserve_previous_file(self):
        with TemporaryDirectory() as td, patch("builtins.print"):
            target = Path(td) / "list.json"
            otc.save(self.doc, target)
            previous = target.read_bytes()
            self.assertEqual(json.loads(previous), self.doc)
            with patch.object(otc, "OUTPUT", target), patch.object(otc, "fetch", side_effect=TimeoutError):
                self.assertNotEqual(otc.main(["--build"]), 0)
            with self.assertRaises(ValueError):
                otc.save(dict(self.doc, rows=[]), target)
            with patch.object(otc.os, "replace", side_effect=OSError), self.assertRaises(OSError):
                otc.save(self.doc, target)
            self.assertEqual(target.read_bytes(), previous)
            self.assertEqual(list(Path(td).iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
