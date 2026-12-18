"""規格別のメーカー案内を静的ページ上で検証する。"""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import generate_item_pages as pages


class CompanionDocumentPages(TestCase):
    def setUp(self):
        self.rows = [
            {"商品名": f"アジルサルタン錠{mg}mg「サンド」", "YJコード": key, "規格": f"{mg}mg1錠",
             "販売メーカー": "サンド", "製造メーカー": "サンド", "供給状況": "①通常出荷"}
            for mg, key in [(10, "2149048F3050"), (20, "2149048F1057"), (40, "2149048F2053")]
        ]
        base = "https://sandoz-jp.cms.sandoz.com/sites/default/files/Media%20Documents/"
        self.notice = {
            "id": "test-sandoz", "event_type": "supply", "maker": "サンド", "title": "文書共通の見出し",
            "announced_at": "2026-12", "verified_at": "2026-12-19", "url": base + "test-hcp.pdf",
            "sha256": "a" * 64,
            "companion_document": {"audience": "特約店向け", "url": base + "test-trade.pdf", "sha256": "b" * 64},
            "targets": [{"product_name": r["商品名"], "yj_code": r["YJコード"], "scope": "package",
                         "display_title": r["商品名"] + " PTP100錠の供給継続",
                         "packages": [{"package": "PTP100錠",
                                       "supply": {"status": "unconfirmed", "plans": [], "note": "供給継続"}}]}
                        for r in self.rows],
        }
        ten = self.notice["targets"][0]
        ten["display_title"] = "10mg PTP500錠のみ販売中止予定"
        ten["packages"].append({"package": "PTP500錠", "supply": {"status": "unconfirmed",
                                "plans": [{"event": "discontinuation", "timing": "在庫消尽時"}]}})

    def load(self):
        data = {"schema_version": 1, "notices": [self.notice]}
        with patch.object(pages, "load_required_json", return_value=data):
            return pages.load_manufacturer_notices(Path(__file__))

    def test_three_pages_keep_their_own_packages_and_both_sources(self):
        index = pages.manufacturer_notice_index(self.load())
        for row, target in zip(self.rows, self.notice["targets"]):
            key = row["YJコード"]
            with self.subTest(key=key):
                notices = index[key]
                self.assertTrue(pages.should_generate(row, key, set(), {}, {}, manufacturer_notices=notices))
                page = pages.page_html(row, key, "ok", "2026-12-19", [], set(),
                                       dataset_date="2026-12-19", manufacturer_notices=notices,
                                       manufacturer_bulletins={"items": []})
                self.assertIn("通常出荷", page)
                self.assertIn(f'<h3>{target["display_title"]}</h3>', page)
                self.assertNotIn(self.notice["title"], page)
                self.assertIn('data-source-sha256="' + self.notice["sha256"] + '"', page)
                self.assertIn('data-companion-sha256="' + self.notice["companion_document"]["sha256"] + '"', page)
                for doc, role in ((self.notice, "医療関係者向け"), (self.notice["companion_document"], "特約店向け")):
                    self.assertIn(f'href="{doc["url"]}"', page)
                    self.assertIn(f"原文を確認（{role}）", page)
                self.assertIn("<dt>PTP100錠</dt>", page)
                self.assertIn("案内時点の出荷対応：</strong>未確認", page)
                summary = pages.supplemental_entry_html({"manufacturer_notices":
                                                         pages.matching_manufacturer_notices(row, notices)})
                self.assertIn(target["display_title"], summary)
                if key == "2149048F3050":
                    self.assertIn("販売中止予定：在庫消尽時", page)
                else:
                    self.assertNotIn("PTP500錠", page + summary)
                    self.assertNotIn("販売中止予定", page + summary)

    def test_changed_companion_hides_unverified_content_and_hashes(self):
        doc = self.notice["companion_document"]
        bulletin = {"items": [], "document_checks": [{"url": doc["url"], "sha256": "c" * 64, "status": "ok"}]}
        html = pages.manufacturer_notices_html(self.rows[0], self.load(), bulletins=bulletin)
        self.assertIn("原典更新を検出", html)
        self.assertNotIn("在庫消尽時", html)
        self.assertNotIn("data-companion-sha256", html)
        self.assertNotIn("data-source-sha256", html)

    def test_invalid_companion_and_empty_title_fail_closed(self):
        original = self.notice["companion_document"]
        for value in [None, dict(original, url="https://example.org/test.pdf"),
                      dict(original, url=self.notice["url"]), dict(original, sha256="invalid"),
                      dict(original, audience="別の宛先")]:
            self.notice["companion_document"] = value
            with self.assertRaises(ValueError):
                self.load()
        self.notice["companion_document"] = original
        self.notice["targets"][0]["display_title"] = " "
        with self.assertRaises(ValueError):
            self.load()
