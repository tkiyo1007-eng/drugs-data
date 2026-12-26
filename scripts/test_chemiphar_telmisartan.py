"""日本ケミファの包装単位の注意を品目単位の供給変更にしない。"""
from copy import deepcopy
import csv
from datetime import date
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from build_official_news import maker_news, reviewed_packages
from generate_item_pages import manufacturer_notice_scope_text, supply_answer_html, telmisartan_brief


SITE = Path(__file__).resolve().parents[1]
SMALL, MEDIUM, LARGE = "2149042F1130", "2149042F2137", "2149042F3133"
PRECAUTION = "chemiphar-telmisartan-40-supply-202612"
LIST = "chemiphar-telmisartan-80-list-202612"
HISTORICAL = "chemiphar-telmisartan-80-limited-202611"
RELEASE = "chemiphar-sartans-release-20261201"


class Telmisartan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (SITE / "drugs_app_ready.csv").open(encoding="utf-8-sig", newline="") as f:
            cls.rows = {r["YJコード"]: r for r in csv.DictReader(f) if r["YJコード"] in (SMALL, MEDIUM, LARGE)}
        notices = json.loads((SITE / "manufacturer_notices.json").read_text(encoding="utf-8"))["notices"]
        cls.sources = {n["id"]: n for n in notices if n["id"] in (PRECAUTION, LIST, HISTORICAL, RELEASE)}

    def setUp(self):
        self.docs = deepcopy(self.sources)
        self.feed = {"items": [], "status": "ok"}

    def render(self, yj):
        return telmisartan_brief(self.rows[yj], list(self.docs.values()), self.feed, "2026-12-26")

    def test_pack_roles(self):
        self.assertFalse(self.render(SMALL))
        target = self.docs[PRECAUTION]["targets"][0]
        self.assertEqual(manufacturer_notice_scope_text(target),
                         "対象範囲：一部包装｜対象包装：PTP100錠｜代替包装：PTP140錠")
        html = self.render(MEDIUM)
        for part in ("PTP100錠", "逼迫する見込み", "1月初旬", "PTP140錠（代替包装）", "卸の在庫", self.docs[PRECAUTION]["url"]):
            self.assertIn(part, html)
        self.assertNotRegex(html, "出荷停止|限定出荷|通常出荷")
        target["packages"][1]["supply"]["reference_only"] = False
        self.assertFalse(self.render(MEDIUM))

    def test_product_list_does_not_establish_release(self):
        html = self.render(LARGE)
        for part in ("11月18日", "限定出荷", "12月22日", "品目全体は通常出荷", "12月1日から出荷調整解除", self.docs[RELEASE]["url"],
                     self.docs[HISTORICAL]["url"], self.docs[LIST]["url"] + "#page=2"):
            self.assertIn(part, html)
        self.assertNotIn("140錠", html)
        self.assertNotIn("解除日は未確認", html)
        answer = supply_answer_html(self.rows[LARGE], "ok", list(self.docs.values()), bulletins=self.feed)
        self.assertNotIn("メーカー説明の理由", answer)
        del self.docs[LIST]
        self.assertFalse(self.render(LARGE))

    def test_joint_release_requires_matching_pack_and_explicit_day(self):
        release = self.docs.pop(RELEASE)
        self.assertFalse(self.render(LARGE))
        self.docs[RELEASE] = release
        release["effective_at"] = ""
        self.assertFalse(self.render(LARGE))
        release["effective_at"] = "2026-12-01"
        release["targets"][0]["packages"][0]["unified_product_code"] = "171786109"
        self.assertFalse(self.render(LARGE))

    def test_unverified_or_ambiguous(self):
        n = self.docs[PRECAUTION]
        self.feed["document_checks"] = [{"url": n["url"], "status": "ok", "sha256": "0" * 64}]
        self.assertFalse(self.render(MEDIUM))
        self.feed["document_checks"] = []
        self.docs["new"] = dict(n, id="another")
        self.assertFalse(self.render(MEDIUM))
        del self.docs["new"]
        n["targets"][0]["product_name"] = self.rows[SMALL]["商品名"]
        self.assertFalse(self.render(MEDIUM))

    def test_one_news_card_only_for_verified_document(self):
        url = self.docs[PRECAUTION]["url"]
        notes = json.loads((SITE / "official_news_explanations.json").read_text(encoding="utf-8"))
        with patch("build_official_news.load_manufacturer_bulletins", return_value=self.feed):
            cards = [r for r in maker_news(SITE, notes) if r["url"] == url]
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0]["date"], "2026-12-22")
            self.assertIn("1月初旬", cards[0]["summary"])
            self.feed["document_checks"] = [{"url": url, "status": "ok", "sha256": "0" * 64}]
            self.assertFalse(any(c["summary"] for c in maker_news(SITE, notes) if c["url"] == url))

    def test_no_false_pack_status_events(self):
        events = reviewed_packages(SITE, date(2026, 12, 26))
        self.assertFalse(any(r["id"] in (PRECAUTION, LIST) for r in events["rows"]))
