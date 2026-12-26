"""ゾフルーザ錠20mgだけに、案内時点の包装差と品目の最新公表値を併記する。"""
import html
import json
import re
import unittest
from pathlib import Path

import generate_item_pages as pages

KEY = "6250047F2029"
ROW = {"YJコード": KEY, "商品名": "ゾフルーザ錠２０ｍｇ", "一般名": "バロキサビル　マルボキシル",
       "製造メーカー": "塩野義製薬", "販売メーカー": "塩野義製薬", "規格": "２０ｍｇ１錠",
       "供給状況": "①通常出荷", "更新日": "2025/01/29", "代替候補": "解除/解消見込み: エ. － / 出荷量状況: Aプラス．出荷量増加"}
SOURCE = "https://med.shionogi.co.jp/news/package/2026/261224_pdf.html"


def render(row, *, jan=True, date="2026-12-24", notices=(), bulletins=None, ingredient=True):
    key = row["YJコード"]
    return pages.page_html(row, key, pages.map_status(row["供給状況"]), date, [], {key},
                           dataset_date=date, has_package_jan=jan,
                           ingredient_slugs={ROW["一般名"]: "6250047"} if ingredient else {},
                           manufacturer_notices=notices, manufacturer_bulletins=bulletins,
                           version_metadata={"version": int(date.replace("-", "")+"0456"), "mhlw_excel_date": date})


def load_both():
    notices = pages.load_manufacturer_notices(Path(__file__).resolve().parents[1] / "manufacturer_notices.json")
    return [n for n in notices if n["url"] in (SOURCE, pages.xofluza_item.STOCK_URL)]


