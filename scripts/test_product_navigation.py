"""検索着地ページと規格比較を結ぶリンクの範囲・更新日を検証する。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from generate_curated_pages import ingredient_navigation, ingredient_page, product_page
from generate_item_pages import featured_item_links, item_page_lastmod, map_status, page_html
from product_navigation import NAVIGATION_EDIT_DATE, comparison_axis


class ProductNavigationTests(unittest.TestCase):
    product = {"slug": "test-tablets", "query": "テスト錠", "label": "テスト錠"}
    rows = [
        {"YJコード": "1111111F1000", "商品名": "テスト錠１０ｍｇ", "規格": "10mg", "一般名": "テスト成分",
         "販売メーカー": "メーカーA", "供給状況": "①通常出荷", "更新日": "2026/10/10"},
        {"YJコード": "1111111F2000", "商品名": "テスト錠２０ｍｇ", "規格": "20mg", "一般名": "テスト成分",
         "販売メーカー": "メーカーA", "供給状況": "②限定出荷（自社の事情）", "更新日": "2026/10/11"},
    ]
    keys = {"1111111F1000", "1111111F2000"}

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)
        (self.site / "products").mkdir()
        self.catalog([self.product])
        (self.site / "products" / "test-tablets.html").touch()

    def catalog(self, products):
        (self.site / "featured_products.json").write_text(
            json.dumps({"products": products}), encoding="utf-8")

    def test_item_link_once_in_both_layouts_and_page_specific_date(self):
        links = featured_item_links(self.site, self.rows, self.keys)
        self.assertEqual(links.keys(), self.keys)
        for row in self.rows:
            key = row["YJコード"]
            page = page_html(row, key, map_status(row["供給状況"]), "2027-01-01", [], self.keys,
                             comparison_link=links[key])
            self.assertEqual(page.count('href="../products/test-tablets.html"'), 1)
            self.assertIn("テスト錠の供給状況を規格別に比較", page)
            self.assertLess(item_page_lastmod(row), NAVIGATION_EDIT_DATE)
            self.assertEqual(item_page_lastmod(row, comparison_link=links[key]), NAVIGATION_EDIT_DATE)
            self.assertRegex(page, rf'"dateModified":\s*"{NAVIGATION_EDIT_DATE}"')
            future = dict(row, 更新日="2027/02/01")
            self.assertEqual(item_page_lastmod(future, comparison_link=links[key]), "2027-02-01")

    def test_no_link_for_duplicate_yj_similar_name_other_ingredient_or_ambiguous_product(self):
        first, second = self.rows
        self.assertEqual(set(featured_item_links(self.site, self.rows, {first["YJコード"]})), {first["YJコード"]})
        self.assertEqual(set(featured_item_links(self.site, self.rows + [first], self.keys)), {second["YJコード"]})
        for other in (dict(second, 商品名="テスト錠プラス20mg"), dict(second, 一般名="別成分"),
                      dict(second, 一般名="")):
            self.assertEqual(featured_item_links(self.site, [first, other], self.keys), {})
        self.assertEqual(featured_item_links(self.site, [dict(first, 商品名="他の製品", 一般名="テスト錠")], self.keys), {})
        self.catalog([self.product, dict(self.product, slug="other")])
        self.assertEqual(set(featured_item_links(self.site, self.rows, self.keys)), self.keys)
        (self.site / "products" / "other.html").touch()
        self.assertEqual(featured_item_links(self.site, self.rows, self.keys), {})

    def test_match_to_ingredient_group_in_both_directions_only_if_published(self):
        links = {}
        self.assertFalse(ingredient_navigation(self.product, self.rows, {}, links))
        self.assertFalse(links)
        group = {"slug": "1111111", "name": "テスト成分", "rows": self.rows}
        anchor = ingredient_navigation(self.product, self.rows, {"テスト成分": "1111111"}, links)
        product, date = product_page(self.product, self.rows, self.keys, {}, ingredient_link=anchor)
        self.assertEqual(date, NAVIGATION_EDIT_DATE)
        self.assertEqual(product.count('href="../ingredients/1111111.html"'), 1)
        self.assertIn("テスト錠の規格別供給状況", product)
        self.assertNotIn("メーカー別", product)
        ingredient, date = ingredient_page(group, self.keys, {}, {}, product_links=links["テスト成分"])
        self.assertEqual(date, NAVIGATION_EDIT_DATE)
        self.assertEqual(ingredient.count('href="../products/test-tablets.html"'), 1)
        self.assertIn("テスト錠の供給状況を規格別に比較", ingredient)

    def test_regular_supply_comparison_does_not_imply_restrictions(self):
        rows = [dict(row, 供給状況="①通常出荷") for row in self.rows]
        html, _ = product_page(self.product, rows, self.keys, {})
        description = html.split('name="description" content="')[1].split('"')[0]
        self.assertIn("供給状況を規格別に確認", description)
        self.assertNotIn("出荷調整", description)

    def test_single_product_and_different_sellers_not_mislabeled_as_strengths(self):
        first, second = self.rows
        self.assertEqual(comparison_axis("test", [first]), "")
        self.assertEqual(comparison_axis("test", [first, dict(second, 販売メーカー="メーカーB")]), "メーカー別")
        self.assertEqual(comparison_axis("test", [first, dict(second, 規格="")]), "")
