"""自動収集の見出しと、2026年12月に包装まで確認した原文との範囲を分ける。"""
import json
from pathlib import Path
import unittest

from build_supply_discrepancies import build, reviewed_package_limits
from check_public_data_health import validate_discrepancy_bundle
from generate_item_pages import manufacturer_notices_html, reviewed_scope_rows


ROOT = Path(__file__).resolve().parents[1]
CHEM = "1190015M1088"
NIPRO = "2189017F2240"


class ReviewedPackageLimitsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = json.loads((ROOT / "manufacturer_notices.json").read_text(encoding="utf-8"))
        by_id = {n["id"]: n for n in source["notices"]}
        cls.chem = by_id["kemifa-nalfurafine-14-202612"]
        cls.nipro = by_id["nipro-rosuvastatin-5-bulk-202612"]
        cls.registry = {"schema_version": 1, "notices": [cls.chem, cls.nipro]}
        cls.rows = {}
        cls.announcements = {}
        for notice in cls.registry["notices"]:
            target, = notice["targets"]
            name = target["product_name"]
            cls.rows[target["yj_code"]] = {
                "商品名": name, "製造メーカー": target["maker"], "販売メーカー": notice["maker"],
                "YJコード": target["yj_code"], "供給状況": "①通常出荷", "更新日": "2026/04/01",
            }
            cls.announcements[name] = {
                "maker": notice["maker"], "url": notice["url"], "title": name + " 出荷調整のご案内",
                "event_type": "limited", "announced_at": "2026-12-22", "checked": "2026-12-22",
            }

    def test_dated_sources_do_not_invent_effective_dates(self):
        for notice in (self.chem, self.nipro):
            self.assertEqual((notice["announced_at"], notice["listed_at"]), ("2026-12", "2026-12-22"))
            self.assertEqual(notice["targets"][0]["source_pages"], [1])
            for pack in notice["targets"][0]["packages"]:
                self.assertEqual(pack["supply"]["plans"], [])

    def test_source_codes_and_unlisted_packages(self):
        t, = self.chem["targets"]
        self.assertEqual((t["yj_code"], t["maker"], t["seller"]), (CHEM, "日本薬品工業", "日本ケミファ"))
        p, = t["packages"]
        self.assertEqual((p["package"], p["unified_product_code"], p["gs1_sales"], p["supply"]["status"]),
                         ("14カプセル", "171801109", "14987171801106", "limited"))
        t, = self.nipro["targets"]
        self.assertEqual((t["yj_code"], t["maker"]), (NIPRO, "ニプロ"))
        self.assertEqual({p["package"]: p["supply"]["status"] for p in t["packages"]},
                         {"バラ500錠": "limited", "PTP100錠": "normal", "PTP500錠": "normal"})
        bulk, = [p for p in t["packages"] if p["package"] == "バラ500錠"]
        self.assertEqual(bulk["unified_product_code"].replace("-", ""), "190091048")
        page = manufacturer_notices_html(self.rows[NIPRO], [self.nipro])
        self.assertIn("バラ500錠", page)
        self.assertNotIn("PTP140錠", page)
        self.assertNotIn("OD錠", page)

    def test_registry_narrows_headline_scope_without_replacing_mhlw(self):
        docs = {"manufacturer_notices.json": self.registry, "maker_announcements.json": self.announcements}
        result = build(list(self.rows.values()), self.announcements, notices=self.registry)
        self.assertEqual(result["counts"], {"high": 0, "review": 2, "total": 2})
        for row in result["products"].values():
            self.assertEqual((row["official"]["status"], row["manufacturer"]["scope"]), ("ok", "package"))
            self.assertEqual(row["evidence"]["verified_target_source"], "manufacturer_notices")
        self.assertEqual(validate_discrepancy_bundle(result, self.rows, docs), [])
        self.assertTrue(validate_discrepancy_bundle(result, self.rows, {}))

    def test_only_promote_the_checked_source_and_exact_pack(self):
        notices = self.registry["notices"]
        bulletins = {"items": [], "status": "partial"}
        rows = build(list(self.rows.values()), self.announcements, notices=self.registry)["products"]
        for key, packs in ((CHEM, ["14カプセル"]), (NIPRO, ["バラ500錠", "PTP100錠", "PTP500錠"])):
            def read(inputs, feeds):
                return reviewed_scope_rows(self.rows[key], rows[key], inputs, feeds)
            self.assertEqual([p for p, _ in read(notices, bulletins)], packs)
            self.assertFalse(read(notices, {"status": "failed"}))
            self.assertFalse(read(notices + notices, bulletins))
            self.assertFalse(read([dict(n, url=n["url"] + "-other") for n in notices], bulletins))
            self.assertFalse(read(notices, dict(bulletins, items=[
                {"url": rows[key]["manufacturer"]["url"], "sha256": "a"*64}])))

    def test_no_cross_matching_and_later_resumption_keeps_priority(self):
        row = self.rows[NIPRO]
        for key, value in (("YJコード", "2189017F2010"), ("商品名", "別規格"), ("製造メーカー", "別メーカー")):
            with self.subTest(key=key):
                changed = {**row, key: value}
                if key == "製造メーカー":
                    changed["販売メーカー"] = value
                self.assertFalse(reviewed_package_limits([changed], self.registry))
        self.assertFalse(reviewed_package_limits([row, row], self.registry))
        name = row["商品名"]
        source = self.announcements[name]
        for change in ({"url": source["url"] + "-other"}, {"announced_at": "2026-12-23"}):
            other = build([row], {name: {**source, **change}}, notices=self.registry)
            self.assertFalse(other["products"][NIPRO]["evidence"]["verified_target_source"])
        later = {**source, "title": name + " 限定出荷解除", "announced_at": "2026-12-23", "event_type": "resumed"}
        result = build([row], self.announcements, events={name: [later]}, notices=self.registry)
        self.assertFalse(result["products"])
