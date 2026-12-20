"""インヴェガの確認済み原文と、自動収集全体の確認状態を分離する回帰。"""
import copy
import html
import json
import re
import unittest
from pathlib import Path

from generate_item_pages import page_html, supplemental_context


class InvegaConfirmationStatusTests(unittest.TestCase):
    keys = ("1179053G1023", "1179053G2020", "1179053G3026")
    generic = "メーカーの供給案内は原典の再確認待ちです。"
    batch_warning = "最新のメーカー自動収集は全収集元の確認が完了していません：別の収集元"

    @classmethod
    def setUpClass(cls):
        document = json.loads((Path(__file__).resolve().parents[1]
                               / "manufacturer_notices.json").read_text())
        cls.original = next(n for n in document["notices"]
                            if n["id"] == "janssen-invega-temporary-stop-202612")

    def render(self, key=None, *, notices=None, bulletins=None, trusted=False, row_change=None):
        key = key or self.keys[0]
        target = next(t for t in self.original["targets"] if t["yj_code"] == key)
        row = {"YJコード": key, "商品名": target["product_name"], "一般名": "パリペリドン",
               "製造メーカー": self.original["maker"], "販売メーカー": self.original["maker"],
               "供給状況": "②限定出荷（自社の事情）", "出荷量状況": "B．出荷量減少",
               "理由": "３．製造トラブル（製造委託を含む）", "更新日": "2026/12/15"}
        row.update(row_change or {})
        return page_html(
            row, row["YJコード"], "limited", "2026-12-20", [], {row["YJコード"]},
            dataset_date="2026-12-20", supplemental_checked_date="2026-12-19",
            supplemental_trusted=trusted, supplemental_warning="" if trusted else self.batch_warning,
            manufacturer_notices=notices if notices is not None else [copy.deepcopy(self.original)],
            manufacturer_bulletins=bulletins,
            version_metadata={"version": 202612200321, "mhlw_excel_date": "2026-12-18"},
            ingredient_slugs={"パリペリドン": "1179053"})

    def test_three_generated_documents_keep_dated_manual_notice_and_batch_warning_separate(self):
        health = {"checked": "2026-12-19", "sources": [{"ok": True}],
                  "last_attempt": {"checked": "2026-12-20", "status": "partial",
                                   "sources": [{"maker": "別の収集元", "ok": False}]}}
        discrepancy = {"source": {"mhlw_version": 202612200321,
                                 "mhlw_note": "2026年12月20日厚労省データ反映",
                                 "manufacturer_checked_through": "2026-12-19"}}
        context = supplemental_context(health, discrepancy, "2026-12-20")
        self.assertFalse(context["trusted"])
        self.assertIn("別の収集元", context["warning"])
        for key, due, other in ((self.keys[0], "2027年1月頃", "2027年3月頃"),
                                (self.keys[1], "2027年1月頃", "2027年3月頃"),
                                (self.keys[2], "2027年3月頃", "2027年1月頃")):
            with self.subTest(key=key):
                doc = self.render(key, trusted=context["trusted"],
                                  bulletins={"items": [], "document_checks": []})
                self.assertNotIn(self.generic, doc)
                self.assertIn("2026年12月9日に原文を手動確認した内容", doc)
                self.assertIn("メーカー補足データ全体の確認は完了していません", doc)
                self.assertIn(self.batch_warning, doc)
                lead = re.search(r'<section class="stbox" aria-label="メーカーの出荷案内">(.*?)</section>',
                                 doc, re.S)[1]
                self.assertIn(due, lead)
                self.assertNotIn(other, lead)
                for text in ("PTP100錠", "一時停止する予定", "約8か月", "具体的な日程は未定",
                             html.escape(self.original["url"]), "../products/invega.html"):
                    self.assertIn(text, lead)
                self.assertIn("②限定出荷（自社の事情）", doc)
                self.assertIn("B．出荷量減少", doc)
                self.assertIn("2026-12-18", doc)
                self.assertIn("メーカー案内の更新履歴", doc)

    def test_real_source_change_and_source_review_stay_visible(self):
        for changed in ({"observed_source_sha256": "b" * 64},):
            notice = dict(copy.deepcopy(self.original), **changed)
            doc = self.render(notices=[notice], bulletins={"items": []})
            self.assertIn(self.generic, doc)
            self.assertIn("メーカー原文を再確認中", doc)
            self.assertNotIn("に原文を手動確認した内容", doc)
        for item in (
                {"url": self.original["url"], "sha256": "b" * 64},
                {"url": self.original["url"], "review_status": "needs_review",
                 "review_reason": "原典hashの今回確認が未完了。前回内容は保持"}):
            with self.subTest(item=item):
                doc = self.render(bulletins={"items": [item]})
                self.assertIn(self.generic, doc)
                self.assertNotIn("に原文を手動確認した内容", doc)

    def test_missing_confirmation_or_document_check_failure_is_not_overridden(self):
        for verified in ("", "不明", "2027-01-01"):
            with self.subTest(verified=verified):
                notice = dict(copy.deepcopy(self.original), verified_at=verified)
                doc = self.render(notices=[notice], bulletins={"items": []})
                self.assertIn(self.generic, doc)
                self.assertNotIn("に原文を手動確認した内容", doc)
        for check in ({"status": "failed"}, {"status": "ok", "sha256": "b" * 64}):
            with self.subTest(check=check):
                doc = self.render(bulletins={"items": [], "document_checks": [
                    dict(check, url=self.original["url"])]})
                self.assertIn(self.generic, doc)
                self.assertNotIn("に原文を手動確認した内容", doc)
        self.assertIn(self.generic, self.render(bulletins=None))

    def test_later_notice_replaces_forecast_and_pending_later_notice_is_not_hidden(self):
        later = copy.deepcopy(self.original)
        later.update(id="invega-followup-test", announced_at="2026-12-19",
                     verified_at="2026-12-19", url="https://example.com/invega-followup.pdf",
                     event_type="resumed", targets=[copy.deepcopy(self.original["targets"][0])])
        later["targets"][0].update(scope="product", packages=[])
        doc = self.render(notices=[later, self.original], bulletins={"items": []})
        self.assertIn("2026年12月19日に原文を手動確認した内容", doc)
        lead = re.search(r'<section class="stbox" aria-label="メーカーの出荷案内">(.*?)</section>',
                         doc, re.S)[1]
        self.assertIn("出荷再開", lead)
        self.assertNotIn("2027年1月頃", doc.partition("</head>")[0])
        self.assertIn("メーカー案内の更新履歴", doc)
        later["observed_source_sha256"] = "b" * 64
        pending = self.render(notices=[later, self.original], bulletins={"items": []})
        self.assertIn(self.generic, pending)
        self.assertIn("メーカー原文を再確認中", pending)
        self.assertNotIn("に原文を手動確認した内容", pending)

    def test_pending_followup_for_other_pack_is_not_hidden_by_confirmed_100_tablets(self):
        later = copy.deepcopy(self.original)
        later.update(id="invega-large-pack-test", announced_at="2026-12-19",
                     verified_at="2026-12-19", url="https://example.com/invega-large-pack.pdf",
                     targets=[copy.deepcopy(self.original["targets"][0])])
        later["targets"][0]["packages"] = ["PTP1000錠"]
        for case in ("source_changed", "needs_review", "check_failed"):
            with self.subTest(case=case):
                followup = copy.deepcopy(later)
                bulletins = {"items": [], "document_checks": []}
                if case == "source_changed":
                    followup["observed_source_sha256"] = "b" * 64
                elif case == "needs_review":
                    bulletins["items"] = [{"url": later["url"], "review_status": "needs_review",
                                          "review_reason": "原典hashの今回確認が未完了。前回内容は保持"}]
                else:
                    bulletins["document_checks"] = [{"url": later["url"], "status": "failed"}]
                doc = self.render(notices=[self.original, followup], bulletins=bulletins)
                self.assertIn(self.generic, doc)
                self.assertNotIn("に原文を手動確認した内容", doc)
                self.assertIn(html.escape(later["url"]), doc)
                self.assertIn("メーカー案内の更新履歴", doc)

    def test_unrelated_item_retains_warning_and_trusted_render_is_unchanged(self):
        other = copy.deepcopy(self.original)
        other["targets"] = [dict(other["targets"][0], yj_code="1179009G1022",
                                 product_name="別の品目")]
        doc = self.render(notices=[other], bulletins={"items": []},
                          row_change={"YJコード": "1179009G1022", "商品名": "別の品目",
                                      "一般名": "別成分"})
        self.assertIn(self.generic, doc)
        self.assertNotIn("に原文を手動確認した内容", doc)
        trusted = self.render(trusted=True, bulletins={"items": []})
        self.assertNotIn(self.generic, trusted)
        self.assertNotIn("メーカー補足データ全体の確認は完了していません", trusted)


if __name__ == "__main__":
    unittest.main()
