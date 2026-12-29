"""検索表示で包装、販売経路、経過措置の予定と確定を混同しない。"""
import copy
from html import unescape
import json
from pathlib import Path
import re
import unittest

import generate_item_pages as pages
import item_supply_answers as answers
from item_supply_answers import (ANSWERS, BETASELEMIN, BREDININ, CLEARAMIN,
                                 INSIDE, MONILAC, NALFURAFINE, REMICUT)


class SawaiPartialEndTest(unittest.TestCase):
    def setUp(self):
        self.row = {"YJコード": "2189017F4145", "商品名": "ロスバスタチンＯＤ錠５ｍｇ「サワイ」",
                    "製造メーカー": "沢井製薬", "販売メーカー": "沢井製薬", "供給状況": "①通常出荷", "規格": "５ｍｇ１錠"}
        records = json.loads((Path(__file__).resolve().parents[1] / "manufacturer_notices.json").read_text())["notices"]
        self.notice = next(n for n in records if n["id"] == "sawai-rosuva-limited-package-discontinuation-202305")

    def render(self, notice, **options):
        key = self.row["YJコード"]
        options.setdefault("manufacturer_bulletins", {"status": "ok", "items": []})
        return pages.page_html(self.row, key, "ok", "2026-12-21", [], {key}, manufacturer_notices=[notice], **options)

    def test_only_140_was_discontinued_and_continuation_is_historical(self):
        match, = pages.matching_manufacturer_notices(self.row, [self.notice])
        self.assertTrue(pages.is_sawai_partial_end(match))
        html = self.render(self.notice)
        for tag in ("title", "h1"):
            heading = re.search(f"<{tag}>(.*?)</{tag}>", html)[1]
            self.assertIn("PTP140錠のみ販売中止", heading)
            self.assertIn("厚労省：通常出荷", heading)
            self.assertNotIn("PTP100錠", heading)
        for region in (html.split("</head>")[0], html.split("<main>")[1].split('class="stbox')[0]):
            self.assertIn("販売中止はPTP140錠のみ（在庫消尽済み）", region)
            self.assertIn("PTP100錠・PTP500錠・バラ200錠は当時販売継続", region)
        self.assertIn('href="https://med.sawai.co.jp/file/pr28_4616_1.pdf"', html)
        self.assertNotIn("在庫消尽予定：在庫消尽済み", html)
        self.assertNotIn("現在の限定出荷", html)
        self.assertNotIn("代替候補（メーカー資料）", html)
        self.assertNotRegex(html, "PTP140錠[・／]PTP100錠")

    def test_discontinued_target_is_also_safe_for_jan_and_release_is_separate(self):
        target, = self.notice["targets"]
        self.assertEqual(["PTP140錠"], pages.notice_package_names(target))
        self.assertEqual(["PTP100錠", "PTP500錠", "バラ200錠"],
                         [p["package"] for p in target["reference_packages"]])
        records = json.loads((Path(__file__).resolve().parents[1] / "manufacturer_notices.json").read_text())["notices"]
        release = next(n for n in records if n["id"] == pages.SAWAI_OD_RELEASE)
        key = self.row["YJコード"]
        for n, active in ((release, True), (dict(release, observed_source_sha256="0"*64), False)):
            html = pages.page_html(self.row, key, "ok", "2026-12-21", [], {key},
                                   manufacturer_notices=[self.notice, n], manufacturer_bulletins={"items": []})
            self.assertEqual("3包装の限定出荷解除" in html.split("</head>")[0], active)
            self.assertEqual("PTP100錠・PTP500錠・バラ200錠は2026年12月8日に限定出荷解除" in html, active)
            self.assertIn("PTP140錠のみ販売中止", html)

    def test_mismatched_evidence_never_groups_continuing_packages_as_discontinued(self):
        for change in (lambda n: n.update(sha256="0" * 64), lambda n: n.update(url="https://example.org/new.pdf"),
                       lambda n: n.update(observed_source_sha256="0" * 64), lambda n: n.update(alternatives=[]),
                       lambda n: n["targets"][0]["packages"][0].update(package="PTP110錠"),
                       lambda n: n["targets"][0]["reference_packages"][0].update(package="PTP110錠")):
            notice = copy.deepcopy(self.notice)
            change(notice)
            match, = pages.matching_manufacturer_notices(self.row, [notice])
            self.assertTrue(pages.is_mixed_sawai_notice(match))
            self.assertFalse(pages.is_sawai_partial_end(match))
            html = self.render(notice)
            self.assertNotIn("PTP140錠のみ販売中止", html)
            self.assertNotIn("PTP500錠", html)
        match, = pages.matching_manufacturer_notices(self.row, [self.notice])
        self.assertFalse(pages.is_sawai_partial_end(dict(match, target=dict(match["target"], yj_code="2189017F3149"))))
        for options in (dict(supplemental_trusted=False), dict(manufacturer_bulletins=None)):
            self.assertNotIn("PTP140錠のみ販売中止", self.render(self.notice, **options).split("</h1>")[0])


class ItemSupplyAnswersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        records = json.loads((Path(__file__).resolve().parents[1] / "manufacturer_notices.json").read_text())["notices"]
        cls.notices = [n for n in records if any(t["yj_code"] in ANSWERS for t in n["targets"])]

    def render(self, key, *, patch=None, bulletins=None, mutate=None, day="2026-12-19", **options):
        answer = ANSWERS[key]
        row = {"YJコード": key, "商品名": answer.name, "製造メーカー": answer.maker,
               "販売メーカー": answer.seller, "経過措置期限": answer.deadline,
               "供給状況": "⑤供給停止" if answer.status == "stopped" else "②限定出荷（自社の事情）",
               "理由": "６．薬価削除", "代替候補": "解除/解消見込み: エ. － / 出荷量状況: D．薬価削除予定"}
        if key == MONILAC:
            row.update(理由="２．原材料調達上の問題", 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: B．出荷量減少")
        elif key == INSIDE:
            row.update(供給状況="①通常出荷", 理由="７．－")
        elif key == CLEARAMIN:
            row.update(理由="２．原材料調達上の問題", 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: C．出荷停止")
        elif key in (BREDININ, BETASELEMIN, NALFURAFINE):
            row.update(理由={BREDININ: "８．その他の理由", BETASELEMIN: "３．製造トラブル（製造委託を含む）",
                           NALFURAFINE: "４．品質トラブル（製造委託を含む）"}[key],
                       代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: A．出荷量通常")
        if key in answers.REVIEWED_HANDLING:
            row["供給状況"] = answers.REVIEWED_HANDLING[key]
            if key in answers.SUPPLY_FACTS:
                reason, volume = answers.SUPPLY_FACTS[key]
                outlook = "ア. あり" if key == answers.NEOMEDROL else "エ. －" if answer.status == "ok" else "ウ. 未定"
                row.update(理由=reason, 代替候補=f"解除/解消見込み: {outlook} / 出荷量状況: {volume}")
        row.update(patch or {})
        notices = copy.deepcopy(self.notices)
        if mutate:
            n = next(n for n in notices if n["id"] == answer.notice_id)
            mutate(notices, n, next(t for t in n["targets"] if t["yj_code"] == key))
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), day, [], {key},
                               manufacturer_notices=notices, manufacturer_bulletins=bulletins or {"status": "ok", "items": []},
                               **options)

    def test_sales_end_historical_schedule_is_not_an_actual_date(self):
        for key, timing in ((answers.PROBUCOL, "2028年3月満了予定"), (answers.ECLAR, "2027年3月31日まで")):
            with self.subTest(key=key):
                doc = self.render(key, has_package_jan=True, day="2026-12-29")
                self.assertEqual(doc.count('id="packageBriefTitle"'), 1)
                panel = doc.split('id="packageBriefTitle"')[1].split('</section>')[0]
                self.assertLess(doc.index('id="packageBriefTitle"'), doc.index('id="watchQuick"'))
                self.assertIn(timing, panel)
                self.assertRegex(panel, r"実際の販売終了日.*未確認")
                self.assertIn('href="#item-jans"', panel)
                for source in ANSWERS[key].sources:
                    self.assertIn('href="' + source.url + '"', panel)
                self.assertEqual(doc.count('id="item-jans"'), 1)
                self.assertNotIn('href="#item-jans"', self.render(key, has_package_jan=False))

    def test_visible_evidence_matches_metadata(self):
        for key, answer in ANSWERS.items():
            with self.subTest(key=key):
                html = self.render(key)
                body = html.split("<main", 1)[1]
                self.assertEqual(body.count('id="packageBriefTitle"'), 1)
                self.assertIn(answer.subject, body)
                self.assertIn(answer.summary, body)
                self.assertIn(answer.summary, re.search(r'<meta name="description" content="([^"]+)', html)[1])
                self.assertIn(answer.subject, re.search(r'<title>([^<]+)', html)[1])
                self.assertIn('id="watchQuick"', body)
                if answer.headline:
                    status_block = '<section class="summary"' if answer.status == "limited" else 'class="answer-status"'
                    self.assertLess(body.index(answer.headline), body.index(status_block))
                if answer.manual_link:
                    self.assertIn(answer.manual_link[1], unescape(body))
                for source in answer.sources:
                    self.assertIn(source.url, unescape(body))
                    self.assertRegex(source.digest, r"^[0-9a-f]{64}$")

    def test_stale_supplement_and_changed_product_fall_back(self):
        for key, a in ANSWERS.items():
            with self.subTest(key=key):
                for args in (dict(supplemental_trusted=False), dict(title_qualifier="別規格"),
                             dict(patch={"販売メーカー": "別の会社"}), dict(patch={"製造メーカー": "別の会社"}),
                             dict(patch={"供給状況": "⑤供給停止" if a.status == "ok" else "①通常出荷"}),
                             dict(patch={"経過措置期限": "R10.3.31まで"}),
                             dict(bulletins={"status": "failed", "items": []}),
                             dict(bulletins={"status": "partial", "items": [
                                 {"url": a.sources[-1].url.split("#")[0], "sha256": "1" * 64}]})):
                    self.assertNotIn(a.summary, self.render(key, **args))
                if key != MONILAC:
                    self.assertNotIn(a.summary, self.render(key, day="2028-04-01"))
                if a.notice_id:
                    for change in (lambda ns,n,t: n.update(sha256="0"*64),
                                   lambda ns,n,t: ns.append(dict(n, id="next", announced_at="2027-01"))):
                        self.assertNotIn(a.summary, self.render(key, mutate=change))

    def test_pekiron_package_answer_and_freshness(self):
        key = "2659711N1033"
        page = self.render(key, has_package_jan=True)
        title = "ペキロンクリーム0.5%の出荷調整はいつまで？"
        self.assertIn("<title>" + title, page)
        self.assertIn('<meta property="og:title" content="' + title, page)
        lead, rest = page.split('<main', 1)[1].split('<section class="summary"', 1)
        for text in ("出荷調整はいつまで？", "解除時期は未定", "10g×10本", "10g×50本",
                     "2026年6月1日", "テイカ製薬の原文", "https://teika-products.jp/upFiles/1780270645.pdf",
                     'href="#item-jans"'):
            self.assertIn(text, lead)
        self.assertIn("③限定出荷（他社品の影響）", rest)
        self.assertIn("A．出荷量通常", rest)
        self.assertIn("対象包装：10g×10本／10g×50本", rest)
        self.assertNotIn("対象範囲：一部包装", rest)
        self.assertEqual(rest.count('<dsn-package-jans id="item-jans" data-yj="2659711N1033"'), 1)
        self.assertNotIn('href="#item-jans"', self.render(key))
        for change in (dict(patch={"供給状況": "②限定出荷（自社の事情）"}),
                       dict(patch={"代替候補": "解除/解消見込み: ア. あり / 出荷量状況: A．出荷量通常"}),
                       dict(mutate=lambda ns,n,t: t["packages"].pop()),
                       dict(mutate=lambda ns,n,t: t["packages"][0]["supply"].update(status="normal"))):
            changed = self.render(key, **change)
            self.assertNotIn(title, changed)
            self.assertNotIn(ANSWERS[key].summary, changed)

    def test_confirmed_scope_and_timing(self):
        nitro = self.render(answers.NITRO)
        self.assertIn("140枚", nitro)
        self.assertNotIn("21枚", nitro)
        self.assertNotIn("302171701", nitro)
        record = next(n for n in self.notices if n["id"] == ANSWERS[answers.NITRO].notice_id)
        package, = record["targets"][0]["packages"]
        self.assertEqual((package["package"], package["unified_product_code"], package["gs1_sales"]),
                         ("140枚", "155048087", "14987155048084"))
        nab = self.render(answers.NABOAL)
        self.assertIn("最終供給予定：2026年11月", nab)
        self.assertNotIn("在庫消尽予定：", nab)
        self.assertIn("②限定出荷", nab)
        med = self.render(answers.MEDROXY)
        self.assertIn("延長は確定していません", med)
        self.assertIn("2027年3月31日", med)
        self.assertNotIn("2028年3月31日", med)
        self.assertIn("PTP100錠", med)
        normal = self.render(answers.RINDERON)
        self.assertIn("厚労省：通常出荷", normal)
        self.assertIn("5g×10本と200g瓶は販売継続", normal)
        self.assertIn("10g×50本は2027年3月、5g×50本は同年6月", normal)
        for key in (answers.MICAMLO, answers.ASTAT):
            a = ANSWERS[key]
            self.assertNotRegex(a.subject + a.summary + a.detail + a.headline, "販売中止|出荷停止")

    def test_older_packages_are_history_only_until_new_evidence(self):
        for key, history in answers.REVIEWED_HISTORY.items():
            with self.subTest(key=key):
                html = self.render(key)
                self.assertEqual(html.count("<summary>過去の案内"), len(history))
                self.assertLess(html.index(ANSWERS[key].notice_id), html.index("<summary>過去の案内"))
                for previous in history:
                    for field in ("sha256", "url", "package"):
                        def change(records, notice, target):
                            older = next(doc for doc in records if doc["id"] == previous)
                            if field == "package":
                                t = next(t for t in older["targets"] if t["yj_code"] == key)
                                t["packages"][0]["package"] = "別包装"
                            else:
                                older[field] += "1"
                        self.assertNotIn(ANSWERS[key].summary, self.render(key, mutate=change))

    def test_recheck_on_updated_status_subtype_or_timing(self):
        for key, handling in answers.REVIEWED_HANDLING.items():
            with self.subTest(key=key):
                for patch in ({"代替候補": "出荷量状況: 未確認"}, {"理由": "公表理由を変更"}):
                    self.assertNotIn(ANSWERS[key].summary, self.render(key, patch=patch))
                if "限定出荷" in handling:
                    other = "③限定出荷（他社品の影響）" if handling.startswith("②") else "②限定出荷（自社の事情）"
                    self.assertNotIn(ANSWERS[key].summary, self.render(key, patch={"供給状況": other}))
        self.assertNotIn(ANSWERS[answers.ILUAMIX].summary, self.render(answers.ILUAMIX, day="2027-02-01"))

    def test_december_strength_specific_answers(self):
        neo = self.render(answers.NEOMEDROL)
        self.assertIn("2027年中頃", neo)
        self.assertNotIn("出荷停止", re.search(r"<title>([^<]+)", neo)[1])
        self.assertNotIn(ANSWERS[answers.NEOMEDROL].summary, self.render(answers.NEOMEDROL, patch={
            "代替候補": "解除/解消見込み: ウ. 未定 / 出荷量状況: A．出荷量通常"}))
        for key in answers.DEC22_REVIEWS:
            self.assertNotIn(ANSWERS[key].summary, self.render(key, mutate=lambda ns,n,t: t["packages"][0].update(package="別包装")))
        self.assertNotIn("販売中止", re.search(r"<title>([^<]+)", self.render(answers.ECLAR_PATCH))[1])
        self.assertIn("2027年3月31日", self.render(answers.ECLAR_LOTION))

    def test_manufacturer_and_ministry_are_distinct(self):
        inside = self.render(INSIDE)
        self.assertIn("厚労省：通常出荷", inside)
        self.assertIn("280枚・560枚", inside)
        self.assertEqual(inside.count("最終供給予定：2026年11月"), 2)
        self.assertNotIn("在庫消尽予定：", inside)
        self.assertNotIn("在庫消尽予定：卸への出荷", self.render(BREDININ))
        self.assertNotIn("500gボトル", inside)
        self.assertIn("販売中止の発表は確認できていません", self.render(CLEARAMIN))
        self.assertIn("限定出荷で再開", self.render(NALFURAFINE))
        for key in (CLEARAMIN, NALFURAFINE, REMICUT):
            self.assertNotIn('href="#manufacturerNoticesTitle"', self.render(key))
        for key in (BREDININ, BETASELEMIN, CLEARAMIN, NALFURAFINE, INSIDE):
            for patch in ({"理由": "更新された理由"}, {"代替候補": "出荷量状況: 不明"}):
                self.assertNotIn(ANSWERS[key].summary, self.render(key, patch=patch))
        def change_later_notice(ns, n, t):
            next(doc for doc in ns if doc["id"] == "asahi-bredinin-od25-50-limited-202610")["sha256"] = "2"*64
        self.assertNotIn(ANSWERS[BREDININ].summary, self.render(BREDININ, mutate=change_later_notice))
        tracked = {"url": ANSWERS[REMICUT].manual_link[1].split("#")[0], "sha256": "0"*64}
        self.assertNotIn(ANSWERS[REMICUT].summary, self.render(REMICUT, bulletins={"status": "ok", "items": [tracked]}))

    def test_od_heading_keeps_dosage_form_and_brand_intact(self):
        for key in (BREDININ, NALFURAFINE):
            heading = re.search(r"<h1>(.*?)</h1>", self.render(key))[1]
            self.assertRegex(heading, r'<span class="strength">OD錠[0-9]*</span>')
            self.assertEqual(re.sub(r"<[^>]+>", "", heading), ANSWERS[key].name)
        self.assertIn('<span class="strength">「サワイ」</span>', heading)
        wide = self.render(NALFURAFINE, patch={"商品名": "ナルフラフィン塩酸塩ＯＤ錠２．５μｇ「サワイ」"})
        self.assertIn('<span class="strength">ＯＤ錠</span><span class="strength">２．５μｇ</span>', wide)

    def test_dated_check_does_not_mask_a_failed_pdf_fetch(self):
        a = ANSWERS[BETASELEMIN]
        stamp = "2026-12-17T00:42:00+09:00"
        record = dict(url=a.sources[0].url, sha256=a.sources[0].digest,
                      hash_status="daily_limit", review_status="needs_review",
                      review_reason="原典hashの今回確認が未完了。前回内容は保持",
                      last_changed_at="2026-10-29T12:00:00+09:00", last_hash_success_at=stamp,
                      last_document_attempt_at=stamp, last_seen="2026-12-19T03:50:00+09:00")
        def render(**patch):
            return self.render(BETASELEMIN, bulletins={"status": "partial", "checked_at": "2026-12-19T04:00:00+09:00",
                                                      "items": [dict(record, **patch)]})
        html = render()
        self.assertIn(a.summary, html)
        self.assertIn("日次上限", html)
        self.assertNotIn(a.summary, render(last_document_attempt_at="2026-12-18T19:00:00+09:00"))
        self.assertNotIn(a.summary, render(hash_status="failed"))
        self.assertNotIn(a.summary, render(sha256="0"*64))

    def test_monilac_package_notice_and_watch_scope(self):
        html = self.render(MONILAC)
        body = html.split("<main", 1)[1]
        lead, summary = body.split('<section class="summary"', 1)
        self.assertIn("丸石製薬　2026年12月17日掲載", lead)
        self.assertIn("2包装とも出荷停止", lead)
        official, rest = summary.split("</section>", 1)
        self.assertIn("②限定出荷（自社の事情）", official)
        self.assertIn("品目全体の供給区分の変更", official)
        brief = rest.split("</section>", 1)[0]
        for text in ("300mL", "10mL分包×84包", "再開の見通しは立っていません",
                     "出荷停止の実施日は記載されていません"):
            self.assertIn(text, brief)
        self.assertNotIn("12月下旬", brief)
        changed = self.render(MONILAC, patch={"供給状況": "③限定出荷（他社品の影響）"})
        self.assertNotIn("2包装とも出荷停止", changed.split('<section class="summary"', 1)[0])
        self.assertNotIn(ANSWERS[MONILAC].summary, changed)

    def test_package_comparison_precedes_official_status_and_explains_watch(self):
        for key, expected in {
                MONILAC: [("300mL", "出荷停止"), ("10mL分包×84包", "出荷停止")],
                "2399009D2020": [("250mg分包", "限定出荷", "通常"), ("500mg分包", "限定出荷", "通常"),
                                 ("1,000mg分包", "限定出荷", "減少"), ("2,000mg分包", "限定出荷", "減少")]
        }.items():
            html = self.render(key)
            lead, summary = html.split('<section class="summary"', 1)
            self.assertEqual(lead.count('id="package-supply"'), 1)
            box = lead.split('id="package-supply"')[1]
            rows = re.findall(r"<tr>(.*?)</tr>", box.split("<tbody>")[1], re.S)
            self.assertEqual(len(rows), len(expected))
            for line, cells in zip(rows, expected):
                self.assertIn('scope="row"', line)
                for cell in cells:
                    self.assertIn(cell, line)
            self.assertIn(ANSWERS[key].sources[0].url, box)
            self.assertIn("品目全体の供給区分の変更", summary)
            self.assertIn("包装別", summary.split("</section>")[0])
            self.assertIn('href="../#watchDashboard"', summary)
            self.assertIn("②限定出荷（自社の事情）", summary)
            if key != MONILAC:
                self.assertIn("2026年7月3日", box)
                self.assertNotIn("通常出荷", box)
                self.assertIn("2025年12月", summary)
                self.assertIn("造粒工程", summary)
                self.assertIn("未定", summary)
                self.assertNotIn("出荷停止", lead)

    def test_packaging_panel_requires_current_checked_evidence(self):
        for key in (MONILAC, "2399009D2020"):
            for options in (dict(patch={"供給状況": "①通常出荷"}),
                            dict(patch={"理由": "変更"}), dict(supplemental_trusted=False),
                            dict(mutate=lambda ns,n,t: t["packages"][0]["supply"].update(note="変更")),
                            dict(mutate=lambda ns,n,t: n.update(observed_source_sha256="0"*64))):
                self.assertNotIn('id="package-supply"', self.render(key, **options))
        self.assertNotIn('id="package-supply"', self.render(answers.PENTASA))

    def test_stop_notice_and_earlier_plans(self):
        html = self.render(MONILAC)
        self.assertIn("②限定出荷（自社の事情）", html)
        self.assertIn("2包装とも出荷停止", html)
        self.assertEqual(html.count("<summary>過去の案内"), 3)
        self.assertEqual(html.count("<div data-nosnippet>"), 3)
        for options in (dict(mutate=lambda ns,n,t: t["packages"][0]["supply"].update(status="normal")),
                        dict(mutate=lambda ns,n,t: t["packages"][0].update(package="別包装")),
                        dict(mutate=lambda ns,n,t: n.update(listed_at="2026-12-01")),
                        dict(mutate=lambda ns,n,t: n.update(resumption="再開日を確認")),
                        dict(patch={"代替候補": "解除/解消見込み: 2027年1月 / 出荷量状況: B．出荷量減少"})):
            self.assertNotIn(ANSWERS[MONILAC].summary, self.render(MONILAC, **options))

    def test_scope_and_deadlines(self):
        vit = self.render("3179107F1041")
        self.assertIn("延長は見込み", vit)
        self.assertEqual(vit.count("在庫消尽予定：2026年12月"), 2)
        self.assertNotIn("この包装の予定情報は未確認", vit)
        self.assertNotIn(ANSWERS["3179107F1041"].summary, self.render(
            "3179107F1041", mutate=lambda ns,n,t: t.pop("seller")))
        self.assertNotIn(ANSWERS["3179107F1041"].summary, self.render(
            "3179107F1041", mutate=lambda ns,n,t: t["packages"][0]["supply"]["plans"][0].update(timing="2027年2月")))
        ros = self.render("2189017F6024")
        self.assertIn("延長願を提出しない", ros)
        self.assertNotIn("2028年3月31日", ros)
        ure = self.render("2669701Q1040")
        self.assertIn("病院の資料", ure)
        self.assertIn("クリームは別品目", ure)
