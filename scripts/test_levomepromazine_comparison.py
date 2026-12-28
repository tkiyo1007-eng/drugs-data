"""25mgの2ページで、品目と包装の範囲・原典再確認時の出し分けを検証。"""
from copy import deepcopy
from pathlib import Path
import unittest

import generate_item_pages as pages
import levomepromazine_comparison as pair

LEVO, HIL = pair.LEVO, pair.HIL
COMMON = {"一般名": "レボメプロマジンマレイン酸塩", "規格": "２５ｍｇ１錠"}
ROWS = [
    dict(COMMON, YJコード=LEVO, 商品名="レボトミン錠２５ｍｇ", 製造メーカー="田辺ファーマ",
         販売メーカー="田辺ファーマ", 供給状況="⑤供給停止", 代替候補="解除/解消見込み: エ. － / 出荷量状況: D．薬価削除予定"),
    dict(COMMON, YJコード=HIL, 商品名="ヒルナミン錠（２５ｍｇ）", 製造メーカー="共和薬品工業",
         販売メーカー="共和薬品工業", 供給状況="④限定出荷（その他）", 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: B．出荷量減少"),
]


class ComparisonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = pages.load_manufacturer_notices(Path(__file__).resolve().parents[1] / "manufacturer_notices.json")
        # 検証対象は登録時点の原文。後続監視の検知はテストごとに指定。
        cls.index = pages.manufacturer_notice_index([
            d for d in docs if d["id"] in {"tanabe-levotomin-p20615-202607",
                                           "amel-hilnamin-tablets-current-packs-20261201"}])
        for k in pair.KEYS:
            cls.index[k][0].pop("observed_source_sha256", None)

    def render(self, **overrides):
        args = dict(rows=ROWS, generated_keys=pair.KEYS, notice_index=self.index, bulletins={"items": []},
                    trusted=True, excel_date="2026-12-25", jan_keys=pair.KEYS)
        return pair.build(**{**args, **overrides})

    def test_both_directions(self):
        result = self.render(rows=reversed(ROWS))
        self.assertEqual(result.keys(), {LEVO, HIL})
        for key, peer in ((LEVO, HIL), (HIL, LEVO)):
            html = result[key]
            self.assertEqual(html.count('id="comparison-25mg"'), 1)
            self.assertIn(f'href="{peer}.html"', html)
            self.assertNotIn(f'href="{key}.html"', html)
            self.assertIn('href="#item-jans"', html)
            self.assertIn(f'href="{peer}.html#item-jans"', html)
            self.assertIn('../products/levotomin.html', html)
            self.assertIn('../products/hilnamin.html', html)
            self.assertIn("実在庫は未確認", html)
            self.assertIn("切り替えを勧めるものではありません", html)
            self.assertEqual(html.count('class="lp-original"'), 2)
            left, right = html.split('class="lp-drug"')[1:]
            for text in ("レボトミン錠", "供給停止", "薬価削除予定", "2026年7月", "在庫消尽済み",
                         "当時の消尽予定は<span>2026年10月末頃。</span>", "包装別の現況は未確認", self.index[LEVO][0]["url"]):
                self.assertIn(text, left)
                self.assertNotIn(text, right)
            for text in ("ヒルナミン錠", "限定出荷</strong>", "出荷量減少", "2026年12月1日", "PTP100錠</b>出荷停止",
                         "案内時の再開予定は<span>2027年1月頃。</span>", "瓶・バラ1,000錠</b>限定出荷", self.index[HIL][0]["url"]):
                self.assertIn(text, right)
                self.assertNotIn(text, left)
            self.assertNotIn("2027年3月", right)

    def test_comparison_is_linked_in_generated_pages_only_for_the_rendered_pair(self):
        rendered = self.render(excel_date="2027-02-08")
        for row in ROWS:
            key = row["YJコード"]
            link = ("levotomin", "レボトミンの供給状況を規格別に比較") if key == LEVO else None
            base = pages.page_html(row, key, pages.map_status(row["供給状況"]), "2027-02-08",
                                   [], pair.KEYS, comparison_link=link)
            own = "levotomin" if key == LEVO else "hilnamin"
            self.assertEqual(base.count(f'href="../products/{own}.html"'), 1)
            html = pages.page_html(row, key, pages.map_status(row["供給状況"]), "2027-02-08",
                                   [], pair.KEYS, has_package_jan=True,
                                   comparison_25mg=rendered[key], pair_edited=pair.EDITED,
                                   comparison_link=link)
            for slug in ("levotomin", "hilnamin"):
                self.assertEqual(html.count(f'href="../products/{slug}.html"'), 1)
            self.assertIn('href="#comparison-25mg"', html)
            self.assertEqual(html.count('id="comparison-25mg"'), 1)
            self.assertEqual(html.count('id="item-jans"'), 1)
            self.assertLess(html.index('id="comparison-25mg"'), html.index('id="item-jans"'))
            self.assertIn("案内時の再開予定は", html)
            self.assertNotIn("2027年1月頃</span>に再開予定", html)
            self.assertIn('"dateModified":"' + pair.EDITED + '"', html)
            self.assertEqual(pages.item_page_lastmod(row, pair_edited="2027-02-01"), "2027-02-01")

    def test_rows_and_dates_are_not_frozen(self):
        rows = [dict(ROWS[0], 供給状況="①通常出荷", 代替候補="解除/解消見込み: エ. － / 出荷量状況: A．出荷量通常"),
                dict(ROWS[1], 供給状況="通常出荷か不明", 代替候補="")]
        html = self.render(rows=rows, excel_date="2027-01-08", jan_keys={HIL})[LEVO]
        self.assertIn("2027-01-08基準", html)
        self.assertIn('lp-ok">通常出荷', html)
        self.assertIn("出荷量通常", html)
        self.assertIn("区分未確認", html)
        self.assertNotIn("薬価削除予定", html)
        self.assertNotIn('href="#item-jans"', html)
        self.assertIn(f'href="{HIL}.html#item-jans"', html)
        self.assertIn("基準日未確認", self.render(excel_date="2027-02-29")[HIL])

    def test_no_partial_or_ambiguous_pair(self):
        for rows in (ROWS[:1], ROWS + ROWS[:1]):
            self.assertEqual(self.render(rows=rows), {})
        self.assertEqual(self.render(generated_keys={HIL}), {})
        for field in ROWS[0].keys() - {"供給状況", "代替候補"}:
            with self.subTest(field=field):
                self.assertEqual(self.render(rows=[ROWS[0], {**ROWS[1], field: "別品目"}]), {})

    def assert_suppressed(self, key, **kwargs):
        for html in self.render(**kwargs).values():
            self.assertNotIn(self.index[key][0]["url"], html)
            self.assertNotIn("2027年1月頃" if key == HIL else "2026年10月末頃", html)
            self.assertEqual(html.count("再確認中"), 1)
            self.assertEqual(html.count('class="lp-original"'), 1)
            self.assertIn("供給停止", html)
            self.assertIn("限定出荷", html)

    def test_wrong_document_or_changed_targets(self):
        for key in pair.KEYS:
            for field in ("sha256", "url", "observed_source_sha256", "id", "reason"):
                with self.subTest(key=key, field=field):
                    index = deepcopy(self.index)
                    index[key][0][field] = "0" * 64
                    self.assert_suppressed(key, notice_index=index)
            index = deepcopy(self.index)
            doc = index[key][0]
            target = next(t for t in doc["targets"] if t["yj_code"] == key)
            target["packages"].reverse()
            self.assert_suppressed(key, notice_index=index)
            target["packages"].reverse()
            doc["targets"].append(target)
            self.assert_suppressed(key, notice_index=index)

    def test_other_notices_and_incomparable_dates(self):
        for k in pair.KEYS:
            doc = self.index[k][0]
            self.assert_suppressed(k, notice_index={**self.index, k: []})
            for day in ("", doc["announced_at"], "2027-01-01", "2026-12" if k == HIL else "2026-07-01"):
                with self.subTest(key=k, day=day):
                    self.assert_suppressed(k, notice_index={**self.index, k: [doc, dict(doc, announced_at=day)]})
            html = self.render(notice_index={**self.index, k: [doc, dict(doc, announced_at="2026-06")]})[k]
            self.assertIn(doc["url"], html)

    def test_no_source_confirmation(self):
        for kwargs in ({"trusted": False}, {"bulletins": None}):
            html = self.render(**kwargs)[HIL]
            self.assertEqual(html.count("再確認中"), 2)
            self.assertNotIn('class="lp-original"', html)
        for k in pair.KEYS:
            url = self.index[k][0]["url"]
            for check in ({"items": [{"url": url, "review_status": "needs_review"}]},
                          {"items": [{"url": url, "sha256": "e"*64}]},
                          {"document_checks": [{"url": url, "status": "failed"}]},
                          {"document_checks": [{"url": url, "status": "ok", "sha256": "e"*64}]}):
                self.assert_suppressed(k, bulletins=check)


if __name__ == "__main__":
    unittest.main()
