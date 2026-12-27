"""掲示板への入口に品名や識別子を渡さず、確認済みの情報と区別する。"""
import unittest

from generate_curated_pages import invega_page, product_page, strength_hub_page
from generate_item_pages import page_html, map_status


class BoardEntryTest(unittest.TestCase):
    def assert_entry(self, page, kind):
        self.assertEqual(page.count('data-board-entry="'), 1)
        start = f'<a href="../#board-{kind}" data-board-entry="{kind}">'
        self.assertIn(start, page)
        entry = page.split(start)[1].split('</a>')[0]
        self.assertNotIn('data-dsn-event', entry)
        self.assertIn('利用者の投稿', entry)
        self.assertIn('公式情報ではありません', entry)
        self.assertIn('欠品・出荷調整速報を開く', entry)
        self.assertIn('a[data-board-entry]:focus-visible', page.split('</head>')[0])

    def test_individual_item(self):
        key = "1234567F1234"
        for label in ("①通常出荷", "②限定出荷（自社の事情）", "⑤供給停止"):
            with self.subTest(label=label):
                row = {"商品名": "テスト錠10mg", "供給状況": label, "YJコード": key}
                page = page_html(row, key, map_status(label), "2026-12-27", [], {key})
                self.assert_entry(page, "item")
                self.assertLess(page.index('id="watchQuick"'), page.index('href="../#board-item"'))
                self.assertIn('href="../#watchDashboard"', page)

    def test_comparison_layouts(self):
        for slug, label, key in (("hilnamin", "ヒルナミン", "1172014F1027"),
                                 ("bonzol", "ボンゾール", "2499007F1021")):
            with self.subTest(slug=slug):
                product = {"slug": slug, "label": label, "query": label}
                rows = [{"YJコード": key, "商品名": label + "錠100mg", "一般名": "試験成分",
                         "販売メーカー": "試験製薬", "製造メーカー": "試験製薬", "供給状況": "①通常出荷"}]
                self.assert_entry(product_page(product, rows, {key}, {})[0], "product")
        hub = [{"YJコード": "2359102B1024", "商品名": "モビコール配合内用剤LD"},
               {"YJコード": "2359102B2020", "商品名": "モビコール配合内用剤HD"}]
        self.assert_entry(strength_hub_page("movicol", hub, set(), ""), "product")
        rows = [{"YJコード": "1179053G1023", "商品名": "インヴェガ錠３ｍｇ", "一般名": "パリペリドン",
                 "製造メーカー": "ヤンセンファーマ", "供給状況": "①通常出荷"}]
        self.assert_entry(invega_page(rows, set(), "", None, {}), "product")
