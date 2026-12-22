"""2026年12月に照合した原文から包装・JANの組合せを再現する。"""
import json
from pathlib import Path
import unittest

from featured_package_guide import applicable_packages, match_jans, read_boxes

SITE = Path(__file__).resolve().parents[1]
NOTICES = {
    "viatris-erythro-reopening-202612", "viatris-erythro-pack-ends-202508",
    "viatris-erythro-iv-202604", "sanwa-lagnos-nf-202612",
    "nichiiko-etanercept-50-pen-resumption-202610", "nichiiko-etanercept-50-pen-202611",
    "nichiiko-etanercept-50-syringe-202609", "nichiiko-etanercept-10-syringe-202609",
    "nichiiko-etanercept25-syringe-20260624",
}
# 同じ含量でも、剤形・デバイス・包装が異なれば個別に照合する。
EXPECTED = {
    "6141004F1038": {"4987901111904": "限定出荷", "4987901112000": "販売終了"},
    "6141004F2042": {"4987901112109": "限定出荷", "4987901112208": "販売終了"},
    "6141001D1033": {"4987901111805": "通常出荷"},
    "6141001R1120": {"4987901111201": "通常出荷", "4987901111300": "販売終了", "4987901111409": "販売終了"},
    "6141001R2053": {"4987901111508": "限定出荷", "4987901111607": "販売終了", "4987901111706": "販売終了"},
    "6141400D1031": {"4987901112307": "通常出荷"},
    "3999451G1030": {"4987376038607": "販売中止"},
    "3999451G2037": {"4987376038706": "限定出荷"},
    "3999451G3033": {"4987376038805": "通常出荷"},
    "3999451G4030": {"4987376038904": "限定出荷"},
    "3999001Q6029": {"4987086220569": "限定出荷（他社品の影響）"},
}


class InquiryPackageTest(unittest.TestCase):
    def test_reviewed_packages_and_codes(self):
        original = json.loads((SITE / "manufacturer_notices.json").read_text())["notices"]
        records = [n for n in original if n["id"] in NOTICES]
        self.assertEqual({n["id"] for n in records}, NOTICES)
        boxes = read_boxes(SITE, EXPECTED)
        for key, expected in EXPECTED.items():
            with self.subTest(key=key):
                item = boxes[key]
                row = {"YJコード": key, "製造メーカー": item["maker"], "販売メーカー": item["seller"]}
                matches = [dict(notice=n, target=t, source_changed=False) for n in records
                           for t in n["targets"] if t["yj_code"] == key]
                packs = applicable_packages(row, matches, {"items": []})
                self.assertEqual(len(packs), len(expected))
                jans = match_jans(key, item, packs, item)
                self.assertEqual(set(jans), set(expected))
                for jan, i in jans.items():
                    self.assertTrue(packs[i][1]["status"].startswith(expected[jan]), jan)
                if key == "3999451G4030":
                    self.assertIn("11月24日", packs[0][1]["note"])
                    self.assertIn("20261118cI1.pdf", packs[0][1]["url"])
                if key == "3999001Q6029":
                    self.assertIn("未定", packs[0][1]["note"])
                self.assertEqual(match_jans(key, item, packs, dict(item, seller="別会社")), {})
                wrong = [dict(b, package="別包装") for b in item["boxes"]]
                self.assertEqual(match_jans(key, item, packs, dict(item, boxes=wrong)), {})
