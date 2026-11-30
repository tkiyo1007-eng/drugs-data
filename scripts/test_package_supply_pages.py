import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from generate_item_pages import (load_manufacturer_notices, manufacturer_notices_html, page_html,
                                 package_overview_notice, package_supply_html, valid_package_supply)


class PackageSupplyPageTests(unittest.TestCase):
    def test_biperiden_other_package_resumption_does_not_hide_discontinuation(self):
        key = "1162001F1082"
        notices = load_manufacturer_notices(Path(__file__).resolve().parent.parent / "manufacturer_notices.json")
        discontinued = next(n for n in notices if n["id"] == "tanabe-biperiden-tablets-ptp1000-end-p20579")
        resumed = next(n for n in notices if n["id"] == "tanabe-biperiden-tablets-resumed-p20580")
        end_match = {"notice": discontinued, "target": discontinued["targets"][0], "source_changed": False}
        restart_match = {"notice": resumed, "target": resumed["targets"][0], "source_changed": False}
        self.assertIs(package_overview_notice(key, [end_match, restart_match], {"items": []}), end_match)
        same_package = dict(restart_match, target=end_match["target"])
        self.assertIsNone(package_overview_notice(key, [end_match, same_package], {"items": []}))

    def row(self):
        return {"商品名": "テスト錠5mg", "YJコード": "1172014F1027", "製造メーカー": "共和薬品工業"}

    def supply(self):
        return {"status": "limited", "status_text": "限定出荷（その他）",
                "plans": [{"event": "stock_depletion", "timing": "2026年10月"},
                          {"event": "shipment_resumption", "timing": "2027年3月頃"}]}

    def notice(self):
        return {"id": "fixture-package", "maker": "共和薬品工業", "title": "包装別の案内",
                "url": "https://www.amel-di.com/medical/di/download/news?nid=69975",
                "announced_at": "2026-09", "verified_at": "2026-10-18", "sha256": "a" * 64,
                "reason": "資料に記載の理由", "alternatives": [], "cautions": [],
                "targets": [{"product_name": "テスト錠5mg", "yj_code": "1172014F1027",
                             "scope": "package", "packages": [
                                 {"package": "PTP100錠", "supply": self.supply()},
                                 {"package": "PTP1000錠"}]}]}

    def test_missing_optional_supply_keeps_legacy_output(self):
        self.assertEqual("", package_supply_html({"packages": [{"package": "100錠"}]}))

    def test_terbinafine_allocation_needs_the_confirmed_sales_route(self):
        key = "6290005F1130"
        notices = load_manufacturer_notices(Path(__file__).resolve().parent.parent / "manufacturer_notices.json")
        notice = next(n for n in notices if n["id"] == "sandoz-terbinafine125-limited-202611")
        target = notice["targets"][0]
        match = {"notice": notice, "target": target, "source_changed": False}
        self.assertIs(package_overview_notice(key, [match], {"items": []}), match)
        for scope, seller in [("package", ""), ("seller_route_and_package", "第一三共エスファ")]:
            with self.subTest(scope=scope, seller=seller):
                other = dict(match, target=dict(target, scope=scope, seller=seller))
                self.assertIsNone(package_overview_notice(key, [other], {"items": []}))

    def test_per_package_unknown_is_not_inherited_from_known_neighbor(self):
        output = package_supply_html(self.notice()["targets"][0])
        self.assertEqual(1, output.count("限定出荷（その他）"))
        self.assertEqual(1, output.count("案内時点の出荷対応：</strong>未確認"))
        self.assertIn("掲載のない包装", output)

    def test_elapsed_plan_remains_plan_not_completed_status(self):
        target = self.notice()["targets"][0]
        target["packages"][0]["supply"]["plans"][0]["timing"] = "2000年1月"
        output = package_supply_html(target)
        self.assertIn("在庫消尽予定：2000年1月", output)
        self.assertIn("出荷再開予定：2027年3月頃", output)
        self.assertIn("案内時点の出荷対応", output)
        self.assertIn("限定出荷（その他）", output)
        self.assertNotIn("供給停止", output)

    def test_empty_plans_without_note_remain_unknown(self):
        target = {"packages": [{"package": "PTP100錠", "supply": {
            "status": "limited", "status_text": "限定出荷", "plans": []}}]}
        output = package_supply_html(target)
        self.assertIn("この包装の予定情報は未確認です。", output)
        self.assertIn("限定出荷", output)

    def test_note_without_structured_plan_is_escaped_without_unknown_fallback(self):
        target = {"packages": [{"package": "PTP100錠", "supply": {
            "status": "unconfirmed", "plans": [],
            "note": "<script>alert(1)</script> 来月に出荷停止予定"}}]}
        output = package_supply_html(target)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; 来月に出荷停止予定", output)
        self.assertNotIn("<script>", output)
        self.assertNotIn("この包装の予定情報は未確認です。", output)
        note = "案内の補足：</strong>&lt;script&gt;alert(1)&lt;/script&gt; 来月に出荷停止予定"
        status = "案内時点の出荷対応：</strong>未確認"
        self.assertLess(output.index(note), output.index(status))

    def test_zictor_future_stop_note_is_not_labeled_unknown(self):
        path = Path(__file__).resolve().parent.parent / "manufacturer_notices.json"
        notices = json.loads(path.read_text(encoding="utf-8"))["notices"]
        notice = next(n for n in notices if n["id"] == "hisamitsu-zictor-fourth-202610")
        target, = notice["targets"]
        output = package_supply_html(target)
        self.assertIn("2026年11月下旬より当面の間、1枚包装の出荷を停止予定", output)
        self.assertIn("7枚包装は限定出荷継続", output)
        self.assertIn("第四報時点：限定出荷", output)
        self.assertNotIn("この包装の予定情報は未確認です。", output)

    def test_fields_are_escaped(self):
        target = self.notice()["targets"][0]
        p = target["packages"][0]
        p["package"] = "<img src=x>"
        p["supply"]["status_text"] = "<script>alert(1)</script>"
        p["supply"]["plans"][0]["timing"] = "<iframe>"
        p["supply"]["note"] = "<svg onload=x>"
        output = package_supply_html(target)
        for tag in ["<img", "<script", "<iframe", "<svg"]:
            self.assertNotIn(tag, output)
        self.assertIn("&lt;img", output)

    def test_invalid_optional_field_stops_generation(self):
        invalids = [None, [], {}, {"status": [], "plans": []},
                    {"status": "unconfirmed", "status_text": "通常出荷", "plans": []},
                    {"status": "normal", "status_text": "", "plans": []},
                    {"status": "limited", "status_text": "限定出荷", "plans": [{"event": ["stock_depletion"], "timing": "明日"}]},
                    {"status": "limited", "status_text": "限定出荷", "plans": [{"event": "other", "timing": "明日"}]},
                    {"status": "limited", "status_text": "限定出荷", "plans": [], "note": " "}]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manufacturer_notices.json"
            for bad in invalids:
                with self.subTest(bad=bad):
                    self.assertFalse(valid_package_supply(bad))
                    notice = self.notice()
                    notice["targets"][0]["packages"][0]["supply"] = bad
                    path.write_text(json.dumps({"schema_version": 1, "notices": [notice]}))
                    with self.assertRaises(ValueError):
                        load_manufacturer_notices(path)

    def test_explicit_unknown_and_unknown_future_fields_remain_compatible(self):
        self.assertTrue(valid_package_supply({"status": "unconfirmed", "plans": [], "future_field": 1}))
        self.assertTrue(valid_package_supply(self.supply()))

    def test_changed_source_and_wrong_identity_do_not_show_package_states(self):
        notice = self.notice()
        changed = {"items": [{"url": notice["url"], "sha256": "b" * 64}]}
        output = manufacturer_notices_html(self.row(), [notice], bulletins=changed)
        self.assertNotIn('class="package-supply"', output)
        self.assertIn("再確認待ち", output)
        for key, value in [("商品名", "他の錠"), ("製造メーカー", "他社"), ("YJコード", "1172014F2023")]:
            row = self.row(); row[key] = value
            self.assertEqual("", manufacturer_notices_html(row, [notice]))

    def test_document_date_and_verification_date_remain_separate(self):
        output = manufacturer_notices_html(self.row(), [self.notice()])
        self.assertIn("2026-09", output)
        self.assertIn("2026-10-18", output)
        self.assertIn("メーカー公式案内の原文を確認", output)
        self.assertIn("厚生労働省の現在の供給区分と分けて", output)

    def test_discontinuation_heading_shows_scope_and_packaging(self):
        notice = self.notice()
        notice.update(event_type="discontinued", title="販売中止予定のお知らせ")
        target = notice["targets"][0]
        for scope, expected in (
            ("package", "一部包装（PTP100錠／PTP1000錠）"),
            ("seller_route_and_package", "テスト販売元の取扱分・一部包装（PTP100錠／PTP1000錠）"),
            ("seller_route", "テスト販売元の取扱分"),
            ("product", "対象品目全体"),
        ):
            with self.subTest(scope=scope):
                target["scope"] = scope
                target["seller"] = "テスト販売元" if scope.startswith("seller_route") else ""
                output = manufacturer_notices_html(self.row(), [notice], bulletins={"items": []})
                self.assertIn(f'<h3>販売中止予定のお知らせ<span class="notice-heading-scope">{expected}</span></h3>', output)
        output = manufacturer_notices_html(self.row(), [notice], bulletins=None)
        self.assertNotIn('class="notice-heading-scope"', output)

    def test_supply_and_dated_original_precede_secondary_tools(self):
        notice = self.notice()
        notice["event_type"] = "restricted"
        row = dict(self.row(), 供給状況="⑤供給停止", 理由="１．需要増")
        output = page_html(row, row["YJコード"], "stopped", "2026-11-23", [], set(),
                           dataset_date="2026-11-23",
                           version_metadata={"version": "202611230930", "mhlw_excel_date": "2026-11-20"},
                           manufacturer_notices=[notice], manufacturer_bulletins={"items": []})
        markers = ("厚労省基準日", "公表理由", 'id="manufacturerNoticesTitle"',
                   "メーカー説明の理由", 'class="package-supply"', "メーカー公式案内の原文を確認",
                   'id="watchButton"', 'id="itemSearchForm"')
        body = output.split("<main>", 1)[1]
        for marker in markers:
            self.assertIn(marker, body[:body.index("</main>")])
        order = [body.index(marker) for marker in markers]
        self.assertEqual(sorted(order), order)


if __name__ == "__main__":
    unittest.main()
