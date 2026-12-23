import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

import build_official_news as news
import manufacturer_x_plan
import validate_manufacturer_notices as notices

import generate_item_pages as pages


class TavneosItemTests(unittest.TestCase):
    row = {"YJコード": "3999056M1026", "商品名": "タブネオスカプセル１０ｍｇ", "一般名": "アバコパン",
           "製造メーカー": "キッセイ薬品工業", "販売メーカー": "キッセイ薬品工業", "規格": "１０ｍｇ１カプセル",
           "供給状況": "①通常出荷", "更新日": "2024/03/07"}

    def render(self, row, records=()):
        key = row["YJコード"]
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), "2027-04-02", [], {key},
                               dataset_date="2026-12-23",
                               version_metadata={"version": 202612230524, "mhlw_excel_date": "2026-12-22"},
                               has_package_jan=True, manufacturer_notices=records)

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
        self.assertLess(main.index("自主回収"), main.index('id="watchQuick"'))
        self.assertIn("<h1>タブネオスカプセル10mg</h1>", main)
        for text in ("2026年12月22日", "2027年3月31日", "アバコパン", "自己判断", "用量", "代替治療",
                     "ADVOCATE", "出荷停止日", "返品期限", "使用期限内の全ロット", "開封済み包装", "購入先の特約店", "2022年5月", "一元流通", "取引卸",
                     "2026-12-22", "2024-03-07", "①通常出荷"):
            self.assertIn(text, main)
        for url in ("https://med.kissei.co.jp/information/info160.pdf",
                    "https://med.kissei.co.jp/information/info160.pdf#page=3",
                    "https://med.kissei.co.jp/information/info161.pdf",
                    "https://www.mhlw.go.jp/stf/newpage_78212.html",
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
        for text in ("返品期限の記載はありません", "回収する方針", "販売中止予定", "薬価削除予定", "取り消されました"):
            self.assertNotIn(text, doc)

    def test_manual_recall_is_scoped_and_not_a_shipment_status(self):
        root = Path(__file__).resolve().parents[1]
        url = "https://med.kissei.co.jp/information/info160.pdf"
        loaded = pages.load_manufacturer_notices(root / "manufacturer_notices.json")
        record, = [n for n in loaded if n["url"] == url]
        self.assertEqual(record["sha256"], "9cbb4eae7887c299b20fa41d84e6a1ab5c6381365a31fca82c873acfa7731ac8")
        self.assertEqual(record["event_type"], "recall")
        self.assertEqual(record["collection_mode"], "manual")
        self.assertEqual(record["recall_class"], "Ⅱ")
        for field in ("listed_at", "announced_at", "recall_started_at"):
            self.assertEqual(record[field], "2026-12-23")
        self.assertIn("使用期限内の全ロット", record["recall_scope"])
        self.assertNotIn("maker_supply_status", record)
        target, = record["targets"]
        self.assertEqual(target["yj_code"], self.row["YJコード"])
        self.assertEqual(target["product_name"], self.row["商品名"])
        self.assertEqual(target["source_pages"], [1, 2, 3])
        box, = target["packages"]
        self.assertEqual(box["gs1_sales"], "14987051356122")
        self.assertEqual(box["package"], "60カプセル（PTP6カプセル×10）")
        self.assertNotIn("supply", box)
        self.assertTrue(notices.is_official_maker_source(record["maker"], urlsplit(url)))
        self.assertFalse(notices.is_official_maker_source(record["maker"], urlsplit(url + "?other=1")))
        self.assertFalse(notices.is_official_maker_source("他社", urlsplit(url)))
        self.assertEqual(manufacturer_x_plan.document_blocker(record, {}, {}, "2026-12-23"), "手動登録の自動取得許可なし")
        item, = [x for x in news.maker_news(root, {}) if x["url"] == url]
        self.assertEqual((item["kind"], item["source"], item["tag"], item["date"], item["date_label"]),
                         ("maker", "キッセイ薬品工業", "自主回収の案内", "2026-12-23", "掲載"))
        doc = self.render(self.row, [record])
        self.assertIn("<h1>タブネオスカプセル10mg</h1>", doc)
        self.assertIn("確認済みメーカー案内", doc)
        self.assertIn("①通常出荷", doc)
        self.assertIn("2026年12月23日", doc)
        self.assertIn("回収期限", doc)
        self.assertEqual(doc.count(f'href="{url}"'), 1)
        self.assertNotIn("対象範囲：一部包装", doc)
        hub = pages.supplemental_entry_html({"manufacturer_notices": [{"notice": record, "target": target}]})
        self.assertIn("使用期限内の全ロット", hub)
        self.assertNotIn("一部包装", hub)
        self.assertNotIn("参考候補", hub)
        self.assertNotIn("⑤供給停止", doc)
        self.assertNotIn("販売中止予定", doc)

    def test_recall_search_and_section_links_are_consistent(self):
        for state in ("①通常出荷", "②限定出荷（自社の事情）", "⑤供給停止"):
            with self.subTest(state=state):
                doc = self.render(dict(self.row, 供給状況=state))
                head, main = doc.split("<main", 1)
                metadata = next(json.loads(v) for v in re.findall(r'<script type="application/ld\+json">(.*?)</script>', head)
                                if json.loads(v)["@type"] == "WebPage")
                canonical = "https://kyokyu-navi.jp/items/3999056M1026.html"
                self.assertIn(f'<link rel="canonical" href="{canonical}">', head)
                self.assertIn(f'<title>{metadata["name"]}</title>', head)
                self.assertEqual(head.count(f'content="{metadata["name"]}"'), 2)
                self.assertEqual(head.count(f'content="{metadata["description"]}"'), 3)
                for key in ("タブネオスカプセル10mg", "自主回収", "返品期限", "承認取消し"):
                    self.assertIn(key, metadata["name"])
                for key in ("アバコパン", "製造番号", "開封済み", "2027年3月31日", "供給状況"):
                    self.assertIn(key, metadata["description"])
                self.assertNotIn("ダブネオス", doc)
                self.assertNotIn("通常出荷", metadata["description"])
                self.assertLess(main.index('info160.pdf#page=3'), main.index('id="watchQuick"'))
                for target in ("return-steps", "supply-status", "approval-reason"):
                    self.assertEqual(main.count(f'id="{target}"'), 1)
                    self.assertLess(main.index(f'href="#{target}"'), main.index(f'id="{target}"'))
                self.assertLess(main.index("使用期限内の全ロット"), main.index('href="#supply-status"'))
                self.assertLess(main.index('id="return-steps"'), main.index('info160.pdf#page=2'))
                self.assertLess(main.index('id="approval-reason"'), main.index("ADVOCATE"))
                self.assertLess(main.index("主治医"), main.index('id="watchQuick"'))
                supply = main.split('id="supply-status"', 1)[1].split("</section>", 1)[0]
                self.assertIn(f'供給区分（品目全体）<strong>{state[1:5]}</strong>', supply)
                self.assertIn("2024-03-07", supply)
                self.assertIn("取引卸", supply)
                if "限定" not in state:
                    self.assertLess(main.index('id="supply-status"'), main.index('id="watchQuick"'))
                    self.assertIn("2026-12-22", main.split('id="supply-status"')[1].split('id="watchQuick"')[0])
                self.assertEqual(main.count('id="watchQuick"'), 1)
                self.assertEqual(main.count('<dsn-package-jans'), 1)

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
