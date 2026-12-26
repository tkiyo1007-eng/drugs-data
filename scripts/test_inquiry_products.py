"""過去の原文の表示範囲を固定し、原表と取り違えない。"""
import unittest

from inquiry_products import INQUIRY_PRODUCTS, additional_sources, _REVIEWED


def identity(key):
    fields = ("商品名", "製造メーカー", "販売メーカー", "規格")
    return {"YJコード": key, **dict(zip(fields, _REVIEWED[INQUIRY_PRODUCTS[key]][key]))}


class InquiryProductsTest(unittest.TestCase):
    def test_dated_references_are_not_inherited(self):
        self.assertEqual(len(set(INQUIRY_PRODUCTS.values())), 25)
        self.assertEqual(len(INQUIRY_PRODUCTS), 110)
        self.assertEqual(len(INQUIRY_PRODUCTS), sum(map(len, _REVIEWED.values())))
        extra = {k for k in INQUIRY_PRODUCTS if additional_sources(identity(k))}
        self.assertEqual(len(extra), 10)
        for k in extra:
            row = identity(k)
            for field in row:
                with self.subTest(key=k, field=field):
                    self.assertFalse(additional_sources({**row, field: row[field] + "別"}))
            for label, url, note in additional_sources(row):
                self.assertIn("の原文", label)
                self.assertTrue(url.startswith("https://"))
                self.assertTrue(note)
                self.assertIn("202", label)

    def test_no_old_dsep_3_schedule_and_no_single_pack_inference(self):
        self.assertFalse(additional_sources(identity("2190103F1038")))
        for key in ("2190101F1039", "2190102F1033", "2190104F1032"):
            self.assertIn("実際の終了日は未確認", additional_sources(identity(key))[0][2])
        for key in ("1190018F5193", "2190101F1110"):
            self.assertIn("品目全体", additional_sources(identity(key))[0][2])
            self.assertIn("包装ごとの出荷状況は記載されていません", additional_sources(identity(key))[0][2])
