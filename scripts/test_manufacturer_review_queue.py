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
from manufacturer_review_queue import LIMIT, ReviewQueue
from test_review_daily_maker_cache import DATE, DAY, health, item, review


@patch.dict(os.environ, MAKER_REVIEWED_IDS="", GITHUB_REPOSITORY="example/test", GITHUB_RUN_ID="123")
class ReviewTests(unittest.TestCase):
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
