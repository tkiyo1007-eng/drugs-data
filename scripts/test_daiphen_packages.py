"""ダイフェンの剤形の照合と、包装情報・供給区分・出荷量の区別。"""

import unittest

import daiphen_packages as daiphen
import generate_item_pages as pages


TABLETS = {"YJコード": "6290100F2107", "商品名": "ダイフェン配合錠", "規格": "１錠",
           "一般名": "スルファメトキサゾール・トリメトプリム", "製造メーカー": "鶴原製薬",
           "販売メーカー": "鶴原製薬", "供給状況": "①通常出荷",
           "代替候補": "解除/解消見込み: エ. － / 出荷量状況: B．出荷量減少"}
GRANULES = dict(TABLETS, YJコード="6290100D1070", 商品名="ダイフェン配合顆粒", 規格="１ｇ",
                代替候補="解除/解消見込み: エ. － / 出荷量状況: Aプラス．出荷量増加")


class DaiphenPackageTests(unittest.TestCase):
    def test_each_form_is_indexed_including_normal_status_and_retains_source_date(self):
        for row in (TABLETS, GRANULES):
            key = row["YJコード"]
            self.assertTrue(pages.should_generate(row, key, set(), {}, {}))
            self.assertFalse(pages.should_generate(dict(row, 製造メーカー="別企業"), key, set(), {}, {}))
            page = pages.page_html(row, key, "ok", "2026-12-24", [], {key},
                                   dataset_date="2026-12-24", has_package_jan=True,
                                   version_metadata=dict(mhlw_excel_date="2026-12-23", version=202612240900))
            self.assertIn('厚労省基準日　<time>2026-12-23</time>', page)
            self.assertEqual(page.count('id="package-supply"'), 1)
            self.assertLess(page.index('id="package-supply"'), page.index('<dsn-package-jans'))
            self.assertIn('包装別の変更は対象外です', page)
            self.assertEqual(page.count('<dsn-package-jans'), 1)

    def test_only_verified_form_and_manufacturer(self):
        self.assertTrue(daiphen.matches(dict(GRANULES, 規格="1g")))
        for field in ("YJコード", "商品名", "規格", "一般名", "製造メーカー", "販売メーカー"):
            with self.subTest(field=field):
                wrong = dict(TABLETS, **{field: GRANULES[field] if TABLETS[field] != GRANULES[field] else "他社"})
                self.assertFalse(daiphen.matches(wrong))
                self.assertEqual(daiphen.panel(wrong), "")
                self.assertEqual(daiphen.metadata(wrong), ("", ""))

    def test_insert_is_packaging_evidence_only(self):
        for row, labels, other, detail in (
            (TABLETS, ("PTP100錠", "PTP600錠"), "分包", "10錠×60"),
            (GRANULES, ("バラ100g", "1g×100包", "1g×600包"), "PTP", "乾燥剤入り"),
        ):
            panel = daiphen.panel(row)
            self.assertIn("460028_6290100D1070_1_20#page=4", panel)
            self.assertIn("2026年6月改訂", panel)
            self.assertIn("第22項", panel)
            self.assertIn(detail, panel)
            self.assertNotIn(other, panel)
            self.assertNotIn("JAN", panel)
            self.assertEqual(panel.count("<td>未確認</td>"), len(labels))
            self.assertNotIn("通常出荷", panel)
            title, desc = daiphen.metadata(row)
            for label in labels:
                self.assertIn(label, panel)
                self.assertIn(label, title)
            self.assertIn("包装別の出荷状況は未確認", desc)

    def test_item_status_and_volume_follow_the_source(self):
        self.assertIn("通常出荷・出荷量減少", daiphen.metadata(TABLETS)[1])
        self.assertIn("通常出荷・出荷量増加", daiphen.metadata(GRANULES)[1])
        changed = dict(TABLETS, 供給状況="⑤供給停止", 出荷量状況="C．出荷停止")
        desc = daiphen.metadata(changed)[1]
        self.assertIn("供給停止・出荷停止", desc)
        self.assertNotIn("減少", desc)
        self.assertEqual(daiphen.panel(changed), daiphen.panel(TABLETS))
        unknown = dict(TABLETS, 供給状況="不明", 出荷量状況="－")
        self.assertNotIn("通常出荷", daiphen.metadata(unknown)[1])
        self.assertNotIn("減少", daiphen.metadata(unknown)[1])
