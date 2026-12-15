import csv
import datetime as dt
import io
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
import tempfile
import unittest
from pathlib import Path

from validate_supply_data import ALLOWED_STATUSES, REQUIRED_COLUMNS, main, validate_csv


class ValidateSupplyDataTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.path = Path(self.tempdir.name) / "drugs.csv"

    def row(self, **overrides):
        row = {column: "値" for column in REQUIRED_COLUMNS}
        row.update({
            "商品名": "テスト錠", "一般名": "テスト成分", "製造メーカー": "テスト製薬",
            "販売メーカー": "", "供給状況": next(iter(ALLOWED_STATUSES)),
            "理由": "７．－",
            "代替候補": "解除/解消見込み: エ. － / 出荷量状況: A．出荷量通常",
            "更新日": "2026/08/01", "ステータス更新日": "2026/08/01",
            "YJコード": "1234567A1234", "薬価": "",
        })
        row.update(overrides)
        return row

    def write(self, rows, headers=REQUIRED_COLUMNS):
        with self.path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def errors(self):
        return validate_csv(self.path, today=dt.date(2026, 8, 3),
                            min_rows=1, max_rows=10, max_age_days=7)[0]

    def test_valid_csv(self):
        self.write([self.row()])
        self.assertEqual(self.errors(), [])

    def test_schema_status_and_identifier_failures_are_rejected(self):
        headers = [column for column in REQUIRED_COLUMNS if column != "理由"]
        self.write([
            self.row(供給状況="⑥未知", YJコード="BAD"),
            self.row(商品名="別の薬", 供給状況="⑥未知", YJコード="BAD"),
        ], headers=headers)
        errors = "\n".join(self.errors())
        self.assertIn("必須列", errors)
        self.assertIn("未対応", errors)
        self.assertIn("YJコード形式", errors)
        self.assertIn("YJコードが重複", errors)

    def test_unknown_publication_codes_and_shifted_metadata_are_rejected(self):
        self.write([
            self.row(
                理由="９．未知",
                代替候補="解除/解消見込み: オ. 未知 / 出荷量状況: E．未知",
            ),
            self.row(
                商品名="列ずれテスト錠", YJコード="1234567A1235",
                代替候補="A．出荷量通常",
            ),
        ])
        errors = "\n".join(self.errors())
        self.assertIn("未対応または空の理由区分", errors)
        self.assertIn("未対応の解除・解消見込み区分", errors)
        self.assertIn("未対応の出荷量状況区分", errors)
        self.assertIn("複合形式が不正", errors)

    def test_invalid_and_future_dates_are_rejected(self):
        self.write([self.row(更新日="2026-07-01", ステータス更新日="2026/08/10")])
        errors = "\n".join(self.errors())
        self.assertIn("更新日の日付形式", errors)
        self.assertIn("ステータス更新日が未来日", errors)

    def test_source_missing_volume_is_retained_with_a_strict_rate_guard(self):
        rows = [self.row(YJコード=f"1234567A{i:04d}") for i in range(1000)]
        rows[0]['代替候補'] = '解除/解消見込み: エ. － / 出荷量状況: －'
        self.write(rows)
        errors, summary = validate_csv(self.path, today=dt.date(2026, 8, 3),
                                       min_rows=1, max_rows=2000)
        self.assertEqual(errors, [])
        self.assertEqual(summary['missing_shipment_volume'], 1)
        self.assertEqual(summary['missing_shipment_volume_rate'], 0.1)
        self.assertIn('出荷量状況: －', self.path.read_text())
        rows[1]['代替候補'] = rows[0]['代替候補']
        self.write(rows)
        errors, _ = validate_csv(self.path, today=dt.date(2026, 8, 3),
                                 min_rows=1, max_rows=2000)
        self.assertTrue(any('出荷量状況の記載なし率' in e for e in errors))

    def test_unknown_or_empty_volume_does_not_become_a_missing_marker(self):
        for value in ('', '-', '不明', 'E．未知'):
            with self.subTest(value=value):
                self.write([self.row(代替候補=f'解除/解消見込み: エ. － / 出荷量状況: {value}')])
                self.assertTrue(any('未対応の出荷量状況区分' in e for e in self.errors()))

    def test_stale_data_is_rejected(self):
        self.write([self.row(更新日="2026/07/01", ステータス更新日="2026/07/01")])
        self.assertTrue(any("データが古すぎます" in error for error in self.errors()))

    def business_day_errors(self, newest, today, limit=3):
        self.write([self.row(更新日=newest, ステータス更新日=newest)])
        return validate_csv(self.path, today=today, min_rows=1, max_rows=10, max_age_days=4,
                            max_age_business_days=limit)[0]

    def test_business_day_freshness_ignores_holiday_closures(self):
        # 2026年9月19〜23日は土日・敬老の日・国民の休日・秋分の日。
        self.assertEqual(self.business_day_errors("2026/09/18", dt.date(2026, 9, 24)), [])
        self.assertTrue(any("データが古すぎます" in error for error in
                            self.errors_calendar("2026/09/18", dt.date(2026, 9, 24))))

    def test_business_day_freshness_still_rejects_stalled_updates(self):
        errors = self.business_day_errors("2026/09/07", dt.date(2026, 9, 11))
        self.assertTrue(any("経過 4営業日" in error and "許容 3営業日" in error for error in errors))
        self.assertEqual(self.business_day_errors("2026/09/07", dt.date(2026, 9, 10)), [])

    def test_business_day_freshness_outside_supported_years_fails_closed(self):
        errors = self.business_day_errors("2099/12/28", dt.date(2100, 1, 5))
        self.assertTrue(any("営業日で判定できません" in error for error in errors))

    def errors_calendar(self, newest, today):
        self.write([self.row(更新日=newest, ステータス更新日=newest)])
        return validate_csv(self.path, today=today, min_rows=1, max_rows=10, max_age_days=4)[0]

    def test_missing_sales_maker_rate_can_be_guarded_without_guessing_values(self):
        self.write([
            self.row(),
            self.row(商品名="別の薬", YJコード="1234567A1235", 販売メーカー="テスト販売"),
        ])
        errors, summary = validate_csv(
            self.path, today=dt.date(2026, 8, 3), min_rows=1, max_rows=10, max_age_days=7,
            max_missing_sales_maker_rate=40.0)
        self.assertEqual(50.0, summary["missing_sales_maker_rate"])
        self.assertTrue(any("記載なし率が上限" in error for error in errors))

    def run_daily_check(self, previous):
        summary = self.path.with_name("summary.md")
        summary.write_text("先行する記録\n", encoding="utf-8")
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), \
                redirect_stdout(output), redirect_stderr(output):
            result = main(["--csv", str(self.path), "--previous-csv", str(previous),
                           "--min-rows", "1", "--max-age-days", "100000"])
        return result, output.getvalue(), summary.read_text(encoding="utf-8")

    def test_daily_summary_distinguishes_new_lost_and_ongoing_blanks_by_id(self):
        rows = [self.row(商品名="同じ品名", YJコード=f"1234567{i:05d}", 薬価="10",
                         販売メーカー="販売元") for i in range(1000)]
        rows[1]["販売メーカー"] = ""
        rows[2]["薬価"] = ""
        self.write(rows)
        previous = self.path.rename(self.path.with_name("previous.csv"))
        rows[0]["販売メーカー"] = " "
        rows[1]["薬価"] = ""
        rows[3] = self.row(YJコード="X00001")
        self.write(list(reversed(rows)))
        result, output, summary = self.run_daily_check(previous)
        self.assertEqual(0, result)
        self.assertIn("::warning::販売メーカー　新規品目の空欄1件、既存値の消失1件、前回から継続1件", output)
        self.assertIn("薬価　新規品目の空欄1件、既存値の消失1件、前回から継続1件", summary)
        self.assertTrue(summary.startswith("先行する記録\n"))
        self.assertNotIn("同じ品名", summary)
        self.assertNotIn("X00001", summary)

    def test_daily_warning_headroom_and_limit(self):
        rows = [self.row(YJコード=f"1234567{i:05d}", 薬価="10", 販売メーカー="販売元")
                for i in range(1000)]
        for blank_count in (9, 10, 40, 41):
            with self.subTest(blank_count=blank_count):
                for row in rows[:blank_count]:
                    row["販売メーカー"] = ""
                self.write(rows)
                result, output, summary = self.run_daily_check(self.path)
                self.assertEqual(int(blank_count > 40), result)
                self.assertEqual(10 <= blank_count <= 40, "::warning::販売元（確認済み除外後）" in output)
                self.assertIn(f"残り{45 - blank_count}件", summary)
                self.assertIn("残り60件", summary)
                self.assertIn(f"残り{40 - blank_count}件" if blank_count <= 40 else "1件超過", summary)

    def test_missing_or_ambiguous_previous_csv_does_not_invent_new_blanks(self):
        previous = self.path.with_name("previous.csv")
        rows = [self.row(薬価="10", 販売メーカー="販売元")]
        for problem in ("absent", "missing_column", "duplicate_id"):
            with self.subTest(problem=problem):
                if problem == "missing_column":
                    self.write(rows, headers=("YJコード", "薬価"))
                    self.path.rename(previous)
                elif problem == "duplicate_id":
                    self.write(rows * 2)
                    self.path.replace(previous)
                self.write(rows)
                result, output, summary = self.run_daily_check(previous)
                self.assertEqual(0, result)
                self.assertIn("::warning::前回または今回のCSV", output)
                self.assertIn("内訳は不明", summary)
                self.assertNotIn("新規品目の空欄", summary)

    def test_default_sales_maker_limit_tolerates_one_new_blank_but_stops_bulk_loss(self):
        # 2026-09-26: 販売元記載のない新規1品目で 558/16,403件=3.4018% となり、旧上限3.4%で停止した。
        import validate_supply_data as vsd
        rows = [self.row(商品名=f"薬{i}", YJコード=f"1234567{i:05d}", 薬価="10",
                         販売メーカー="" if i < 558 else "販売元") for i in range(16403)]
        self.write(rows)
        with mock.patch.object(sys, "argv", ["x"]):
            self.assertEqual(0, vsd.main(["--csv", str(self.path), "--min-rows", "1", "--max-rows", "30000",
                                          "--max-age-days", "100000"]))
        rows = [dict(row, 販売メーカー="") for row in rows[:800]] + rows[800:]
        self.write(rows)
        self.assertNotEqual(0, vsd.main(["--csv", str(self.path), "--min-rows", "1", "--max-rows", "30000",
                                         "--max-age-days", "100000"]))

    def test_reviewed_gas_missing_sales_does_not_weaken_other_missing_checks(self):
        rows = [self.row(商品名=f"薬{i}", YJコード=f"1234567{i:05d}", 薬価="10",
                         販売メーカー="" if i < 40 else "販売元") for i in range(999)]
        rows.append(self.row(商品名="液化酸素", YJコード="X00001", 製造メーカー="会社A", 販売メーカー="", 薬価="10"))
        reviewed = {'X00001': {'name': '液化酸素', 'manufacturer': '会社A'}}
        kwargs = dict(today=dt.date(2026, 8, 3), min_rows=1, max_rows=2000,
                      max_missing_sales_maker_rate=4.0, reviewed_missing_sales=reviewed)
        self.write(rows)
        errors, summary = validate_csv(self.path, **kwargs)
        self.assertEqual([], errors)
        self.assertEqual(1, summary['reviewed_missing_sales'])
        reviewed['X00001']['exclude_from_limit'] = False
        errors, summary = validate_csv(self.path, **kwargs)
        self.assertEqual(0, summary['reviewed_missing_sales'])
        self.assertTrue(any('記載なし率が上限' in e for e in errors))
        reviewed['X00001']['exclude_from_limit'] = True
        rows[40]['販売メーカー'] = ''
        self.write(rows)
        self.assertTrue(any('記載なし率が上限' in e for e in validate_csv(self.path, **kwargs)[0]))
        rows[40]['販売メーカー'] = '販売元'
        rows[-1]['製造メーカー'] = '別会社'
        self.write(rows)
        self.assertTrue(any('識別情報が変わりました' in e for e in validate_csv(self.path, **kwargs)[0]))

    def test_verified_gas_seller_must_match_and_cannot_be_exempted(self):
        reviewed = {'X00026': {'name': '液化酸素', 'manufacturer': '会社A',
                               'verified_seller': '会社B', 'exclude_from_limit': False}}
        for seller in ('会社B', '', '会社A'):
            with self.subTest(seller=seller):
                self.write([self.row(商品名='液化酸素', YJコード='X00026', 製造メーカー='会社A',
                                     販売メーカー=seller, 薬価='10')])
                errors, summary = validate_csv(self.path, today=dt.date(2026, 8, 3), min_rows=1,
                                               reviewed_missing_sales=reviewed)
                self.assertEqual(0, summary['reviewed_missing_sales'])
                if seller == '会社B':
                    self.assertEqual([], errors)
                else:
                    self.assertTrue(any('確認済み販売元が一致しません: X00026' in e for e in errors))

    def test_reviewed_missing_sales_still_has_an_overall_cap(self):
        rows = [self.row(商品名=f"薬{i}", YJコード=f"1234567{i:05d}", 薬価="10",
                         販売メーカー="" if i < 36 else "販売元") for i in range(990)]
        reviewed = {}
        for i in range(10):
            code = f'X{i:05d}'
            rows.append(self.row(商品名="液化酸素", YJコード=code, 製造メーカー="会社A", 販売メーカー="", 薬価="10"))
            reviewed[code] = {'name': '液化酸素', 'manufacturer': '会社A'}
        self.write(rows)
        errors, _ = validate_csv(self.path, today=dt.date(2026, 8, 3), min_rows=1, max_rows=2000,
                                 max_missing_sales_maker_rate=4.0, reviewed_missing_sales=reviewed)
        self.assertTrue(any('全体率が上限' in e for e in errors))

    def test_maker_document_noise_and_invalid_prices_are_rejected(self):
        self.write([self.row(
            製造メーカー="会社名 本注意事項等情報を使用している製造販売業者一覧表",
            薬価="無料",
        )])
        errors = "\n".join(self.errors())
        self.assertIn("外部文書の説明文", errors)
        self.assertIn("薬価が正の数値ではない", errors)

    def test_remote_compatibility_can_defer_new_maker_noise_rule(self):
        self.write([self.row(
            製造メーカー="会社名 本注意事項等情報を使用している製造販売業者一覧表",
        )])
        errors, _ = validate_csv(
            self.path, today=dt.date(2026, 8, 3), min_rows=1, max_rows=10,
            max_age_days=7, reject_maker_noise=False)
        self.assertFalse(any("外部文書の説明文" in error for error in errors))

    def test_missing_price_rate_can_be_guarded(self):
        self.write([
            self.row(),
            self.row(商品名="別の薬", YJコード="1234567A1235", 薬価="10.5"),
        ])
        errors, summary = validate_csv(
            self.path, today=dt.date(2026, 8, 3), min_rows=1, max_rows=10, max_age_days=7,
            max_missing_price_rate=40.0)
        self.assertEqual(50.0, summary["missing_price_rate"])
        self.assertTrue(any("薬価の記載なし率が上限" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
