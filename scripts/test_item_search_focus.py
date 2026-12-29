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

    def render(self, key, extra=(), mutate=None, trusted=True, today="2026-12-22", **kwargs):
        spec = focus.REVIEWS[key]
        # 日次の供給区分が変わっても同じ条件で編集対象を検査する。
        notice = copy.deepcopy(self.notices[spec.notice_id])
        target = notice["targets"][0]
        row = {"YJコード": key, "商品名": target["product_name"], "製造メーカー": target["maker"],
               "販売メーカー": spec.seller, "供給状況": "①通常出荷" if key == focus.CAF else "②限定出荷（自社の事情）",
               "代替候補": "出荷量状況: D．薬価削除予定" if key in {focus.ZES, focus.ACT} else ""}
        if key == focus.LAG:
            row.update(一般名="ラクツロース", 規格="５４．１６７％１２ｇ１包", 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: B．出荷量減少")
        if mutate:
            mutate(notice, target, row)
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), today, [], {key},
                               manufacturer_notices=[notice, *extra], manufacturer_bulletins=kwargs.pop("manufacturer_bulletins", {"items": []}),
                               supplemental_trusted=trusted, **kwargs)

    def test_four_search_answers_share_visible_source_and_canonical(self):
        for key, spec in focus.REVIEWS.items():
            with self.subTest(key=key):
                html = self.render(key, today="2026-12-22")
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
        lag = self.render(focus.LAG, today="2026-12-22").split('id="packageBriefTitle"')[1].split('</section>')[0]
        self.assertLess(lag.index("限定出荷解除日 未定"), lag.index("<details>"))

    def test_unverified_or_ambiguous_notices_revert_to_standard_page(self):
        for key, spec in focus.REVIEWS.items():
            with self.subTest(key=key):
                def assert_standard(page):
                    self.assertNotIn(spec.answer, page)
                    self.assertNotIn(spec.subject, re.search(r"<title>(.*?)</title>", page)[1])
                assert_standard(self.render(key, trusted=False, today="2026-12-19"))
                assert_standard(self.render(key, title_qualifier="別容量"))
                assert_standard(self.render(key, mutate=lambda n,t,r: n.update(sha256="1"*64)))
                assert_standard(self.render(key, mutate=lambda n,t,r: t["packages"][0].update(package="別包装")))
                assert_standard(self.render(key, mutate=lambda n,t,r: r.update(販売メーカー="別会社")))
                assert_standard(self.render(key, mutate=lambda n,t,r: r.update(供給状況="⑤供給停止")))
                for date in (spec.month + "-21", "2027-02"):
                    other = dict(self.notices[spec.notice_id], id="later", announced_at=date)
                    assert_standard(self.render(key, extra=[other]))

    def test_reviewed_packaging_precedes_watch_and_links_only_to_present_jans(self):
        for key, (url, _) in focus.SOURCES.items():
            with self.subTest(key=key):
                doc = self.render(key, has_package_jan=True, today=focus.PACKAGE_EDITED)
                panel = doc.split('id="packageBriefTitle"')[1].split('</section>')[0]
                self.assertIn('href="' + url + '"', panel)
                self.assertIn('href="#item-jans"', panel)
                self.assertEqual(doc.count('id="item-jans"'), 1)
                self.assertLess(doc.index('id="packageBriefTitle"'), doc.index('id="watchQuick"'))
                self.assertNotIn('href="#item-jans"', self.render(key, has_package_jan=False))
                for patch in (dict(url="https://example.org/new.pdf"), dict(reason="訂正後")):
                    changed = self.render(key, mutate=lambda n,t,r: n.update(patch))
                    self.assertNotIn(focus.REVIEWS[key].subject, changed.split("</title>")[0])
                    self.assertNotIn(focus.PACKAGE_STYLE, changed)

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

    def test_lagnos_search_question_and_84_pack_are_one_answer(self):
        doc = self.render(focus.LAG, today="2026-12-28", has_package_jan=True)
        title = re.search(r"<title>(.*?)</title>", doc)[1]
        self.assertIn("ラグノスNF経口ゼリー分包12gの出荷調整はいつまで？", title)
        self.assertIn("84包", title)
        self.assertIn("未定", title)
        intro = doc.split("</h1>", 1)[1].split('<section class="summary"', 1)[0]
        self.assertIn("12g×84包", intro)
        self.assertIn("限定出荷解除日 未定", intro)
        self.assertIn("2026年12月1日", intro)
        self.assertIn("三和化学研究所の原文", intro)
        self.assertEqual(intro.count("LAGNF2612i.pdf"), 1)
        self.assertEqual(doc.count('href="#item-jans"'), 1)
        self.assertEqual(doc.count('id="item-jans"'), 1)
        self.assertEqual(doc.count('id="watchQuick"'), 1)
        self.assertIn("他社品の影響", intro)
        official = doc.split('<section class="summary"', 1)[1].split("</section>", 1)[0]
        self.assertIn("自社の事情", official)
        self.assertIn("出荷量減少", official)
        self.assertNotIn("出荷量増加", official)

    def test_lagnos_changed_or_conflicting_facts_retire_question(self):
        source = self.notices[focus.REVIEWS[focus.LAG].notice_id]
        def standard(**kwargs):
            page = self.render(focus.LAG, today="2026-12-28", **kwargs)
            self.assertNotIn("出荷調整はいつまで？", page)
            self.assertNotIn(focus.REVIEWS[focus.LAG].answer, page)
        for field, value in (("規格", "別規格"), ("一般名", "異成分"), ("製造メーカー", "他社"),
                             ("代替候補", "解除/解消見込み: ア. あり"), ("供給状況", "①通常出荷")):
            with self.subTest(field=field):
                standard(mutate=lambda n,t,r: r.update({field:value}))
        standard(mutate=lambda n,t,r: n.update(reason="訂正"))
        standard(mutate=lambda n,t,r: n.update(url="https://example.jp/changed.pdf"))
        standard(mutate=lambda n,t,r: t["packages"][0].update(unified_product_code="123456789"))
        standard(extra=[dict(source, id="supplement", announced_at="2026-12-12")])
        standard(extra=[dict(source, id="later", announced_at="2027-01")])
        # 案内一覧の別URLと、品名照合で保留になった同一YJの後続文書。
        other = {"title":"ラグノスＮＦ経口ゼリー分包12g 限定出荷解除のお知らせ",
                 "source_id":"sanwa", "posted_at":"2026-12-27", "review_status":"needs_review",
                 "url":"https://example.org/new.pdf"}
        standard(manufacturer_bulletins={"items":[other]})
        archived = self.render(focus.LAG, manufacturer_bulletins={"items":[dict(other, posted_at="2026-10-01")]})
        self.assertIn(focus.REVIEWS[focus.LAG].subject, archived)
        standard(extra=[dict(source, id="unmatched", announced_at="2026-12-27",
                             targets=[dict(source["targets"][0], product_name="未照合の表記")])])
        standard(manufacturer_bulletins=None)
        standard(manufacturer_bulletins={"items":[{"url":source["url"],"review_status":"needs_review"}]})
        standard(manufacturer_bulletins={"document_checks":[{"url":source["url"],"status":"ok","sha256":"1"*64}]})
        self.assertNotIn("出荷調整はいつまで？", self.render(focus.LAG, today="2026-12-21"))

    def test_lagnos_same_manual_source_only_until_listing_changes(self):
        notice = self.notices[focus.REVIEWS[focus.LAG].notice_id]
        record = {"review_status":"needs_review", "review_reason":"検証済み原典registryへの登録がない",
                  "url":notice["url"], "source_id":"sanwa", "posted_at":"2026-12-01",
                  "last_changed_at":"2026-12-02T21:28:37.752875+09:00",
                  "listing_fingerprint":"b00e7075742740a9e22459b2c95f2e3b2865169615cc7acf2ddb630cb264b04d"}
        def render(**changes):
            return self.render(focus.LAG, today="2026-12-28", manufacturer_bulletins={"items":[dict(record, **changes)]})
        question = focus.REVIEWS[focus.LAG].subject
        self.assertIn(question, render())
        self.assertNotIn(question, render(last_changed_at="2026-12-23T00:00:00+09:00"))
        self.assertNotIn(question, render(listing_fingerprint="changed"))
        self.assertNotIn(question, render(review_reason="原典hashの今回確認が未完了。前回内容は保持"))
        self.assertNotIn(question, render(sha256="1"*64))

    def test_lactulose_uses_same_form_only_and_opens_other_forms_separately(self):
        def row(key, name, spec):
            return {"YJコード":key, "商品名":name, "規格":spec, "一般名":"ラクツロース",
                    "販売メーカー":"販売元", "供給状況":"②限定出荷（自社の事情）"}
        jelly = row(focus.LAG, "ラグノスＮＦ経口ゼリー分包１２ｇ", "５４．１６７％１２ｇ１包")
        syrup = row("3999001Q2058", "モニラック・シロップ６５％", "６５％１ｍＬ")
        third = row("3999001Q1051", "ラクツロース・シロップ６０％「コーワ」", "６０％１ｍＬ")
        rows = [jelly, syrup, third, row("3999001Q3001", "形式不明", "１ｍＬ"),
                dict(syrup, 一般名="別成分", 商品名="別成分シロップ"),
                dict(syrup, YJコード="3999002Q2058", 商品名="別コードシロップ")]
        def render(current):
            return pages.page_html(current, current["YJコード"], "limited", "2026-12-28",
                                   pages.pick_siblings(current, rows), {focus.LAG, "3999001Q2058"},
                                   product_variants=rows)
        self.assertEqual(pages.pick_siblings(jelly, rows), [])
        self.assertEqual(pages.pick_siblings(syrup, rows), [third])
        forward, reverse = render(jelly), render(syrup)
        for html, alternate in ((forward,syrup), (reverse,jelly)):
            self.assertEqual(html.count("別の剤形を見る"), 1)
            self.assertNotIn("形式不明", html)
            self.assertNotIn("別成分シロップ", html)
            self.assertNotIn("別コードシロップ", html)
            fold = re.search(r'<details([^>]*)><summary>別の剤形を見る</summary>(.*?)</details>', html, re.S)
            self.assertNotIn("open", fold[1])
            self.assertIn(alternate["商品名"], fold[2])
            self.assertIn(alternate["YJコード"]+".html", fold[2])
            self.assertIn("代替", fold[2])
        self.assertNotIn("同成分・同剤形の一覧つき", forward)
        self.assertNotIn('href="#compare">規格を比較', forward)
        self.assertIn('href="../#item=3999001Q1051"', forward)
        self.assertIn("同成分・同剤形の供給状況", reverse)
        self.assertIn(third["商品名"], reverse.split("別の剤形を見る")[0])
