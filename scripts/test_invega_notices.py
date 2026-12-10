import unittest
from copy import deepcopy
from pathlib import Path

from generate_item_pages import load_manufacturer_notices
from invega_notices import (
    INVEGA_STRENGTHS, invega_history_html, matching_invega_targets, reviewed_invega,
)


class InvegaNoticesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        notices = load_manufacturer_notices(Path(__file__).resolve().parents[1] / "manufacturer_notices.json")
        cls.baseline = next(n for n in notices if n["id"] == "janssen-invega-temporary-stop-202612")

    def row(self, index=0):
        target = self.baseline["targets"][index]
        return {"YJコード": target["yj_code"], "商品名": target["product_name"], "製造メーカー": target["maker"]}

    def followup(self, index=0, day="2027-01-20"):
        notice = deepcopy(self.baseline)
        notice.update(id="followup-" + day, announced_at=day, verified_at="2027-01-21",
                      title="出荷に関する案内", url="https://example.org/update-" + day + ".pdf")
        target = notice["targets"][index]
        notice["targets"] = [target]
        target["packages"][0]["supply"] = {"status": "unconfirmed", "plans": []}
        return notice

    def test_published_notice_is_baseline_and_keeps_month_precision_and_source(self):
        self.assertEqual([t["yj_code"] for t in matching_invega_targets(self.baseline)], list(INVEGA_STRENGTHS))
        for i, timing in enumerate(["2027年1月頃", "2027年1月頃", "2027年3月頃"]):
            with self.subTest(i=i):
                history = reviewed_invega(self.row(i), [self.baseline])
                self.assertEqual(history.entries, (history.current,))
                self.assertEqual(history.current.date, "2026-12")
                self.assertEqual(history.current.stock_depletion, timing)
                self.assertIn("約8か月", history.current.shipment_resumption)
                self.assertEqual(history.current.status, "")
                self.assertEqual(history.current.changes, ())
                html = invega_history_html(history)
                self.assertIn("初回案内", html)
                self.assertIn('datetime="2026-12">2026年12月</time>', html)
                self.assertNotIn("前回からの変更", html)
                self.assertNotIn("2026年12月1日", html)
                self.assertIn(self.baseline["url"].replace("&", "&amp;"), html)

    def test_partial_notice_only_changes_target_strength_and_compares_explicit_new_values(self):
        later = self.followup(1)
        supply = later["targets"][0]["packages"][0]["supply"]
        supply.update(status="limited", status_text="限定出荷", plans=[
            {"event": "stock_depletion", "timing": "2027年2月中旬"},
            {"event": "shipment_resumption", "timing": "日程調整中"},
        ])
        for i in (0, 2):
            self.assertEqual(reviewed_invega(self.row(i), [later, self.baseline]).current.notice, self.baseline)
        history = reviewed_invega(self.row(1), [later, self.baseline])
        self.assertEqual([entry.date for entry in history.entries], ["2026-12", "2027-01-20"])
        self.assertEqual(history.current.status, "限定出荷")
        self.assertEqual(len(history.current.changes), 3)
        self.assertIn("在庫消尽見込み：2027年1月頃 → 2027年2月中旬", history.current.changes)
        self.assertIn("出荷対応：限定出荷（今回明記）", history.current.changes)
        self.assertIn("日程調整中", history.current.changes[1])

    def test_product_wide_notice_updates_all_confirmed_targets_without_carrying_forward_forecasts(self):
        later = self.followup()
        later["event_type"] = "resumed"
        later["targets"] = [dict(t, scope="product", packages=[]) for t in self.baseline["targets"]]
        for i in range(3):
            history = reviewed_invega(self.row(i), [self.baseline, later])
            self.assertEqual(history.current.status, "出荷再開")
            self.assertEqual((history.current.stock_depletion, history.current.shipment_resumption), ("", ""))
            self.assertEqual(history.entries[0].stock_depletion, self.baseline["targets"][i]["packages"][0]
                             ["supply"]["plans"][0]["timing"])
            self.assertIn("出荷対応：出荷再開（今回明記）", history.current.changes)
            self.assertIn("在庫消尽見込み：今回の案内に記載なし", history.current.changes[0])

    def test_explicit_package_and_reviewed_product_identity_are_required(self):
        for field, other_value in [("scope", "seller_route_and_package"), ("yj_code", "1179053G2020"),
                                   ("maker", "別会社"), ("product_name", "別名"),
                                   ("packages", [{"package": "PTP1000錠"}])]:
            notice = self.followup()
            notice["targets"][0][field] = other_value
            with self.subTest(field=field):
                self.assertEqual(matching_invega_targets(notice), ())
                self.assertFalse(reviewed_invega(self.row(), [notice]).entries)
        for record in [dict(self.baseline, maker="他のメーカー"), dict(self.baseline, event_type="recall")]:
            self.assertFalse(matching_invega_targets(record))
        bad_row = dict(self.row(), 製造メーカー="別会社")
        self.assertFalse(reviewed_invega(bad_row, [self.baseline]).entries)
        self.assertEqual(invega_history_html(reviewed_invega(self.row(), [])), "")

    def test_stale_latest_document_including_failed_checksum_is_not_shown_as_current(self):
        later = self.followup()
        for bulletins in (
            {"items": [{"url": later["url"], "sha256": "0" * 64}]},
            {"items": [{"url": later["url"], "review_status": "needs_review",
                        "review_reason": "原典hashの今回確認が未完了。前回内容は保持"}]},
        ):
            history = reviewed_invega(self.row(), [self.baseline, later], bulletins)
            self.assertIsNone(history.current)
            self.assertIn("再確認", history.review_note)
            self.assertEqual(history.entries[-1].changes, ())
        stale = dict(later, observed_source_sha256="f" * 64)
        self.assertIsNone(reviewed_invega(self.row(), [self.baseline, stale]).current)

    def test_month_only_and_same_day_documents_do_not_get_ordered_by_verification_or_input(self):
        same_month = self.followup(day="2026-12-09")
        for left, right in [(self.baseline, same_month), (same_month, dict(same_month, id="other"))]:
            for notices in [[left, right], [right, left]]:
                history = reviewed_invega(self.row(), notices)
                self.assertIsNone(history.current)
                self.assertIn("前後を特定できません", history.review_note)
                self.assertTrue(all(not entry.changes for entry in history.entries))
        later = self.followup()
        history = reviewed_invega(self.row(), [self.baseline, later, same_month])
        self.assertEqual(history.current.notice, later)
        self.assertIn("比較はできません", history.current.context)

    def test_dated_notice_after_review_of_month_only_original_supersedes_without_inventing_release_day(self):
        later = self.followup(day="2026-12-15")
        later["targets"][0]["packages"][0]["supply"]["plans"] = [
            {"event": "shipment_resumption", "timing": "2027年5月"}]
        for original in [self.baseline, dict(self.baseline, listed_at="2026-12-07", verified_at="2027-01-01")]:
            history = reviewed_invega(self.row(), [later, original])
            self.assertEqual([entry.date for entry in history.entries], ["2026-12", "2026-12-15"])
            self.assertEqual(history.current.notice, later)
            self.assertEqual(history.current.stock_depletion, "")
            self.assertIn("今回の案内に記載なし（前回は2027年1月頃）", history.current.changes[0])
            self.assertIn("2027年5月", history.current.changes[1])


if __name__ == "__main__":
    unittest.main()
