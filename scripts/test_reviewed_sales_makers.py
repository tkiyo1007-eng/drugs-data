import unittest

from scripts.reviewed_sales_makers import reviewed_seller


class ReviewedSellerTests(unittest.TestCase):
    def test_verified_combinations_only(self):
        for yj, name, maker, seller in [
            ("2149048F3106", "アジルサルタン錠１０ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ", "武田薬品工業"),
            ("2149040F2391", "カンデサルタン錠４ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ", "武田薬品工業"),
            ("2149040F3398", "カンデサルタン錠８ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ", "武田薬品工業"),
            ("2189011F1319", "シンバスタチン錠５ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ", "武田薬品工業"),
            ("3969014F1040", "リナグリプチン錠５ｍｇ「杏林」", "キョーリンリメディオ", "杏林製薬"),
        ]:
            with self.subTest(yj=yj):
                self.assertEqual(reviewed_seller(yj, name, maker), seller)
                self.assertEqual(reviewed_seller(yj, name, "別会社"), "")
                self.assertEqual(reviewed_seller(yj, "別規格", maker), "")
                self.assertEqual(reviewed_seller("", name, maker), "")
        self.assertEqual(reviewed_seller("2149040F2391", "カンデサルタン錠８ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ"), "")
