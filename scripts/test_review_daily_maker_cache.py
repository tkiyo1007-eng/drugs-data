import datetime as dt
import json
import unittest

from review_daily_maker_cache import SOURCE_MAKERS, review

DAY = dt.date(2026, 12, 22)
DATE = DAY.isoformat()


def health():
    rows = [{"source": s, "ok": True, "count": 2, "error": "", "last_success": DATE} for s in SOURCE_MAKERS]
    doc = {"checked": DATE, "sources": rows, "total": len(rows)*2}
    doc["last_attempt"] = dict(doc, sources=[dict(r) for r in rows], status="success", errors=[])
    return doc


def item(maker, url, title="未照合の案内", checked=DATE):
    return {"maker": maker, "url": "https://example.invalid/" + url, "title": title, "checked": checked}


class DailyReview(unittest.TestCase):
    def test_isolated_summary_hashes_only_and_no_repeat(self):
        rows = [(item("日医工", "a"), True)]
        baseline, _, count = review(health(), rows, {}, DAY)
        self.assertEqual(count, 0)
        changed = [(item("日医工", "a", "変更後"), True), (item("沢井製薬", "b"), False)] * 2
        changed += [(item("沢井製薬", "c", checked="2026-11-01"), True)]
        saved, text, count = review(health(), changed, baseline, DAY)
        self.assertEqual(count, 2)
        self.assertIn("沢井製薬**　新規 1本", text)
        self.assertIn("日医工**　新規 0本、改訂候補 1本", text)
        for raw in ["変更後", "未照合の案内", "https:"]:
            self.assertNotIn(raw, json.dumps(saved, ensure_ascii=False)+text)
        self.assertEqual(review(health(), changed, saved, DAY)[-1], 0)

    def test_only_public_pdfs_for_this_maker_are_linked(self):
        baseline = review(health(), [], {}, DAY)[0]
        url = "https://med.sawai.co.jp/file/test.pdf"
        rows = [(dict(item("沢井製薬","a"), url=v), True) for v in
                (url, url+"?secret=1", url+"#page=2", url.replace("med.", "example."),
                 url.replace("med.", "login@med."), url.replace("test.pdf","page.html"))]
        saved, text, count = review(health(), rows, baseline, DAY)
        self.assertEqual(count, 6)
        self.assertIn("[原文1]("+url+")", text)
        self.assertEqual(text.count("https://"), 1)
        self.assertNotIn("https://", json.dumps(saved))
        rows[0][0]["title"] = "差し替え確認用"
        text = review(health(), rows, saved, DAY)[1]
        self.assertIn("改訂候補の公式資料", text)
        self.assertNotIn("差し替え確認用", text)

    def test_reappearing_old_notice_is_not_given_the_collection_date(self):
        base = review(health(), [], {}, DAY)[0]
        rows = [(dict(item("沢井製薬", "x"), url="https://med.sawai.co.jp/file/"+name+".pdf",
                      announced_at=date, event_type=kind), False) for name, date, kind in [
                        ("a","2026-11-09","resumed"),("b",DATE,"limited"),("c","bad","unknown")]]
        _, text, _ = review(health(), rows, base, DAY)
        self.assertLess(text.index("調整候補"), text.index("再開候補"))
        self.assertIn("再開候補　参考日 2026-11-09",text)
        self.assertIn("参考日 不明",text)
        self.assertIn("以前の案内も含みます",text)

    def test_only_recognized_nipro_document_path(self):
        url = "https://med.nipro.co.jp/sfsites/c/sfc/servlet.shepherd/version/download/" + "a"*18
        baseline = review(health(), [], {}, DAY)[0]
        rows = [(dict(item("ニプロ","a"),url=s), False) for s in
                (url, url[:-1], url+"?id=x", url.replace("download/","redirect/"))]
        _, text, _ = review(health(), rows, baseline, DAY)
        self.assertIn("[原文1]("+url+")",text)
        self.assertEqual(text.count("https://"),1)

    def test_one_failed_parser_keeps_both_nichiiko_sources_and_other_makers_advance(self):
        baseline = review(health(), [], {}, DAY)[0]
        doc = health()
        attempt = doc["last_attempt"]
        attempt.update(status="partial", total=attempt["total"] - 2, errors=["failed"])
        row = next(r for r in attempt["sources"] if r["source"] == "parse_nichiiko_excel")
        row.update(ok=False, count=0, retained=True, retained_count=2, error="failed")
        rows = [(item("日医工", "a"), False), (item("久光製薬", "b"), True)]
        saved, text, count = review(doc, rows, baseline, DAY)
        self.assertEqual(saved["日医工"], baseline["日医工"])
        self.assertEqual(count, 1)
        self.assertIn("日医工　取得失敗", text)
        self.assertIn("久光製薬**　新規 1本", text)
        self.assertEqual(review(health(), rows, saved, DAY)[-1], 1)

    def test_stale_or_failed_retains_history(self):
        rows = [(item("沢井製薬", "x"), True)]
        baseline = review(health(), [], {}, DAY)[0]
        _, summary, count = review(health(), rows, baseline, DAY+dt.timedelta(days=1))
        self.assertIn("前日", summary)
        self.assertEqual(count, 1)
        doc = health()
        for delay in [2, -1, 0]:
            if not delay:
                doc["last_attempt"].update(status="failed", errors=["validation failed"])
            saved, summary, count = review(doc, rows, baseline, DAY+dt.timedelta(days=delay))
            self.assertEqual(saved, baseline)
            self.assertEqual(count, 0)
            self.assertIn("差分", summary)
            self.assertIn("未確認", summary)
