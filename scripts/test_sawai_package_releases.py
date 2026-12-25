"""沢井製薬の合同解除案内。検知日・別URL・他包装を新たな解除と数えない。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from generate_item_pages import package_overview_content, package_overview_notice

SITE = Path(__file__).resolve().parents[1]
SOURCES = {
    "sawai-six-packages-released-20261208": (
        "2026-12-08", "pr27_1176_2.pdf", "4bbcb1e881b1f1944d0ab4062600e7e36eae759fe18ffbb9329b2a54295c1224",
        {"2259701G1071": ["080025023"], "1129008F1055": ["080124115"],
         "2499011M1094": ["080195115", "080195122"], "2149113F1043": ["080681212"],
         "2149113F2040": ["080682219"], "4490022F1097": ["080002611"]}),
    "sawai-vardenafil10-released-20261109": (
        "2026-11-09", "pr27_235_1.pdf", "973e10d2f20812d0cdc081368f2e3e376885c8a9710a66247c8698b47633480a",
        {"259000BF2033": ["080160113"]}),
}


class SawaiReleases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notices = json.loads((SITE / "manufacturer_notices.json").read_text(encoding="utf-8"))["notices"]
        cls.by_id = {n["id"]: n for n in cls.notices}

    def test_only_missing_packages_and_one_record_per_code(self):
        for key, (day, file, sha, codes) in SOURCES.items():
            n = self.by_id[key]
            self.assertEqual((n["listed_at"], n["effective_at"]), (day, day))
            self.assertEqual(n["url"], "https://med.sawai.co.jp/file/" + file)
            self.assertEqual(n["sha256"], sha)
            self.assertEqual({t["yj_code"]: [p["unified_product_code"] for p in t["packages"]]
                              for t in n["targets"]}, codes)
            packages = [(t["yj_code"], p["unified_product_code"]) for doc in self.notices
                        if doc["sha256"] == sha for t in doc["targets"] for p in t["packages"]]
            self.assertEqual(len(set(packages)), len(packages))
            self.assertEqual(len(packages), 13 if day == "2026-12-08" else 11)

    def test_telchia_100_continued_in_2023_and_is_not_a_discontinuation(self):
        for strength, code in (("ap", "080681212"), ("bp", "080682219")):
            target = self.by_id[f"sawai-telchia-{strength}-ptp140-500-discontinuation-202305"]["targets"][0]
            self.assertEqual([p["package"] for p in target["packages"]], ["PTP140錠", "PTP500錠"])
            self.assertEqual([(p["package"], p["unified_product_code"]) for p in target["reference_packages"]],
                             [("PTP100錠", code)])

    def test_mhlw_and_manufacturer_are_distinct_and_superseded_source_is_hidden(self):
        for key in SOURCES:
            n = self.by_id[key]
            for t in n["targets"]:
                yj = t["yj_code"]
                m = dict(notice=n, target=t, source_changed=False)
                picked = package_overview_notice(yj, [m], {"items": []})
                hint, desc, html = package_overview_content(yj, picked, t["product_name"], "限定出荷")
                self.assertIn("厚労省公表区分は「限定出荷」", desc)
                self.assertIn("限定出荷解除", hint)
                self.assertIn(n["url"], html)
                self.assertIn(n["effective_at"], html)
                for missing in ("listed_at", "effective_at"):
                    undated = deepcopy(m)
                    del undated["notice"][missing]
                    self.assertIsNone(package_overview_notice(yj, [undated], {"items": []}))
                self.assertIsNone(package_overview_notice(yj, [dict(m, source_changed=True)], {"items": []}))
                later = deepcopy(m)
                later["notice"].update(announced_at="2027-01", id="later")
                self.assertIsNone(package_overview_notice(yj, [m, later], {"items": []}))
