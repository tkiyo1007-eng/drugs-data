"""規格比較の対象と、既存の品目ページからの入口を検証する。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from generate_item_pages import featured_item_links, item_page_lastmod, map_status, page_html
from product_navigation import (
    COMPARISON_EDIT_DATE, STRENGTH_PRODUCTS, matching_product, product_link, strength_rows,
)


PRODUCTS = {p["slug"]: p for p in STRENGTH_PRODUCTS}
DECEMBER_22 = {"erythrocin", "etanercept-nichiiko"}
DECEMBER_26 = {"xofluza", "vasomet", "antebate"}


def fixture(key, name, spec, ingredient, maker, seller, status):
    return {"YJコード": key, "商品名": name, "規格": spec, "一般名": ingredient,
            "製造メーカー": maker, "販売メーカー": seller, "供給状況": status, "更新日": "2026/10/01"}


def example_rows():
    # テスト用の区分と日付。実データの更新とは独立して3種類のレイアウトを通す。
    lev = ("レボメプロマジンマレイン酸塩", "田辺ファーマ", "田辺ファーマ", "⑤供給停止")
    bon = ("ダナゾール", "田辺ファーマ", "田辺ファーマ", "①通常出荷")
    pen = ("メサラジン", "フェリング・ファーマ", "杏林製薬", "②限定出荷（自社の事情）")
    lud = ("マプロチリン塩酸塩", "サンファーマ", "サンファーマ", "③限定出荷（他社品の影響）")
    ros = ("ロスバスタチンカルシウム", "沢井製薬", "沢井製薬", "①通常出荷")
    can = ("カンデサルタンシレキセチル", "東和薬品", "東和薬品", "②限定出荷（自社の事情）")
    con = ("メチルフェニデート塩酸塩", "ヤンセンファーマ", "ヤンセンファーマ", "①通常出荷")
    aze = ("アゼラスチン塩酸塩", "エーザイ", "エーザイ", "⑤供給停止")
    via = ("ヴィアトリス・ヘルスケア合同会社", "ヴィアトリス製薬合同会社")
    tab = ("エリスロマイシンステアリン酸塩", *via, "③限定出荷（他社品の影響）")
    oral = ("エリスロマイシンエチルコハク酸エステル", *via, "①通常出荷")
    iv = ("エリスロマイシンラクトビオン酸塩", *via, "①通常出荷")
    eta = ("エタネルセプト（遺伝子組換え）［エタネルセプト後続２］", "日医工", "日医工", "②限定出荷（自社の事情）")
    xof = ("バロキサビル マルボキシル", "塩野義製薬", "塩野義製薬", "①通常出荷")
    vas = ("テラゾシン塩酸塩水和物", "田辺ファーマ", "田辺ファーマ", "⑤供給停止")
    ant = ("ベタメタゾン酪酸エステルプロピオン酸エステル", "鳥居薬品", "鳥居薬品", "④限定出荷（その他）")
    return {
        "levotomin": [
            fixture("1172014F1043", "レボトミン錠５ｍｇ", "５ｍｇ１錠", *lev),
            fixture("1172014F2120", "レボトミン錠25mg", "25mg1錠", *lev),
            fixture("1172014F3070", "レボトミン錠50mg", "50mg1錠", *lev),
            fixture("1172014B1033", "レボトミン散10%", "10%1g", *lev),
            fixture("1172014B2048", "レボトミン散50%", "50%1g", *lev),
            fixture("1172014D1077", "レボトミン顆粒10%", "10%1g", *lev),
        ],
        "bonzol": [
            fixture("2499007F1021", "ボンゾール錠100mg", "100mg1錠", *bon),
            fixture("2499007F2028", "ボンゾール錠200mg", "200mg1錠", *bon),
        ],
        "pentasa": [
            fixture("2399009F1149", "ペンタサ錠250mg", "250mg1錠", *pen),
            fixture("2399009F2030", "ペンタサ錠500mg", "500mg1錠", *pen),
            fixture("2399009D2020", "ペンタサ顆粒94%", "94%1g", *pen),
            fixture("2399715J1020", "ペンタサ坐剤1g", "1g1個", *pen),
            fixture("2399715X1023", "ペンタサ注腸1g", "1g1個", *pen),
        ],
        "ludiomil": [
            fixture("1179008F1022", "ルジオミール錠10mg", "10mg1錠", *lud),
            fixture("1179008F2029", "ルジオミール錠25mg", "25mg1錠", *lud),
        ],
        "rosuvastatin-sawai": [
            fixture("2189017F1154", "ロスバスタチン錠2.5mg「サワイ」", "2.5mg1錠", *ros),
            fixture("2189017F2150", "ロスバスタチン錠5mg「サワイ」", "5mg1錠", *ros),
            fixture("2189017F3149", "ロスバスタチンＯＤ錠２．５ｍｇ「サワイ」", "2.5mg1錠", *ros),
            fixture("2189017F4145", "ロスバスタチンOD錠5mg「サワイ」", "5mg1錠", *ros),
        ],
        "candesartan-towa": [
            fixture("2149040F1301", "カンデサルタン錠2mg「トーワ」", "2mg1錠", *can),
            fixture("2149040F2308", "カンデサルタン錠4mg「トーワ」", "4mg1錠", *can),
            fixture("2149040F3304", "カンデサルタン錠8mg「トーワ」", "8mg1錠", *can),
            fixture("2149040F4300", "カンデサルタン錠12mg「トーワ」", "12mg1錠", *can),
            fixture("2149040F5056", "カンデサルタンOD錠2mg「トーワ」", "2mg1錠", *can),
            fixture("2149040F6052", "カンデサルタンOD錠4mg「トーワ」", "4mg1錠", *can),
            fixture("2149040F7059", "カンデサルタンOD錠8mg「トーワ」", "8mg1錠", *can),
            fixture("2149040F8055", "カンデサルタンOD錠12mg「トーワ」", "12mg1錠", *can),
        ],
        "concerta-tablets": [
            fixture("1179009G1022", "コンサータ錠18mg", "18mg1錠", *con),
            fixture("1179009G2029", "コンサータ錠27mg", "27mg1錠", *con),
            fixture("1179009G3025", "コンサータ錠36mg", "36mg1錠", *con),
        ],
        "azeptin": [
            fixture("4490004F1021", "アゼプチン錠0.5mg", "0.5mg1錠", *aze),
            fixture("4490004F2028", "アゼプチン錠1mg", "1mg1錠", *aze),
        ],
        "erythrocin": [
            fixture("6141004F1038", "エリスロシン錠100mg", "100mg1錠", *tab),
            fixture("6141004F2042", "エリスロシン錠200mg", "200mg1錠", *tab),
            fixture("6141001D1033", "エリスロシンＷ顆粒２０％", "200mg1g", *oral),
            fixture("6141001R1120", "エリスロシンドライシロップ10%", "100mg1g", *oral),
            fixture("6141001R2053", "エリスロシンドライシロップW20%", "200mg1g", *oral),
            fixture("6141400D1031", "エリスロシン点滴静注用500mg", "500mg1瓶", *iv),
        ],
        "etanercept-nichiiko": [
            fixture("3999451G1030", "エタネルセプトＢＳ皮下注１０ｍｇシリンジ１．０ｍＬ「日医工」", "10mg1mL1筒", *eta),
            fixture("3999451G2037", "エタネルセプトBS皮下注25mgシリンジ0.5mL「日医工」", "25mg0.5mL1筒", *eta),
            fixture("3999451G3033", "エタネルセプトBS皮下注50mgシリンジ1.0mL「日医工」", "50mg1mL1筒", *eta),
            fixture("3999451G4030", "エタネルセプトBS皮下注50mgペン1.0mL「日医工」", "50mg1mL1キット", *eta),
        ],
        "xofluza": [
            fixture("6250047F1022", "ゾフルーザ錠１０ｍｇ", "10mg1錠", *xof),
            fixture("6250047F2029", "ゾフルーザ錠20mg", "20mg1錠", *xof),
            fixture("6250047D1021", "ゾフルーザ顆粒2%分包", "2%500mg1包", *xof),
        ],
        "vasomet": [
            fixture("2149023F1030", "バソメット錠0.25mg", "0.25mg1錠", *vas),
            fixture("2149023F2037", "バソメット錠0.5mg", "0.5mg1錠", *vas),
            fixture("2149023F3033", "バソメット錠1mg", "1mg1錠", *vas),
            fixture("2149023F4030", "バソメット錠2mg", "2mg1錠", *vas),
        ],
        "antebate": [
            fixture("2646730M1059", "アンテベート軟膏0.05%", "0.05%1g", *ant),
            fixture("2646730N1054", "アンテベートクリーム0.05%", "0.05%1g", *ant),
            fixture("2646730Q1026", "アンテベートローション0.05%", "0.05%1g", *ant),
        ],
    }


class StrengthNavigationTests(unittest.TestCase):
    def setUp(self):
        self.groups = example_rows()
        self.rows = [row for group in self.groups.values() for row in group]
        self.keys = {row["YJコード"] for row in self.rows} - {"2399715X1023", "2189017F1154", "4490004F2028"}
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name)

    def test_display_order_independent_of_csv_and_status(self):
        self.assertEqual(list(PRODUCTS), list(self.groups))
        for slug, examples in self.groups.items():
            product = PRODUCTS[slug]
            self.assertEqual(strength_rows(product, reversed(self.rows)), examples)
            self.assertTrue(matching_product(product, examples))
            self.assertFalse(matching_product(product, []))
            self.assertFalse(matching_product(dict(product, label="別製品"), examples))
            changed = dict(examples[0], 供給状況="①通常出荷", 更新日="2027/02/01")
            self.assertEqual(strength_rows(product, [changed]), [changed])
            self.assertNotIn("比較", product_link(product, [changed])[1])

    def test_mismatch_or_duplicate_only_removes_the_affected_yj(self):
        product = PRODUCTS["pentasa"]
        first, second = self.groups["pentasa"][:2]
        for field in ("商品名", "規格", "一般名", "製造メーカー", "販売メーカー", "YJコード"):
            for value in ("", "他の値"):
                other = dict(second, **{field: value})
                self.assertEqual(strength_rows(product, [other, first]), [first])
                self.assertFalse(matching_product(product, [first, other]))
            missing = {k: v for k, v in second.items() if k != field}
            self.assertEqual(set(featured_item_links(self.site, [first, missing], self.keys)),
                             {first["YJコード"]})
        for other in (second, dict(second, 商品名="別製品")):
            self.assertEqual(strength_rows(product, [first, second, other]), [first])
            self.assertNotIn(second["YJコード"],
                             featured_item_links(self.site, [other, second, first], self.keys))

    def test_same_quantity_does_not_merge_different_forms(self):
        for slug, left, right in (("pentasa", -2, -1), ("levotomin", 3, 5),
                                  ("rosuvastatin-sawai", 1, 3), ("candesartan-towa", 1, 5),
                                  ("erythrocin", 2, 4), ("antebate", 0, 1), ("antebate", 1, 2)):
            first, second = self.groups[slug][left], self.groups[slug][right]
            self.assertEqual(first["規格"], second["規格"])
            self.assertFalse(strength_rows(PRODUCTS[slug], [dict(first, 商品名=second["商品名"])]))

    def test_erythrocin_requires_the_correct_salt_or_ester_per_yj(self):
        rows = self.groups["erythrocin"]
        for row in rows:
            for other in {r["一般名"] for r in rows} - {row["一般名"]}:
                with self.subTest(yj=row["YJコード"], ingredient=other):
                    self.assertFalse(strength_rows(PRODUCTS["erythrocin"], [dict(row, 一般名=other)]))

    def test_etanercept_checks_biosimilar_company_and_device(self):
        product = PRODUCTS["etanercept-nichiiko"]
        syringe, pen = self.groups["etanercept-nichiiko"][-2:]
        for wrong in (dict(pen, 商品名=syringe["商品名"]), dict(pen, 規格=syringe["規格"]),
                      dict(pen, 商品名=pen["商品名"].replace("日医工", "他社")),
                      dict(pen, 一般名=pen["一般名"].replace("後続２", "後続１")),
                      dict(pen, 製造メーカー="他社"), dict(pen, 販売メーカー="他社")):
            with self.subTest(wrong=wrong):
                self.assertEqual(strength_rows(product, [wrong, syringe]), [syringe])
                self.assertFalse(matching_product(product, [wrong, syringe]))

    def test_only_published_items_get_a_single_link_watch_explanation_and_edit_date(self):
        links = featured_item_links(self.site, self.rows, self.keys)
        self.assertEqual(set(links), self.keys)
        self.assertEqual(sum(link[0] not in DECEMBER_22 | DECEMBER_26 for link in links.values()), 29)
        self.assertEqual(sum(link[0] in DECEMBER_22 for link in links.values()), 10)
        self.assertEqual(sum(link[0] in DECEMBER_26 for link in links.values()), 10)
        self.assertEqual(sum(link[0] in {"pentasa", "levotomin", "bonzol", "ludiomil"}
                             for link in links.values()), 14)
        for slug, rows in self.groups.items():
            for row in rows:
                key = row["YJコード"]
                if key not in self.keys:
                    continue
                with self.subTest(key=key):
                    self.assertEqual(links[key][0], slug)
                    page = page_html(row, key, map_status(row["供給状況"]), "2026-12-20", [],
                                     self.keys, comparison_link=links[key])
                    self.assertEqual(page.count(f'href="../products/{slug}.html"'), 1)
                    self.assertEqual(page.count('id="watchQuick"'), 1)
                    self.assertIn(f'const watchKey = "{key}"', page)
                    hint = "次回このブラウザで供給区分の変更を確認できます"
                    edit = "2026-12-22" if slug in DECEMBER_22 else COMPARISON_EDIT_DATE
                    if key in {"6250047F2029", "2399009D2020"}:
                        hint = "次回はこのブラウザの「監視」で品目全体の供給区分の変更を確認できます"
                    if (slug in {"erythrocin", "etanercept-nichiiko", "ludiomil"}
                            or key in {"6250047F2029", "2646730Q1026", "2399009F1149", "2399009F2030",
                                       "2399009D2020", "2399715J1020"}):
                        edit = "2026-12-27"
                        self.assertEqual(item_page_lastmod(row), edit)
                        self.assertIn('class="inq-answer"', page)
                    elif slug in DECEMBER_26:
                        edit = "2026-12-26"
                    else:
                        self.assertLess(item_page_lastmod(row), COMPARISON_EDIT_DATE)
                    self.assertLess(page.index(hint), page.index('class="item-freshness"'))
                    self.assertEqual(item_page_lastmod(row, comparison_link=links[key]), edit)
                    self.assertRegex(page, rf'"dateModified":\s*"{edit}"')
                    self.assertIn('class="supply-navigation"', page)
                    self.assertIn('class="watch-purpose"', page)
                    self.assertNotIn(' style="', page)
                    later = dict(row, 更新日="2027/01/05")
                    self.assertEqual(item_page_lastmod(later, comparison_link=links[key]), "2027-01-05")
