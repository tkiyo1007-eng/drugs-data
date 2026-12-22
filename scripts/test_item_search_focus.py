"""特定の告知だけを取り上げた検索文の有効範囲と失効条件。"""
import copy
import json
from pathlib import Path
import re
import unittest

import generate_item_pages as pages
import item_search_focus as focus


class SearchFocusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "manufacturer_notices.json"
        ids = {v.notice_id for v in focus.REVIEWS.values()}
        cls.notices = {n["id"]: n for n in json.loads(path.read_text())["notices"] if n["id"] in ids}

    def render(self, key, extra=(), mutate=None, trusted=True, today="2026-12-19", **kwargs):
        spec = focus.REVIEWS[key]
        # 日次の供給区分が変わっても同じ条件で編集対象を検査する。
        notice = copy.deepcopy(self.notices[spec.notice_id])
        target = notice["targets"][0]
        row = {"YJコード": key, "商品名": target["product_name"], "製造メーカー": target["maker"],
               "販売メーカー": spec.seller, "供給状況": "①通常出荷" if key == focus.CAF else "②限定出荷（自社の事情）",
               "代替候補": "出荷量状況: D．薬価削除予定" if key in {focus.ZES, focus.ACT} else ""}
        if mutate:
            mutate(notice, target, row)
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), today, [], {key},
                               manufacturer_notices=[notice, *extra], manufacturer_bulletins={"items": []},
                               supplemental_trusted=trusted, **kwargs)

    def test_four_search_answers_share_visible_source_and_canonical(self):
        for key, spec in focus.REVIEWS.items():
            with self.subTest(key=key):
                html = self.render(key)
                self.assertIn(spec.subject, re.search(r"<title>(.*?)</title>", html)[1])
                self.assertIn(spec.answer, html)
                self.assertIn('href="' + self.notices[spec.notice_id]["url"] + '"',html)
                self.assertIn(f'href="https://kyokyu-navi.jp/items/{key}.html"', html)
                self.assertEqual(html.count('id="packageBriefTitle"'), 1)
                self.assertNotIn('確認済みのメーカー供給案内は未掲載です', html)
                self.assertLessEqual(len(re.search(r"<title>(.*?)</title>", html)[1]), 70)

    def test_different_packs_and_dates_do_not_become_whole_product_status(self):
        caf = self.render(focus.CAF)
        self.assertIn("厚労省：通常出荷", caf)
        self.assertIn("PTP100錠</dt><dd>通常出荷再開", caf)
        self.assertIn("PTP1,000錠</dt><dd>供給停止継続", caf)
        self.assertIn("バラ1,000錠については記載がありません", caf)
        act = self.render(focus.ACT)
        self.assertIn("出荷終了</dt><dd>2027年8月予定", act)
        self.assertIn("経過措置期限</dt><dd>2028年3月31日", act)
        self.assertIn("2027年3月末予定", self.render(focus.ZES).split('id="packageBriefTitle"')[1].split('</section>')[0])
        lag = self.render(focus.LAG).split('id="packageBriefTitle"')[1].split('</section>')[0]
        self.assertLess(lag.index("限定出荷解除日 未定"), lag.index("<details>"))

    def test_unverified_or_ambiguous_notices_revert_to_standard_page(self):
        for key, spec in focus.REVIEWS.items():
            with self.subTest(key=key):
                def assert_standard(page):
                    self.assertNotIn(spec.answer, page)
                    self.assertNotIn(spec.subject, re.search(r"<title>(.*?)</title>", page)[1])
                assert_standard(self.render(key, trusted=False))
                assert_standard(self.render(key, title_qualifier="別容量"))
                assert_standard(self.render(key, mutate=lambda n,t,r: n.update(sha256="1"*64)))
                assert_standard(self.render(key, mutate=lambda n,t,r: t["packages"][0].update(package="別包装")))
                assert_standard(self.render(key, mutate=lambda n,t,r: r.update(販売メーカー="別会社")))
                assert_standard(self.render(key, mutate=lambda n,t,r: r.update(供給状況="⑤供給停止")))
                for date in (spec.month + "-21", "2027-02"):
                    other = dict(self.notices[spec.notice_id], id="later", announced_at=date)
                    assert_standard(self.render(key, extra=[other]))

    def test_lagnos_archived_manual_report_has_strict_scope(self):
        def render(mutate=None):
            return self.render(focus.LAG, trusted=False, today="2026-12-22", mutate=mutate)
        answer = focus.REVIEWS[focus.LAG].answer
        self.assertIn(answer, render())
        self.assertIn("メーカーの包装別報告", render())
        for changes in ({"verified_at": "2026-12-23"}, {"manufacturer_volume": "不明"},
                        {"collection_mode": "auto"}, {"url": "https://example.org/other.pdf"},
                        {"sha256": "1"*64}, {"resumption": "未記載"}):
            with self.subTest(changes=changes):
                self.assertNotIn(answer, render(lambda n, t, r: n.update(changes)))
        self.assertNotIn(answer, render(lambda n,t,r: t["packages"][0].update(unified_product_code="123456789")))
