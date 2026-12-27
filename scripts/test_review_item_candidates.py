import contextlib
import csv
from datetime import date
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import review_item_candidates as review

YJ = '1234567F1234'
ITEM = f'https://kyokyu-navi.jp/items/{YJ}.html'
PDF = 'https://med.sawai.co.jp/news/notice.pdf'
DAY = '2024-07-01'
NORMAL, LIMITED = '①通常出荷', '②限定出荷（自社の事情）'


class CandidateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = Path(folder.name) / "site"
        (self.site / "items").mkdir(parents=True)
        self.gsc = self.site.parent / "pages.csv"
        self.html = self.site.parent / "review.html"
        self.item = self.site / "items" / f"{YJ}.html"
        self.row = {"YJコード": YJ, "商品名": "試験錠１０ｍｇ", "供給状況": LIMITED,
                    "製造メーカー": "沢井製薬", "販売メーカー": "沢井製薬"}
        self.event = {"yj": YJ, "name": self.row["商品名"], "date": "2024/07/01",
                      "from": NORMAL, "to": LIMITED}
        self.notice = {
            "id": "test", "maker": "沢井製薬", "title": "出荷に関するお知らせ",
            "announced_at": "2024-06", "listed_at": "2024-06-25", "verified_at": DAY,
            "url": PDF, "sha256": "a" * 64, "targets": [{
                "yj_code": YJ, "product_name": self.row["商品名"], "scope": "package",
                "packages": [{"package": "PTP100錠"}],
            }]}
        self.write("version", {"version": 202407011010, "mhlw_excel_date": "2024-06-28"})
        self.write("mhlw_source", {"excel_date": "2024-06-28",
                                   "url": "https://www.mhlw.go.jp/content/10800000/240628iyakuhinkyoukyu.xlsx"})
        self.write("manufacturer_bulletins", {"schema_version": 1, "items": []})

    def write(self, name, data):
        (self.site / f"{name}.json").write_text(json.dumps(data), encoding='utf-8')

    def collect(self, events=(), notices=(), rows=None):
        with (self.site / "drugs_app_ready.csv").open('w', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(self.row))
            writer.writeheader()
            writer.writerows(rows or [self.row])
        self.write("status_changes", events)
        self.write("manufacturer_notices", {"schema_version": 1, "notices": notices})
        return review.collect(self.site)

    def test_separate_publication_and_detection_merged_by_exact_yj(self):
        report = self.collect([self.event], [self.notice])
        self.assertEqual((report.start, report.end, report.excel), ("2024-06-25", DAY, "2024-06-28"))
        row, = report.rows
        self.assertFalse(row.page)
        self.assertEqual([s.label for s in row.sources], ["検知", "掲載"])
        self.assertIn("通常出荷 → 限定出荷", row.sources[0].title)
        self.assertIn("PTP100錠", row.sources[1].title)
        self.assertIn(PDF, review.markdown(report))
        self.assertNotIn(ITEM, review.html_report(report))
        self.item.write_text('existing')
        report = self.collect(notices=[self.notice, dict(self.notice, id='two', url=PDF+'?new')])
        self.assertEqual(report.rows[0].page, ITEM)
        self.assertEqual(len(report.rows[0].sources), 2)
        self.assertIn("既存ページの補足候補　1品目", review.markdown(report))
        self.assertEqual(self.item.read_text(), 'existing')

    def test_skip_ambiguous_and_mismatching_changes(self):
        for events in ([dict(self.event, name='別規格')], [dict(self.event, date='2024/06/24')],
                       [dict(self.event, date='2024/07/02')], [dict(self.event, to=NORMAL)],
                       [dict(self.event, **{'from': '③限定出荷（他社品の影響）'})],
                       [self.event, dict(self.event, to="⑤供給停止")]):
            self.assertFalse(self.collect(events).rows)
        self.assertFalse(self.collect([self.event], [self.notice],
                                      [self.row, self.row, dict(self.row, YJコード="1234567F4321")]).rows)

    def test_skip_unverified_and_partial_dates(self):
        for n in (dict(self.notice, observed_source_sha256='b'*64),
                  dict(self.notice, url="https://med.sawai.co.jp.example.com/test.pdf"),
                  dict(self.notice, maker="エーザイ"), dict(self.notice, listed_at="2024-06-24"),
                  dict(self.notice, verified_at="2024-07-02"),
                  dict(self.notice, targets=[dict(self.notice['targets'][0], product_name="試験錠２０ｍｇ")])):
            self.assertFalse(self.collect(notices=[n]).rows)
        del self.notice['listed_at']
        self.assertFalse(self.collect(notices=[self.notice]).rows)
        self.notice["announced_at"] = "2024-06-30"
        self.assertEqual(self.collect(notices=[self.notice]).rows[0].sources[0].label, '発表')
        self.write("manufacturer_bulletins", {"schema_version": 1, "items": [{"url": PDF, "sha256": 'b'*64}]})
        report = self.collect(notices=[self.notice])
        self.assertEqual((report.withheld, len(report.rows)), (1, 0))
        self.write("manufacturer_bulletins", {"schema_version": 1, "items": [],
                                              "document_checks": [{"url": PDF, "status": "failed"}]})
        self.assertFalse(self.collect(notices=[self.notice]).rows)

    def test_missing_inputs_are_failures(self):
        self.collect()
        (self.site / "manufacturer_bulletins.json").unlink()
        with self.assertRaises(ValueError):
            review.collect(self.site)
        self.write("version", {"version": "invalid"})
        with self.assertRaises(ValueError):
            review.collect(self.site)

    def test_sanitize_summary_and_local_report(self):
        self.notice["title"] = '<script>alert(1)</script> ![link](https://foo.invalid)'
        report = self.collect(notices=[self.notice])
        for text in (review.markdown(report), review.html_report(report)):
            self.assertNotIn('<script>', text)
            self.assertIn(PDF, text)
        self.assertNotIn('![link]', review.markdown(report))

    def test_daily_review_collapses_long_sections_without_losing_the_last_candidate(self):
        source = review.Source(DAY, "掲載", "案内", PDF)
        rows = [review.Candidate(f"1234567F{i:04}", f"品目{i}", "通常出荷", "", [source]) for i in range(1, 24)]
        review_text = review.markdown(review.Report(DAY, DAY, DAY, PDF, rows, 0))
        first, rest = review_text.split("<details>")
        self.assertIn("品目20", first)
        self.assertNotIn("品目21", first)
        self.assertIn("品目23", rest.split("</details>")[0])
        self.assertNotIn("省略しました", review_text)

    def test_japanese_comparison_and_zero_distinct_from_absence(self):
        self.gsc.write_text('上位のページ,過去 7 日間の表示回数,前の 7 日間の表示回数,過去7日間のクリック数,前の7日間のクリック数\n'
                            f'{ITEM},"1,003",0,12,20\n{ITEM}?q=other,999,0,1,0\n', encoding="utf-8-sig")
        search = review.search_export(self.gsc, date(2024, 6, 25), date(2024, 7, 1))
        self.assertIn('2024-06-18〜2024-06-24', search.periods)
        self.assertEqual(search.metrics, {YJ: [('表示', 0, 1003), ('クリック', 20, 12)]})
        report = self.collect(notices=[self.notice])
        html = review.html_report(report, search)
        self.assertIn('0 → 1,003（+1,003）', html)
        self.assertIn('20 → 12（-8）', html)
        self.assertNotIn('q=other', html)
        self.assertIn('集計行なし</td>', review.html_report(report, review.Search("同期間", {})))
        with self.assertRaises(ValueError):
            review.search_export(self.gsc, date(2024, 6, 26), date(2024, 7, 1))

    def test_positive_impression_top_three_only_with_local_links_and_unchanged_rows(self):
        report = self.collect([self.event])
        base, = report.rows
        report.rows[:] = [review.Candidate(f'1234567F123{i}', f'項目{i}', base.current, '', base.sources)
                          for i in range(7)]
        search = review.Search("比較", {row.yj: [("表示", 1000, after), ("クリック", 0, 9999)]
                                          for row, after in zip(report.rows, (1000, 999, 1001, 1099, 1010, 3000))})
        self.assertFalse(review.search_leaders(report, review.Search("未取得", {})))
        self.assertNotIn("Google表示の増加", review.html_report(report))
        html = review.html_report(report, search)
        self.assertIn("Google表示の増加 上位3品目", html)
        self.assertIn("1,000 → 3,000（+2,000）", html)
        self.assertEqual(html.count('href="#item-'), 3)
        self.assertLess(html.index('href="#item-1234567F1235"'), html.index('href="#item-1234567F1233"'))
        self.assertIn('href="#item-1234567F1234"', html)
        self.assertLess(html.index('id="item-1234567F1230"'), html.index('id="item-1234567F1235"'))
        self.assertNotIn('href="#item-1234567F1232"', html)
        self.assertNotIn("Google表示の増加", review.markdown(report))

    def test_ambiguous_japanese_comparison_requires_explicit_direction(self):
        start, end = date(2024, 6, 4), date(2024, 7, 1)
        header = ('上位のページ,過去 28 日間 クリック数,過去 28 日間 クリック数,過去 28 日間 表示回数,過去 28 日間 表示回数,'
                  '過去 28 日間 CTR,過去 28 日間 CTR,過去 28 日間 掲載順位,過去 28 日間 掲載順位')
        self.gsc.write_text(f'{header}\n{ITEM},4,1,75,40,5%,2%,8,9\n')
        with self.assertRaises(ValueError):
            review.search_export(self.gsc, start, end)
        self.assertEqual(review.search_export(self.gsc, start, end, current_first=True).metrics[YJ],
                         [('表示', 40, 75), ('クリック', 1, 4)])
        self.gsc.write_text(f'url,impressions,impressions\n{ITEM},40,25\n')
        with self.assertRaises(ValueError):
            review.search_export(self.gsc, start, end, current_first=True)

    def test_reject_invalid_aggregates(self):
        header = 'url,impressions,previous_impressions\n'
        for text in (header+f'{ITEM},1,\n', header+f'{ITEM},-1,2\n',
                     header+f'{ITEM},1,0\n{ITEM},2,0\n', header+f'{ITEM}#ref,2,0\n',
                     'url,impressions,previous_impressions,query\n'+f'{ITEM},10,0,excluded\n'):
            self.gsc.write_text(text)
            with self.assertRaises(ValueError):
                review.search_export(self.gsc, date(2024, 6, 25), date(2024, 7, 1))

    def test_local_report_separate_from_automation(self):
        self.collect([self.event])
        args = ['review', '--site', str(self.site)]
        summary = self.site.parent / "summary.md"
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)), patch.object(sys, "argv", args+['--summary']):
            with contextlib.redirect_stdout(io.StringIO()) as log:
                review.main()
            self.assertIn("既存ページの補足候補", log.getvalue())
            self.assertIn("メーカー原文あり", log.getvalue())
            self.assertNotIn(ITEM, log.getvalue())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.gsc.write_text(f'url,impressions,previous_impressions\n{ITEM},9231,10\n')
            local = args + ['--html', str(self.html), '--gsc', str(self.gsc), '--gsc-start', DAY, '--gsc-end', DAY]
            with patch.object(sys, "argv", local):
                review.main()
            self.assertIn("9,231", self.html.read_text())
            self.assertNotIn("9,231", summary.read_text())
            for bad in (local+['--summary'], args+['--html',str(self.item)]):
                with patch.object(sys, "argv", bad), self.assertRaises(SystemExit):
                    review.main()
        self.assertFalse(self.item.exists())

    def test_daily_report_is_read_only_and_non_blocking(self):
        text = (Path(__file__).parents[1]/".github/workflows/update_drugs.yml").read_text()
        step = text.split('name: 品目ページの確認候補を実行概要に表示', 1)[1].split('\n      - name:', 1)[0]
        self.assertIn("continue-on-error: true", step)
        self.assertIn("steps.push_core.outcome == 'success'", step)
        self.assertNotIn("steps.push_core.outputs.pushed", step)
        self.assertIn("scripts/review_item_candidates.py --summary", step)
        self.assertNotIn("--gsc", step)
        self.assertNotIn("git ", step)

    def test_release_summary_uses_daily_review_without_write_or_private_metrics(self):
        workflow = (Path(__file__).parents[1]/".github/workflows/validate.yml").read_text()
        step = workflow.split('name: 公開対象の品目ページの確認候補を集計', 1)[1].split('\n      - name:', 1)[0]
        self.assertIn("github.event_name == 'push' && github.ref == 'refs/heads/main'", step)
        self.assertIn("continue-on-error: true", step)
        self.assertIn("scripts/review_item_candidates.py --summary", step)
        self.assertNotIn("--gsc", step)
        self.assertNotIn("git ", step)
