import html
import json
import re
import unittest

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
