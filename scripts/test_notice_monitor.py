"""Offline checks for restricted notice indexes and the public NPI revision monitor."""
import datetime as dt
import json
from pathlib import Path
import unittest

import fetch_manufacturer_bulletins as feeds


ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 18, 8, tzinfo=feeds.JST)
NPI = "https://www.npi-inc.co.jp"
DAIICHI = "https://www.medicalcommunity.jp"
MONITOR = NPI + "/medical/info/file/973"
PDF = b"%PDF-1.7\nupdated list"


class Transport:
    def __init__(self):
        self.calls = []
        self.responses = {
            NPI + "/robots.txt": (404, b"", None),
            DAIICHI + "/robots.txt": (200, b"User-agent: *\nAllow: /\n", None),
            NPI + "/medical/products": (302, b"", NPI + "/medical/agree"),
            DAIICHI + "/products/news": (302, b"", DAIICHI + "/member/certification"),
            MONITOR: (200, PDF, None),
        }

    def __call__(self, url, limit):
        self.calls.append(url)
        return self.responses.get(url, (404, b"", None))


class NoticeMonitorTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "manufacturer_feed_sources.json").read_text(encoding="utf-8"))
        sources = [s for s in self.config["sources"] if s["id"] in {"npi", "daiichi"}]
        self.config["sources"] = sources
        self.assertEqual({s["id"] for s in sources}, {"npi", "daiichi"})
        makers = {s["maker"] for s in sources}
        self.registry = json.loads((ROOT / "manufacturer_notices.json").read_text(encoding="utf-8"))
        self.registry["notices"] = [n for n in self.registry["notices"] if n["maker"] in makers]
        self.transport = Transport()

    def collect(self, previous=None, now=NOW):
        return feeds.collect(self.config, self.registry, previous, transport=self.transport, now=now)

    def test_confirmation_redirects_remain_failed_without_following(self):
        result = self.collect()
        for source in result["sources"]:
            self.assertEqual(source["status"], "failed")
            self.assertIn("医療関係者", source["error"])
            self.assertIsNone(source["last_success_at"])
        self.assertNotIn(NPI + "/medical/agree", self.transport.calls)
        self.assertNotIn(DAIICHI + "/member/certification", self.transport.calls)

    def test_unrelated_redirects_do_not_claim_professional_confirmation(self):
        for index, destination in [(NPI + "/medical/products", "https://other.test/medical/agree"),
                                   (DAIICHI + "/products/news", DAIICHI + "/different")]:
            self.transport.responses[index] = (302, b"", destination)
        for source in self.collect()["sources"]:
            self.assertEqual(source["status"], "failed")
            self.assertNotIn("医療関係者", source["error"])
            self.assertNotIn(self.transport.responses[source["index_url"]][2], self.transport.calls)

    def test_public_pdf_revision_is_not_a_new_notice(self):
        result = self.collect()
        self.assertEqual(self.transport.calls.count(MONITOR), 1)
        checks = [c for c in result["document_checks"] if c["url"] == MONITOR]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["purpose"], "revision_only")
        self.assertEqual(checks[0]["status"], "ok")
        self.assertEqual(checks[0]["sha256"], feeds.digest(PDF))
        self.assertNotIn(MONITOR, [item["url"] for item in result["items"]])
        self.assertEqual(result["drafts"], [])
        self.assertEqual(feeds.validate_document(result, self.config), [])
        again = self.collect(result, NOW + dt.timedelta(hours=1))
        self.assertEqual(again["document_checks"], result["document_checks"])
        self.assertEqual(self.transport.calls.count(MONITOR), 1)

    def test_monitor_shares_daily_allowance_with_regular_pdf_checks(self):
        for cap in (0, 1):
            with self.subTest(cap=cap):
                self.transport = Transport()
                self.config["max_document_checks_per_day"] = cap
                result = self.collect()
                again = self.collect(result, NOW + dt.timedelta(hours=1))
                self.assertEqual(len(again["document_checks"]), cap)
                pdf_calls = [url for url in self.transport.calls
                             if "/medical/info/file/" in url or "/filedsp/" in url]
                self.assertEqual(len(pdf_calls), cap)

    def test_robots_denial_blocks_pdf_and_never_marks_it_verified(self):
        self.transport.responses[NPI + "/robots.txt"] = (200, b"User-agent: *\nDisallow: /medical/info/file/\n", None)
        result = self.collect()
        self.assertNotIn(MONITOR, self.transport.calls)
        self.assertFalse(any(c["url"] == MONITOR and c["status"] == "ok" for c in result["document_checks"]))

    def test_summary_distinguishes_index_and_pdf_and_never_promotes_monitor(self):
        import manufacturer_x_plan as plan
        sources = {s["maker"]: s for s in self.config["sources"]}
        result = self.collect()
        day = NOW.date().isoformat()
        lines = feeds.source_diagnostics(result, self.registry["notices"], sources, day)
        self.assertTrue(any("日本薬品工業｜一覧未確認" in line and "医療関係者" in line for line in lines))
        self.assertTrue(any(MONITOR in line and "原文差し替え" in line for line in lines))
        self.assertTrue(any("第一三共｜登録PDF" in line and "取得失敗" in line for line in lines))
        notice = next(n for n in self.registry["notices"] if n["url"] == MONITOR)
        check = next(c for c in result["document_checks"] if c["url"] == MONITOR)
        check.update(sha256=notice["sha256"], robots_status="ok")
        self.assertIn("改訂監視", plan.document_blocker(notice, result, sources, day))
        del sources["日本薬品工業"]["monitor_pdf_url"]
        self.assertIn("改訂監視", plan.document_blocker(notice, result, sources, day))
        self.assertTrue(feeds.validate_document(result, self.config))