class XofluzaItemTest(unittest.TestCase):
    def test_scope(self):
        for name in ("ゾフルーザ錠20mg", ROW["商品名"]):
            self.assertTrue(pages.should_generate(dict(ROW, 商品名=name), KEY, set(), {}, {}))
        self.assertFalse(pages.should_generate(ROW, "6250047F1022", set(), {}, {}))
        for col, value in [("YJコード", "6250047F1022"), ("商品名", "ゾフルーザ顆粒２％分包"),
                           ("一般名", "他成分"), ("規格", "10mg1錠"), ("製造メーカー", ""), ("販売メーカー", "別会社")]:
            with self.subTest(col=col):
                row = {**ROW, col:value}
                self.assertFalse(pages.should_generate(row, row["YJコード"], set(), {}, {}))
                self.assertNotIn(SOURCE, render(row))

    def test_pack_scope_and_search(self):
        source = render(ROW, notices=load_both(), date="2026-12-25")
        title = html.unescape(re.search(r"<title>(.*?)</title>", source).group(1))
        description = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', source).group(1))
        page = next(d for d in map(json.loads, re.findall(r'<script type="application/ld\+json">(.*?)</script>', source, re.S))
                    if d["@type"]=="WebPage")
        self.assertEqual((page["name"], page["description"]), (title, description))
        self.assertEqual(page["dateModified"], "2026-12-27")
        self.assertIn("厚労省・品目全体　2026-12-25基準", source)
        self.assertIn('<time datetime="2026-12-24">2026年12月24日掲載</time>', source)
        self.assertIn('2026年12月24日付案内', description)
        self.assertEqual(source.count('href="https://med.shionogi.co.jp/news/package/2026/261225_pdf.html"'), 1)
        self.assertNotIn("この文書の本文は未確認", source)
        self.assertIn("2026年12月25日掲載", source)
        self.assertIn("PTP10錠の停止予定期間に変更はありません", source)
        details, = re.findall(r'<div data-nosnippet><details><summary>PTP2錠(.*?)</details>', source, re.S)
        for text in ("約220万人分", "約2か月分"):
            self.assertIn(text, details)
            self.assertEqual(source.count(text), 1)
        for text in ("2026年12月24日時点", "物流センター", "医薬品卸", "2026年12月の", "出荷量", "両包装合計", "取引卸"):
            self.assertIn(text, details)
        self.assertEqual(page["url"], "https://kyokyu-navi.jp/items/6250047F2029.html")
        self.assertIn('rel="canonical" href="'+page["url"]+'"', source)
        self.assertEqual(title, "ゾフルーザ錠20mgの出荷停止はいつまで？10錠の予定と2錠の出荷状況｜医薬品供給ナビ")
        for text in (title,description):
            self.assertIn("ゾフルーザ錠20mg", text)
            self.assertRegex(text, "10錠.*予定.*2錠")
            self.assertNotRegex(text, "卸|現場|出荷停止中|再開確定")
        self.assertRegex(description, "10錠.*出荷一時停止")
        self.assertRegex(description, "2錠.*継続")
        for keyword in ("バロキサビル", "2027年1月上旬", "4月上旬", "予定"):
            self.assertIn(keyword, description)
        self.assertIn("出荷量増加", source)
        self.assertNotIn('href="#item-jans"',render(ROW,jan=False))

    def test_stock_requires_both_verified_sources(self):
        original, = (n for n in load_both() if n["url"] == SOURCE)
        stock, = (n for n in load_both() if n["url"] != SOURCE)
        self.assertEqual(render(ROW, notices=[original, stock]), render(ROW, notices=[stock, original]))
        wrong = dict(stock, targets=[dict(stock["targets"][0], packages=stock["targets"][0]["packages"][:1])])
        for notices in ([], [original], [stock], [original, stock, stock], [original, wrong],
                        [original, dict(stock, observed_source_sha256="4"*64)],
                        [original, dict(stock, listed_at="2026-12-24")]):
            self.assertNotIn("220万人分", render(ROW, notices=notices))
        for url in (SOURCE, stock["url"]):
            bulletin = {"document_checks": [{"url": url, "status": "ok", "sha256": "1"*64}]}
            self.assertNotIn("220万人分", render(ROW, notices=load_both(), bulletins=bulletin))

    def test_questions_distinguish_product_and_package(self):
        self.assertNotIn('../ingredients/6250047.html', render(ROW, ingredient=False))
        for status in ("①通常出荷", "②限定出荷（自社の事情）"):
            source = render(dict(ROW, 供給状況=status))
            self.assertIn('href="#xofluza-questions"', source)
            faq = source.split('id="xofluza-questions"', 1)[1].split('</section>', 1)[0]
            self.assertEqual(faq.count('<dt>'), 6)
            self.assertEqual(faq.count('<dd>'), 6)
            self.assertEqual('「通常出荷」' in faq, status == "①通常出荷")
            for expected in ("2027年1月上旬", "2027年4月上旬", "確定日は示されていません",
                             "需要", "10mg", "顆粒2％分包", "対象外", "PTP2錠", "品目全体",
                             'href="#manufacturerNoticesTitle"', 'href="../ingredients/6250047.html"'):
                self.assertIn(expected, faq)
        for status in ("⑤供給停止", ""):
            source = render(dict(ROW, 供給状況=status))
            self.assertNotIn('id="xofluza-questions"', source)
            self.assertNotIn(pages.xofluza_item.TITLE, source)

    def test_status_changes_do_not_expand_the_scope_of_the_notice(self):
        for status in ("①通常出荷","②限定出荷（自社の事情）","⑤供給停止"):
            with self.subTest(status=status):
                source = render(dict(ROW, 供給状況=status))
                self.assertEqual(source.count('id="package-supply"'),1)
                panel = source.split('id="package-supply"',1)[1].split("</section>",1)[0]
                for text in (SOURCE, "PTP10錠", "PTP2錠","2026年12月24日","一時停止","2027年1月上旬","4月上旬","出荷継続","取引卸"):
                    self.assertIn(text,panel)
                self.assertEqual(source.count("<dsn-package-jans "),1)
                self.assertLess(source.index('id="package-supply"'),source.index("<dsn-package-jans "))
                self.assertIn(status[1:5], source)
                self.assertIn("包装別の変更は対象外",source)

    def test_later_editions_do_not_infer_resumption(self):
        source = render(ROW, date="2027-04-20")
        self.assertNotIn('id="xofluza-questions"', source)
        self.assertNotIn(pages.xofluza_item.TITLE, source)
        self.assertNotIn("出荷再開済み", source)
        self.assertIn("2026年12月24日", source)
        self.assertIn('href="#item-jans"', source)
        self.assertEqual(source.count('id="item-jans"'), 1)

    def test_registered_notice_keeps_one_reviewed_panel(self):
        notices = pages.load_manufacturer_notices(Path(__file__).resolve().parents[1] / "manufacturer_notices.json")
        notice = next(n for n in notices if n["id"] == "shionogi-xofluza-20mg-ptp10-20261224")
        for status in ("①通常出荷", "②限定出荷（自社の事情）", "⑤供給停止"):
            with self.subTest(status=status):
                source = render(dict(ROW, 供給状況=status), notices=[notice])
                self.assertEqual(source.count('id="package-supply"'), 1)
                self.assertEqual(source.count(f'href="{SOURCE}"'), 1)
                self.assertEqual(source.count('id="item-jans"'), 1)
                self.assertIn('href="#item-jans"', source)
                panel = source.split('id="package-supply"',1)[1].split("</section>",1)[0]
                for text in ("塩野義製薬", "2026年12月24日", "ゾフルーザ錠20mg PTP10錠",
                             "出荷一時停止のお知らせ", "当初の想定を上回る需要", "2027年1月上旬",
                             "2027年4月上旬", "PTP2錠", "通常どおり", "現場報告"):
                    self.assertIn(text, panel)
                self.assertIn(status[1:5], source)
                self.assertEqual(pages.xofluza_item.TITLE in source, status != "⑤供給停止")

        # 新しい案内、原典変更、対象包装の変更があれば定型の案内で覆わない。
        target = notice["targets"][0]
        for candidates in ([notice, dict(notice, id="another", title="次の案内")],
                           [dict(notice, observed_source_sha256="1"*64)],
                           [dict(notice, targets=[dict(target, packages=target["packages"][:1])])]):
            source = render(ROW, notices=candidates)
            self.assertNotIn(pages.xofluza_item.TITLE, source)
            self.assertNotIn('id="package-supply"', source)
            self.assertNotIn('id="xofluza-questions"', source)
            self.assertIn(SOURCE, source)
        pending = {"items":[{"url": SOURCE, "sha256":"2"*64}]}
        changed = render(ROW, notices=[notice], bulletins=pending)
        self.assertNotIn('id="package-supply"', changed)
        self.assertIn("原典更新を検出", changed)
        edited = {"document_checks": [{"url": SOURCE, "status": "ok", "sha256": "3"*64}]}
        self.assertNotIn('id="package-supply"', render(ROW, notices=[notice], bulletins=edited))
