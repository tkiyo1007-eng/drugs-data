import json
import re
import unittest

import generate_item_pages as pages


class TavneosItemTests(unittest.TestCase):
    row = {"YJコード": "3999056M1026", "商品名": "タブネオスカプセル１０ｍｇ", "一般名": "アバコパン",
           "製造メーカー": "キッセイ薬品工業", "販売メーカー": "キッセイ薬品工業", "規格": "１０ｍｇ１カプセル",
           "供給状況": "①通常出荷", "更新日": "2024/03/07"}

    def render(self, row):
        key = row["YJコード"]
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), "2027-04-02", [], {key},
                               dataset_date="2026-12-23",
                               version_metadata={"version": 202612230524, "mhlw_excel_date": "2026-12-22"},
                               has_package_jan=True)

    def test_normal_shipment_still_generates_only_for_exact_product(self):
        for name in ("タブネオスカプセル10mg", self.row["商品名"]):
            self.assertTrue(pages.should_generate(dict(self.row, 商品名=name, 規格="10mg1カプセル"), self.row["YJコード"], set(), {}, {}))
        for field, value in [("商品名", "タブネオスカプセル２０ｍｇ"), ("一般名", "別成分"),
                             ("規格", "１０ｍｇ１錠"), ("規格", ""),
                             ("製造メーカー", "他社"), ("販売メーカー", "他社"), ("YJコード", "3999056M1027")]:
            with self.subTest(field=field):
                row = {**self.row, field: value}
                self.assertFalse(pages.should_generate(row, row["YJコード"], set(), {}, {}))
                self.assertNotIn("承認取消し", self.render(row))

    def test_decision_precedes_supply_and_has_dated_sources(self):
        doc = self.render(self.row)
        head, main = doc.split("<main>")
        decision = main.index("製造販売承認の取消し")
        self.assertLess(decision, main.index("通常出荷"))
        self.assertLess(main.index("主治医"), main.index("<dsn-package-jans"))
        self.assertLess(main.index("主治医"), main.index('id="watchQuick"'))
        self.assertLess(main.index("回収する方針"), main.index('id="watchQuick"'))
        self.assertIn("<h1>タブネオスカプセル10mg</h1>", main)
        for text in ("2026年12月22日", "2027年3月31日", "アバコパン", "自己判断", "用量", "代替治療",
                     "ADVOCATE", "出荷停止日", "返品期限", "回収する方針", "2022年5月", "一元流通", "取引卸",
                     "2026-12-22", "2024-03-07", "①通常出荷"):
            self.assertIn(text, main)
        for url in ("https://www.mhlw.go.jp/stf/newpage_78212.html",
                    "https://www.pmda.go.jp/files/000284114.pdf",
                    "https://www.pmda.go.jp/files/000283466.pdf#page=8",
                    "https://ssl4.eir-parts.net/doc/4547/tdnet/2932245/00.pdf#page=2",
                    "https://www.kissei.co.jp/investor/library/result/uploaded/57954886e1243e09988301acc4bdf2f4.pdf#page=13"):
            self.assertIn(f'href="{url}"', main)
        schema = next(json.loads(data) for data in re.findall(r'<script type="application/ld\+json">(.*?)</script>', head)
                      if json.loads(data)["@type"] == "WebPage")
        self.assertEqual(schema["dateModified"], "2026-12-23")
        self.assertIn("承認取消し", schema["name"])
        self.assertIn("2027年3月31日", schema["description"])
        self.assertEqual(head.count(f'content="{schema["description"]}"'), 3)
        for text in ("回収開始", "販売中止予定", "薬価削除予定", "取り消されました"):
            self.assertNotIn(text, doc)

    def test_new_supply_data_never_rewrites_the_dated_decision(self):
        for status in ("②限定出荷（自社の事情）", "⑤供給停止"):
            with self.subTest(status=status):
                row = dict(self.row, 供給状況=status, 更新日="2027/04/01")
                doc = self.render(row)
                self.assertEqual(pages.item_page_lastmod(row), "2027-04-01")
                self.assertIn(status, doc)
                self.assertNotIn("通常出荷", doc)
                self.assertLess(doc.index("製造販売承認の取消し"), doc.index(status))
                self.assertIn("2026年12月22日", doc)
