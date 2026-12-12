"""Only local fixtures. Include reimports, missing measurements and mismatched editions."""
from contextlib import redirect_stdout
from functools import partial
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

import build_outlook_diff as diff
import build_shipment_diff
from test_shipment_diff import OLD, NEW, NORMAL, KEY, drug, edition
from validate_supply_data import validate_csv

MIDDLE = "2026-11-21"
LATER = "2026-11-25"
JAN, MAR = "2027年1月", "2027年3月頃"
READY, UNKNOWN, NONE = "ア. あり", "ウ. 未定", "イ. なし"
LIMITED, STOPPED = "②限定出荷（自社の事情）", "⑤供給停止"
BASELINE = "1234567F1002"


def saved(day, value=None, *, label=READY, status=LIMITED, volume=NORMAL, key=KEY, **fields):
    def row(yj, reported, state, amount, **changes):
        return drug(yj, 供給状況=state,
                    代替候補=f"解除/解消見込み: {reported} / 出荷量状況: {amount}", **changes)

    # 1 missing value in 1,001 rows remains below the CSV quality threshold.
    padding = [drug(f"1234567F{i:04d}") for i in range(1, 1000)] if volume == "－" else []
    files = edition(day, row(BASELINE, UNKNOWN, STOPPED, NORMAL), row(key, label, status, volume, **fields), *padding)
    if value is not False:
        meta = json.loads(files[diff.SOURCE])
        meta["release_outlooks"] = {key: value} if value is not None else {}
        files[diff.SOURCE] = json.dumps(meta).encode()
    return files


class OutlookDiffTests(unittest.TestCase):
    def setUp(self):
        checker = patch.object(build_shipment_diff, "validate_csv", partial(validate_csv, min_rows=1))
        checker.start()
        self.addCleanup(checker.stop)

    def build(self, *history, site=None):
        def git(cmd):
            if cmd[3] == "log":
                self.assertIn("--first-parent", cmd)
                return "\n".join(str(i) for i in range(len(history))).encode()
            self.assertEqual(cmd[3], "show")
            i, name = cmd[4].split(":")
            return history[int(i)][name]

        with tempfile.TemporaryDirectory() as tmp, patch.object(diff.subprocess, "check_output", git):
            for name, raw in (site or history[0]).items():
                Path(tmp, name).write_bytes(raw)
            return diff.build(Path(tmp), Path(tmp))

    def test_every_adjacent_pair_includes_reversals_and_empty_intervals(self):
        result = self.build(saved(LATER, JAN), saved(NEW, JAN), saved(MIDDLE, label=UNKNOWN), saved(OLD, JAN))
        self.assertEqual([e["date"] for e in result["editions"]], [LATER, NEW, MIDDLE, OLD])
        self.assertEqual(result["intervals"], [
            {"changes": [], "compared": 2},
            {"changes": [[KEY, LIMITED, "未定", JAN]], "compared": 2},
            {"changes": [[KEY, LIMITED, JAN, "未定"]], "compared": 2},
        ])

    def test_time_revisions_and_explicit_none_preserve_the_wording(self):
        result = self.build(saved(NEW, MAR, status=STOPPED), saved(MIDDLE, JAN, status=STOPPED),
                            saved(OLD, label=NONE, status=STOPPED))
        self.assertEqual([i["changes"] for i in result["intervals"]],
                         [[[KEY, STOPPED, JAN, MAR]], [[KEY, STOPPED, "なし", JAN]]])
        self.assertEqual(self.build(saved(NEW, JAN), saved(OLD, "２０２７年 １月"))["intervals"][0]["changes"], [])

    def test_missing_period_is_neither_undetermined_nor_an_inferred_revision(self):
        result = self.build(saved(NEW, MAR), saved(MIDDLE), saved(OLD, JAN))
        self.assertEqual(result["intervals"], [{"changes": [], "compared": 1}]*2)

    def test_unavailable_edition_ends_coverage_and_is_not_skipped(self):
        result = self.build(saved(LATER, MAR), saved(NEW, JAN), saved(MIDDLE, False), saved(OLD, MAR))
        self.assertEqual([e["date"] for e in result["editions"]], [LATER, NEW])
        with self.assertRaises(ValueError):
            self.build(saved(NEW, JAN), saved(MIDDLE, False), saved(OLD, MAR))

    def test_reimport_same_source_uses_latest_extraction_only(self):
        result = self.build(saved(NEW, JAN), saved(NEW, MAR), saved(MIDDLE, JAN), saved(MIDDLE, False), saved(OLD, JAN))
        self.assertEqual(result["intervals"], [{"changes": [], "compared": 2}]*2)
        with self.assertRaises(ValueError):
            self.build(saved(OLD, JAN), saved(NEW, MAR))

    def test_rejects_status_changes_delisting_identity_changes_and_missing_specs(self):
        for replacement in [
            saved(NEW, MAR, status=STOPPED), saved(NEW, MAR, status="③限定出荷（他社品の影響）"),
            saved(NEW, label="エ. －", status="①通常出荷"), saved(NEW, label=UNKNOWN, volume="D．薬価削除予定"),
            saved(NEW, MAR, 規格=""), saved(NEW, MAR, key="1234567F1003"),
            saved(NEW, MAR, 商品名="別錠"), saved(NEW, MAR, 販売メーカー="別会社"),
        ]:
            self.assertEqual(self.build(replacement, saved(OLD, JAN))["intervals"],
                             [{"changes": [], "compared": 1}])
        # A historical pair cannot be linked to a repurposed current ID.
        result = self.build(saved(NEW, MAR, 規格="１０ｍｇ１錠"), saved(MIDDLE, MAR), saved(OLD, JAN))
        self.assertEqual(result["intervals"], [{"changes": [], "compared": 1}]*2)

    def test_blank_volume_cannot_create_a_change(self):
        result = self.build(saved(NEW, label=NONE, volume="－"), saved(OLD, JAN))
        self.assertEqual(result["intervals"], [{"changes": [], "compared": 1}])

    def test_inconsistent_periods_invalid_csv_or_metadata_are_not_skipped(self):
        damaged = saved(MIDDLE, MAR)
        damaged[diff.CSV] += b"!"
        for version in [damaged, saved(MIDDLE, JAN, label=UNKNOWN), saved(MIDDLE, JAN, volume="D．薬価削除予定"),
                        saved(MIDDLE, "未定"), saved(MIDDLE, "不明（2026年）"), saved(MIDDLE, label="不正")]:
            with self.assertRaises(ValueError):
                self.build(saved(NEW, JAN), version, saved(OLD, MAR))
        with self.assertRaises(ValueError):
            self.build(saved(NEW, MAR), saved(OLD, JAN), site=saved(NEW, JAN))

    def test_envelope_and_failed_generation_keep_last_verified_result(self):
        data = self.build(saved(NEW, MAR), saved(OLD, JAN))
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), patch(
                "sys.argv", ["build", "--history", tmp, "--site", tmp, "--output-dir", tmp]):
            with patch.object(diff, "build", return_value=data):
                diff.main()
            path = Path(tmp, "outlook-diff.json")
            envelope = json.loads(path.read_bytes())
            self.assertEqual(sha256(envelope["payload"].encode()).hexdigest(), envelope["sha256"])
            self.assertEqual(json.loads(envelope["payload"]), data)
            with patch.object(diff, "build", side_effect=ValueError), self.assertRaises(ValueError):
                diff.main()
            self.assertEqual(json.loads(path.read_bytes()), envelope)


