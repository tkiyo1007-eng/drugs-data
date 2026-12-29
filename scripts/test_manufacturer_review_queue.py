import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check_manufacturer_lists as watch
import review_daily_maker_cache as daily
import test_check_manufacturer_lists as hourly
from manufacturer_review_queue import LIMIT, ReviewQueue, review_kind
from test_review_daily_maker_cache import DATE, DAY, health, item, review


@patch.dict(os.environ, MAKER_REVIEWED_IDS="", GITHUB_REPOSITORY="example/test", GITHUB_RUN_ID="123")
class ReviewTests(unittest.TestCase):
    def test_no_direct_link_keeps_date_and_priority_with_private_query_withheld(self):
        baseline = review(health(), [], {}, DAY)[0]
        private = "https://med.towayakuhin.co.jp/medical/product/file.php?f=restricted"
        stopped = dict(item("東和薬品", "a", "試験薬の出荷 一時停止のお知らせ"),
                       event_type="supply", announced_at=DATE, url=private)
        limited = dict(item("ニプロ", "b"), event_type="limited", url="https://med.nipro.co.jp/test.pdf")
        past = dict(item("沢井製薬", "c", "限定出荷 の 解除に関するご案内 PDF"),
                    event_type="limited", url="https://med.sawai.co.jp/test.pdf")
        rows = [(past, True), (limited, True), (stopped, False)]
        raw = json.dumps(rows, ensure_ascii=False)
        saved, text, n = review(health(), rows, baseline, DAY)
        self.assertEqual(n, 3)
        again, retained, n = review(health(), rows, saved, DAY)
        self.assertEqual(n, 0)
        self.assertEqual(again, saved)
        self.assertEqual(raw, json.dumps(rows, ensure_ascii=False))
        for summary in (text, retained):
            self.assertIn("保存案内から原文を確認（直リンクなし）　停止候補　参考日 " + DATE, summary)
            self.assertLess(summary.index("停止候補"), summary.index("調整候補"))
            self.assertLess(summary.index("調整候補"), summary.index("再開候補"))
            for word in ("restricted", "file.php", "towayakuhin", "試験薬"):
                self.assertNotIn(word, summary + json.dumps(saved, ensure_ascii=False))

    def test_review_hint_does_not_promote_ambiguous_or_conflicting_titles(self):
        for name in ["出荷一時停止", "供給の一時停止のお詫び", "出荷一時停止について"]:
            self.assertEqual(review_kind("supply", name), "stopped")
        self.assertEqual(review_kind("supply", "出荷量制限に関するお知らせ"), "limited")
        self.assertEqual(review_kind("limited", "出荷調整の解除"), "resumed")
        self.assertEqual(review_kind("stopped", "供給停止の解除のお知らせ"), "resumed")
        for name in ["出荷一時停止に関する見通し", "出荷一時停止ではありません", "他社品の出荷一時停止",
                     "限定出荷の解除延期", "出荷一時停止・限定出荷の解除", "限定出荷の解除予定"]:
            self.assertEqual(review_kind("supply", name), "supply")
        self.assertEqual(review_kind("discontinued", "出荷一時停止のお知らせ"), "discontinued")

    def test_after_import_uses_verified_older_baseline_only_for_comparison(self):
        old_day = "2026-12-17"
        previous = json.loads(json.dumps(health()).replace(DATE, old_day))
        old = dict(item("沢井製薬", "old", checked=old_day), url="https://med.sawai.co.jp/old.pdf")
        rows = [(dict(old, checked=DATE), True), (item("ニプロ", "new"), False)]
        with patch.object(daily, "load_daily", side_effect=[(previous, [(old, True)]), (health(), rows)]), \
                patch.object(daily, "write_summary") as output, patch("builtins.print"):
            daily.after_import(hourly.START)
        text = output.call_args.args[0]
        self.assertIn("比較元　2026-12-17（取得成功） → 今回　2026-12-22（取得成功）", text)
        self.assertIn("延べ1本", text)
        self.assertIn("ニプロ", text)
        self.assertNotIn("old.pdf", text)
        # 同じ古い版を新着データとして毎時照合に渡しても計上しない。
        self.assertIn("差分未確認", review(previous, [], {}, DAY)[1])

    def test_after_import_failed_or_future_snapshot_cannot_create_candidates(self):
        old = health()
        old["last_attempt"].update(status="failed", errors=["source failed"])
        for baseline in (old, json.loads(json.dumps(health()).replace(DATE, "2026-12-23"))):
            with patch.object(daily, "load_daily", side_effect=[(baseline, []), (health(), [(item("ニプロ", "new"), False)])]), \
                    patch.object(daily, "write_summary") as output, patch("builtins.print"):
                if baseline is old:
                    daily.after_import(hourly.START)
                    self.assertIn("取得・検証失敗", output.call_args.args[0])
                    self.assertIn("差分未確認", output.call_args.args[0])
                    self.assertNotIn("延べ1本", output.call_args.args[0])
                else:
                    with self.assertRaises(ValueError):
                        daily.after_import(hourly.START)
                    output.assert_not_called()

    def test_carried_documents_rechecked_and_ranked_before_fresh_lower_priority(self):
        baseline = review(health(), [], {}, DAY)[0]
        stopped = dict(item("沢井製薬", "a"), event_type="stopped", url="https://med.sawai.co.jp/first.pdf")
        limited = dict(item("ニプロ", "b"), event_type="limited", url="https://med.nipro.co.jp/second.pdf")
        resumed = dict(item("久光製薬", "c"), event_type="resumed", url="https://www.hisamitsu-pharm.jp/third.pdf")
        first, _, _ = review(health(), [(stopped, True)], baseline, DAY, now=hourly.START)
        group, = first["_pending"]
        rows = [(resumed, True), (limited, False), (stopped, True)]
        later = hourly.START + dt.timedelta(hours=26, minutes=13)
        state, summary, n = review(health(), rows, json.loads(json.dumps(first)), later.date(), now=later)
        self.assertEqual(n, 2)
        self.assertIn(group, summary)
        self.assertIn("検知から26時間13分", summary)
        self.assertLess(summary.index("停止候補"), summary.index("調整候補"))
        self.assertLess(summary.index("調整候補"), summary.index("再開候補"))
        self.assertEqual(summary.count(stopped["url"]), 1)
        for private in ["https:", ".pdf", "未照合", "stopped", "first"]:
            self.assertNotIn(private, json.dumps(state, ensure_ascii=False))
        # 同じURLでも掲載内容の差し替えを以前の検知IDに割り当てない。
        stopped.update(title="変更", event_type="resumed")
        revised, report, n = review(health(), rows, state, later.date(), now=later + dt.timedelta(hours=1))
        self.assertEqual(n, 1)
        self.assertIn(group, revised["_pending"])
        self.assertIn("原文リンクを照合できません", report)
        self.assertEqual(report.count(stopped["url"]), 1)
        self.assertNotIn("停止候補", report)

    def test_old_or_damaged_refs_keep_original_id_without_guessing_document(self):
        rows = [(dict(item("沢井製薬", "a"), url="https://med.sawai.co.jp/test.pdf", event_type="limited"), True)]
        base = review(health(), [], {}, DAY)[0]
        pending, _, _ = review(health(), rows, base, DAY)
        group, = pending["_pending"]
        for refs in [None, [["<unsafe>", "https://bad.example"]], [["0" * 64, "1" * 64]], [None]]:
            old = json.loads(json.dumps(pending))
            old["_pending"][group].pop("refs")
            if refs is not None:
                old["_pending"][group]["refs"] = refs
            kept, summary, n = review(health(), rows, old, DAY)
            self.assertIn(group, kept["_pending"])
            self.assertNotIn("refs", kept["_pending"][group])
            self.assertEqual(n, 0)
            self.assertIn("検知時の概要", summary)
            self.assertNotIn(".pdf", summary)
            self.assertNotIn("bad.example", summary + json.dumps(kept))
        os.environ["MAKER_REVIEWED_IDS"] = group
        stale, summary, _ = review(health(), rows, pending, DAY + dt.timedelta(days=4))
        self.assertEqual(stale, pending)
        self.assertNotIn(".pdf", summary)
        self.assertIn("保留", summary)

    def test_hourly_classification_only_for_allowed_listing(self):
        fake = hourly.ListingWatch()
        fake.setUp()
        base = fake.check()[0]
        for source, key in [(hourly.SANWA, "sanwa"), (hourly.SANDOZ, "sandoz")]:
            fake.responses[source] = hourly.listing(key, [("a.pdf", "限定出荷", "2026/12/20")])
        changed, text, _, n = fake.check(base, 1)
        self.assertEqual(n, 2)
        self.assertEqual(text.count("調整候補"), 1)
        self.assertNotIn("refs", next(r for r in changed["_pending"].values() if r["maker"] == "サンド"))
        _, text, _, n = fake.check(changed, 3)
        self.assertEqual(n, 0)
        self.assertIn("検知から2時間0分", text)
        self.assertIn("検知時の概要", text)
        self.assertNotIn("a.pdf", text)

    def test_after_import_shows_candidates_without_touching_cache_or_maker_sites(self):
        os.environ["MAKER_REVIEWED_IDS"] = "invalid value"
        new = dict(item("沢井製薬", "new"), url="https://med.sawai.co.jp/test.pdf", event_type="stopped")
        old = {"手動": item("沢井製薬", "manual")}
        snapshots = {"maker_announcements.json": old, "unmatched_maker_announcements.json": [],
                     "maker_collection_health.json": health()}
        def head(args, **kwargs):
            self.assertEqual(args[:2], ["git", "show"])
            self.assertTrue(args[2].startswith("HEAD:"))
            return json.dumps(snapshots[args[2][5:]]).encode()
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, "ROOT", Path(tmp)), \
                patch.object(daily, "load_manual_announcements", return_value=(old, set(), [])), \
                patch.object(daily.subprocess, "check_output", side_effect=head) as git, \
                patch.object(daily, "write_summary") as output, patch("builtins.print") as warning, \
                patch("urllib.request.urlopen", side_effect=AssertionError("unexpected access")):
            for f, obj in snapshots.items():
                if f == "maker_announcements.json":
                    obj = {"手動": item("沢井製薬", "manual changed"), "自動": new}
                (Path(tmp) / f).write_text(json.dumps(obj))
            with patch.object(Path, "write_text", side_effect=AssertionError("unexpected write")):
                daily.after_import(hourly.START)
            self.assertEqual(git.call_count, 3)
            text = output.call_args.args[0]
            self.assertIn("延べ1本", text)
            self.assertIn("停止候補", text)
            self.assertIn(new["url"], text)
            self.assertNotIn("確認ID", text)
            self.assertNotIn("MAKER_REVIEWED_IDS", text)
            self.assertNotIn(new["url"], str(warning.call_args))

    def test_after_import_invalid_baseline_never_reports_zero(self):
        with patch.object(daily, "load_daily", return_value=(health(), [])), \
                patch.object(daily, "write_summary") as output:
            with self.assertRaises(ValueError):
                daily.after_import(hourly.START + dt.timedelta(days=3))
            output.assert_not_called()

    def test_hourly_carry_over_outage_recovery_and_new_revision(self):
        fake = hourly.ListingWatch()
        fake.setUp()
        base = fake.check()[0]
        fake.responses[hourly.SANDOZ] = hourly.listing("sandoz", [("a.pdf", "供給停止改訂1", "2026/12/17")])
        changed, text, _, n = fake.check(base, 1)
        self.assertEqual(n, 1)
        first, = changed["_pending"]
        self.assertIn(first, text)
        self.assertIn("原文の確認待ち", text)
        self.assertNotIn("供給停止改訂", text)
        self.assertNotIn("a.pdf", text)
        invalid = json.dumps(changed, ensure_ascii=False)
        for token in ["https:", ".pdf", "供給停止改訂"]:
            self.assertNotIn(token, invalid)

        fake.responses[hourly.SANDOZ] = hourly.EMPTY_SANDOZ
        gap, text, failed, n = fake.check(changed, 2)
        self.assertEqual((failed, n), (1, 0))
        self.assertIn("https://github.com/example/test/actions/runs/123", text)
        self.assertIn(first, text)
        fake.responses[hourly.SANDOZ] = hourly.listing("sandoz", [("a.pdf", "供給停止改訂2", "2026/12/17")])
        restored, text, _, n = fake.check(gap, 3)
        self.assertIn(first, text)
        self.assertIn("復旧後の初回", text)
        self.assertEqual(n, 0)
        fake.responses[hourly.SANDOZ] = hourly.listing("sandoz", [("a.pdf", "供給停止改訂3", "2026/12/17")])
        os.environ["MAKER_REVIEWED_IDS"] = first
        after, text, _, n = fake.check(restored, 4)
        current, = after["_pending"]
        self.assertNotEqual(current, first)
        self.assertIn("確認済み", text)
        self.assertEqual(n, 1)
        saved, text, _, n = fake.check(after, 5)
        self.assertEqual(n, 0)
        self.assertIn(current, text)
        self.assertEqual(saved["_pending"], after["_pending"])

    def test_daily_age_does_not_clear_candidate_and_only_previous_matching_groups_are_reviewed(self):
        rows = [(item("沢井製薬", "a"), False), (item("沢井製薬", "b"), True)]
        base = review(health(), [], {}, DAY)[0]
        first, text, n = review(health(), rows, base, DAY)
        self.assertEqual(n, 2)
        group, = first["_pending"]
        self.assertIn("延べ2本（1組）", text)
        kept, text, n = review(health(), rows, first, DAY + dt.timedelta(days=32))
        self.assertEqual((kept, n), (first, 0))
        self.assertIn("差分未確認", text)
        self.assertIn(group, text)
        rows[0][0]["title"] = "訂正"
        second, text, n = review(health(), rows, first, DAY)
        self.assertEqual(n, 1)
        revision, = second["_pending"].keys() - {group}
        self.assertIn(revision, text)
        os.environ["MAKER_REVIEWED_IDS"] = group + " ::warning::"
        preserved, text, n = review(health(), rows, second, DAY)
        self.assertEqual(preserved, second)
        self.assertIn("保留", text)
        self.assertNotIn("::warning::", text)

        os.environ["MAKER_REVIEWED_IDS"] = group + "\n" + revision
        rows[0][0]["title"] = "再訂正"
        third, text, n = review(health(), rows, second, DAY)
        self.assertEqual(n, 1)
        new_key, = third["_pending"]
        self.assertNotIn(new_key, [group, revision])
        self.assertNotIn("訂正", text)
        self.assertEqual(text.count("- 確認済み　"), 2)
        os.environ["MAKER_REVIEWED_IDS"] = new_key
        cleared, text, n = review(health(), rows, third, DAY)
        self.assertNotIn("_pending", cleared)
        self.assertNotIn("確認待ち", text)
        self.assertEqual(n, 0)

    def test_invalid_cached_row_is_not_rendered_and_truncation_does_not_discard(self):
        queue = ReviewQueue({}, {"沢井製薬"}, hourly.START)
        for i in range(LIMIT + 2):
            queue.add("沢井製薬", "新規", [watch.feeds.digest(i)])
        state = {}
        queue.finish(state)
        bad = next(iter(state["_pending"].values()))
        bad["run"] = "44)[bad](evil"
        lines = ReviewQueue(state, {"沢井製薬"}, hourly.START).finish(state)
        self.assertEqual(len(state["_pending"]), LIMIT + 1)
        self.assertIn("ほか1組", "\n".join(lines))
        self.assertIn("不正", "\n".join(lines))
        self.assertNotIn("evil", "\n".join(lines))
        queue = ReviewQueue(state, {"沢井製薬"}, hourly.START)
        queue.add("沢井製薬", "改訂候補", ["new"])
        self.assertIn("改訂候補", "\n".join(queue.finish(state)))
        self.assertEqual(len(state["_pending"]), LIMIT + 2)

    def test_unreadable_daily_input_keeps_pending_visible_and_acknowledgement_unapplied(self):
        queue = ReviewQueue({}, {"沢井製薬"}, dt.datetime.now(watch.feeds.JST))
        queue.add("沢井製薬", "新規", ["candidate"])
        previous = {}
        queue.finish(previous)
        key, = previous["_pending"]
        os.environ["MAKER_REVIEWED_IDS"] = key
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, "load_manual_announcements",
                side_effect=ValueError), patch.object(daily, "write_summary") as output:
            path = Path(tmp) / "daily.json"
            path.write_text(json.dumps(previous))
            with self.assertRaises(SystemExit):
                daily.main(path)
            self.assertEqual(json.loads(path.read_text()), previous)
            self.assertIn(key, output.call_args.args[0])
            self.assertIn("差分未算出", output.call_args.args[0])
            self.assertNotIn("- 確認済み", output.call_args.args[0])

    def test_only_trusted_registered_listing_dates_and_no_extra_access(self):
        fake = hourly.ListingWatch()
        fake.setUp()
        source = watch.PRIORITY_MANUAL["塩野義製薬"]
        row = dict(maker="塩野義製薬", url=source.replace(".html", "/test.html"),
                   source_index_url=source, listed_at="2026-12-19", verified_at=DATE)
        rows = [row, dict(row, listed_at="2026-12-20", verified_at="2026-12-25"),
                dict(row, listed_at=DATE, url="https://example.invalid/doc.pdf"),
                dict(row, listed_at=DATE, source_index_url="https://example.invalid/"),
                dict(row, listed_at="2026-12-21", url=source + "?key=private")]
        _, text, _, n = watch.run(hourly.CONFIG, {}, now=hourly.START, registered=rows,
                                  transport=fake.transport, sleep=fake.sleep)
        self.assertEqual(n, 0)
        self.assertEqual(len(fake.calls), 4)
        self.assertIn("登録済みの直近掲載日 2026-12-19", text)
        self.assertIn(source, text)
        self.assertNotIn("example.invalid", text)
        self.assertNotIn("private", text)
        self.assertFalse(set(fake.calls) & set(watch.PRIORITY_MANUAL.values()))
        self.assertIn("登録情報を読み取れません", "\n".join(watch.manual_review(None, DATE)))
