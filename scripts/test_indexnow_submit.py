import contextlib
import datetime as dt
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import indexnow_submit as mod

ROOT = Path(__file__).resolve().parents[1]


class IndexNowTests(unittest.TestCase):
    def make_site(self, files):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        tmp = Path(work.name)
        for name, text in files.items():
            (tmp / name).write_text(text, encoding="utf-8")
        return tmp

    def test_selects_only_recent_own_urls_without_duplicates(self):
        site = self.make_site({
            "sitemap.xml": "<urlset><url><loc>https://kyokyu-navi.jp/</loc><lastmod>2026-10-03</lastmod></url>"
                           "<url><loc>https://kyokyu-navi.jp/about.html</loc><lastmod>2026-09-01</lastmod></url></urlset>",
            "sitemap-updates.xml": "<urlset><url><loc>https://kyokyu-navi.jp/updates/2026-10-02.html</loc><lastmod>2026-10-02</lastmod></url>"
                                   "<url><loc>https://kyokyu-navi.jp/</loc><lastmod>2026-10-03</lastmod></url>"
                                   "<url><loc>https://example.com/x</loc><lastmod>2026-10-03</lastmod></url></urlset>",
        })
        with mock.patch.object(mod, "jst_today", return_value=dt.date(2026, 10, 3)):
            urls = mod.recent_urls(site, dt.date(2026, 10, 2))
        self.assertEqual(urls, ["https://kyokyu-navi.jp/", "https://kyokyu-navi.jp/updates/2026-10-02.html"])

    def test_payload_points_to_published_key_file(self):
        payload = mod.build_payload("0" * 32, ["https://kyokyu-navi.jp/"])
        self.assertEqual(payload["host"], "kyokyu-navi.jp")
        self.assertEqual(payload["keyLocation"], "https://kyokyu-navi.jp/" + "0" * 32 + ".txt")

    def test_repository_has_exactly_one_valid_key_file(self):
        key = mod.find_key(ROOT)
        self.assertRegex(key, r"^[0-9a-f]{32}$")
        self.assertEqual((ROOT / f"{key}.txt").read_text(encoding="utf-8").strip(), key)

    def test_dry_run_never_posts(self):
        with mock.patch.object(mod, "submit") as submit, contextlib.redirect_stdout(io.StringIO()), \
             mock.patch("sys.argv", ["indexnow_submit.py", "--site", str(ROOT), "--days", "3650"]):
            self.assertEqual(mod.main(), 0)
        submit.assert_not_called()

    def test_workflow_is_gated_by_repository_variable(self):
        workflow = (ROOT / ".github/workflows/indexnow.yml").read_text(encoding="utf-8")
        self.assertIn("vars.INDEXNOW_ENABLED", workflow)
        self.assertIn("workflows: ['Deploy GitHub Pages']", workflow)
        self.assertIn("python3 scripts/indexnow_submit.py --submit", workflow)

    def preview(self, entries, *expected):
        xml = "".join(
            f"<url><loc>{mod.SITE_ROOT}{path}</loc><lastmod>{day}</lastmod></url>"
            for path, day in entries
        )
        site = self.make_site({"sitemap-curated.xml": f"<urlset>{xml}</urlset>",
                               "0" * 32 + ".txt": "0" * 32})
        args = ["indexnow_submit.py", "--site", str(site)]
        for url in expected:
            args.extend(["--expect-url", url])
        out = io.StringIO()
        with mock.patch.object(mod, "jst_today", return_value=dt.date(2026, 12, 21)), \
             mock.patch.object(mod, "submit") as send, mock.patch("sys.argv", args), \
             contextlib.redirect_stdout(out):
            code = mod.main()
        send.assert_not_called()
        return code, out.getvalue()

    def test_preview_includes_product_urls_after_the_first_twenty_items(self):
        entries = [(f"items/{i}.html", "2026-12-21") for i in range(21)]
        entries += [("products/a.html", "2026-12-20"), ("products/a.html", "2026-12-20"),
                    ("products/b.html", "2026-12-21")]
        code, report = self.preview(entries, "/products/a.html", mod.SITE_ROOT + "products/b.html")
        self.assertEqual(code, 0)
        self.assertIn("products/ 2件", report)
        self.assertIn("items/ 21件", report)
        self.assertIn(mod.SITE_ROOT + "products/a.html", report)
        self.assertIn(mod.SITE_ROOT + "products/b.html", report)
        self.assertIn("指定URL 2件", report)

    def test_check_explains_missing_expired_invalid_and_future_even_with_no_targets(self):
        code, report = self.preview(
            [("old.html", "2026-12-19"), ("bad.html", "2026-12-21oops"),
             ("future.html", "2026-12-22"), ("undated.html", "")],
            "/absent.html", "/old.html", "/bad.html", "/future.html", "/undated.html")
        self.assertNotEqual(code, 0)
        for reason in ("記載なし", "期間外", "日付不正", "未来日", "lastmodなし"):
            self.assertIn(reason, report)
        self.assertIn("0件", report)

    def test_expect_url_checks_final_batch_after_limit(self):
        with mock.patch.object(mod, "MAX_URLS", 1):
            code, report = self.preview(
                [("a.html", "2026-12-21"), ("b.html", "2026-12-20")], "/b.html")
        self.assertNotEqual(code, 0)
        self.assertIn("件数上限", report)

    def test_expect_url_is_local_only(self):
        for args in (["--expect-url", "/products/a.html", "--submit"],
                     ["--expect-url", "https://example.com/products/a.html"],
                     ["--expect-url", "//example.com/products/a.html"],
                     ["--expect-url", "/items/a.html?x=1"]):
            with self.subTest(args=args), mock.patch.object(mod, "submit") as send, \
                 mock.patch("sys.argv", ["indexnow_submit.py", *args]), \
                 contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                mod.main()
            self.assertEqual(stop.exception.code, 2)
            send.assert_not_called()

    def test_tee_keeps_script_failure_for_both_steps(self):
        workflow = (ROOT / ".github/workflows/indexnow.yml").read_text(encoding="utf-8")
        # 実際のパイプラインを取り出し、送信スクリプトはローカルの失敗関数に置き換える。
        steps = re.findall(r"^ +set -o pipefail\n +python3 scripts/indexnow_submit\.py(?: --submit)?"
                           r' \| tee -a "\$GITHUB_STEP_SUMMARY"$', workflow, re.M)
        self.assertEqual(len(steps), 2)
        with tempfile.TemporaryDirectory() as work:
            summary = Path(work) / "summary"
            for step in steps:
                script = 'python3() { echo "失敗"; return 1; }\n' + step
                result = subprocess.run(["bash", "-e", "-c", script], capture_output=True,
                                        env={"GITHUB_STEP_SUMMARY": str(summary)})
                self.assertEqual(result.returncode, 1)
            self.assertEqual(summary.read_text(encoding="utf-8"), "失敗\n失敗\n")


if __name__ == "__main__":
    unittest.main()
