"""Local, synthetic MHLW editions. Do not depend on a real Git checkout or today's date."""
import csv
from contextlib import redirect_stdout
from functools import partial
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import subprocess
import textwrap
import unittest
from unittest.mock import patch

import build_shipment_diff as diff
from validate_supply_data import REQUIRED_COLUMNS, validate_csv


OLD, NEW = "2026-11-20", "2026-11-24"
NORMAL, DECREASE, INCREASE = "A．出荷量通常", "B．出荷量減少", "Aプラス．出荷量増加"
KEY = "1234567F1001"


def drug(key=KEY, volume=NORMAL, **fields):
    return {
        "商品名": "検証用錠５ｍｇ", "一般名": "試験成分", "規格": "５ｍｇ１錠",
        "製造メーカー": "甲製薬", "販売メーカー": "乙製薬", "YJコード": key,
        "供給状況": "①通常出荷", "更新日": OLD.replace("-", "/"), "薬効分類": "試験", "理由": "７．－",
        "代替候補": "解除/解消見込み: エ. － / 出荷量状況: " + volume, **fields,
    }


def edition(day, *rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=REQUIRED_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    raw = output.getvalue().encode("utf-8-sig")
    digest = sha256(day.encode()).hexdigest()
    return {
        diff.CSV: raw,
        "version.json": json.dumps({"mhlw_excel_date": day}).encode(),
        "mhlw_source.json": json.dumps({"excel_date": day, "sha256": digest}).encode(),
        "specification_differences.json": json.dumps({
            "schema_version": 1, "differences": {},
            "source_date": day, "source_sha256": digest, "csv_sha256": sha256(raw).hexdigest(),
        }).encode(),
    }


def snap(day, *rows):
    return diff.snapshot(edition(day, *rows).__getitem__)


class ShipmentDiffTests(unittest.TestCase):
    def setUp(self):
        # Only scale the CSV size limit for tiny fixtures. Keep all semantic checks.
        checker = patch.object(diff, "validate_csv", partial(validate_csv, min_rows=1))
        checker.start()
        self.addCleanup(checker.stop)

    def test_status_preserving_changes_are_sorted_by_exact_key(self):
        second, third = "1234567F1002", "1234567F1003"
        old = snap(OLD, drug(third), drug(second, DECREASE), drug())
        new = snap(NEW, drug(second, INCREASE), drug(KEY, DECREASE), drug(third))
        result = diff.compare(old, new)
        self.assertEqual((result["compared"], result["total"]), (3, 3))
        self.assertEqual(result["changes"], [
            [KEY, "①通常出荷", NORMAL, DECREASE],
            [second, "①通常出荷", DECREASE, INCREASE],
        ])
        self.assertEqual(result["previous"], old[0])
        self.assertEqual(result["current"], new[0])

    def test_changed_or_incomplete_identity_and_status_changes_are_excluded(self):
        stable = drug("1234567F1002")
        old = snap(OLD, drug(), stable, drug("X00001"))
        for replacement in [
            drug("1234567F1003", DECREASE), drug(KEY, DECREASE, 商品名="別の錠剤"),
            drug(KEY, DECREASE, 一般名="別成分"),
            drug(KEY, DECREASE, 製造メーカー="丙製薬"), drug(KEY, DECREASE, 販売メーカー="丙製薬"),
            drug(KEY, DECREASE, 規格="１０ｍｇ１錠"), drug(KEY, DECREASE, 規格=""),
            drug(KEY, DECREASE, 供給状況="②限定出荷（自社の事情）"),
            drug(KEY, "D．薬価削除予定"),
        ]:
            with self.subTest(replacement=replacement):
                new = snap(NEW, stable, replacement, drug("X00001", DECREASE))
                result = diff.compare(old, new)
                self.assertEqual((result["compared"], result["total"]), (1, 3))
                self.assertEqual(result["changes"], [])

    def test_missing_volume_is_excluded_within_the_csv_quality_limit(self):
        # One blank among 1,001 respects the production validator's 0.1% cap.
        others = [drug(f"1234567F{i:04d}") for i in range(1, 1001)]
        result = diff.compare(snap(OLD, drug(), *others), snap(NEW, drug(volume="－"), *others))
        self.assertEqual((result["compared"], result["total"]), (1000, 1001))
        self.assertEqual(result["changes"], [])

    def test_retained_specification_cannot_mask_changed_original(self):
        raw = edition(NEW, drug(KEY, DECREASE))
        name = "specification_differences.json"
        metadata = json.loads(raw[name])
        metadata["differences"][KEY] = {"source": "１０ｍｇ１錠", "retained": "５ｍｇ１錠"}
        raw[name] = json.dumps(metadata)
        with self.assertRaisesRegex(ValueError, "共通品目"):
            diff.compare(snap(OLD, drug()), diff.snapshot(raw.__getitem__))
        metadata["differences"][KEY]["retained"] = "１０ｍｇ１錠"
        raw[name] = json.dumps(metadata)
        with self.assertRaisesRegex(ValueError, "規格の対応"):
            diff.snapshot(raw.__getitem__)

    def test_no_common_measurement_is_not_zero_changes(self):
        for previous in [drug("1234567F2222"), drug(volume="－"), drug(volume="D．薬価削除予定")]:
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                diff.compare(snap(OLD, previous), snap(NEW, drug()))
        self.assertEqual(diff.compare(snap(OLD, drug()), snap(NEW, drug()))["changes"], [])

    def test_missing_specs_and_different_limited_categories_are_not_comparable(self):
        for previous, current in [
            (drug(規格=""), drug(volume=DECREASE, 規格="")),
            (drug(供給状況="②限定出荷（自社の事情）"), drug(volume=DECREASE, 供給状況="③限定出荷（他社品の影響）")),
        ]:
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                diff.compare(snap(OLD, previous), snap(NEW, current))

    def test_rejects_missing_invalid_and_duplicate_values(self):
        for rows in [(drug(), drug()), (drug(""),), (drug("bad"),), (drug(供給状況="？"),),
                     (drug(volume="未対応"),), (drug(代替候補=""),), (drug(更新日="2030/01/01"),)]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                snap(NEW, *rows)
        for filename in edition(NEW, drug()):
            files = edition(NEW, drug())
            del files[filename]
            with self.subTest(missing=filename), self.assertRaises(KeyError):
                diff.snapshot(files.__getitem__)

    def test_each_edition_must_bind_csv_and_source_to_the_same_date_and_digest(self):
        for filename, field, value in [
            ("version.json", "mhlw_excel_date", OLD),
            ("mhlw_source.json", "excel_date", "2026-02-31"),
            ("specification_differences.json", "source_date", OLD),
            ("specification_differences.json", "source_sha256", "0"*64),
            ("specification_differences.json", "csv_sha256", "1"*64),
        ]:
            files = edition(NEW, drug())
            files[filename] = json.dumps({**json.loads(files[filename]), field: value}).encode()
            with self.subTest(field=field), self.assertRaises(ValueError):
                diff.snapshot(files.__getitem__)

    def test_rejects_same_day_reversed_editions_and_reuse_of_one_source(self):
        old, new = snap(OLD, drug()), snap(NEW, drug(volume=DECREASE))
        for previous, current in [(new, old), (old, old), (old, ({**new[0], "source": old[0]["source"]}, new[1]))]:
            with self.subTest(current=current), self.assertRaises(ValueError):
                diff.compare(previous, current)

    def from_history(self, site, *editions):
        def read_git(cmd):
            if cmd[3] == "log":
                self.assertIn("--first-parent", cmd)
                return "\n".join(map(str, range(len(editions)))).encode()
            self.assertEqual(cmd[3], "show")
            index, filename = cmd[4].split(":")
            return editions[int(index)][filename]

        with tempfile.TemporaryDirectory() as temp, patch.object(diff.subprocess, "check_output", read_git):
            for filename, data in site.items():
                (Path(temp) / filename).write_bytes(data)
            return diff.build(Path(temp), Path(temp))

    def test_same_day_import_is_not_a_previous_edition(self):
        current = edition(NEW, drug(volume=DECREASE))
        earlier = edition(NEW, drug(volume=INCREASE))
        result = self.from_history(current, current, earlier, edition(OLD, drug()))
        self.assertEqual(result["previous"]["date"], OLD)
        self.assertEqual(result["changes"], [[KEY, "①通常出荷", NORMAL, DECREASE]])
        with self.assertRaises(ValueError):
            self.from_history(current, current, earlier)

    def test_never_skips_corrupt_previous_edition_or_mismatched_tip(self):
        current, old = edition(NEW, drug()), edition(OLD, drug())
        corrupt = edition("2026-11-23", drug())
        corrupt[diff.CSV] += b"tamper"
        with self.assertRaises(ValueError):
            self.from_history(current, current, corrupt, old)
        with self.assertRaises(ValueError):
            self.from_history(current, edition(NEW, drug(volume=INCREASE)), old)

    def test_deploy_without_history_removes_stale_comparison_and_warns(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/deploy_pages.yml").read_text()
        step = workflow.split("      - name: 保存した原表の前版と出荷量を比較", 1)[1].split("      - name:", 1)[0]
        self.assertIn("python3 scripts/build_shipment_diff.py", step)
        command = textwrap.dedent(step.split("run: |", 1)[1])
        with tempfile.TemporaryDirectory() as temp:
            previous = Path(temp, "shipment-diff.json")
            previous.write_text("stale")
            # Simulate network failure locally. No git traffic.
            result = subprocess.run(["bash", "-e", "-c", "timeout() { return 124; }\n" + command],
                                    cwd=temp, capture_output=True, check=True, text=True)
            self.assertIn("::warning::", result.stdout)
            self.assertFalse(previous.exists())

    def test_output_digest_and_stability_even_with_no_changes(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            args = ["build", "--history", tmp, "--site", tmp, "--output-dir", tmp]
            result = diff.compare(snap(OLD, drug()), snap(NEW, drug()))
            with patch("sys.argv", args), patch.object(diff, "build", return_value=result):
                diff.main()
                output = Path(tmp, "shipment-diff.json")
                first = output.read_bytes()
                envelope = json.loads(first)
                self.assertEqual(sha256(envelope["payload"].encode()).hexdigest(), envelope["sha256"])
                self.assertEqual(json.loads(envelope["payload"]), result)
                diff.main()
                self.assertEqual(first, output.read_bytes())
            with patch("sys.argv", args), patch.object(diff, "build", side_effect=ValueError):
                with self.assertRaises(ValueError):
                    diff.main()
                self.assertEqual(first, output.read_bytes())
