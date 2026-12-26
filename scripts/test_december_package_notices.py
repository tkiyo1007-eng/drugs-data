"""12月の原文で確認した包装と、品目全体・参考包装・掲載日の境界。"""
import csv
import json
import unittest
from copy import deepcopy
from datetime import date
from html import escape
from pathlib import Path
from unittest.mock import patch

from build_official_news import maker_news, reviewed_packages
from generate_item_pages import REVIEWED_PACK_DOCUMENTS, reviewed_package_lead

SITE = Path(__file__).resolve().parents[1]
DAY = "2026-12-26"
CEF = "6132005C1240"


class DecemberNotices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        notices = json.loads((SITE / "manufacturer_notices.json").read_text(encoding="utf-8"))["notices"]
        cls.docs = [n for n in notices if n["id"] in REVIEWED_PACK_DOCUMENTS]
        cls.targets = {t["yj_code"]: (n, t) for n in cls.docs for t in n["targets"]}
        with (SITE / "drugs_app_ready.csv").open(encoding="utf-8-sig", newline="") as stream:
            cls.products = {r["YJコード"]: r for r in csv.DictReader(stream) if r["YJコード"] in cls.targets}

    def setUp(self):
        self.feed = {"status": "ok", "items": []}

    def render(self, yj, docs=None):
        return reviewed_package_lead(self.products[yj], self.docs if docs is None else docs, self.feed, DAY)

    def test_reviewed_documents_and_package_identity(self):
        self.assertEqual(len({d["url"] for d in self.docs}), 25)
        self.assertEqual(len(self.targets), 37)
        codes, references = set(), set()
        for yj, (n, t) in self.targets.items():
            self.assertEqual(n["collection_mode"], "manual")
            self.assertEqual(self.products[yj]["商品名"], t["product_name"])
            self.assertRegex(n["sha256"], r"^[a-f0-9]{64}$")
            for boxes, found in ((t["packages"], codes), (t.get("reference_packages", []), references)):
                for b in boxes:
                    code = b["unified_product_code"].replace("-", "")
                    self.assertRegex(code, r"^\d{9}$")
                    self.assertNotIn(code, codes | references)
                    found.add(code)
            # テルミサルタン80mgは11月・12月の3資料専用欄で表示。
            if yj != "2149042F3133":
                self.assertIn(escape(n["url"]), self.render(yj), yj)
        self.assertEqual((len(codes), len(references)), (53, 4))

    def test_release_announcement_without_effective_date(self):
        doc, target = self.targets[CEF]
        self.assertEqual(doc["listed_at"], "2026-12-24")
        self.assertFalse(doc.get("effective_at"))
        self.assertEqual(target["packages"][0]["package"], "バラ100g")
        html = self.render(CEF)
        for part in ("限定出荷解除", "12月24日", "掲載", "解除日の記載はありません"):
            self.assertIn(part, html)
        self.assertNotIn("12月24日から", html)

    def test_months_and_reference_packages(self):
        for yj, month in (("2149118F1054", "2月"), ("2149118F2050", "3月")):
            html = self.render(yj)
            for part in ("PTP100錠", "2027年" + month, "販売中止", "出荷状況は未確認"):
                self.assertIn(part, html)
            self.assertNotIn("出荷停止", html)
        celecoxib = self.render("1149037F2140")
        self.assertIn("バラ300錠", celecoxib)
        self.assertIn("2027年1月", celecoxib)
        self.assertRegex(celecoxib, r"PTP100錠[^<]*</strong>[^<]*販売継続")
        self.assertRegex(celecoxib, r"PTP140錠[^<]*</strong>[^<]*販売継続")

    def test_different_actions_within_a_single_notice(self):
        html = self.render("2325401A3058")
        self.assertRegex(html, r"10A</strong>[^<]*限定出荷で再開")
        self.assertRegex(html, r"50A</strong>[^<]*出荷停止継続")
        self.assertNotIn("50A", self.render("2325401A4054"))
        self.assertIn("日本ケミファ販売分", self.render("2399009F2064"))

    def test_skips_unverified_or_conflicting_evidence(self):
        doc = deepcopy(self.targets[CEF][0])
        self.assertFalse(self.render(CEF, [doc, deepcopy(doc)]))
        other = dict(doc, id="later", listed_at="2026-12-25")
        self.assertFalse(self.render(CEF, [doc, other]))
        other = dict(doc, collection_mode="auto")
        self.assertFalse(self.render(CEF, [other]))
        self.feed["document_checks"] = [{"url": doc["url"], "status": "ok", "sha256": "0"*64}]
        self.assertFalse(self.render(CEF))
        self.feed["document_checks"] = [{"url": doc["url"], "status": "failed"}]
        self.assertFalse(self.render(CEF))
        self.feed = None
        self.assertFalse(self.render(CEF))

    def test_news_has_one_per_source_and_no_false_package_changes(self):
        notes = json.loads((SITE / "official_news_explanations.json").read_text(encoding="utf-8"))
        with patch("build_official_news.load_manufacturer_bulletins", return_value=self.feed):
            cards = maker_news(SITE, notes)
            for d in self.docs:
                hits = [r for r in cards if r["url"] == d["url"]]
                self.assertEqual(len(hits), 1, d["id"])
                self.assertTrue(hits[0]["summary"])
                if not d.get("listed_at"):
                    self.assertIn(hits[0]["date_label"], ("確認", "原文確認"))
            events = reviewed_packages(SITE, date.fromisoformat(DAY))
        rows = [r for r in events["rows"] if r["id"] in REVIEWED_PACK_DOCUMENTS]
        self.assertEqual(len({r["yj"] for r in rows}), 26)
        self.assertEqual(sum(len(r["packages"]) for r in rows), 41)
        self.assertFalse(any(r["yj"] in ("2149118F1054", "2149118F2050", "1149037F2140") for r in rows))
