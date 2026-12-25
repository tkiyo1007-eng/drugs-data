"""比較ページのメタデータ、表示内容、原文が使えない場合の切り分け。"""
import json
import re
import unittest
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from generate_curated_pages import (baloxavir_notice, load_rows, manufacturer_notice_index, product_page,
                                    product_package_snapshot, row_link)
from strength_comparisons import archived_package_notices, historical_package_matches
from product_navigation import COMPARISON_EDIT_DATE, STRENGTH_PRODUCTS, strength_rows
import xofluza_item

ROOT = Path(__file__).resolve().parents[1]


class StrengthComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = load_rows(ROOT / "drugs_app_ready.csv")
        cls.rows = {p["slug"]: strength_rows(p, rows) for p in STRENGTH_PRODUCTS}
        cls.products = {p["slug"]: p for p in STRENGTH_PRODUCTS}
        cls.keys = set(json.loads((ROOT / "items/keys.json").read_text(encoding="utf-8")))

    def test_generated_item_graph_matches_visible_rows_and_actual_links(self):
        for slug, rows in self.rows.items():
            with self.subTest(slug=slug):
                page = (ROOT / f"products/{slug}.html").read_text(encoding="utf-8")
                canonical = f"https://kyokyu-navi.jp/products/{slug}.html"
                self.assertIn(f'rel="canonical" href="{canonical}"', page)
                graph = json.loads(re.search(r'type="application/ld\+json">(.*?)</script>', page)[1])
                doc = graph["@graph"][0]
                self.assertEqual(doc['url'], canonical)
                self.assertEqual(doc['name'], unescape(re.search(r'<title>(.*?)</title>', page)[1]))
                self.assertEqual(doc['description'], unescape(re.search(r'name="description" content="(.*?)"', page)[1]))
                self.assertEqual(doc['mainEntity']['numberOfItems'], len(rows))
                self.assertEqual([i['name'] for i in doc['mainEntity']['itemListElement']],
                                 [row["商品名"] for row in rows])
                self.assertEqual(re.findall(r'<button type="button" data-watch-key="([^"]+)"', page),
                                 [row['YJコード'] for row in rows])
                for row in rows:
                    href = row_link(row, self.keys)
                    self.assertIn(f'class="sc-name" href="{href}"', page)
                    if row["YJコード"] in self.keys:
                        target = (ROOT / "products" / href).read_text(encoding="utf-8")
                        self.assertEqual(target.count(f'href="../products/{slug}.html"'), 1)
                for link in re.findall(r'href="#([^"]+)"', page):
                    self.assertEqual(page.count(f'id="{link}"'), 1)

    def test_no_default_normal_status_date_or_other_strength_for_unconfirmed_row(self):
        row = dict(self.rows["pentasa"][0], 供給状況="未確認", 更新日="2026/02/30", 代替候補="")
        page, lastmod = product_page(self.products['pentasa'], [row], set(), {})
        self.assertIn("公表区分未確認", page)
        self.assertIn("厚労省の基準日未確認", page)
        self.assertIn("公表行更新 未確認", page)
        self.assertNotIn("2026-02-30", page)
        self.assertNotIn("500mg", page)
        self.assertNotIn("通常出荷", page.split("</head>")[0])
        self.assertNotIn('class="sc-badge sc-ok"', page)
        self.assertEqual(lastmod, COMPARISON_EDIT_DATE)

    def test_each_package_anchor_contains_only_its_own_jan_component(self):
        for slug, count in (("xofluza", 3), ("vasomet", 4), ("antebate", 3)):
            page = (ROOT / f"products/{slug}.html").read_text(encoding="utf-8")
            self.assertEqual(len(self.rows[slug]), count)
            self.assertEqual(page.count('src="../package-jans.js"'), 1)
            self.assertEqual(page.count('<dsn-package-jans '), count)
            for row in self.rows[slug]:
                key = row["YJコード"]
                self.assertIn(f'href="#packages-{key}"', page)
                block = page.split(f'id="packages-{key}"', 1)[1].split('class="packages-back"', 1)[0]
                self.assertEqual(re.findall(r'data-yj="([^"]+)"', block), [key])
                self.assertIn("data-source-date=", block)
                self.assertIn("data-detail", block)
                self.assertEqual("data-compact-unavailable" in block, key in {"2646730M1059", "2646730N1054"})
                if key != xofluza_item.KEY:
                    self.assertIn("現在の包装別の出荷状況は未確認", block)
                    self.assertNotIn(xofluza_item.NOTICE, block)
                    self.assertNotIn(xofluza_item.STOCK_URL, block)
                if slug == "antebate" and key != "2646730Q1026":
                    self.assertNotIn("ant_2412.pdf", block)

    def test_xofluza_stock_and_shipment_sources_and_recheck(self):
        rows = [dict(row, 供給状況="①通常出荷") for row in self.rows["xofluza"]]
        ns = json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
        notices = [n for n in ns if n["id"] in {xofluza_item.NOTICE_ID, xofluza_item.STOCK_ID}]
        self.assertEqual(len(notices), 2)
        with TemporaryDirectory() as directory:
            item_dir = Path(directory)
            item = item_dir / f"{xofluza_item.KEY}.html"
            item.write_text(xofluza_item.panel(stock=True))
            def panel(records, day="2026-12-25"):
                return baloxavir_notice(rows, {xofluza_item.KEY}, {}, day, records, {}, item_dir)
            snapshot = panel(notices)
            page, _ = product_page(self.products["xofluza"], rows, self.keys, {}, package_snapshot=snapshot)
            for value in (xofluza_item.NOTICE, xofluza_item.STOCK_URL, "PTP10錠　出荷一時停止予定",
                          "PTP2錠　出荷継続", "2027年1月上旬", "2027年4月上旬"):
                self.assertIn(value, page)
            self.assertNotIn("220万人", page)
            self.assertNotIn("2か月分", page)
            self.assertFalse(panel(notices, "2027-04-01"))
            self.assertFalse(panel([n for n in notices if n["id"] == xofluza_item.STOCK_ID]))
            self.assertFalse(panel([dict(notices[0], observed_source_sha256="9"*64), notices[1]]))
            item.write_text(xofluza_item.panel(stock=False))
            self.assertFalse(panel(notices))

    def test_history_is_historical_and_rejects_mismatched_package_and_source(self):
        notices = json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
        for slug, size in (("vasomet", 4), ("antebate", 1)):
            rows = self.rows[slug]
            def history(records, bulletins=None):
                return historical_package_matches(slug, rows, manufacturer_notice_index(records), bulletins)
            matches = history(notices)
            self.assertEqual(len(matches), size)
            page, _ = product_page(self.products[slug], rows, self.keys, {}, evidence=matches)
            self.assertEqual(page.count("過去の案内　"), size)
            if slug == "vasomet":
                self.assertEqual(page.count("当時の在庫消尽見込みは2026年10月頃"), 1)
                self.assertEqual(page.count("当時の在庫消尽見込みは2026年12月頃"), 3)
                self.assertEqual(page.split("<main>", 1)[1].count("実際の終了日は未確認"), 4)
            else:
                self.assertIn("10g×10本・10g×50本", page)
                self.assertIn("鳥居薬品・2024年12月", page)
            for key, match in matches.items():
                n, t = match["notice"], match["target"]
                self.assertNotIn(key, history([dict(n, observed_source_sha256="0"*64)]))
                self.assertNotIn(key, history([n], {"document_checks": [{"url": n["url"], "status": "error"}]}))
                for change in ({"unified_product_code": "000000000"}, {"package": "別包装"}):
                    other = dict(t, packages=[dict(t["packages"][0], **change)] + t["packages"][1:])
                    self.assertNotIn(key, history([dict(n, targets=[other])]))

    def test_separate_dosage_forms_and_search_by_sales_name_instead_of_combination_ingredient(self):
        for slug, drug, house in (("rosuvastatin-sawai", "ロスバスタチン", "サワイ"),
                                 ("candesartan-towa", "カンデサルタン", "トーワ")):
            rows = self.rows[slug]
            page, _ = product_page(self.products[slug], rows, set(), {})
            self.assertNotIn(quote(drug + " " + house), page)
            for key, suffix in (("standard", "錠"), ("od", "OD錠")):
                block = page.split(f'<section aria-labelledby="form-{key}">', 1)[1].split("</section>")[0]
                expected = [r["YJコード"] for r in rows if ("ＯＤ" in r["商品名"] or "OD" in r["商品名"]) == (key == "od")]
                self.assertEqual(re.findall('data-watch-key="([^"]+)"', block), expected)
                self.assertIn(quote(drug + suffix + " " + house) + "&amp;view=packages", block)
                self.assertEqual(block.count("view=packages"), 1)
            reduced, _ = product_page(self.products[slug], [rows[0]], set(), {})
            self.assertNotIn("OD錠", reduced)
            self.assertNotIn('href="#form-od"', reduced)

    def test_mixed_sales_notice_cannot_mark_all_sawai_packages_as_discontinued(self):
        row = next(r for r in self.rows["rosuvastatin-sawai"] if r["YJコード"] == "2189017F4145")
        ns = json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
        notice = next(n for n in ns if n["id"] == "sawai-rosuva-limited-package-discontinuation-202305")
        for n, show in ((notice, True), (dict(notice, sha256="b"*64), False)):
            evidence = {}
            snapshot, _ = product_package_snapshot(
                [row], manufacturer_notice_index([n]), {}, self.keys, include_details=True,
                link_comparison=True, comparison_evidence=evidence)
            self.assertEqual(bool(evidence), show)
            self.assertEqual("PTP140錠：販売中止（在庫消尽済み）" in snapshot, show)
            for name in ("PTP100錠", "PTP500錠", "バラ200錠"):
                self.assertNotIn(name + "：販売中止", snapshot)
                self.assertEqual(name + "：販売継続（2023年5月の案内時点）" in snapshot, show)

    def test_normal_shipping_and_reduced_volume_remain_distinct(self):
        row = dict(self.rows["azeptin"][0], 供給状況="①通常出荷", 代替候補="解除/解消見込み: エ. － / 出荷量状況: B．出荷量減少")
        page, _ = product_page(self.products["azeptin"], [row], set(), {})
        self.assertIn('class="sc-badge sc-ok">通常出荷', page)
        self.assertIn('class="sc-date sc-caution"><span>出荷量減少', page)

    def notice_snapshot(self, slug, key, *ids, changed=""):
        row = next(r for r in self.rows[slug] if r["YJコード"] == key)
        records = json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
        ns = [dict(n, observed_source_sha256="0"*64) if n["id"] == changed else n
              for n in records if n["id"] in ids]
        self.assertEqual({n["id"] for n in ns}, set(ids))
        snapshot, _ = product_package_snapshot(
            [row], manufacturer_notice_index(ns), {}, self.keys, include_details=True,
            link_comparison=True, comparison_evidence={})
        return snapshot

    def test_item_facts_precede_old_package_statements_only_on_reviewed_strengths(self):
        levo = "tanabe-levotomin-p20615-202607"
        for slug, key, notice, packaging, period, finding, old in (
                ("rosuvastatin-sawai", "2189017F1154", "sawai-rosuvastatin-4613-ptp140-202305",
                 "PTP100錠・PTP500錠・バラ200錠", "沢井製薬・2026年12月8日版", "通常出荷・出荷量減少", "2023年5月"),
                *(("levotomin", yj, levo, "バラ1,000錠（ボトル）", "厚労省・2026年12月21日版",
                   "供給停止・在庫消尽済み", "2026年7月") for yj in ("1172014F2120", "1172014F3070"))):
            with self.subTest(yj=key):
                page = self.notice_snapshot(slug, key, notice).split(f'id="packages-{key}"')[1]
                first, history = page.split('<p class="sc-context">', 1)
                self.assertIn(packaging + "<br>現在の出荷状況は未確認", first)
                self.assertIn(f"品目全体（{period}）<br>{finding}", first)
                self.assertNotIn("PTP140錠", first)
                self.assertIn(old, history)
                if notice == levo:
                    self.assertIn("在庫消尽予定 2026年10月末頃", history)
                    self.assertNotIn("PTP", first)
                else:
                    self.assertIn("PTP140錠：販売中止", history)
                self.assertNotIn(finding, self.notice_snapshot(slug, key, notice, changed=notice))
        self.assertNotIn("2026年12月21日版", self.notice_snapshot("levotomin", "1172014F1043", levo))

    def test_sawai_new_release_does_not_include_discontinued_or_standard_tablets(self):
        ids = ("sawai-rosuvastatin-od-released-202612", "sawai-rosuva-limited-package-discontinuation-202305")
        page = self.notice_snapshot("rosuvastatin-sawai", "2189017F4145", *ids)
        self.assertEqual(page.count("通常出荷（12月8日から限定出荷解除）"), 3)
        self.assertIn("PTP140錠は販売中止", page)
        self.assertNotIn("PTP140錠：通常出荷", page)
        self.assertNotIn("PTP100錠は販売中止", page)
        # 解除文書には140錠が対象外とある。旧文書の中止判断とリンクだけを取り下げる。
        pending = self.notice_snapshot("rosuvastatin-sawai", "2189017F4145", *ids, changed=ids[1])
        self.assertNotIn("PTP140錠は販売中止", pending)
        self.assertNotIn("pr28_4616_1.pdf", pending)
        self.assertIn("普通錠とPTP140錠はこの案内の対象に含まれていません", pending)
        self.assertEqual("", self.notice_snapshot("rosuvastatin-sawai", "2189017F4145", *ids, changed=ids[0]))
        self.assertEqual("", self.notice_snapshot("rosuvastatin-sawai", "2189017F2150", *ids))

    def test_towa_current_pack_status_and_announced_sales_plans_are_independent(self):
        ids = ("towa-candesartan-packages-20261217", "towa-candesartan-od-4-discontinuation-20261029",
               "towa-candesartan-selected-packs-end-202505")
        od = self.notice_snapshot("candesartan-towa", "2149040F6052", *ids)
        self.assertIn("PTP500錠：通常出荷", od)
        self.assertIn("PTP500錠が2027年5月", od)
        self.assertIn("PTP100錠・バラ300錠が2027年6月", od)
        self.assertIn("PTP140錠は販売中止", od)
        self.assertNotIn("2027年", self.notice_snapshot("candesartan-towa", "2149040F6052", *ids, changed=ids[1]))
        plain = self.notice_snapshot("candesartan-towa", "2149040F2308", *ids)
        self.assertIn("PTP500錠：限定出荷", plain)
        self.assertIn("PTP140錠・PTP700錠は販売中止", plain)
        self.assertNotIn("2027年", plain)
        two = self.notice_snapshot("candesartan-towa", "2149040F1301", *ids)
        self.assertIn("バラ300錠はこの一覧に記載がなく", two)
        self.assertNotIn("バラ300錠：限定出荷", two)

    def test_concerta_society_publication_and_pharmacy_handling_are_not_package_status(self):
        ids = ("janssen-concerta-limited-202612", "janssen-concerta-limited-202607",
               "janssen-concerta-pharmacy-transfer-202607")
        for row in self.rows["concerta-tablets"]:
            snapshot = self.notice_snapshot("concerta-tablets", row["YJコード"], *ids)
            self.assertIn("学会の掲載ページ", snapshot)
            self.assertIn("oshirase_20261202.pdf", snapshot)
            self.assertNotIn("oshirase_20260723", snapshot)
            self.assertIn("PTP100錠：限定出荷", snapshot)
            self.assertIn("解除時期は記載されていません", snapshot)

    def test_package_reference_does_not_imply_supply_or_import_other_strengths(self):
        product = self.products["azeptin"]
        half, one = self.rows["azeptin"]
        page, _ = product_page(product, [half], set(), {})
        self.assertIn("PTP100錠・500錠", page)
        self.assertIn("包装別案内は未確認", page)
        self.assertNotIn("1,000錠", page)
        self.assertNotIn('id="packages-', page)
        page, _ = product_page(product, [dict(one, 製造メーカー="別企業")], set(), {})
        self.assertNotIn("電子添文", page)
        pentasa = self.products["pentasa"]
        rows = self.rows["pentasa"]
        full, _ = product_page(pentasa, rows, set(), {})
        partial, _ = product_page(pentasa, rows[:-1], set(), {})
        self.assertIn("注腸1g　100mLボトル×7本", full)
        self.assertNotIn("100mLボトル", partial)

    def test_half_mg_recall_stays_in_past_section_and_tracks_current_status(self):
        product = self.products["azeptin"]
        half, one = self.rows["azeptin"]
        key = 'id="azeptin-05mg-recall"'
        stopped = dict(half, 供給状況="⑤供給停止")
        page, _ = product_page(product, [stopped, one], set(), {})
        before, rest = page.split(key)
        recall, after = rest.split("</section>", 1)
        self.assertNotIn("自主回収", before + after)
        self.assertNotIn("kaisyuu2018-2-8643", before + after)
        for text in ("過去の回収", "アゼプチン錠0.5mg", "2019年1月8日", "PTP100錠", "PTP500錠",
                     "当時使用期限内", "全ロット", "現在の供給停止との関係は未確認",
                     "https://www.mhlw.go.jp/topics/bukyoku/iyaku/kaisyu/2018/kaisyuu2018-2-8643.html"):
            self.assertIn(text, recall)
        for rows in ([one], [half, half], [dict(half, 製造メーカー="別企業")]):
            self.assertNotIn(key, product_page(product, rows, set(), {})[0])
        changed, _ = product_page(product, [dict(half, 供給状況="①通常出荷")], set(), {})
        self.assertIn(key, changed)
        self.assertNotIn("現在の供給停止", changed)

    def test_pentasa_granule_shortcut_requires_matching_item_and_visible_comparison(self):
        product = self.products["pentasa"]
        rows = self.rows["pentasa"]
        key = "2399009D2020"
        row = next(r for r in rows if r["YJコード"] == key)
        notices = [n for n in json.loads((ROOT / "manufacturer_notices.json").read_text())["notices"]
                   if n["id"] == "kyorin-pentasa-supply-20260703"]
        evidence = {}
        snapshot, _ = product_package_snapshot(
            rows, manufacturer_notice_index(notices), {}, self.keys,
            include_details=True, link_comparison=True, comparison_evidence=evidence)
        href = f'href="../items/{key}.html#package-supply"'
        with TemporaryDirectory() as temp:
            item = Path(temp) / f"{key}.html"

            def render(items=rows, keys=self.keys, notices=evidence):
                return product_page(product, items, keys, {}, package_snapshot=snapshot,
                                    evidence=notices, item_dir=item.parent)

            self.assertNotIn(href, render()[0])
            item.write_text('<section id="old"></section>', encoding="utf-8")
            self.assertNotIn(href, render()[0])
            item.write_text('<section id="package-supply"></section>', encoding="utf-8")
            page, modified = render()
            self.assertEqual(page.count(href), 1)
            self.assertLess(page.index(href), page.index('href="#packageSnapshotTitle"'))
            self.assertIn("ペンタサ顆粒94%の分包4種類を比較", page)
            description = re.search(r'name="description" content="(.*?)"', page)[1]
            self.assertIn("顆粒94%の分包4種類", description)
            self.assertIn("出荷量", description)
            self.assertGreaterEqual(modified, "2026-12-24")
            missing = [r for r in rows if r != row]
            incomplete = dict(evidence[key], target=dict(evidence[key]["target"],
                                                        packages=evidence[key]["target"]["packages"][:2]))
            for bad in (render(missing), render(rows + [row]), render(keys=set()), render(notices={key: incomplete}),
                        render(missing + [dict(row, 販売メーカー="別企業")]), render(notices={})):
                self.assertNotIn(href, bad[0])
                self.assertNotIn("分包4種類", bad[0])
                self.assertGreaterEqual(bad[1], "2026-12-24")

    def test_pentasa_transfer_is_only_for_enema_and_not_a_release(self):
        product = self.products["pentasa"]
        rows = self.rows["pentasa"]
        page, _ = product_page(product, rows, set(), {})
        before, rest = page.split('id="comparison-2399715X1023"')
        link = 'href="#pentasa-enema-transfer"'
        self.assertNotIn(link, before)
        self.assertIn(link, rest.split("</li>", 1)[0])
        self.assertEqual(page.count(link), 1)
        self.assertEqual(page.count("202508pentasa_eneindicate.pdf"), 1)
        info = rest.split('id="pentasa-enema-transfer"')[1].split("</section>", 1)[0]
        for text in ("注腸1g　100mLボトル×7本", "2025年7月1日", "杏林製薬からフェリング・ファーマ",
                     "販売元は引き続き杏林製薬", "2025年10月", "新しい表示", "出荷状況は未確認"):
            self.assertIn(text, info)
        self.assertNotIn("供給再開", info)
        yj = "2399715X1023"
        current_link, history = archived_package_notices(product, rows, {yj: {}})[yj]
        self.assertEqual("", current_link)
        self.assertIn('id="pentasa-enema-transfer"', history)
        self.assertNotIn("出荷状況は未確認", history)
        for cases in (rows[:-1], rows + rows[-1:], [dict(rows[-1], 販売メーカー="別企業")]):
            self.assertNotIn("pentasa-enema-transfer", product_page(product, cases, set(), {})[0])

    def test_azeptin_archived_announcement_is_not_a_current_status_or_end_date(self):
        product = self.products["azeptin"]
        half, one = self.rows["azeptin"]
        page, _ = product_page(product, [half, one], set(), {})
        link = 'href="#azeptin-1mg-history"'
        small, rest = page.split('id="comparison-4490004F2028"')
        self.assertNotIn(link, small)
        self.assertIn("包装別案内は未確認", small)
        self.assertIn(link, rest)
        self.assertNotIn("包装別案内は未確認", rest)
        self.assertIn('id="azeptin-1mg-history"', rest)
        self.assertIn("PTP500錠はこの案内の対象外", re.sub(r"<[^>]+>", "", rest))
        for text in ("PTP280錠（28錠×10）", "バラ500錠（ボトル）",
                     "2021年2月9日掲載", "販売終了日", "20210307121027id_/https://medical.eisai.jp/news/?clicklog=footer"):
            self.assertIn(text, rest)
        self.assertNotIn("販売中止", small.split("</head>")[0])
        self.assertIn("1mg　PTP100錠・500錠・1,000錠", rest)
        for rows in ([half], [one, one], [dict(one, 製造メーカー="別企業")],
                     [dict(one, 規格="0.5mg1錠")], [dict(one, 販売メーカー="別企業")]):
            page, _ = product_page(product, rows, set(), {})
            self.assertNotIn("azeptin-1mg-history", page)
            self.assertNotIn("PTP280錠", page)

    def test_withdraw_changed_manufacturer_source_from_search_and_body_together(self):
        row = self.rows["bonzol"][0]
        key = row["YJコード"]
        notice = {"id": "fixture", "title": "販売中止予定", "event_type": "discontinued",
                  "maker": row["製造メーカー"], "announced_at": "2026-11", "sha256": "a" * 64,
                  "url": "https://example.org/test.pdf", "targets": [
                      {"yj_code": key, "product_name": row["商品名"], "maker": row["製造メーカー"],
                       "scope": "package", "packages": [{"package": "PTP100錠",
                            "supply": {"status": "unconfirmed", "plans": []}}]}]}
        for changed in (False, True):
            evidence = {}
            notices = [dict(notice, observed_source_sha256="b" * 64) if changed else notice]
            snapshot, _ = product_package_snapshot(
                [row], manufacturer_notice_index(notices), {}, self.keys, include_details=True,
                link_comparison=True, comparison_evidence=evidence)
            page, _ = product_page(self.products["bonzol"], [row], self.keys, {},
                                   package_snapshot=snapshot, evidence=evidence)
            self.assertEqual('販売中止案内' in page.split('</head>')[0], not changed)
            self.assertEqual('PTP100錠' in page, not changed)
            self.assertEqual(notice['url'] in page, not changed)
            self.assertEqual('包装別案内は未確認' in page, changed)
            self.assertIn(f'data-watch-key="{key}"', page)
