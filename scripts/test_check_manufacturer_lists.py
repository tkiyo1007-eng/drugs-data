import datetime as dt
import json
import os
from functools import partial
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import check_manufacturer_lists as watch
from test_sandoz_index_recovery import empty_index, render

CONFIG = json.loads((watch.ROOT / "manufacturer_feed_sources.json").read_text(encoding="utf-8"))
START = dt.datetime(2026, 12, 22, 8, 13, tzinfo=watch.feeds.JST)
SANDOZ, SANWA = [watch.APPROVED[k][2] for k in ("sandoz", "sanwa")]
EMPTY_SANDOZ = (200, render(empty_index(paywallRoles="", pinProtectionFallbackPageUrl="/")), None)
SANWA_ROBOTS = "https://med.skk-net.com/robots.txt"


def listing(key, rows):
    body = "<table>" + "".join(
        f'<tr><td>{date}</td><td><a href="{watch.APPROVED[key][3]}{path}">{title}</a></td></tr>'
        for path, title, date in rows) + "</table>"
    if key == "sandoz":
        body = '<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"table": body}}}) + '</script>'
    return (200, body.encode(), None)


class ListingWatch(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.sleep = mock.Mock()
        self.rows = [("a.pdf", "未確認の出荷停止案内", "2026/12/17")]
        self.responses = {SANWA: listing("sanwa", self.rows), SANDOZ: listing("sandoz", self.rows)}

    def transport(self, url, limit):
        self.calls.append(url)
        if url.endswith("/robots.txt") and url not in self.responses:
            return 200, b"User-agent: *\nAllow: /\n", None
        result = self.responses[url]
        if isinstance(result, list):
            result = result.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def check(self, previous=None, hour=0, config=CONFIG):
        return watch.run(config, previous or {}, transport=self.transport, sleep=self.sleep,
                         now=START + dt.timedelta(hours=hour))

    def test_first_run_empty_cache_no_mass_alerts_and_no_document_fetch(self):
        saved, summary, failed, changed = self.check()
        self.assertEqual((failed, changed), (0, 0))
        self.assertEqual(summary.count("比較元がない"), 2)
        self.assertIn("日本薬品工業", summary)
        self.assertIn("第一三共", summary)
        self.assertIn("毎時の確認対象外", summary)
        for url in watch.MANUAL_ENTRY.values():
            self.assertIn(url, summary)
            self.assertNotIn(url, self.calls)
        self.assertNotIn("api.pfizer", summary)
        self.assertNotIn("新規 **", summary)
        self.assertEqual(self.calls, ["https://www.sandoz.com/robots.txt", SANDOZ, SANWA_ROBOTS, SANWA])
        for text in ["未確認の出荷停止案内", ".pdf", "https://"]:
            self.assertNotIn(text, json.dumps(saved, ensure_ascii=False))
        self.assertEqual(self.check(saved, 1)[1].count("新規 **0本**"), 2)

    def test_revision_new_link_and_repeat(self):
        baseline = self.check()[0]
        rows = [("a.pdf", "改訂版 供給停止", "2026/12/17"), ("b.xlsx", "出荷調整の一覧", "2026/12/21")]
        self.responses[SANWA] = listing("sanwa", rows + rows)
        self.responses[SANDOZ] = listing("sandoz", [("a.pdf", self.rows[0][1], "2026/12/19"),
                                                   ("unknown.pdf", "出荷案内", "2026/12/22")])
        after, result, failed, count = self.check(baseline, 1)
        self.assertEqual((failed, count), (0, 4))
        self.assertEqual(result.count("新規 **1本**　改訂候補 **1本**"), 2)
        self.assertIn("https://med.skk-net.com/significant/item/b.xlsx", result)
        self.assertIn("最新掲載日 2026-12-22", result)
        self.assertNotIn("unknown.pdf", result)
        self.assertNotIn("改訂版 供給停止", result)
        self.assertEqual(self.check(after, 2)[2:], (0, 0))

    def test_single_transient_retry_then_failure_retains_baseline(self):
        baseline = self.check()[0]
        self.responses[SANWA] = [TimeoutError(), (502, b"", None)]
        saved, summary, failed, changed = self.check(baseline, 1)
        self.sleep.assert_called_once_with(15)
        self.assertEqual((failed, changed), (1, 0))
        self.assertEqual(saved["sanwa"], baseline["sanwa"])
        self.assertNotEqual(saved["sandoz"], baseline["sandoz"])
        self.assertIn("**未確認**", summary)
        self.assertEqual(summary.count("新規 **0本**"), 1)
        self.responses[SANWA] = [(502, b"", None), listing("sanwa", self.rows+[("c.pdf", "出荷調整", "2026/12/20")])]
        _, result, failed, changed = self.check(saved, 2)
        self.assertEqual((failed, changed), (0, 1))
        self.assertIn("前回成功 2026/12/22 08:13", result)
        self.assertIn("再試行で取得", result)

    def test_robots_rate_limit_or_gate_never_retried_or_followed(self):
        for where, response in [(SANWA_ROBOTS, (200, b"User-agent: *\nDisallow: /significant/", None)),
                                (SANWA_ROBOTS, (404, b"", None)), (SANWA_ROBOTS, (403, b"", None)),
                                (SANWA, (429, b"", None)), (SANWA, (302, b"", "https://example.org/agree"))]:
            with self.subTest(response=response):
                self.setUp()
                self.responses[where] = response
                saved, result, failed, count = self.check()
                self.assertEqual(self.calls.count(SANWA), int(where == SANWA))
                self.assertEqual((failed, count), (1, 0))
                self.assertNotIn("sanwa", saved)
                self.assertNotIn("example.org", result)
                self.sleep.assert_not_called()

    def test_empty_or_partial_is_not_no_news(self):
        self.responses[SANWA] = listing("sanwa", [(f"{i}.pdf", "供給情報", "2026/10/21") for i in range(5)])
        saved = self.check()[0]
        for response in [listing("sanwa", self.rows), (200, b"<html/>", None), (200, b"", None)]:
            self.responses[SANWA] = response
            after, _, failed, changed = self.check(saved, 1)
            self.assertEqual((failed, changed), (1, 0))
            self.assertEqual(saved["sanwa"], after["sanwa"])

    def test_markdown_injection_and_unapproved_source(self):
        prior = self.check()[0]
        self.calls.clear()
        config = json.loads(json.dumps(CONFIG))
        src = next(s for s in config["sources"] if s["id"] == "sandoz")
        src["index_url"] = SANDOZ + "&extra=1"
        self.responses[SANWA] = listing("sanwa", self.rows + [("x)[evil](a.pdf", "供給 ::warning:: BAD", "2026/12/21")])
        _, text, failed, count = self.check(prior, 1, config)
        self.assertEqual((failed, count), (1, 1))
        self.assertNotIn(src["index_url"], self.calls)
        self.assertNotIn("::warning::", text)
        self.assertNotIn(")[evil](", text)
        self.assertIn("x%29%5Bevil%5D%28a.pdf", text)

    def test_cache_failure_does_not_replace_records(self):
        state = self.check()[0]
        state["sanwa"]["success"] = "<img src=test>"
        after, text, failed, changed = self.check(state, 1)
        self.assertEqual((failed, changed), (0, 0))
        self.assertIn("比較用の記録が不正", text)
        self.assertNotIn("<img", text)
        self.assertEqual(after["sanwa"]["success"], "2026-12-22T09:13:00+09:00")
        self.responses[SANWA] = self.responses[SANDOZ] = (403, b"", None)
        with tempfile.TemporaryDirectory() as d:
            summary, path = Path(d) / "summary", Path(d) / "listing-hashes.json"
            with mock.patch("sys.argv", ["watch", "--state-dir", d]), mock.patch.dict(
                    os.environ, GITHUB_STEP_SUMMARY=str(summary)), mock.patch.object(
                    watch, "run", return_value=self.check()), mock.patch("builtins.print"):
                with self.assertRaises(SystemExit):
                    watch.main()
                self.assertFalse(path.exists())
                self.assertEqual(summary.read_text().count("**未確認**"), 2)

    def test_missing_sandoz_table_on_successful_http_is_not_no_news(self):
        baseline = self.check()[0]
        raw = b'<script id="__NEXT_DATA__">{"props":{"pageProps":{"pageBlocks":[]}}}</script>'
        self.responses[SANDOZ] = (200, raw, None)
        after, text, failed, count = self.check(baseline, 1)
        self.assertEqual(after["sandoz"], baseline["sandoz"])
        self.assertEqual((failed, count), (1, 0))
        self.assertIn("公式ページから供給案内を読み取れません", text)
        self.assertNotIn("新規 **0本**", text.split("### 三和")[0])

    def test_empty_page_recovers_in_same_run_and_diffs_old_snapshot(self):
        first = self.check()[0]
        self.calls.clear()
        self.responses[SANDOZ] = [EMPTY_SANDOZ, listing("sandoz", self.rows + [
            ("b.pdf", "出荷再開 ::warning:: BAD", "2026/12/22")])]
        saved, text, failed, changed = self.check(first, 1)
        self.sleep.assert_called_once_with(15)
        self.assertEqual(self.calls[:3], ["https://www.sandoz.com/robots.txt", SANDOZ, SANDOZ])
        self.assertEqual((failed, changed), (0, 1))
        self.assertIn("再試行で取得", text)
        self.assertIn("新規 **1本**", text)
        self.assertNotIn("BAD", text)
        self.assertNotIn("b.pdf", text)
        self.assertEqual(len(saved["sandoz"]["seen"]), 2)

    def test_empty_and_network_failure_share_one_retry(self):
        for pair in [[EMPTY_SANDOZ, TimeoutError()], [(502, b"", None), EMPTY_SANDOZ],
                     [EMPTY_SANDOZ, (429, b"", None)], [EMPTY_SANDOZ, EMPTY_SANDOZ]]:
            with self.subTest(pair=pair):
                self.setUp()
                self.responses[SANDOZ] = list(pair)
                after, text, failed, count = self.check()
                self.assertEqual(self.calls.count(SANDOZ), 2)
                self.sleep.assert_called_once_with(15)
                self.assertEqual((failed, count), (1, 0))
                self.assertNotIn("sandoz", after)
                self.assertIn("15秒後", text)
                self.assertNotIn("新規 **0本**", text.split("### 三和")[0])

    def test_sandoz_gap_rebuilds_baseline_once(self):
        old = self.check()[0]
        self.responses[SANDOZ] = EMPTY_SANDOZ
        gap, text, failed, _ = self.check(old, 1)
        self.assertEqual(failed, 1)
        self.assertEqual(gap["sandoz"], old["sandoz"])
        self.assertIn("一覧本文が空", text)
        self.assertIn("2026/12/22 08:13", text)
        self.assertIn("1本", text)
        self.assertIn(SANDOZ, text)
        plus = self.rows + [("b.pdf", "出荷再開", "2026/12/21")]
        self.responses[SANDOZ] = listing("sandoz", plus)
        fresh, result, failed, count = self.check(gap, 2)
        self.assertEqual((failed, count), (0, 0))
        self.assertIn("復旧", result)
        self.assertIn("基準を保存", result)
        self.assertNotIn("新規 **", result.split("### 三和")[0])
        self.responses[SANDOZ] = listing("sandoz", plus + [("c.pdf", "試験錠 限定出荷", "2026/12/22")])
        _, third, failed, count = self.check(fresh, 3)
        self.assertEqual((failed, count), (0, 1))
        self.assertIn("新規 **1本**", third)

    def test_outage_on_both_sites_keeps_known_hashes_and_sets_recovery_flag(self):
        old = self.check()[0]
        self.responses[SANDOZ] = EMPTY_SANDOZ
        self.responses[SANWA] = (403, b"", None)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "listing-hashes.json"
            path.write_text(json.dumps(old))
            isolated = partial(watch.run, transport=self.transport, sleep=self.sleep)
            with mock.patch.object(watch, "daily_reference", return_value=None), mock.patch(
                    "sys.argv", ["watch", "--state-dir", root]), mock.patch.object(
                    watch, "run", isolated), mock.patch("builtins.print"), mock.patch.dict(
                    os.environ, GITHUB_STEP_SUMMARY=str(Path(root) / "summary")), mock.patch("sys.stdout"):
                with self.assertRaises(SystemExit):
                    watch.main()
            self.assertEqual(json.loads(path.read_text()), dict(old, sandoz_gap=True))

    def test_daily_count_is_context_only_and_not_a_diff_baseline(self):
        ref = (START - dt.timedelta(minutes=10), 2)
        self.responses[SANDOZ] = EMPTY_SANDOZ
        reports = []
        gap, text, failed, _ = watch.run(CONFIG, {}, now=START, transport=self.transport, sleep=self.sleep,
                                         daily=ref, on_failure=reports.append)
        self.assertNotIn("sandoz", gap)
        self.assertEqual(failed, 1)
        for value in [text, reports[0]]:
            for word in ["日次", "08:03", "2本", SANDOZ, "未確認"]:
                self.assertIn(word, value)
        self.responses[SANDOZ] = listing("sandoz", self.rows)
        recovered, text, failed, changed = watch.run(CONFIG, gap, now=START, transport=self.transport,
                                                      sleep=self.sleep, daily=ref)
        self.assertEqual((failed, changed), (0, 0))
        self.assertIn("基準を保存", text.split("### 三和")[0])
        self.assertNotIn("新規 **", text.split("### 三和")[0])
        stale, text, failed, _ = watch.run(CONFIG, {}, now=START, transport=self.transport, sleep=self.sleep,
                                            daily=(ref[0], 5))
        self.assertEqual(failed, 1)
        self.assertNotIn("sandoz", stale)

    def test_daily_reference_bound_to_source_and_not_future(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily.json"
            src = dict(id="sandoz", maker="サンド", index_url=SANDOZ, status="ok", count=8,
                       last_success_at=START.isoformat())
            for change in [{"index_url":"https://other.test/"},{"maker":"別社"},{"count":True},
                           {"last_success_at":"2026-12-30T00:00:00+09:00"},{"count":0},{"last_success_at":"BAD"}]:
                path.write_text(json.dumps({"sources":[dict(src, **change)]}))
                self.assertIsNone(watch.daily_reference(path, START))
            path.write_text(json.dumps({"sources":[src]}))
            self.assertEqual(watch.daily_reference(path, START), (START, 8))
            path.write_text("{")
            self.assertIsNone(watch.daily_reference(path, START))

    def test_actions_warning_identifies_maker_without_remote_text(self):
        self.responses[SANDOZ] = (200, b'<html>private ::notice:: missing</html>', None)
        self.responses[SANWA] = (429, b'', None)
        with tempfile.TemporaryDirectory() as root:
            isolated = partial(watch.run, transport=self.transport, sleep=self.sleep)
            with mock.patch.object(watch, "daily_reference", return_value=None), mock.patch(
                    "sys.argv", ["watch", "--state-dir", root]), mock.patch.object(
                    watch, "run", isolated), mock.patch("builtins.print") as console, mock.patch.dict(
                    os.environ, GITHUB_STEP_SUMMARY=str(Path(root) / "summary")):
                with self.assertRaises(SystemExit):
                    watch.main()
        self.assertEqual(console.call_count, 2)
        self.assertIn("::warning::サンド　取得不可・一覧形式の変更", console.call_args_list[0].args[0])
        self.assertIn("::warning::三和化学研究所　取得失敗 HTTP 429", console.call_args_list[1].args[0])
        self.assertNotIn("private", str(console.call_args_list))
        self.sleep.assert_not_called()

    def test_cli_reuses_only_hashes_between_runs(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root)
            state_path = d / "listing-hashes.json"
            isolated = partial(watch.run, transport=self.transport, sleep=self.sleep)
            with mock.patch.object(watch, "daily_reference", return_value=None), mock.patch(
                    "sys.argv", ["watch", "--state-dir", root]), mock.patch.object(
                    watch, "run", isolated), mock.patch("builtins.print") as console, mock.patch("sys.stdout") as log:
                for i in range(3):
                    if i:
                        self.responses[SANWA] = listing("sanwa", self.rows + [("new.pdf", "出荷調整", "2026/12/20")])
                    with mock.patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(d / str(i))):
                        watch.main()
            self.assertEqual(console.call_count, 1)
            output = "".join(call.args[0] for call in log.write.call_args_list)
            self.assertIn("サンド　比較元がない", output)
            self.assertIn("サンド　比較完了", output)
            self.assertNotIn(".pdf", output)
            self.assertIn("比較元がない", (d / "0").read_text())
            self.assertIn("/new.pdf", (d / "1").read_text())
            self.assertNotIn("/new.pdf", (d / "2").read_text())
            self.assertEqual(len(json.loads(state_path.read_text())["sanwa"]["seen"]), 2)
            self.assertNotIn(".pdf", state_path.read_text())

    def test_workflow_is_independent_and_read_only(self):
        text = (watch.ROOT / ".github/workflows/monitor_manufacturer_lists.yml").read_text()
        for expected in ["13 0-10,23 * * *", "contents: read", "persist-credentials: false",
                         "actions/cache/restore@", "actions/cache/save@", "github.run_attempt"]:
            self.assertIn(expected, text)
        for forbidden in ["git push", "workflow_run:", "contents: write", "x_daily_post", "workflow run"]:
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
