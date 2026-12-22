"""Only reviewed, source-bound package facts reach the update tab."""
import csv
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_official_news import reviewed_packages

TODAY = date(2026, 12, 22)
URL = "https://www.nichiiko.co.jp/medicine/files/20261205-01.pdf"
CODE = "1234567F1010"
ROW = [CODE, "試験錠５ｍｇ", "日医工", "日医工"]


def notice(uid="first", day="2026-12-01"):
    def pack(label, code, status, text):
        return dict(package=label, unified_product_code=code, supply=dict(
            status=status, status_text=text, plans=[dict(event="shipment_resumption", timing="未定")]))
    return dict(id=uid, url=URL, maker="日医工", verified_at="2026-12-21", announced_at=day,
                sha256="a"*64, event_type="supply", title="出荷再開予定", targets=[dict(
                    yj_code=CODE, product_name="試験錠5mg", maker="日医工", scope="package",
                    packages=[pack("PTP100錠", "123456789", "stopped", "出荷停止"),
                              pack("PTP500錠", "123456780", "limited", "限定出荷"),
                              pack("バラ", "123456781", "unconfirmed", "")])])


class PackageReviews(unittest.TestCase):
    def feed(self, *notices, rows=(ROW,), status="partial", items=(), checks=()):
        with TemporaryDirectory() as d:
            site = Path(d)
            with (site / "drugs_app_ready.csv").open("w", newline="", encoding="utf-8-sig") as file:
                csv.writer(file).writerows([["YJコード", "商品名", "製造メーカー", "販売メーカー"], *rows])
            for name, data in (
                ("manufacturer_notices", dict(notices=notices)),
                ("manufacturer_bulletins", dict(schema_version=1, status=status, items=items, document_checks=checks)),
                ("maker_announcement_events", {"試験錠": [notice()]}),
            ):
                (site / (name + ".json")).write_text(json.dumps(data))
            return reviewed_packages(site, TODAY)

    def test_separate_plans_and_month_only_dates(self):
        r, = self.feed(notice(day="2026-12"))["rows"]
        self.assertEqual((r["issued"], r["verified"]), ("2026-12", "2026-12-21"))
        self.assertEqual([p["status"] for p in r["packages"]], ["stopped", "limited"])
        self.assertEqual(r["packages"][0]["plans"][0]["timing"], "未定")
        self.assertFalse(self.feed()["rows"])  # auto-only title
        self.assertFalse(self.feed(notice(day="2026-12-23"))["rows"])
        self.assertFalse(self.feed(dict(notice(), verified_at="2026-11-22"))["rows"])

    def test_source_and_identity_mismatch(self):
        for rows in [[ROW, ROW], [[CODE, "別規格", *ROW[2:]]], [[CODE, ROW[1], "別会社", "別会社"]],
                     [["1234567F1028", *ROW[1:]]]]:
            self.assertFalse(self.feed(notice(), rows=rows)["rows"])
        for settings in [dict(items=[dict(url=URL, sha256="b"*64)]),
                         dict(checks=[dict(url=URL, status="failed")]),
                         dict(items=[dict(url=URL, review_status="needs_review",
                                          review_reason="原典hashの今回確認が未完了。前回内容は保持")])]:
            result = self.feed(notice(), **settings)
            self.assertFalse(result["rows"])
            self.assertEqual(result["pending"], 1)
        self.assertIsNone(self.feed(notice(), status="failed"))
        self.assertFalse(self.feed(dict(notice(), url="https://example.com/anon"))["rows"])

    def test_newer_notice_replaces_only_identical_package(self):
        newer = notice("second", "2026-12-12")
        newer["url"] = URL.replace("01.pdf", "02.pdf")
        pack = newer["targets"][0]["packages"][0]
        pack.update(unified_product_code="123-456789", supply=dict(status="normal", status_text="通常出荷"))
        newer["targets"][0]["packages"] = [pack]
        for records in [(newer, notice()), (notice(), newer)]:
            result = self.feed(*records)
            self.assertEqual([(r["id"],p["status"]) for r in result["rows"] for p in r["packages"]],
                             [("second", "normal"), ("first", "limited")])
        newer["observed_source_sha256"] = "f"*64
        remaining, = self.feed(notice(), newer)["rows"]
        self.assertEqual([p["name"] for p in remaining["packages"]], ["PTP500錠"])
