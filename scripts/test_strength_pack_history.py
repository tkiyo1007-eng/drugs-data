"""包装別実績が別規格や現在の出荷状況に転用されないことを検証する。"""
import csv
import json
import unittest
from pathlib import Path

from featured_package_guide import supplement_comparison, box_matches
from product_navigation import STRENGTH_PRODUCTS, strength_rows
from generate_curated_pages import manufacturer_notice_index, product_package_snapshot
from strength_pack_history import item_context, levotomin_history

ROOT = Path(__file__).resolve().parents[1]
NOTICES = [n for n in json.loads((ROOT / "manufacturer_notices.json").read_bytes())["notices"]
           if n['id'] in {"kyorin-pentasa-supply-20260703", "sun-ludiomil-supply-20261202"}]


def list_packages(yj):
    return [dict(code=p["unified_product_code"], issuer=n["maker"], date=n["announced_at"],
                 label=p["package"], note=p["supply"]["note"])
            for n in NOTICES for t in n["targets"] if t["yj_code"] == yj for p in t["packages"]]


def reviewed_sections(product, rows):
    if product["slug"] == "levotomin":
        return levotomin_history(product, rows)
    evidence = {}
    page, _ = product_package_snapshot(
        strength_rows(product, rows), manufacturer_notice_index(NOTICES), None, set(),
        include_details=True, link_comparison=True, show_package_notes=True, comparison_evidence=evidence)
    return page


class StrengthPackHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products = {p["slug"]: p for p in STRENGTH_PRODUCTS}
        path = Path(__file__).resolve().parents[1] / "drugs_app_ready.csv"
        with path.open(encoding="utf-8-sig", newline="") as file:
            cls.rows = {r["YJコード"]: r for r in csv.DictReader(file)
                        if r["商品名"].startswith(("レボトミン", "ペンタサ", "ルジオミール"))}

    def render(self, slug, *ids):
        rows = [self.rows[key] for key in ids] if ids else self.rows.values()
        return reviewed_sections(self.products[slug], rows)

    def test_pentasa_by_dose_and_package(self):
        page = self.render("pentasa")
        self.assertIn('id="packages-2399715J1020"', page)
        self.assertIn("2026年7月3日の案内時点", page)
        self.assertIn("202607_01all_product_apology.pdf", page)
        self.assertEqual(page.count("<li>"), 10)
        self.assertEqual(page.count("限定出荷（自社の事情）"), 10)
        self.assertNotIn("注腸", page)
        self.assertEqual(self.render("pentasa", "2399715X1023"), "")
        self.assertEqual(list_packages("2399715X1023"), [])
        for yj, codes in (("2399009F1149", ["060007278", "060007285"]),
                          ("2399009F2030", ["060007292", "060007308"]),
                          ("2399715J1020", ["060007902", "060007919"])):
            with self.subTest(yj=yj):
                self.assertEqual([p["code"] for p in list_packages(yj)], codes)
                section = self.render("pentasa", yj)
                self.assertEqual(section.count("<li>"), 2)
                self.assertNotIn("減少", section)
                for label in (("50個", "100個") if yj == "2399715J1020" else ("PTP100錠", "PTP500錠")):
                    self.assertIn(label, section)

    def test_granule_code_selects_content_and_volume(self):
        packs = list_packages("2399009D2020")
        self.assertEqual([(p["code"], p["label"], p["note"]) for p in packs], [
            ("060008183", "250mg分包（0.265g×100包）", "出荷量通常"),
            ("060008190", "500mg分包（0.53g×100包）", "出荷量通常"),
            ("060008206", "1,000mg分包（1.06g×100包）", "出荷量減少"),
            ("060008213", "2,000mg分包（2.12g×100包）", "出荷量減少"),
        ])
        lines = self.render("pentasa", "2399009D2020").split("<li>")[1:]
        self.assertEqual(len(lines), len(packs))
        for pack, line in zip(packs, lines):
            self.assertIn(pack["label"], line)
            self.assertIn(pack["note"], line.split("</li>")[0])
            self.assertEqual(pack["date"], "2026-07-03")
            self.assertEqual(pack["issuer"], "杏林製薬")

    def test_sun_document_date_and_row_date_are_distinct(self):
        page = self.render("ludiomil")
        self.assertIn('id="packages-1179008F1022"', page)
        self.assertIn("2026年12月2日の案内時点", page)
        self.assertIn("2026年6月3日", page)
        self.assertEqual(page.count("<li>"), 2)
        for key, code, name in (("1179008F1022", "047211537", "錠10mg"),
                                ("1179008F2029", "047211568", "錠25mg")):
            pack, = list_packages(key)
            self.assertEqual((pack["code"], pack["issuer"], pack["date"]), (code, "サンファーマ", "2026-12-02"))
            section = self.render("ludiomil", key)
            self.assertEqual(section.count("<li>"), 1)
            for text in (name, "PTP100錠", "限定出荷（他社品の影響）", "出荷量通常", "解除見込み未定"):
                self.assertIn(text, section)

    def test_old_500g_coverage_is_form_specific(self):
        page = self.render("levotomin")
        self.assertIn('id="levotomin-500g"', page)
        self.assertEqual(page.count("<li>"), 2)
        self.assertEqual(page.count('data-dsn-event="official-source-open"'), 2)
        self.assertNotIn("filedownloader", page)
        powder = self.render("levotomin", "1172014B1033")
        for text in ("P20017", "在庫消尽予定", "実際の販売終了日は未確認"):
            self.assertIn(text, powder)
        self.assertNotIn("顆粒", powder)
        granule = self.render("levotomin", "1172014D1077")
        self.assertIn("出荷状況は未確認", granule)
        self.assertNotIn("P20017", granule)
        self.assertEqual(self.render("levotomin", "1172014B2048"), "")
        self.assertEqual(list_packages("1172014D1077"), [])
        self.assertEqual(list_packages("1172014B1033"), [])

    def test_missing_ambiguous_or_mismatched_identity_is_not_evidence(self):
        for slug, key in (("ludiomil", "1179008F2029"), ("pentasa", "2399009F1149"),
                          ("levotomin", "1172014B1033")):
            with self.subTest(slug=slug):
                row = self.rows[key]
                for rows in ([], [row, row], [dict(row, 販売メーカー="")], [dict(row, 規格="2g")]):
                    self.assertEqual(reviewed_sections(self.products[slug], rows), "")
                self.assertEqual(reviewed_sections(dict(self.products[slug], label="別品目"), [row]), "")

    def test_unique_package_and_code_required(self):
        box = {"jan": "4987060007902", "package": "50個"}
        pack = {"label": "50個（SP10個×5）", "seller": "杏林製薬"}
        def matched(label, code="060007902", seller="杏林製薬"):
            return box_matches("2399715J1020", dict(box, package=label), seller, code, pack)
        self.assertTrue(matched("50個"))
        self.assertFalse(matched("100個"))
        self.assertFalse(matched("50個", "060007919"))
        self.assertFalse(matched("50個", seller="別会社"))
        ambiguous = {"jan": "4987060008190", "package": "100包"}
        for p in list_packages("2399009D2020"):
            ok = box_matches("2399009D2020", ambiguous, "杏林製薬", p["code"], dict(p, seller="杏林製薬"))
            self.assertEqual(ok, p["code"] == "060008190")

    def test_old_package_references_never_determine_supply(self):
        for key, code in [("1172014B1033", "128002641"), ("1172014D1077", "128301263"),
                          ("2149040F1301", "155221091"), ("2149040F4300", "155224115")]:
            packs = []
            supplement_comparison(key, packs, [])
            (actual, pack), = packs
            self.assertEqual(actual, code)
            self.assertTrue(pack["referenceOnly"])
            self.assertIn("未確認", pack["note"])
            self.assertFalse(pack["status"] or pack["shipmentStopped"] or pack["plans"])
            pending = []
            supplement_comparison(key, pending, [{"target": {"packages": [{"unified_product_code": code}]}}])
            self.assertEqual(pending, [])
        for key in ("2149040F5056", "2149040F8055", "1172014B2048"):
            packs = []
            supplement_comparison(key, packs, [])
            self.assertEqual(packs, [])

    def test_item_context_requires_the_reviewed_pack_and_document(self):
        documents = {n["id"]: n for n in json.loads((ROOT / "manufacturer_notices.json").read_bytes())["notices"]}
        notice = documents["tanabe-levotomin-p20615-202607"]
        key, code, label = "1172014F2120", "128012312", "バラ1,000錠（ボトル）"
        self.assertEqual(item_context(key, notice, code, label, False)["date"], "2026-12-21")
        for change in ({"sha256": "1"*64}, {"announced_at": "2027-01"}, {"id": "new-notice"}):
            self.assertIsNone(item_context(key, dict(notice, **change), code, label, False))
        self.assertIsNone(item_context(key, notice, code, "PTP1,000錠（10錠×100）", False))
        self.assertIsNone(item_context(key, notice, "128012305", label, False))
        self.assertIsNone(item_context("1172014F3070", notice, code, label, False))
        sawai = documents["sawai-rosuvastatin-4613-ptp140-202305"]
        for ref in sawai["targets"][0]["reference_packages"]:
            args = ("2189017F1154", sawai, ref["unified_product_code"], ref["package"])
            self.assertEqual(item_context(*args, True)["date"], "2026-12-08")
            self.assertIsNone(item_context(*args, False))
        self.assertIsNone(item_context("2189017F1154", sawai, "080359173", "PTP140錠", True))
