import html
import json
import re
import unittest
from pathlib import Path

from generate_item_pages import item_page_lastmod, page_html


class InvegaItemPageTests(unittest.TestCase):
    key = "1179053G1023"
    maker = "ヤンセンファーマ"
    row = {"YJコード": key, "商品名": "インヴェガ錠３ｍｇ", "製造メーカー": maker,
           "供給状況": "①通常出荷", "更新日": "2026/12/01"}

    def notice(self, identifier, day, event, packages):
        return {"id": identifier, "title": "テスト用の供給案内", "maker": self.maker,
                "url": f"https://example.com/{identifier}.pdf", "event_type": event,
                "announced_at": day, "verified_at": day, "sha256": "a" * 64,
                "targets": [{"yj_code": self.key, "product_name": self.row["商品名"],
                             "maker": self.maker, "scope": "package" if packages else "product",
                             "packages": packages}]}

    def setUp(self):
        original_package = {"package": "PTP100錠", "supply": {"status": "unconfirmed", "plans": [
            {"event": "stock_depletion", "timing": "2027年1月頃"},
            {"event": "shipment_resumption", "timing": "日程が確定次第案内（再開まで約8か月の見込み）"}]}}
        self.original = self.notice("janssen-invega-temporary-stop-202612", "2026-12-02", "supply",
                                    [original_package])

    def render(self, later, **kwargs):
        document = page_html(self.row, self.key, "ok", "2026-12-10", [], {self.key},
                             manufacturer_notices=[later, self.original], **kwargs)
        head = document.partition("</head>")[0]
        lead = re.search(r'<section class="stbox" aria-label="メーカーの出荷案内">(.*?)</section>',
                         document, re.S).group(1)
        return document, head, lead

    def test_reviewed_new_status_replaces_forecast_in_every_search_field(self):
        resumed = self.notice("resumed", "2026-12-10", "resumed", [])
        doc, head, lead = self.render(resumed)
        metadata = re.findall(r'<meta (?:name|property)="(?:description|(?:og|twitter):(?:title|description))" '
                              r'content="([^"]+)">', head)
        self.assertEqual(len(metadata), 5)
        for text in [*metadata, re.search(r"<title>(.*?)</title>", head).group(1)]:
            self.assertIn("出荷再開", text)
            self.assertNotIn("2027年1月頃", text)
            self.assertNotIn("約8か月", text)
        schema = next(json.loads(s) for s in re.findall(r'<script type="application/ld\+json">(.*?)</script>', head)
                      if json.loads(s).get("@type") == "WebPage")
        self.assertEqual(schema["description"], html.unescape(metadata[0]))
        self.assertEqual(schema["dateModified"], "2026-12-10")
        self.assertEqual("2026-12-10", item_page_lastmod(self.row, manufacturer_notices=[resumed, self.original]))
        self.assertIn("前回からの変更", lead)
        self.assertIn(resumed["url"], lead)
        self.assertIn("2026年12月10日", lead)
        self.assertNotIn("在庫消尽次第、出荷一時停止", lead)
        self.assertIn("メーカー案内の更新履歴", doc)
        self.assertIn("初回案内", doc)
        self.assertIn("①通常出荷", doc)

    def test_current_forecast_does_not_inherit_unmentioned_resumption(self):
        package = {"package": "PTP100錠", "supply": {"status": "unconfirmed", "plans": [
            {"event": "stock_depletion", "timing": "2027年5月頃"}]}}
        later = self.notice("revised-forecast", "2026-12-10", "supply", [package])
        _, head, lead = self.render(later)
        self.assertIn("2027年5月頃", head)
        self.assertIn("2027年5月頃", lead)
        self.assertNotIn("約8か月", head)
        self.assertIn("今回の案内に記載なし", lead)

    def test_changed_source_keeps_only_qualified_history_and_omits_stale_forecast_from_metadata(self):
        pending = dict(self.notice("new-notice", "2026-12-10", "supply", []),
                       observed_source_sha256="b" * 64)
        doc, head, lead = self.render(pending)
        self.assertIn("再確認", lead)
        self.assertIn("前回", doc)
        self.assertNotIn("2027年1月頃", head + lead)
        self.assertNotIn("約8か月", head + lead)
        self.assertIn("メーカー案内の更新履歴", doc)

    def test_other_package_does_not_replace_current_plan(self):
        other = self.notice("large-pack", "2026-12-10", "resumed", ["PTP1000錠"])
        _, head, lead = self.render(other)
        self.assertIn("2027年1月頃", head)
        self.assertIn(self.original["url"], lead)
        self.assertNotIn(other["url"], lead)

    def limited_page(self, *later, source_date="2026-12-18", **overrides):
        row = dict(self.row, 一般名="パリペリドン", 供給状況="②限定出荷（自社の事情）",
                   理由="３．製造トラブル（製造委託を含む）", 出荷量状況="B．出荷量減少",
                   更新日="2026/12/15")
        row.update(overrides)
        key = row["YJコード"]
        doc = page_html(row, key, "limited", "2026-12-19", [], {key},
                        dataset_date="2026-12-19", manufacturer_notices=[*later, self.original],
                        version_metadata={"version": 202612190351, "mhlw_excel_date": source_date},
                        ingredient_slugs={"パリペリドン": "1179053"})
        return doc.partition("</head>")[0], doc.split('<div class="actions">')[0].split("<main")[-1]

    def test_3mg_distinguishes_restriction_from_pack_forecast(self):
        head, intro = self.limited_page()
        title = re.search(r"<title>(.*?)</title>", head)[1]
        description = re.search(r'<meta name="description" content="([^"]+)">', head)[1]
        self.assertIn("インヴェガ錠3mgは限定出荷", title)
        self.assertIn("PTP100錠の出荷停止予定", title)
        for text in ("パリペリドン", "2026-12-18", "限定出荷", "PTP100錠",
                     "2027年1月頃", "特約店への出荷を一時停止する予定", "約8か月", "未定"):
            self.assertIn(text, description)
            self.assertIn(text, intro)
        self.assertNotIn("2026-12-19", description)
        self.assertNotIn("1000錠", description + intro)
        self.assertIn('href="../ingredients/1179053.html"', intro)
        self.assertIn('href="../products/invega.html"', intro)
        self.assertIn(self.original["url"], intro)
        for text in ("②限定出荷（自社の事情）", "B．出荷量減少", "品目行の更新日 2026-12-15"):
            self.assertIn(text, intro)
        schema = next(json.loads(s) for s in re.findall(r'<script type="application/ld\+json">(.*?)</script>', head)
                      if json.loads(s).get("@type") == "WebPage")
        self.assertEqual((schema["name"], schema["description"]), (title, description))
        self.assertEqual(schema["dateModified"], "2026-12-19")
        self.assertEqual(head.count(f'content="{description}"'), 3)

    def test_3mg_requires_matching_ingredient_and_source_date_and_tracks_latest_notice(self):
        for change in ({"一般名": "別成分"}, {"source_date": ""}, {"source_date": "2026-12-20"}):
            with self.subTest(change=change):
                head, _ = self.limited_page(**change)
                self.assertNotIn("インヴェガ錠3mgは限定出荷", head)
        resumed = self.notice("resumed", "2026-12-17", "resumed", [])
        head, intro = self.limited_page(resumed)
        self.assertIn("出荷再開", head)
        self.assertIn("②限定出荷（自社の事情）", intro)
        self.assertNotIn("出荷停止予定", head + intro)
        current, label, history = intro.partition("前回からの変更")
        self.assertNotIn("2027年1月頃", head + current)
        self.assertEqual(label, "前回からの変更")
        self.assertIn("今回の案内に記載なし（前回は2027年1月頃）", history)
        pending = dict(resumed, observed_source_sha256="b" * 64)
        head, intro = self.limited_page(pending)
        self.assertIn("再確認", intro)
        self.assertNotIn("2027年1月頃", head + intro)

    def test_6mg_and_9mg_use_only_own_package_forecast(self):
        root = Path(__file__).resolve().parents[1]
        notices = json.loads((root / "manufacturer_notices.json").read_text())["notices"]
        self.original, = (n for n in notices if n["id"] == "janssen-invega-temporary-stop-202612")
        for key, strength, due, other in (
                ("1179053G2020", "6mg", "2027年1月頃", "2027年3月頃"),
                ("1179053G3026", "9mg", "2027年3月頃", "2027年1月頃")):
            with self.subTest(strength=strength):
                target = next(t for t in self.original["targets"] if t["yj_code"] == key)
                row = {"YJコード": key, "商品名": target["product_name"]}
                head, intro = self.limited_page(**row)
                title = re.search(r"<title>(.*?)</title>", head)[1]
                description = re.search(r'<meta name="description" content="([^"]+)">', head)[1]
                self.assertIn(f"インヴェガ錠{strength}は限定出荷", title)
                self.assertIn("PTP100錠の出荷停止予定", title)
                self.assertIn(f'items/{key}.html', head)
                self.assertEqual(head.count(f'content="{description}"'), 3)
                for text in ("限定出荷", "PTP100錠", due, "特約店への出荷を一時停止する予定",
                             "約8か月", "未定", "2026-12-18"):
                    self.assertIn(text, description)
                    self.assertIn(text, intro)
                self.assertNotIn(other, head + intro)
                self.assertNotIn("1000錠", description + intro)
                for text in ("②限定出荷（自社の事情）", "B．出荷量減少", html.escape(self.original["url"]),
                             "../ingredients/1179053.html", "../products/invega.html", "watchQuick"):
                    self.assertIn(text, intro)
                # 3mgだけの続報で他規格の検索表示を更新しない。
                resumed = self.notice("resumed-3mg", "2026-12-17", "resumed", [])
                self.assertEqual(self.limited_page(resumed, **row), (head, intro))
                for change in ({"商品名": "インヴェガ錠３ｍｇ"}, {"製造メーカー": "別会社"},
                               {"一般名": "別成分"}, {"source_date": ""}):
                    altered, _ = self.limited_page(**{**row, **change})
                    self.assertNotIn("は限定出荷｜PTP100錠", altered)
