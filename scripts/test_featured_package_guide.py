"""JANの完全照合・変更判定・原文の再確認待ちを検証する。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from featured_package_guide import applicable_packages, box_matches, match_jans, add_insert_reference, read_boxes


ROW = {"YJコード": "1172014F1027", "製造メーカー": "共和薬品工業", "販売メーカー": "共和薬品工業"}
ITEM = {"name": "ヒルナミン錠(5mg)", "maker": "共和薬品工業", "seller": "共和薬品工業", "spec": "5mg1錠"}


def record(day, state, *, pack="PTP100錠", code="058682036", timing="2027年1月頃"):
    supply = {"status": state, "status_text": {"limited": "限定出荷", "stopped": "出荷停止"}[state],
              "plans": [{"event": "shipment_resumption", "timing": timing}]}
    return {
        "notice": {"id": "notice", "title": "供給のご案内", "url": "https://example.test/notice",
                   "maker": "共和薬品工業", "announced_at": day, "event_type": state, "collection_mode": "manual"},
        "target": {"maker": "共和薬品工業", "scope": "package",
                   "packages": [{"package": pack, "unified_product_code": code, "supply": supply}]},
        "source_changed": False,
    }


class FeaturedPackageGuideTests(unittest.TestCase):
    def test_read_boxes_checks_current_format_and_file_identity(self):
        key = ROW["YJコード"]
        box = {"jan": "4987058682036", "package": "PTP100錠"}
        envelope = dict(box, source="https://kyokyu-navi.jp/", version="配信形式1（索引検査日）", checked="2026-12-28")
        entry = dict(ITEM, boxes=[envelope])
        with TemporaryDirectory() as temp:
            site = Path(temp)
            directory = site / "barcode-index"
            directory.mkdir()

            def write(record, schema=1):
                raw = json.dumps({key: record}).encode()
                name = f"yj-00-{hashlib.sha256(raw).hexdigest()}.json"
                (directory / name).write_bytes(raw)
                manifest = {"schema": schema, "items": {"00": name}}
                (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                return directory / name

            valid = write(entry)
            self.assertEqual(read_boxes(site, [key]), {key: dict(ITEM, boxes=[box])})
            valid.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                read_boxes(site, [key])
            for record, schema in [(entry, 2), (dict(entry, extra="private"), 1),
                                   (dict(entry, boxes=[dict(envelope, extra="private")]), 1),
                                   (dict(entry, boxes=[dict(envelope, source="https://example.invalid/")]), 1),
                                   (dict(entry, boxes=[dict(envelope, version="private")]), 1),
                                   (dict(entry, boxes=[dict(envelope, checked="2026-02-30")]), 1)]:
                write(record, schema)
                with self.assertRaises(ValueError):
                    read_boxes(site, [key])

    def test_history_requires_a_matching_box_and_code(self):
        for yj, jan, label, source, wrong in (
            ("2646730Q1026", "4987158143215", "10g×10瓶", "10g×10本", "10g×50瓶"),
            ("2149023F1030", "4987128650286", "PTP100錠", "PTP100錠（10錠×10）", "PTP500錠"),
            ("2149023F2037", "4987128650293", "PTP100錠", "PTP100錠（10錠×10）", "PTP700錠"),
            ("2149023F3033", "4987128650347", "PTP100錠", "PTP100錠（10錠×10）", "バラ600錠"),
            ("2149023F4030", "4987128650385", "PTP100錠", "PTP100錠（10錠×10）", "バラ100錠"),
        ):
            with self.subTest(yj=yj):
                box = dict(jan=jan, package=label)
                pack = dict(label=source, seller="")
                self.assertTrue(box_matches(yj, box, "", jan[4:], pack))
                self.assertFalse(box_matches(yj, box, "", "000000000", pack))
                self.assertFalse(box_matches(yj, dict(box, package=wrong), "", jan[4:], pack))
                self.assertFalse(box_matches("6250047F1022", box, "", jan[4:], pack))

    def test_invega_archived_insert_is_not_a_stop_plan(self):
        for key, strength, jan in [
            ("1179053G1023", "3mg", "4987672105751"), ("1179053G2020", "6mg", "4987672105775"),
            ("1179053G3026", "9mg", "4987672105799"),
        ]:
            item = dict(name="インヴェガ錠" + strength, spec=strength + "1錠",
                        maker="ヤンセンファーマ", seller="ヤンセンファーマ")
            box = dict(jan=jan, package="PTP1000錠")
            entries = []
            add_insert_reference(key, item, [], entries, dict(item, boxes=[box]))
            code, pack = entries[0]
            self.assertTrue(pack["referenceOnly"])
            self.assertEqual(pack["date"], "2017-11")
            self.assertEqual(pack["sourceKind"], "archived-insert")
            self.assertFalse(pack["shipmentStopped"] or pack["status"] or pack["plans"] or pack["change"])
            self.assertIn("2013年11月", pack["note"])
            self.assertIn("2017年11月", pack["note"])
            self.assertIn("未確認", pack["note"])
            self.assertEqual(match_jans(key, item, entries, dict(item, boxes=[box])), {jan: 0})
            self.assertEqual(code, jan[4:])

    def test_insert_reference_never_overrides_a_notice_or_an_uncertain_identity(self):
        key = "1179053G1023"
        item = dict(name="インヴェガ錠3mg", spec="3mg1錠", maker="ヤンセンファーマ", seller="ヤンセンファーマ")
        box = dict(jan="4987672105751", package="PTP1000錠")
        index = dict(item, boxes=[box])
        for wrong in [dict(item, name="インヴェガ錠6mg"), dict(item, spec="6mg1錠"),
                      dict(item, seller="別会社"), dict(item, maker="別会社")]:
            entries = []
            add_insert_reference(key, wrong, [], entries, dict(wrong, boxes=[box]))
            self.assertFalse(entries)
        for candidate in [None, dict(index, seller="別会社"), dict(item, boxes=[box, box]),
                          dict(item, boxes=[dict(box, jan="4987672105775")]),
                          dict(item, boxes=[dict(box, package="PTP100錠")])]:
            entries = []
            add_insert_reference(key, item, [], entries, candidate)
            self.assertFalse(entries)
        for pack in ["PTP1000錠", {"package": "別表記", "unified_product_code": "672-10575-1"}]:
            entries = []
            add_insert_reference(key, item, [{"target": {"packages": [pack]}, "source_changed": True}],
                                 entries, index)
            self.assertFalse(entries)

    def test_one_box_only_and_unchanged_resumption_not_reported_as_change(self):
        previous = record("2026-11-25", "limited")
        previous["notice"]["url"] = "https://example.test/november"
        now = record("2026-12-01", "stopped")
        other = record("2026-12-01", "limited", pack="PTP1000錠", code="058682111")
        entries = applicable_packages(ROW, [other, previous, now], None)
        by_label = {p["label"]: p for _, p in entries}
        self.assertEqual(by_label["PTP100錠"]["change"], "限定出荷 → 出荷停止")
        self.assertEqual(by_label["PTP100錠"]["previous"], {
            "url": "https://example.test/november", "date": "2026-11-25",
        })
        self.assertEqual(by_label["PTP100錠"]["url"], now["notice"]["url"])
        self.assertTrue(by_label["PTP100錠"]["shipmentStopped"])
        self.assertFalse(by_label["PTP1000錠"]["shipmentStopped"])
        self.assertNotIn("previous", by_label["PTP1000錠"])
        self.assertEqual(by_label["PTP1000錠"]["change"], "")
        self.assertEqual(by_label["PTP100錠"]["plans"], [{"label": "出荷再開予定", "timing": "2027年1月頃"}])
        self.assertEqual(entries, applicable_packages(ROW, [now, other, previous], None))

    def test_invalidated_or_overlapping_latest_notice_does_not_revive_prior_claim(self):
        earlier = record("2026-11-25", "limited")
        changed = record("2026-12-01", "stopped")
        changed["source_changed"] = True
        self.assertEqual(applicable_packages(ROW, [earlier, changed], None), [])
        newer = record("2026-12-01", "stopped")
        newer["notice"]["collection_mode"] = "monitored"
        self.assertEqual(applicable_packages(ROW, [earlier, newer], None), [])
        overlap = record("2026-12", "limited")
        self.assertEqual(applicable_packages(ROW, [earlier, overlap, record("2026-12-01", "stopped")], None), [])

    def test_end_of_sales_and_an_announced_future_stop_are_not_a_current_shipment_stop(self):
        ended = record("2026-12-01", "stopped")
        ended["notice"]["event_type"] = "discontinued"
        planned = record("2026-12-01", "limited")
        planned["target"]["packages"][0]["supply"] = {
            "status": "unconfirmed", "plans": [{"event": "stock_depletion", "timing": "2027年1月頃"}],
        }
        for example in (ended, planned):
            packages = applicable_packages(ROW, [example], None)
            self.assertEqual(len(packages), 1)
            self.assertFalse(packages[0][1]["shipmentStopped"])

    def test_summary_is_limited_to_reviewed_notice_and_packaging(self):
        earlier = record("2026-10", "limited")
        earlier["notice"]["summary"] = "この包装の出荷量に関する予定"
        earlier["target"]["packages"][0]["supply"]["include_notice_summary"] = True
        box = deepcopy(earlier["target"]["packages"][0])
        box.update(package="PTP1000錠", unified_product_code="058682111")
        del box["supply"]["include_notice_summary"]
        earlier["target"]["packages"].append(box)
        packages = dict(applicable_packages(ROW, [earlier], None))
        self.assertEqual(packages["058682036"]["summary"], earlier["notice"]["summary"])
        self.assertNotIn("summary", packages["058682111"])
        latest = record("2026-12", "limited")
        self.assertNotIn("summary", dict(applicable_packages(ROW, [earlier, latest], None))["058682036"])

    def test_later_unscoped_notice_does_not_claim_a_box(self):
        earlier = record("2026-11-25", "limited")
        broad = record("2026-12-01", "stopped")
        broad["target"].update(scope="product", packages=[])
        self.assertEqual(applicable_packages(ROW, [earlier, broad], None), [])

    def test_sales_history_and_continuation_never_share_a_status(self):
        end = record("2023-05", "stopped", pack="PTP140錠", code="080132776")
        end["notice"]["event_type"] = "discontinued"
        end["target"]["packages"][0]["supply"] = {
            "status": "stopped", "status_text": "販売中止・在庫消尽済み",
            "sales_end_confirmed": True, "plans": [],
        }
        end["target"]["reference_packages"] = [
            {"package": "PTP100錠", "unified_product_code": "080132714",
             "note": "当時は販売継続。現在の出荷は未確認。"}]
        broad = record("2026-12", "limited")
        broad["target"].update(scope="product", packages=[])
        packs = dict(applicable_packages(ROW, [broad, end], None))
        self.assertIn("販売中止", packs["080132776"]["status"])
        self.assertTrue(packs["080132714"]["referenceOnly"])
        self.assertEqual(packs["080132714"]["status"], "")
        self.assertIn("未確認", packs["080132714"]["note"])
        self.assertFalse(any(p["shipmentStopped"] for p in packs.values()))
        end["source_changed"] = True
        self.assertEqual(applicable_packages(ROW, [broad, end], None), [])

    def test_transfer_and_newer_supply_of_same_box(self):
        old = record("2025-05", "limited", code="123874830")
        new = record("2025-12", "limited", code="376784528")
        new["target"]["packages"][0]["supply"] = {
            "status": "unconfirmed", "reference_only": True, "plans": [],
            "note": "販売元変更。現在の出荷状況は未確認。"}
        entries = applicable_packages(ROW, [old, new], None)
        boxes = dict(ITEM, boxes=[{"jan": "4987376784528", "package": "PTP100錠"}])
        i = match_jans("2149117F1114", ITEM, entries, boxes)["4987376784528"]
        self.assertEqual(entries[i][0], "376784528")
        self.assertTrue(entries[i][1]["referenceOnly"])
        self.assertEqual(entries[i][1]["change"], "")
        after = record("2026-12", "stopped", code="376784528")
        replaced = dict(applicable_packages(ROW, [old, new, after], None))["376784528"]
        self.assertTrue(replaced["shipmentStopped"])
        self.assertNotIn("referenceOnly", replaced)
        self.assertEqual(replaced["change"], "")

    def test_manufacturer_and_seller_must_match(self):
        mismatch = record("2026-12-01", "stopped")
        mismatch["target"]["maker"] = "別会社"
        self.assertEqual(applicable_packages(ROW, [mismatch], None), [])
        route = record("2026-12-01", "limited")
        route["target"].update(scope="seller_route_and_package", seller="別販売元")
        self.assertEqual(applicable_packages(ROW, [route], None), [])

    def test_source_issuer_is_the_verified_document_issuer(self):
        prior = record("2026-11", "limited")
        prior["notice"]["source_issuer"] = "製造販売元・販売元"
        current = record("2026-12", "stopped")
        current["notice"].update(source_issuer="製造販売元・販売元", source_kind="rolling-list")
        package = applicable_packages(ROW, [prior, current], None)[0][1]
        self.assertEqual(package["sourceIssuer"], "製造販売元・販売元")
        self.assertEqual(package["sourceKind"], "rolling-list")
        self.assertEqual(package["previous"]["sourceIssuer"], "製造販売元・販売元")
        self.assertNotIn("sourceKind", package["previous"])
        prior["notice"]["source_issuer"] = "別の発行元"
        self.assertNotIn("previous", applicable_packages(ROW, [prior, current], None)[0][1])
        current["notice"].pop("source_issuer")
        self.assertNotIn("sourceIssuer", applicable_packages(ROW, [current], None)[0][1])

    def test_previous_source_requires_the_same_verified_issuer_and_sales_route(self):
        current = record("2026-12", "stopped")
        for variation in ("issuer", "route", "source_changed", "same_status"):
            with self.subTest(variation=variation):
                earlier = record("2026-10", "limited")
                if variation == "issuer":
                    earlier["notice"]["maker"] = "別の発行元"
                elif variation == "route":
                    earlier["target"]["seller"] = ROW["販売メーカー"]
                elif variation == "source_changed":
                    earlier["source_changed"] = True
                else:
                    earlier = record("2026-10", "stopped")
                for _, package in applicable_packages(ROW, [earlier, current], None):
                    self.assertNotIn("previous", package)
                    self.assertEqual(package["change"], "")

    def test_only_existing_exact_jan_identity_and_pack(self):
        pack = {"label": "PTP100錠", "seller": ""}
        entries = [("058682036", pack)]
        boxes = [{"jan": "4987058682036", "package": "PTP100錠"}, {"jan": "4987058682111", "package": "PTP1000錠"}]
        index = dict(ITEM, boxes=boxes)
        select = lambda input_: match_jans(ROW["YJコード"], ITEM, entries, input_)
        self.assertEqual(select(index), {"4987058682036": 0})
        self.assertEqual(select(dict(index, maker="別製造元")), {})
        self.assertEqual(select(dict(index, boxes=[dict(boxes[0], jan="4987058682037")])), {})
        self.assertEqual(select(dict(index, boxes=[dict(boxes[0], package="PTP1000錠")])), {})
        self.assertEqual(select(dict(index, boxes=[dict(boxes[1], package="PTP100錠")])), {})
        self.assertEqual(match_jans(ROW["YJコード"], ITEM, entries + entries, index), {})

    def test_same_label_cannot_confirm_a_missing_or_superseded_product_code(self):
        box = {"jan": "4987058682036", "package": "PTP100錠"}
        for code in ("", "058682111"):
            with self.subTest(code=code):
                self.assertFalse(box_matches(ROW["YJコード"], box, ROW["販売メーカー"],
                                             code, {"label": box["package"], "seller": ""}))
        old = record("2026-11-25", "limited")
        newer = record("2026-12-01", "stopped", code="")
        packages = applicable_packages(ROW, [newer, old], None)
        self.assertEqual(match_jans(ROW["YJコード"], ITEM, packages, dict(ITEM, boxes=[box])), {})

    def test_combined_distributors_require_explicit_route_on_box(self):
        pack = {"label": "PTP100錠", "seller": "日医工"}
        box = {"jan": "4987376908306", "package": "PTP100錠（日医工取扱分）"}
        self.assertTrue(box_matches("2149117F1041", box, "エルメッド・日医工", "376908306", pack))
        self.assertFalse(box_matches("2149117F1041", dict(box, package="PTP100錠"),
                                     "エルメッド・日医工", "376908306", pack))
        self.assertFalse(box_matches("2149117F1041", dict(box, package="PTP100錠（エルメッド取扱分）"),
                                     "エルメッド・日医工", "376908306", pack))

    def test_280g_cream_and_ten_vials_need_package_identity_and_matching_code(self):
        pack = {"label": "280g［56gチューブ×5］", "seller": ""}
        box = {"jan": "4987028209812", "package": "56g×5本"}
        self.assertTrue(box_matches("2649805M1026", box, "エーザイ", "028209812", pack))
        self.assertFalse(box_matches("2649805M1026", dict(box, package="280g"), "エーザイ", "028209812", pack))
        self.assertFalse(box_matches("2649805M1026", box, "エーザイ", "", pack))
        self.assertFalse(box_matches("2649805M1026", box, "エーザイ", "028209829", pack))
        self.assertFalse(box_matches("2454402A3033", {"jan": "4987279115238", "package": "5瓶"},
                                     "", "279115238", {"label": "10バイアル", "seller": ""}))

    def test_missing_or_changed_plan_remains_unknown(self):
        a = record("2026-11-25", "limited", timing="2027年3月頃")
        b = record("2026-12-01", "limited", timing="2027年1月頃")
        self.assertIn("2027年3月頃 → 2027年1月頃", applicable_packages(ROW, [b, a], None)[0][1]["change"])
        missing = deepcopy(b)
        missing["target"]["packages"][0]["supply"] = {"status": "unconfirmed", "plans": []}
        p = applicable_packages(ROW, [a, missing], None)[0][1]
        self.assertEqual((p["status"], p["plans"], p["change"]), ("", [], ""))


if __name__ == "__main__":
    unittest.main()
