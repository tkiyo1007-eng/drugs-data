"""個別ページの包装欄は品目区分・別包装の出荷可否を継承しない。"""
import unittest
from unittest.mock import patch
from pathlib import Path

import generate_item_pages as pages
import item_package_overview as view


def pack(**kwargs):
    return dict(dict(label="PTP100錠", status="限定出荷", date="2026-12-01", plans=[],
                     sourceIssuer="製薬会社", url="https://example.jp/notice.pdf"), **kwargs)


class ItemPackageTests(unittest.TestCase):
    def test_stale_plan_is_not_a_completed_event(self):
        item = dict(slug="teramuro", packages=[
            pack(date="2025-08", plans=[dict(label="在庫消尽予定", timing="2025年10月予定")]),
            pack(label="PTP140錠", date="2024-07", status="販売終了（2025年3月10日）"),
        ])
        html = view.panel(item, "")
        self.assertEqual(html.count("現在の出荷状況は未確認"), 1)
        self.assertIn("在庫消尽予定", html)
        self.assertNotIn("消尽済み", html)
        self.assertIn("販売終了（2025年3月10日）", html)
        self.assertEqual(html.count('data-dsn-event="official-source-open"'), 2)

    def test_seller_transfer_is_not_one_status(self):
        item = dict(slug="teramuro", packages=[
            pack(referenceOnly=True, seller="日医工", note="移管後は未確認", status=""),
            pack(date="2025-05", status="限定出荷（2025年5月の移管前包装の案内）")])
        html = view.panel(item, "")
        self.assertEqual(html.count("PTP100錠"), 2)
        self.assertIn("移管後は未確認", html)
        self.assertIn("移管前</small>", html)
        self.assertIn("日医工販売", html)

    def test_invega_reference_only_adds_the_missing_size(self):
        new = pack(status="出荷一時停止予定")
        old = pack(referenceOnly=True, label="PTP1000錠", sourceKind="archived-insert",
                   date="2017-11", status="", note="現在の出荷状況は未確認です。")
        html = view.panel(dict(slug="invega", packages=[new, old]), "")
        self.assertIn("1,000錠", html)
        self.assertIn("未確認", html)
        self.assertNotIn("出荷一時停止", html)
        for wrong in ([], [new], [old, old], [dict(old, referenceOnly=False)]):
            self.assertEqual(view.panel(dict(slug="invega", packages=wrong), ""), "")
        self.assertEqual(view.panel(dict(slug="movicol", packages=[new]), ""), "")

    def test_extra_size_requires_exact_identity_and_valid_brief(self):
        row = {"YJコード": pages.ZICTOR_KEY, "商品名": "ジクトルテープ７５ｍｇ", "規格": "７５ｍｇ１枚",
               "製造メーカー": "久光製薬", "販売メーカー": "久光製薬"}
        record = dict(name="ジクトルテープ75mg", spec="75mg1枚", maker="久光製薬",
                      seller="久光製薬", boxes=[dict(package="140枚")])
        with patch("featured_package_guide.read_boxes", return_value={pages.ZICTOR_KEY: record}):
            def read(r):
                return view.for_pages(Path("."), [r], {}, {})[pages.ZICTOR_KEY]
            self.assertFalse(read(dict(row, 販売メーカー="別企業"))["has140"])
            self.assertFalse(read(dict(row, 規格="他規格"))["has140"])
            item = read(row)
            self.assertTrue(item["has140"])
            self.assertEqual(view.panel(item, ""), "")
            html = view.panel(item, '<section class="package-brief"><dl>70枚</dl></section>')
            self.assertEqual(html.count("70枚"), 1)
            self.assertIn("140枚", html)
            self.assertIn("未確認", html)

    def test_unknown_and_undecided_are_different(self):
        item = dict(slug="ludiomil", packages=[pack(note="出荷量通常・解除見込み未定")])
        html = view.panel(item, "")
        self.assertIn("解除見込み未定", html)
        self.assertNotIn("未確認", html)
        self.assertEqual(view.panel(dict(item, packages=[]), ""), "")
        with self.assertRaises(ValueError):
            view.panel(dict(item, packages=[pack(url="file:///tmp/a")]), "")
