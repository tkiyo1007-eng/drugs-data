"""ゾフルーザ錠20mgの包装別案内と、成分全体の集計を混同しない。"""
import json
import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import generate_curated_pages as pages
import xofluza_item as product


NAME = "バロキサビル　マルボキシル"
ROW = {"一般名": NAME, "製造メーカー": "塩野義製薬", "販売メーカー": "塩野義製薬",
       "供給状況": "①通常出荷", "商品名": "ゾフルーザ錠２０ｍｇ", "規格": "２０ｍｇ１錠", "YJコード": product.KEY}
OTHERS = [dict(ROW, 商品名="ゾフルーザ錠１０ｍｇ", 規格="１０ｍｇ１錠", YJコード="6250047F1022"),
          dict(ROW, 商品名="ゾフルーザ顆粒２％分包", 規格="２％５００ｍｇ１包", YJコード="6250047D1021")]
FRAGMENT = f'../items/{product.KEY}.html#package-supply'


class BaloxavirNoticeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        notices = pages.load_manufacturer_notices(Path(__file__).resolve().parents[1] / "manufacturer_notices.json")
        cls.notice = next(n for n in notices if n["id"] == product.NOTICE_ID)
        cls.stock = next(n for n in notices if n["id"] == product.STOCK_ID)

    def render(self, row=ROW, *, others=OTHERS, name=NAME, slug="6250047", day="2026-12-25",
               panel=product.panel(stock=True), keys=None, notices=None, **kwargs):
        item_dir = MagicMock()
        target = item_dir.__truediv__.return_value
        target.is_file.return_value = panel is not None
        target.read_text.return_value = panel
        group = {"slug": slug, "name": name, "rows": [row, *others]}
        version = {"version": int(day.replace("-", "") + "2001"), "mhlw_excel_date": day}
        return pages.ingredient_page(
            group, {product.KEY} if keys is None else keys, {}, {}, day, version,
            notice_index={product.KEY: [self.notice, self.stock] if notices is None else notices}, item_dir=item_dir, **kwargs)

    def test_links_scope_and_sitemap_date(self):
        page, lastmod = self.render()
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page).group(1))["@graph"][0]
        self.assertIn("バロキサビル マルボキシル（ゾフルーザ）", graph["name"])
        self.assertIn(f'<title>{graph["name"]}</title>', page)
        self.assertIn(f'<meta property="og:description" content="{graph["description"]}">', page)
        self.assertIn("PTP10錠は出荷一時停止予定、PTP2錠は出荷継続", graph["description"])
        self.assertEqual(graph["url"], "https://kyokyu-navi.jp/ingredients/6250047.html")
        self.assertEqual(graph["dateModified"], lastmod)
        self.assertEqual(lastmod, "2026-12-25")
        self.assertEqual(graph["mainEntity"]["numberOfItems"], 3)
        self.assertIn("通常出荷 3", page)
        self.assertEqual(page.count('class="tag" data-supply="ok"'), 3)
        self.assertIn('class="chip" data-supply="ok"', page)
        self.assertLess(page.index('id="xofluza-notice"'), page.index('class="summary"'))
        panel = page.split('id="xofluza-notice"')[1].split("</section>")[0]
        self.assertEqual(panel.count('href="https://med.shionogi.co.jp/news/package/2026/261225_pdf.html"'), 1)
        self.assertNotIn("本文は未確認", panel)
        self.assertIn("2026年12月25日掲載", panel)
        self.assertIn("12月24日時点のPTP2錠", panel)
        self.assertNotRegex(page, "220万人分|約2か月分")
        self.assertNotIn(product.STOCK_URL, self.render(notices=[self.notice])[0])
        for label in ("塩野義製薬", "2026年12月24日掲載", product.NOTICE_TITLE, product.NOTICE,
                      "メーカーの原文", "PTP10錠　出荷一時停止予定", "2027年1月上旬見込み", "2027年4月上旬",
                      "PTP2錠　出荷継続", "10mg錠と顆粒2%分包は、この案内の対象外", FRAGMENT):
            self.assertIn(label, panel)
        for row in page.split('<div class="product">')[1:]:
            self.assertEqual(FRAGMENT in row, ROW["商品名"] in row)

    def test_other_strengths_and_public_changes(self):
        page, _ = self.render(dict(ROW, 供給状況="②限定出荷（自社の事情）"))
        self.assertIn("限定出荷 1", page)
        self.assertIn("通常出荷 2", page)
        self.assertEqual(page.count(FRAGMENT), 2)
        for attrs in ({"slug": "other"}, {"name": "別成分"}, {"row": dict(ROW, 販売メーカー="別会社")},
                      {"others": [*OTHERS, ROW]}, {"others": OTHERS[:1]}, {"keys": set()},
                      {"row": dict(ROW, 供給状況="⑤供給停止")}, {"row": dict(ROW, 供給状況="")},
                      {"day": "2027-04-01"}, {"panel": None}, {"panel": product.panel(stock=True).replace(product.NOTICE, "")},
                      {"panel": product.panel(stock=False)}, {"notices": [self.stock]},
                      {"notices": [self.notice, dict(self.stock, observed_source_sha256="1"*64)]},
                      {"notices": []}, {"notices": [self.notice, dict(self.notice, id="later")]},
                      {"bulletins": {"document_checks": [{"url": product.NOTICE, "status": "ok", "sha256": "1"*64}]}}):
            with self.subTest(fields=attrs.keys()):
                page, _ = self.render(**attrs)
                self.assertNotIn('id="xofluza-notice"', page)
                self.assertNotIn(FRAGMENT, page)
                self.assertNotIn("出荷一時停止予定", page)
