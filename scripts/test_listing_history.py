"""First listings and major transitions must come from consistent source editions."""
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_listing_history as history
from test_shipment_diff import drug, edition, snap, KEY, OLD, NEW
from validate_supply_data import validate_csv


OTHER = "1234567F1002"
NORMAL = "①通常出荷"
LIMITED = "②限定出荷（自社の事情）"
LIMITED_OTHER = "③限定出荷（他社品の影響）"
STOP = "⑤供給停止"
LATER = "2026-11-25"


class ListingHistoryTests(unittest.TestCase):
    def setUp(self):
        checker = patch("build_shipment_diff.validate_csv", partial(validate_csv, min_rows=1))
        checker.start()
        self.addCleanup(checker.stop)

    def test_existing_new_flag_and_newly_listed_are_distinct(self):
        older = snap(OLD, drug())
        current = snap(NEW, drug(今回更新="New"), drug(OTHER), drug("X00001"))
        out = history.advance(history.baseline(older, set()), older, current)
        self.assertEqual(out["first"], {OTHER: NEW})
        self.assertEqual(out["changes"], {})
        self.assertEqual(history.advance(out, current, current), out)
        after = snap(LATER, drug(), drug(OTHER, 供給状況=STOP))
        result = history.advance(out, current, after)
        self.assertEqual(result["first"], {OTHER: NEW})
        self.assertEqual(result["changes"], {OTHER: [LATER, NORMAL, STOP]})

    def test_minor_change_keeps_original_transition_and_recovery_replaces_it(self):
        older = snap(OLD, drug())
        current = snap(NEW, drug(供給状況=LIMITED))
        later = snap(LATER, drug(供給状況=LIMITED_OTHER))
        out = history.advance(history.baseline(older, set()), older, current)
        result = history.advance(out, current, later)
        self.assertEqual(result["changes"], {KEY: [NEW, NORMAL, LIMITED]})
        recovered = history.advance(result, later, snap("2026-11-26", drug()))
        self.assertEqual(recovered["changes"], {KEY: ["2026-11-26", LIMITED_OTHER, NORMAL]})

    def test_known_or_relisted_yj_is_never_new(self):
        older = snap(OLD, drug(), drug(OTHER))
        absent = snap(NEW, drug())
        later = snap(LATER, drug(), drug(OTHER, 供給状況=STOP))
        out = history.advance(history.baseline(older, set()), older, absent)
        self.assertEqual(out["retired"], [OTHER])
        for ledger in [out, history.baseline(absent, {KEY, OTHER})]:
            result = history.advance(ledger, absent, later)
            self.assertFalse(result["changes"] or result["first"] or result["retired"])

    def test_identity_mismatch_does_not_transfer_history(self):
        older = snap(OLD, drug())
        current = snap(NEW, drug(), drug(OTHER))
        out = history.advance(history.baseline(older, set()), older, current)
        for field in ("商品名", "一般名", "規格", "製造メーカー", "販売メーカー"):
            with self.subTest(field=field):
                later = snap(LATER, drug(), drug(OTHER, 供給状況=STOP, **{field: "別製品"}))
                result = history.advance(out, current, later)
                self.assertFalse(result["changes"] or result["first"])

    def test_reject_wrong_input_version_and_inconsistent_history(self):
        older = snap(OLD, drug())
        current = snap(NEW, drug())
        ledger = history.baseline(older, set())
        with self.assertRaises(ValueError):
            history.advance(ledger, older, ({**older[0], "source": "b" * 64}, older[1]))
        with self.assertRaises(ValueError):
            history.advance(ledger, older, snap(OLD, drug(供給状況=STOP)))
        with self.assertRaises(ValueError):
            history.advance(ledger, current, older)
        with self.assertRaises(ValueError):
            history.advance({**ledger, "first": {KEY: NEW}}, older, current)

    def test_next_import_replays_missed_edition_from_git(self):
        older = snap(OLD, drug())
        previous = edition(OLD, drug())
        head = edition(NEW, drug(), drug(OTHER, 供給状況=LIMITED))
        head[history.FILE] = json.dumps(history.baseline(older, set())).encode()

        def git(command):
            if command[3] == "log":
                return b"before\nhead\n"
            self.assertEqual(command[3], "show")
            commit, name = command[-1].split(":")
            return {"before": previous, "head": head, "HEAD": head}[commit][name]

        with tempfile.TemporaryDirectory() as folder, patch.object(history.subprocess, "check_output", git):
            root = Path(folder)
            for name, raw in edition(LATER, drug(), drug(OTHER)).items():
                (root / name).write_bytes(raw)
            result = history.build(root)
            self.assertEqual(result["first"], {OTHER: NEW})
            self.assertEqual(result["changes"], {OTHER: [LATER, LIMITED, NORMAL]})
            head[history.FILE] = json.dumps(history.advance(history.baseline(older, set()),
                                                            older, history.snapshot(head.__getitem__))).encode()
            self.assertEqual(history.build(root), result)


if __name__ == "__main__":
    unittest.main()