class OutlookDeliveryTests(unittest.TestCase):
    def test_deployment_omits_stale_diff_when_history_or_build_fails(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/deploy_pages.yml").read_text()
        stage = workflow.split("  prepare_publication:", 1)[1].split("      - uses: actions/upload-pages-artifact@", 1)[0]
        step = stage.split("      - name: 保存した原表の解除・解消見込みを比較", 1)[1].split("      - name:", 1)[0]
        command = textwrap.dedent(step.split("run: |", 1)[1])
        self.assertIn('origin "$SOURCE_COMMIT"', command)
        self.assertIn("python3 scripts/build_outlook_diff.py --history . --site . --output-dir .", command)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "outlook-diff.json"
            shipment = Path(tmp) / "shipment-diff.json"
            shipment.write_text("verified")
            for scenario in ("fetch", "build", "success"):
                with self.subTest(scenario=scenario):
                    out.write_text("stale")
                    script = """
timeout() {
  shift
  if [ "$1" = git ]; then
    [ "$MODE" != fetch ]
    return
  fi
  echo new > outlook-diff.json
  [ "$MODE" = success ]
}
"""
                    result = subprocess.run(["bash", "-e", "-c", script + command], cwd=tmp,
                                            env={"MODE": scenario, "SOURCE_COMMIT": "a" * 40},
                                            capture_output=True, text=True, check=True)
                    self.assertEqual(shipment.read_text(), "verified")
                    if scenario == "success":
                        self.assertEqual(out.read_text().strip(), "new")
                    else:
                        self.assertIn("::warning::", result.stdout)
                        self.assertFalse(out.exists())
