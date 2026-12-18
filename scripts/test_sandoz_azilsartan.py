import json
import tempfile
import unittest
from pathlib import Path

from build_official_news import maker_news

ROOT = Path(__file__).resolve().parents[1]


class AzilsartanNoticeTests(unittest.TestCase):
    def setUp(self):
        notices = json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
        self.notice, = [n for n in notices if n["id"] == "sandoz-azilsartan10-package-20261216"]
        self.explanations = json.loads((ROOT / "official_news_explanations.json").read_text())

    def test_only_10mg_500_tablets_has_a_discontinuation_plan(self):
        expected = {
            ("2149048F3050", "PTP500錠"): ("614440315", "14987614440312"),
            ("2149048F3050", "PTP100錠"): ("614440308", "14987614440305"),
            ("2149048F1057", "PTP100錠"): ("614440407", "14987614440404"),
            ("2149048F2053", "PTP100錠"): ("614440506", "14987614440503"),
        }
        self.assertEqual(self.notice["event_type"], "supply")
        for target in self.notice["targets"]:
            for pack in target["packages"]:
                identity = (target["yj_code"], pack["package"])
                self.assertEqual(expected.pop(identity), (pack["unified_product_code"], pack["gs1_sales"]))
                supply = pack["supply"]
                self.assertEqual(supply["status"], "unconfirmed")
                if identity == ("2149048F3050", "PTP500錠"):
                    timing = {p["event"]: p["timing"] for p in supply["plans"]}
                    self.assertIn("在庫がなくなり次第", timing["discontinuation"])
                    self.assertIn("2027年2月頃", timing["stock_depletion"])
                else:
                    self.assertFalse(supply["plans"])
                    self.assertIn("供給継続", supply["note"])
        self.assertFalse(expected)

    def test_one_card_for_two_audiences_and_suppress_changed_documents(self):
        n = self.notice
        other = n["companion_document"]["url"]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            def write(name, content):
                (root / (name + ".json")).write_text(json.dumps(content))
            write("manufacturer_notices", {"notices": [n]})
            write("maker_announcement_events", {"row": [dict(n), dict(n, url=other)]})
            entry, = maker_news(root, self.explanations)
            self.assertEqual((entry["date"], entry["source"], entry["tag"]),
                             ("2026-12-16", "サンド", "包装の販売中止の案内"))
            self.assertEqual((entry["url"], entry["companion_url"]), (n["url"], other))
            self.assertIn("PTP100錠", entry["summary"])
            self.assertIn("2027年2月頃", entry["summary"])
            write("manufacturer_bulletins", {"schema_version": 1, "items": [], "document_checks": [
                {"url": other, "status": "ok", "sha256": "0"*64}]})
            self.assertFalse(list(maker_news(root, self.explanations)))
