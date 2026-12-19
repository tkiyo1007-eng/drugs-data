"""検索表示で包装、販売経路、経過措置の予定と確定を混同しない。"""
import copy
from html import unescape
import json
from pathlib import Path
import re
import unittest

import generate_item_pages as pages
from item_supply_answers import (ANSWERS, BETASELEMIN, BREDININ, CLEARAMIN,
                                 INSIDE, MONILAC, NALFURAFINE, REMICUT)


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
        row.update(patch or {})
        notices = copy.deepcopy(self.notices)
        if mutate:
            n = next(n for n in notices if n["id"] == answer.notice_id)
            mutate(notices, n, next(t for t in n["targets"] if t["yj_code"] == key))
        return pages.page_html(row, key, pages.map_status(row["供給状況"]), day, [], {key},
                               manufacturer_notices=notices, manufacturer_bulletins=bulletins or {"status": "ok", "items": []},
                               **options)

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
                             dict(patch={"供給状況": "⑤供給停止" if key == INSIDE else "①通常出荷"}),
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
