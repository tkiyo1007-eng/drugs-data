import html
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from generate_item_pages import (
    ITEM_HUB_SLUGS,
    strength_groups, strength_switch,
    STATUS_NOTES,
    build_item_identities,
    discrepancy_matches,
    hub_html,
    index_html,
    ingredient_pages,
    item_hub_slugs,
    item_page_lastmod,
    latest_publication_date,
    latest_changes_by_key,
    load_manufacturer_notices,
    load_manufacturer_bulletins,
    manufacturer_notice_changed,
    lifecycle_for_display,
    lifecycle_end_details,
    lifecycle_verification_is_recent,
    supplemental_labels,
    supplemental_bucket,
    manufacturer_notice_index,
    matching_manufacturer_notices,
    manufacturer_notices_html,
    zictor_package_overview,
    load_status_changes,
    official_row_date,
    page_html,
    page_title,
    pick_siblings,
    recent_recovery_keys,
    recent_restriction_keys,
    reconcile_existing_pages,
    should_generate,
    sitemap_xml,
    supply_metadata_values,
    supplemental_context,
    validated_product_map,
    version_date,
    mhlw_excel_date,
)


class ItemPageMetadataTests(unittest.TestCase):
    def test_movicol_selector_only_for_two_confirmed_rows(self):
        ld, hd = "2359110B1037", "2359110B2025"
        common = {"規格": "1包", "製造メーカー": "EAファーマ", "販売メーカー": "EAファーマ", "一般名": "共通成分"}
        first = dict(common, YJコード=ld, 商品名="モビコール配合内用剤ＬＤ", 供給状況="②限定出荷（自社の事情）")
        second = dict(common, YJコード=hd, 商品名="モビコール配合内用剤ＨＤ", 供給状況="⑤供給停止")
        def render(*rows, keys=frozenset((ld, hd)), date="2026-12-15"):
            return strength_switch(ld, strength_groups(rows, keys).get(ld), date)
        result = render(second, first)
        self.assertNotIn(" style=", result)
        self.assertIn('class="strength-limited"', result)
        self.assertIn('class="strength-stopped"', result)
        self.assertIn('aria-current="page"><b>LD</b>', result)
        self.assertIn('href="2359110B2025.html"', result)
        self.assertIn("2026-12-15 基準", result)
        self.assertLess(result.index("限定出荷"), result.index("供給停止"))
        self.assertIn("通常出荷", render(first, dict(second, 供給状況="①通常出荷")))
        self.assertFalse(render(first, second, keys={ld}))
        self.assertFalse(render(first, second, date=""))
        self.assertFalse(render(first))
        self.assertFalse(render(first, second, second))
        for field in ("一般名", "製造メーカー", "販売メーカー", "商品名", "供給状況"):
            self.assertFalse(render(first, dict(second, **{field: "未確認"})))

    def test_switch_preserves_identity_and_only_links_published_strengths(self):
        first = dict(商品名="ヒルナミン錠（５ｍｇ）", YJコード="1172014F1027", 規格="５ｍｇ１錠",
                     一般名="成分", 製造メーカー="製造社", 販売メーカー="販売社", 供給状況="①通常出荷")
        second = dict(first, 商品名="ヒルナミン錠（２５ｍｇ）", YJコード="1172014F2139", 規格="２５ｍｇ１錠")
        other = dict(second, 商品名="ヒルナミン錠（５０ｍｇ）", YJコード="1172014F3038")
        keys = {first["YJコード"], second["YJコード"]}
        result = strength_groups([second, first, other], keys)
        self.assertEqual([r[1] for r in result[first["YJコード"]]], ["5mg", "25mg"])
        for change in (dict(商品名="ヒルナミンOD錠（２５ｍｇ）"), dict(商品名="ヒルナミン錠（５ｍｇ）"),
                       dict(商品名="ヒルナミン錠（２５ｍｇ）「別社」"), dict(商品名="ヒルナミン徐放錠（２５ｍｇ）"),
                       dict(一般名="別成分"), dict(規格=""), dict(販売メーカー=""), dict(製造メーカー="他社"),
                       dict(YJコード="1172014C1055"), dict(供給状況="通常出荷の予定")):
            self.assertFalse(strength_groups([first, dict(second, **change)], keys | {"1172014C1055"}))
        pairs = [dict(r, 商品名=f"ヘパリンＮａ透析用２００単位／ｍＬシリンジ{v}ｍＬ") for r,v in [(first,10),(second,20)]]
        self.assertEqual(strength_groups(pairs, keys)[first["YJコード"]][0][1], "200単位/mLシリンジ10mL")

    def test_duplicate_concentration_requires_unique_volume(self):
        common = dict(一般名="成分", 製造メーカー="製造社", 販売メーカー="販売社", 供給状況="⑤供給停止",
                      商品名="テスト注射液０．５％")
        rows = [dict(common, YJコード=k, 規格=v) for k,v in
                [("1211401A1023", "０．５％５ｍＬ１管"), ("1211401A2032", "０．５％１０ｍＬ１管")]]
        keys = {r["YJコード"] for r in rows}
        choices = strength_groups(rows, keys)["1211401A1023"]
        self.assertIn("0.5% 10mL 1管", strength_switch("1211401A1023", choices, "2026-12-15"))
        rows[1]["規格"] = rows[0]["規格"]
        self.assertFalse(strength_groups(rows, keys))

    def test_movicol_comparison_is_reachable_once_for_each_strength(self):
        for key, strength, status, label in [
                ("2359110B1037", "LD", "limited", "②限定出荷（自社の事情）"),
                ("2359110B2025", "HD", "stopped", "⑤供給停止")]:
            row = {"商品名": "モビコール配合内用剤" + strength, "供給状況": label,
                   "製造メーカー": "EAファーマ", "販売メーカー": "EAファーマ",
                   "規格": "1包", "個別医薬品コード": key}
            result = page_html(row, key, status, "2026-12-14", [], {key})
            href = 'href="../products/movicol.html"'
            self.assertEqual(result.count(href), 1)
            self.assertLess(result.index(href), result.index('id="itemFreshnessTitle"'))

    def test_invega_pages_show_each_verified_package_forecast_and_source(self):
        root = Path(__file__).resolve().parent.parent
        notice = next(n for n in load_manufacturer_notices(root / "manufacturer_notices.json")
                      if n["id"] == "janssen-invega-temporary-stop-202612")
        for target in notice["targets"]:
            key = target["yj_code"]
            row = {"YJコード": key, "商品名": target["product_name"], "製造メーカー": notice["maker"],
                   "供給状況": "①通常出荷"}
            package, = target["packages"]
            plans = {plan["event"]: plan["timing"] for plan in package["supply"]["plans"]}
            with self.subTest(yj=key):
                result = page_html(row, key, "ok", "2026-12-10", [], {key}, manufacturer_notices=[notice])
                title = re.search(r"<title>(.*?)</title>", result).group(1)
                self.assertEqual(title.count("mg"), 1)
                self.assertIn("PTP100錠は" + plans["stock_depletion"], title)
                self.assertIn("再開まで約8か月", result)
                self.assertIn("具体的な日程は未定", result)
                self.assertIn("メーカー案内の更新履歴", result)
                self.assertIn("初回案内", result)
                self.assertIn(html.escape(notice["url"]), result)
                self.assertIn("3規格を比較", result)
                self.assertIn("リスパダール", result)
                self.assertIn("生産が遅れている", result)
                self.assertIn("①通常出荷", result)

    def test_missing_volume_is_explicit_in_answer_and_table(self):
        for marker in ("－", "-"):
            with self.subTest(marker=marker):
                row = {"商品名": "対象錠", "供給状況": "②限定出荷（自社の事情）",
                       "代替候補": f"解除/解消見込み: ウ. 未定 / 出荷量状況: {marker}",
                       "YJコード": "1234567F1234"}
                self.assertEqual(supply_metadata_values(row)["出荷量状況"], "区分の記載なし")
                output = page_html(row, "1234567F1234", "limited", "2026-11-08", [], {"1234567F1234"})
                self.assertIn("出荷量の区分は公表データに記載されていません。", output)
                self.assertIn("<td>区分の記載なし</td>", output)
                self.assertEqual(supply_metadata_values({"出荷量状況": marker})["出荷量状況"], "区分の記載なし")

    def test_item_page_answers_reason_release_and_shipment_without_inference(self):
        row = {
            "商品名": "テスト錠10mg",
            "一般名": "テスト成分",
            "製造メーカー": "テスト製薬",
            "供給状況": "③限定出荷（他社品の影響）",
            "理由": "１．需要増",
            "代替候補": "解除/解消見込み: ウ. 未定 / 出荷量状況: B．出荷量減少",
            "更新日": "2026/08/20",
            "YJコード": "1234567F1234",
        }
        self.assertEqual({
            "解除・解消見込み": "ウ. 未定",
            "出荷量状況": "B．出荷量減少",
        }, supply_metadata_values(row))

        output = page_html(
            row, "1234567F1234", "limited", "2026-08-28", [],
            {"1234567F1234"},
        )

        self.assertIn("テスト錠10mgはなぜ限定出荷（出荷調整）？", output)
        self.assertIn("理由欄は「<strong>１．需要増</strong>」", output)
        self.assertIn("公表欄の記載は「<strong>ウ. 未定</strong>」", output)
        self.assertIn("出荷量状況の記載は「<strong>B．出荷量減少</strong>」", output)
        self.assertIn("公表されていない個別事情は推測していません", output)
        self.assertLess(output.index('class="quick-answers"'), output.index("<table>"))
        self.assertIn('id="watchButton"', output)
        self.assertLess(output.index('id="watchButton"'), output.index("<table>"))
        self.assertLess(output.index('id="watchButton"'), output.index('class="quick-answers"'))
        self.assertIn('localStorage.setItem("favDrugKeysV2"', output)
        self.assertIn('watchKeys = readWatchKeys();', output)
        self.assertIn('addEventListener("storage"', output)
        self.assertIn('window.dsnTrack("item-watchlist-add")', output)
        self.assertIn('"@type":"WebPage"', output)
        self.assertIn("解除・解消見込みの公表区分は？", output)
        self.assertIn("厚生労働省の公式システムとメーカー案内の原文", output)
        description = output.split('<meta name="description" content="', 1)[1].split('">', 1)[0]
        self.assertIn("公表理由は「１．需要増」", description)
        self.assertIn("解除・解消見込みは「ウ. 未定」", description)

    def test_item_page_search_form_routes_encoded_query_to_web_search(self):
        row = {
            "商品名": "テスト錠10mg",
            "一般名": "テスト成分",
            "製造メーカー": "テスト製薬",
            "供給状況": "限定出荷",
            "YJコード": "1234567F1234",
        }
        output = page_html(
            row, "1234567F1234", "limited", "2026-08-28", [],
            {"1234567F1234"},
        )

        self.assertIn('<form class="item-search" id="itemSearchForm" role="search">', output)
        self.assertIn('label for="itemSearchInput">薬品名・成分名・メーカー名・YJコード', output)
        self.assertIn('id="itemSearchInput" type="search" required maxlength="100"', output)
        self.assertIn("検索語はURLの#以降に保持し、アクセス解析には送りません", output)
        self.assertIn('const query = itemSearchInput ? itemSearchInput.value.trim() : "";', output)
        self.assertIn('window.dsnTrack("search-cta-open")', output)
        self.assertIn(
            'location.href = "https://kyokyu-navi.jp/" + '
            '"#q=" + encodeURIComponent(query);',
            output,
        )

    def test_related_items_prioritize_same_spec_before_status(self):
        row = {
            "商品名": "対象錠20mg", "一般名": "対象成分", "規格": "20mg1錠",
            "供給状況": "②限定出荷（自社の事情）", "YJコード": "1234567F1000",
        }
        candidates = [row,
            {"商品名": "別社錠10mg", "規格": "10mg1錠", "供給状況": "①通常出荷", "YJコード": "1234567F1001"},
            {"商品名": "別社B錠20mg", "規格": "20mg1錠", "供給状況": "②限定出荷（自社の事情）", "YJコード": "1234567F1002"},
            {"商品名": "別社A錠20mg", "規格": "20mg1錠", "供給状況": "①通常出荷", "YJコード": "1234567F1003"},
        ]

        ordered = pick_siblings(row, candidates)

        self.assertEqual(
            ["別社A錠20mg", "別社B錠20mg", "別社錠10mg"],
            [item["商品名"] for item in ordered],
        )
        output = page_html(
            row, "1234567F1000", "limited", "2026-08-28", ordered,
            {"1234567F1000", "1234567F1001", "1234567F1002", "1234567F1003"},
        )
        self.assertIn('<small>20mg1錠</small>', output)
        self.assertIn("同じ規格を優先し、その中で現在の厚生労働省公表区分と薬価削除予定", output)
        self.assertIn("同成分・同剤形の供給状況", output)

    def test_item_page_explicitly_explains_when_no_related_candidates_exist(self):
        row = {
            "商品名": "単独品目", "一般名": "単独成分", "規格": "10mg1錠",
            "供給状況": "供給停止", "YJコード": "1234567F1000",
        }
        output = page_html(
            row, "1234567F1000", "stopped", "2026-08-28", [],
            {"1234567F1000"},
        )
        self.assertIn("確認候補は見つかりませんでした", output)
        self.assertIn("候補がないことは、代替品が存在しないこと", output)
        self.assertIn('>Web版でこの品目を開く</a>', output)
        self.assertNotIn("同成分・同剤形の一覧つき", output)

    def test_json_ld_escapes_script_closing_sequences(self):
        row = {
            "商品名": "安全性テスト錠", "一般名": "安全性成分",
            "製造メーカー": "テスト製薬", "供給状況": "限定出荷",
            "理由": "</script><script>alert(1)</script>",
            "YJコード": "1234567F1234",
        }
        output = page_html(
            row, "1234567F1234", "limited", "2026-08-28", [],
            {"1234567F1234"},
        )
        self.assertNotIn("</script><script>alert(1)", output.lower())
        self.assertIn("\\u003c/script\\u003e", output)
        documents = [json.loads(value) for value in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', output, re.S)]
        self.assertTrue(any(document.get("@type") == "WebPage" for document in documents))

    def test_sales_ended_note_requires_professional_current_information_check(self):
        note = STATUS_NOTES["ended"]
        self.assertIn("メーカー・卸の最新情報", note)
        self.assertIn("医師・薬剤師等の専門職", note)
        self.assertNotIn("代替薬への切り替え検討が必要", note)
        output = page_html({
            "商品名": "販売中止テスト錠",
            "製造メーカー": "テスト製薬",
            "供給状況": "販売中止",
            "更新日": "2026/08/20",
            "YJコード": "1234567F1234",
        }, "1234567F1234", "ended", "2026-08-20", [], {"1234567F1234"})
        self.assertIn(note, output)
        self.assertNotIn("代替薬への切り替え検討が必要", output)

    def test_item_page_has_one_canonical_and_large_preview_permission(self):
        row = {
            "商品名": "テスト錠10mg",
            "一般名": "テスト成分",
            "製造メーカー": "テスト製薬",
            "販売メーカー": "",
            "供給状況": "限定出荷",
            "規格": "10mg1錠",
            "更新日": "2026/08/16",
            "YJコード": "1234567F1234",
        }
        output = page_html(row, "1234567F1234", "limited", "2026-08-16", [], {"1234567F1234"})
        self.assertEqual(output.count('rel="canonical"'), 1)
        self.assertIn('content="index,follow,max-image-preview:large"', output)
        self.assertIn('href="https://kyokyu-navi.jp/#item=1234567F1234"', output)
        self.assertIn(
            '<meta name="apple-itunes-app" content="app-id=6777696446, '
            'app-argument=drugsupplynavi://search?q=1234567F1234">',
            output,
        )
        self.assertIn('<script src="../analytics.js"></script>', output)
        self.assertIn('src="https://gc.zgo.at/count.js"', output)
        self.assertIn('data-dsn-event="item-web-open"', output)
        self.assertIn('data-dsn-event="item-app-store-open"', output)
        self.assertIn('厚生労働省の公式システムで品目名・YJコードを再確認', output)
        self.assertIn('data-dsn-event="official-source-open">PMDAで添付文書を探す', output)
        self.assertIn('../about.html">運営情報・編集方針', output)
        self.assertIn('../privacy.html">プライバシー', output)
        self.assertIn('window.dsnTrack("item-share-success")', output)
        self.assertIn('url.searchParams.set("src", "share")', output)

    def test_item_page_does_not_deep_link_non_formal_identifiers(self):
        for identifier in ("X00001", "", "1234567f1234", "1234567F123<"):
            with self.subTest(identifier=identifier):
                row = {
                    "商品名": "テスト医療用ガス",
                    "製造メーカー": "テスト製薬",
                    "供給状況": "供給停止",
                    "YJコード": identifier,
                }
                output = page_html(
                    row, "safe-page-key", "stopped", "2026-08-16", [],
                    {"safe-page-key"},
                )
                self.assertIn(
                    '<meta name="apple-itunes-app" content="app-id=6777696446">',
                    output,
                )
                self.assertNotIn("app-argument=", output)

    def test_normal_status_keeps_official_label_and_adds_verified_maker_context(self):
        row = {
            "商品名": "テスト錠10mg「サワイ」",
            "一般名": "テスト成分",
            "製造メーカー": "沢井製薬",
            "販売メーカー": "沢井製薬",
            "供給状況": "通常出荷",
            "更新日": "2024/03/11",
            "YJコード": "1234567F1234",
        }
        lifecycle = {
            "product_name": row["商品名"],
            "maker": "沢井製薬",
            "announced_at": "2026-08-07",
            "verified_at": "2026-08-26",
            "source_title": "テスト錠10mg「サワイ」販売中止のご案内",
            "source_url": "https://example.test/lifecycle.pdf",
        }
        discrepancy = {
            "product_name": row["商品名"],
            "confidence": "high",
            "official": {"status": "ok", "label": "通常出荷", "updated_at": "2024-03-11"},
            "manufacturer": {
                "label": "限定出荷", "announced_at": "2026-08-17",
                "maker": "沢井製薬", "scope": "product",
                "url": "https://example.test/limited.pdf",
            },
        }
        output = page_html(
            row, "1234567F1234", "ok", "2026-08-26", [], {"1234567F1234"},
            lifecycle=lifecycle, discrepancy=discrepancy, dataset_date="2026-08-26",
            supplemental_checked_date="2026-08-26",
        )
        self.assertIn("厚生労働省公表データ上の供給区分は「<strong>通常出荷</strong>」", output)
        self.assertIn("メーカー公式：販売中止の案内あり", output)
        self.assertIn("情報差異あり", output)
        self.assertIn("メーカー公式：限定出荷（2026-08-17）", output)
        self.assertEqual(4, output.count('data-dsn-event="official-source-open"'))
        self.assertIn("メーカー：販売中止の案内あり／メーカー：限定出荷", output)
        self.assertIn("サイト全体の公開データ基準日", output)
        self.assertIn('fetch("../version.json"', output)
        self.assertIn('response.headers.get("X-DSN-Source") === "cache"', output)
        self.assertIn("公開データ基準日が7日以上更新されていません", output)
        self.assertNotIn("全体データ基準日 2026-08-26", output)
        self.assertNotIn("\x08", output)
        self.assertNotIn("メーカーが通常どおり出荷", output)

    def test_related_same_ingredient_link_uses_only_the_fixed_event_name(self):
        row = {
            "商品名": "テスト錠10mg",
            "一般名": "テスト成分",
            "製造メーカー": "テスト製薬",
            "供給状況": "限定出荷",
            "YJコード": "1234567F1234",
        }
        sibling = {
            "商品名": "同成分錠10mg「他社」",
            "一般名": "テスト成分",
            "製造メーカー": "他社製薬",
            "供給状況": "通常出荷",
            "YJコード": "1234567F5678",
        }

        output = page_html(
            row,
            "1234567F1234",
            "limited",
            "2026-08-28",
            [sibling],
            {"1234567F1234", "1234567F5678"},
        )

        self.assertIn(
            'href="1234567F5678.html" data-dsn-event="related-item-open"',
            output,
        )
        self.assertNotIn("1234567F5678-related-item-open", output)

    def test_verified_supplemental_item_is_generated_even_when_official_status_is_normal(self):
        row = {
            "商品名": "対象錠", "供給状況": "通常出荷", "YJコード": "1234567F1234",
            "製造メーカー": "対象製薬",
        }
        lifecycle = {"1234567F1234": {"product_name": "対象錠", "maker": "対象製薬"}}
        self.assertTrue(should_generate(row, "1234567F1234", set(), lifecycle, {}))
        wrong_name = {"1234567F1234": {"product_name": "別の品目", "maker": "対象製薬"}}
        self.assertFalse(should_generate(row, "1234567F1234", set(), wrong_name, {}))
        wrong_maker = {"1234567F1234": {"product_name": "対象錠", "maker": "別会社"}}
        self.assertFalse(should_generate(row, "1234567F1234", set(), wrong_maker, {}))

    def test_missing_or_invalid_supplemental_schema_fails_closed(self):
        with self.assertRaises(ValueError):
            validated_product_map({}, "販売中止補足データ")
        with self.assertRaises(ValueError):
            validated_product_map({"schema_version": 1, "products": []}, "販売中止補足データ")

    def test_version_date_distinguishes_dataset_date_from_item_update_date(self):
        self.assertEqual(version_date({"note": "2026年08月26日厚労省データ反映"}), "2026-08-26")
        self.assertEqual(version_date({"version": 202608260000}), "2026-08-26")

    def test_sitemap_lastmod_uses_newest_verified_manufacturer_publication(self):
        row = {
            "商品名": "対象錠", "製造メーカー": "対象製薬", "供給状況": "通常出荷",
            "更新日": "2024/03/11", "ステータス更新日": "2024/03/12",
        }
        lifecycle = {
            "product_name": "対象錠", "maker": "対象製薬", "announced_at": "2026-08-07",
        }
        discrepancy = {
            "product_name": "対象錠", "confidence": "high",
            "official": {"status": "ok", "label": "通常出荷", "updated_at": "2024-03-12"},
            "manufacturer": {"maker": "対象製薬", "label": "限定出荷",
                             "scope": "product", "announced_at": "2026-08-17"},
        }
        self.assertEqual(latest_publication_date(row, lifecycle, discrepancy), "2026-08-17")

    def test_sitemap_lastmod_uses_fixed_template_revision_without_advancing_daily(self):
        old_row = {"商品名": "対象錠", "更新日": "2024/03/11"}
        self.assertEqual(item_page_lastmod(old_row), "2026-11-24")
        future_notice = {"product_name": "対象錠", "maker": "対象製薬",
                         "announced_at": "2026-11-24"}
        old_row["製造メーカー"] = "対象製薬"
        self.assertEqual(item_page_lastmod(old_row, future_notice), "2026-11-24")

    def test_discrepancy_must_match_current_official_row_and_manufacturer(self):
        row = {
            "商品名": "対象錠", "製造メーカー": "対象製薬", "供給状況": "限定出荷",
            "更新日": "2026/08/20", "ステータス更新日": "2026/08/22",
        }
        item = {
            "product_name": "対象錠", "confidence": "high",
            "official": {"status": "limited", "label": "限定出荷（A）",
                         "updated_at": "2026-08-22"},
            "manufacturer": {"maker": "対象製薬", "label": "供給停止",
                             "scope": "product"},
        }
        self.assertEqual(official_row_date(row), "2026-08-22")
        self.assertTrue(discrepancy_matches(row, item))
        item["official"]["updated_at"] = "2026-08-20"
        self.assertFalse(discrepancy_matches(row, item))
        item["official"]["updated_at"] = "2026-08-22"
        item["manufacturer"]["maker"] = "無関係製薬"
        self.assertFalse(discrepancy_matches(row, item))

    def test_unhealthy_supplement_downgrades_instead_of_stopping_official_pages(self):
        discrepancy_doc = {"source": {
            "mhlw_note": "2026年08月26日厚労省データ反映",
            "manufacturer_checked_through": "2026-08-18",
        }}
        state = supplemental_context({
            "checked": "2026-08-18",
            "sources": [{"name": "maker", "ok": False}],
        }, discrepancy_doc, "2026-08-26")
        self.assertFalse(state["trusted"])
        self.assertIn("健全性確認が完了していません", state["warning"])
        self.assertIn("7日以上前", state["warning"])

        row = {
            "商品名": "対象錠", "製造メーカー": "対象製薬", "供給状況": "通常出荷",
            "更新日": "2026/08/26", "YJコード": "1234567F1234",
        }
        discrepancy = {
            "product_name": "対象錠", "confidence": "high",
            "official": {"status": "ok", "label": "通常出荷", "updated_at": "2026-08-26"},
            "manufacturer": {"maker": "対象製薬", "label": "限定出荷",
                             "scope": "product", "announced_at": "2026-08-17"},
        }
        output = page_html(
            row, "1234567F1234", "ok", "2026-08-26", [], {"1234567F1234"},
            discrepancy=discrepancy, dataset_date="2026-08-26",
            supplemental_checked_date=state["checked"], supplemental_trusted=False,
            supplemental_warning=state["warning"],
        )
        self.assertIn("メーカー案内あり（要原文確認）", output)
        self.assertIn("収録済みメーカー案内（要原文確認）：限定出荷", output)
        self.assertIn("補足情報の確認注意", output)
        title = output.split("<title>", 1)[1].split("</title>", 1)[0]
        self.assertNotIn("メーカー：限定出荷", title)

    def test_healthy_supplement_context_keeps_verified_labels(self):
        state = supplemental_context({
            "checked": "2026-08-26",
            "sources": [{"name": "maker", "ok": True}],
        }, {"source": {
            "mhlw_note": "2026年08月26日厚労省データ反映",
            "manufacturer_checked_through": "2026-08-26",
        }}, "2026-08-26")
        self.assertEqual(state, {"checked": "2026-08-26", "trusted": True, "warning": ""})

    def test_seo_title_keeps_meaning_without_exceeding_seventy_characters(self):
        name = "フルボキサミンマレイン酸塩錠２５ｍｇ「タカタ」"
        title = page_title(
            name, "供給停止", ["メーカー：販売中止の案内あり", "メーカー：限定出荷解除・通常出荷"],
        )
        self.assertLessEqual(len(title), 70)
        self.assertIn(name, title)
        self.assertIn("供給停止", title)
        self.assertIn("医薬品供給ナビ", title)

        limited = page_title("テスト錠10mg", "限定出荷", [])
        self.assertIn("限定出荷（出荷調整）", limited)
        self.assertLessEqual(len(limited), 70)

        very_long = page_title("長" * 100, "限定出荷", ["メーカー：補足あり"])
        self.assertLessEqual(len(very_long), 70)
        self.assertTrue(very_long.endswith("｜供給状況｜医薬品供給ナビ"))

        qualified = page_title("長" * 100, "限定出荷", [], "10mg1錠")
        self.assertLessEqual(len(qualified), 70)
        self.assertIn("10mg1錠", qualified)

        long_a = page_title("長" * 100, "限定出荷", [], "規格" * 40 + "A")
        long_b = page_title("長" * 100, "限定出荷", [], "規格" * 40 + "B")
        self.assertLessEqual(len(long_a), 70)
        self.assertLessEqual(len(long_b), 70)
        self.assertNotEqual(long_a, long_b)

    def test_duplicate_names_get_unique_spec_or_maker_identity(self):
        targets = {
            "1111111A1111": ({"商品名": "同名注", "規格": "1mL", "製造メーカー": "A社"}, "limited"),
            "1111111A1112": ({"商品名": "同名注", "規格": "2mL", "製造メーカー": "A社"}, "limited"),
            "1111111A1113": ({"商品名": "単独錠", "規格": "10mg", "製造メーカー": "B社"}, "stopped"),
            "1111111A1114": ({"商品名": "完全同名注", "規格": "1mL", "製造メーカー": "A社"}, "limited"),
            "1111111A1115": ({"商品名": "完全同名注", "規格": "1mL", "製造メーカー": "A社"}, "limited"),
        }
        identities = build_item_identities(targets)
        self.assertEqual("同名注（1mL）", identities["1111111A1111"]["display_name"])
        self.assertEqual("同名注（2mL）", identities["1111111A1112"]["display_name"])
        self.assertEqual("単独錠", identities["1111111A1113"]["display_name"])
        self.assertNotEqual(identities["1111111A1114"]["display_name"],
                            identities["1111111A1115"]["display_name"])
        self.assertIn("YJ 1111111A1114", identities["1111111A1114"]["display_name"])

        output = page_html(
            {"商品名": "同名注", "規格": "1mL", "製造メーカー": "A社",
             "供給状況": "限定出荷", "YJコード": "1111111A1111"},
            "1111111A1111", "limited", "2026-08-26", [], {"1111111A1111"},
            title_qualifier="1mL", hub_slugs=["limited"],
        )
        self.assertIn("<h1>同名注（1mL）", output)
        self.assertEqual(output.count('href="limited.html"'), 1)
        self.assertLess(output.index('href="limited.html"'), output.index('id="itemFreshnessTitle"'))
        self.assertIn(
            '<a href="limited.html">限定出荷（出荷調整）の一覧</a>',
            output,
        )

    def test_generated_item_is_qualified_when_same_name_exists_outside_targets(self):
        targets = {
            "1111111A1111": (
                {"商品名": "同名錠", "規格": "10mg", "製造メーカー": "A社"},
                "stopped",
            ),
        }
        catalog = {
            "1111111A1111": targets["1111111A1111"][0],
            "1111111A1112": {
                "商品名": "同名錠", "規格": "10mg", "製造メーカー": "A社",
            },
        }
        identities = build_item_identities(targets, catalog)
        self.assertEqual(
            "同名錠（10mg／A社／YJ 1111111A1111）",
            identities["1111111A1111"]["display_name"],
        )
        self.assertEqual(
            "同名錠（10mg／A社／YJ 1111111A1112）",
            identities["1111111A1112"]["display_name"],
        )

    def test_pages_missing_from_current_csv_are_removed(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "keep.html").write_text("keep", encoding="utf-8")
            (out / "stale.html").write_text("stale", encoding="utf-8")
            (out / "index.html").write_text("index", encoding="utf-8")
            for slug in ITEM_HUB_SLUGS:
                (out / f"{slug}.html").write_text("hub", encoding="utf-8")
            existing, removed = reconcile_existing_pages(out, {"keep"})
            self.assertEqual(existing, {"keep"})
            self.assertEqual(removed, {"stale"})
            self.assertFalse((out / "stale.html").exists())
            self.assertTrue((out / "index.html").exists())
            for slug in ITEM_HUB_SLUGS:
                self.assertTrue((out / f"{slug}.html").exists())

    def test_item_index_links_each_item_once_and_routes_supplements_to_hub(self):
        output = index_html([{
            "key": "1234567F1234", "name": "対象錠", "maker": "対象製薬", "status": "ok",
            "supplements": ["メーカー：限定出荷"], "hubs": ["supplemental"],
        }], "2026-08-26")
        self.assertIn('href="supplemental.html"', output)
        self.assertIn("販売中止・メーカー補足", output)
        self.assertIn("厚労省公表区分が通常出荷の品目", output)
        self.assertEqual(output.count('href="1234567F1234.html"'), 1)

    def test_recent_recovery_requires_exact_identity_current_normal_and_latest_change(self):
        by_key = {
            "1234567F1234": {"商品名": "回復錠", "YJコード": "1234567F1234",
                              "供給状況": "①通常出荷"},
            "1234567F5678": {"商品名": "再停止錠", "YJコード": "1234567F5678",
                              "供給状況": "⑤供給停止"},
        }
        events = [
            {"date": "2026/08/25", "yj": "1234567F1234", "name": "回復錠",
             "from": "③限定出荷（他社品の影響）", "to": "①通常出荷"},
            {"date": "2026/08/24", "yj": "1234567F5678", "name": "再停止錠",
             "from": "③限定出荷（他社品の影響）", "to": "①通常出荷"},
            {"date": "2026/08/26", "yj": "1234567F5678", "name": "再停止錠",
             "from": "①通常出荷", "to": "⑤供給停止"},
            {"date": "2026/08/25", "yj": "1234567F1234", "name": "別名錠",
             "from": "③限定出荷（他社品の影響）", "to": "①通常出荷"},
        ]
        latest = latest_changes_by_key(events, by_key)
        recovered = recent_recovery_keys(latest, by_key, "2026-08-26")
        self.assertEqual({"1234567F1234"}, recovered)
        self.assertTrue(should_generate(
            by_key["1234567F1234"], "1234567F1234", set(), {}, {}, recovered))

    def test_recent_restrictions_include_boundary_and_require_current_status_match(self):
        by_key = {
            "boundary": {"供給状況": "②限定出荷（自社の事情）"},
            "today": {"供給状況": "⑤供給停止"},
            "too-old": {"供給状況": "②限定出荷（自社の事情）"},
            "future": {"供給状況": "⑤供給停止"},
            "changed-again": {"供給状況": "⑤供給停止"},
            "same-category": {"供給状況": "③限定出荷（他社品の影響）"},
        }
        latest = {
            "boundary": {"iso_date": "2026-07-27", "from": "①通常出荷",
                         "to": "②限定出荷（自社の事情）"},
            "today": {"iso_date": "2026-08-26", "from": "①通常出荷",
                      "to": "⑤供給停止"},
            "too-old": {"iso_date": "2026-07-26", "from": "①通常出荷",
                        "to": "②限定出荷（自社の事情）"},
            "future": {"iso_date": "2026-08-27", "from": "①通常出荷",
                       "to": "⑤供給停止"},
            "changed-again": {"iso_date": "2026-08-25", "from": "①通常出荷",
                              "to": "②限定出荷（自社の事情）"},
            "same-category": {"iso_date": "2026-08-25",
                              "from": "②限定出荷（自社の事情）",
                              "to": "③限定出荷（他社品の影響）"},
        }

        restricted = recent_restriction_keys(
            latest, by_key, "2026-08-26", days=30)

        self.assertEqual({"boundary", "today"}, restricted)

    def test_status_change_loader_rejects_unknown_status(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "status_changes.json"
            path.write_text(
                '[{"date":"2026/08/26","yj":"1234567F1234","name":"対象錠",'
                '"from":"不明","to":"①通常出荷"}]', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_status_changes(path)
            path.write_text(
                '[{"date":"2026/99/99","yj":"1234567F1234","name":"対象錠",'
                '"from":"③限定出荷（他社品の影響）","to":"①通常出荷"}]',
                encoding="utf-8")
            with self.assertRaises(ValueError):
                load_status_changes(path)

    def test_internal_id_change_is_valid_history_but_never_a_recovery_hub_item(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "status_changes.json"
            path.write_text(
                '[{"date":"2026/08/26","yj":"X00001","name":"医療用ガス",'
                '"from":"⑤供給停止","to":"①通常出荷"}]', encoding="utf-8")
            events = load_status_changes(path)
        by_key = {
            "X00001": {"商品名": "医療用ガス", "YJコード": "X00001",
                        "供給状況": "①通常出荷"},
        }
        self.assertEqual({}, latest_changes_by_key(events, by_key))
        self.assertEqual(set(), recent_recovery_keys({}, by_key, "2026-08-26"))

    def test_hub_page_and_sitemap_have_canonical_context_and_unique_urls(self):
        entry = {
            "key": "1234567F1234", "name": "対象錠", "display_name": "対象錠",
            "maker": "対象製薬", "status": "limited", "updated": "2026-08-25",
            "supplements": [], "hubs": ["limited"],
        }
        output = hub_html("limited", [entry], "2026-08-26")
        self.assertEqual(output.count('rel="canonical"'), 1)
        self.assertIn('href="https://kyokyu-navi.jp/items/limited.html"', output)
        self.assertIn('href="1234567F1234.html"', output)
        self.assertIn("各施設の在庫・受注可否は示しません", output)
        self.assertIn("厚生労働省の公式システム", output)

        sitemap = sitemap_xml({"1234567F1234": "2026-08-25"}, "2026-08-26", ITEM_HUB_SLUGS)
        for slug in ITEM_HUB_SLUGS:
            self.assertEqual(sitemap.count(f"items/{slug}.html"), 1)

    def test_status_hubs_show_the_concrete_item_outlook_when_available(self):
        for status, label in (("limited", "解除"), ("stopped", "解消")):
            entry = {"key": "1234567F1234", "name": "対象錠", "maker": "対象製薬", "status": status,
                     "release": "ア. あり", "hubs": [status],
                     "release_period": "2027年3月"}
            page = hub_html(status, [entry], "2026-11-23")
            self.assertIn(f"<dt>{label}見込み（品目全体）</dt><dd>2027年3月</dd>", page)
            entry.pop("release_period")
            self.assertIn("<dt>解除・解消見込み（公表区分）</dt><dd>ア. あり</dd>",
                          hub_html(status, [entry], "2026-11-23"))

    def test_recent_restrictions_hub_explains_scope_and_lists_change_date(self):
        entries = [{
            "key": "1234567F1234", "name": "対象錠", "display_name": "対象錠",
            "maker": "対象製薬", "status": "limited", "updated": "2026-08-25",
            "supplements": [], "hubs": ["limited", "recent-restrictions"],
            "latest_change": {"iso_date": "2026-08-24"},
        }]

        output = hub_html("recent-restrictions", entries, "2026-08-26")

        self.assertIn("<title>最近、限定出荷・供給停止になった医薬品一覧", output)
        self.assertIn("<h1>最近、限定出荷・供給停止になった医薬品一覧</h1>", output)
        self.assertIn("recent-restrictions.html", output)
        self.assertIn("実際の制限開始日、受注可否、流通在庫を示す一覧ではありません", output)
        self.assertIn("限定出荷へ変更 2026-08-24", output)
        self.assertIn('href="1234567F1234.html"', output)

        limited = hub_html("limited", entries, "2026-08-26")
        self.assertIn("<title>医薬品の出荷調整・限定出荷一覧", limited)
        self.assertIn("<h1>限定出荷一覧 <small>1品目</small></h1>", limited)

    def test_hub_transition_preserves_destination_and_distinguishes_detection_day(self):
        for slug, status, previous, current in (
            ("recent-restrictions", "limited", "通常出荷", "限定出荷"),
            ("recent-restrictions", "stopped", "限定出荷", "供給停止"),
            ("resumed", "ok", "供給停止", "通常出荷"),
        ):
            with self.subTest(status=status):
                entry = {"key": "1234567F1234", "name": "対象錠", "maker": "対象製薬",
                         "status": status, "updated": "2026-08-23", "hubs": [slug],
                         "latest_change": {"iso_date": "2026-08-24"},
                         "transition": ("2026-08-24", previous, current)}
                output = hub_html(slug, [entry], "2026-08-26")
                text = re.sub(r"<[^>]+>", "", output)
                self.assertIn(f"{previous}から{current}へ変更 2026-08-24 検知｜品目行更新 2026-08-23", text)

    def test_hub_membership_uses_current_status_supplements_and_verified_recovery(self):
        entry = {"status": "ok", "delist": False, "supplements": [],
                 "recent_recovery": True}
        self.assertEqual(["resumed"], item_hub_slugs(entry, "2026-08-26"))
        entry.update({"status": "limited", "supplements": ["メーカー案内あり"],
                      "recent_restriction": True})
        self.assertEqual(["limited", "supplemental", "recent-restrictions"],
                         item_hub_slugs(entry, "2026-08-26"))

    def test_item_index_keeps_the_context_free_banner(self):
        output = index_html([], "2026-08-16")
        self.assertIn(
            '<meta name="apple-itunes-app" content="app-id=6777696446">',
            output,
        )
        self.assertNotIn("app-argument=", output)
        self.assertIn('../guides/how-to-check-drug-supply.html', output)


    def test_item_page_links_to_ingredient_page_only_when_generated(self):
        row = {"商品名": "テスト錠10mg", "一般名": "テスト成分", "製造メーカー": "テスト製薬",
               "供給状況": "③限定出荷（他社品の影響）", "更新日": "2026/08/20", "YJコード": "1234567F1234"}
        linked = page_html(row, "1234567F1234", "limited", "2026-08-28", [], {"1234567F1234"},
                           ingredient_slugs={"テスト成分": "1234567"})
        self.assertIn('<a href="../ingredients/1234567.html" data-dsn-event="related-item-open">'
                      'テスト成分の全品目の供給状況を見る</a>', linked)
        self.assertIn("代替の候補を示すものではありません", linked)
        unlinked = page_html(row, "1234567F1234", "limited", "2026-08-28", [], {"1234567F1234"},
                             ingredient_slugs={"別成分": "7654321"})
        self.assertNotIn("../ingredients/", unlinked)

    def test_ingredient_slugs_match_curated_ingredient_pages(self):
        try:
            from generate_curated_pages import ingredient_groups
        except ImportError:  # Web版リポジトリには成分ページ生成器がない
            self.skipTest("generate_curated_pages.py がありません")
        rows = [
            {"一般名": "A成分", "YJコード": "1111111F1011", "供給状況": "③限定出荷"},
            {"一般名": "A成分", "YJコード": "1111111F2011", "供給状況": "④通常出荷"},
            {"一般名": "B成分", "YJコード": "1111111F3011", "供給状況": "④通常出荷"},
            {"一般名": "B成分", "YJコード": "1111111F4011", "供給状況": "④通常出荷"},
            {"一般名": "B成分", "YJコード": "1111111F5011", "供給状況": "④通常出荷"},
            {"一般名": "C成分", "YJコード": "2222222F1011", "供給状況": "④通常出荷"},
            {"一般名": "C成分", "YJコード": "2222222F2011", "供給状況": "④通常出荷"},
            {"一般名": "D成分", "YJコード": "", "供給状況": "①供給停止"},
            {"一般名": "D成分", "YJコード": "", "供給状況": "①供給停止"},
        ]
        csv_path = Path(__file__).resolve().parents[1] / "drugs_app_ready.csv"
        if csv_path.exists():
            import csv
            with csv_path.open(encoding="utf-8-sig", newline="") as f:
                rows += list(csv.DictReader(f))
        expected = {group["name"]: slug for slug, group in ingredient_groups(rows).items()}
        self.assertEqual(expected, ingredient_pages(rows))
        self.assertNotIn("C成分", ingredient_pages(rows))


class VerifiedManufacturerNoticeTests(unittest.TestCase):
    def row(self):
        return {"商品名": "テスト錠10mg「ケミファ」", "一般名": "テスト成分",
                "製造メーカー": "日本ケミファ", "販売メーカー": "日本薬品工業・日本ケミファ",
                "供給状況": "①通常出荷", "理由": "７．－", "更新日": "2026/07/07",
                "YJコード": "2329028F1210"}

    def notice(self):
        return {"id": "test-notice", "maker": "日本薬品工業", "title": "10mg 500T 限定出荷案内",
                "url": "https://www.npi-inc.co.jp/medical/info/file/1269", "announced_at": "2026-10",
                "listed_at": "2026-10-13", "verified_at": "2026-10-14", "sha256": "a" * 64,
                "event_type": "limited", "reason": "製造工程上の確認事項により入庫が遅延",
                "targets": [{"product_name": "テスト錠10mg「ケミファ」", "yj_code": "2329028F1210",
                             "scope": "seller_route_and_package", "seller": "日本薬品工業",
                             "packages": [{"package": "500T", "unified_product_code": "440576059"}]}],
                "alternatives": [], "cautions": ["今回案内は日本薬品工業販売品500Tだけが対象"]}

    def test_optional_registry_missing_preserves_existing_behavior_but_invalid_present_fails(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manufacturer_notices.json"
            self.assertEqual([], load_manufacturer_notices(path))
            document = {"schema_version": 1, "notices": [self.notice()]}
            path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(document["notices"], load_manufacturer_notices(path))
            for mutation in (lambda n: n.update(sha256="bad"),
                             lambda n: n.update(url="javascript:alert(1)"),
                             lambda n: n.update(verified_at="2026-13-01"),
                             lambda n: n["targets"][0].update(packages=[{}]),
                             lambda n: n["targets"][0].update(seller="")):
                invalid = self.notice()
                mutation(invalid)
                path.write_text(json.dumps({"schema_version": 1, "notices": [invalid]}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_manufacturer_notices(path)
            path.write_text('{broken', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manufacturer_notices(path)

    def test_notice_requires_yj_name_and_maker_identity(self):
        notice = self.notice()
        index = manufacturer_notice_index([notice])
        self.assertEqual([notice], index["2329028F1210"])
        self.assertEqual(1, len(matching_manufacturer_notices(self.row(), [notice])))
        for field, value in (("YJコード", "2329028F2216"), ("商品名", "別の錠10mg「ケミファ」")):
            row = dict(self.row(), **{field: value})
            self.assertEqual([], matching_manufacturer_notices(row, [notice]))
        row = dict(self.row(), 製造メーカー="別メーカー", 販売メーカー="別販売元")
        self.assertEqual([], matching_manufacturer_notices(row, [notice]))
        self.assertEqual("", manufacturer_notices_html(row, [notice]))

    def test_package_overview_keeps_date_precision_and_hides_superseded_or_uncertain_documents(self):
        key = "3179106F1039"
        row = dict(self.row(), YJコード=key, 供給状況="②限定出荷（自社の事情）")
        notice = self.notice()
        notice["targets"][0] = {"yj_code": key, "product_name": row["商品名"], "scope": "package",
                                "packages": [{"package": "500錠（PTP）",
                                              "supply": {"status": "limited", "status_text": "限定出荷", "plans": []}}]}
        older = dict(notice, announced_at="2026-09", url="https://example.jp/older.pdf")
        def render(notices, bulletins, trusted=True):
            return page_html(row, key, "limited", "2026-11-21", [], {key},
                             manufacturer_notices=notices, manufacturer_bulletins=bulletins,
                             supplemental_trusted=trusted)
        page = render([older, notice], {"items": []})
        brief = re.search(r'<section class="package-brief".*?</section>', page, re.S).group()
        self.assertIn("500錠（PTP）", brief)
        self.assertIn("2026年10月の日本薬品工業の原文", brief)
        self.assertIn(notice["url"], brief)
        self.assertNotIn(older["url"], brief)
        self.assertIn("500錠（PTP）のメーカー案内", page.split("</title>", 1)[0])
        self.assertLess(page.index("厚労省の供給状況"), page.index(brief))
        self.assertLess(page.index(brief), page.index('id="share"'))
        changed = {"items": [{"url": notice["url"], "sha256": "b" * 64}]}
        for uncertain_page in (
            render([older, notice], changed),
            render([notice], None),
            render([notice], {"items": []}, trusted=False),
            render([notice, dict(older, announced_at="2026-10-02")], {"items": []}),
            render([older, dict(notice, targets=[dict(notice["targets"][0],
                        scope="seller_route_and_package", seller="特定販売元")])], {"items": []}),
        ):
            self.assertNotIn('id="packageBriefTitle"', uncertain_page)
            self.assertNotIn("500錠（PTP）のメーカー案内", uncertain_page.split("</title>", 1)[0])

    def test_normal_supply_page_preserves_mhlw_and_displays_only_target_seller_package(self):
        row, notice = self.row(), self.notice()
        self.assertFalse(should_generate(row, row["YJコード"], set(), {}, {}))
        self.assertTrue(should_generate(row, row["YJコード"], set(), {}, {}, manufacturer_notices=[notice]))
        output = page_html(row, row["YJコード"], "ok", "2026-10-14", [], {row["YJコード"]},
                           manufacturer_notices=[notice])
        self.assertIn("厚労省：通常出荷", output)
        self.assertIn("確認済みメーカー案内", output)
        self.assertIn("対象範囲：販売経路・一部包装｜販売元：日本薬品工業｜対象包装：500T", output)
        self.assertIn("原典の案内年月日：2026-10｜", output)
        self.assertIn("原文確認日：2026-10-14", output)
        self.assertNotIn("原典の案内年月日：2026-10-13", output)
        self.assertIn('data-source-sha256="' + "a" * 64 + '"', output)
        self.assertIn("メーカー説明の理由：製造工程上の確認事項により入庫が遅延", output)

    def test_zictor_package_comparison_uses_only_the_latest_verified_original(self):
        row = dict(self.row(), 商品名="ジクトルテープ７５ｍｇ", YJコード="1147700S1028",
                   供給状況="②限定出荷（自社の事情）", 販売メーカー="久光製薬")
        def package(code, name, handling):
            return {"unified_product_code": code, "package": name,
                    "supply": {"status": "limited", "plans": [], "status_text": "案内時点で限定出荷", "note": handling}}
        packages = [package("188-48801-0", "1枚×70袋", "出荷を停止予定。"),
                    package("188-48802-7", "7枚×10袋", "限定出荷継続。")]
        target = {"product_name": row["商品名"], "yj_code": row["YJコード"], "scope": "package", "packages": packages}
        notice = dict(self.notice(), maker="久光製薬", announced_at="2026-10", listed_at="2026-10-30",
                      targets=[target], event_type="limited",
                      resumption="限定出荷は2026年4月30日から。解除時期は未定です。")
        listing = {"maker": "久光製薬", "url": notice["url"], "announced_at": "2026-10-30"}
        missing = ("", "", "")
        def render(notices, current=listing, bulletins={"items": []}, trusted=True):
            return zictor_package_overview(row, notices, bulletins, trusted=trusted, latest_listing=current)
        hint, desc, block = render([notice])
        self.assertIn("1枚包装・7枚包装", hint)
        self.assertIn("②限定出荷", desc)
        self.assertLess(desc.index("解除時期は未定"), desc.index("出荷を停止予定"))
        self.assertIn("限定出荷の期間", block)
        self.assertIn(notice["resumption"], block)
        _, no_date_desc, no_date_block = render([dict(notice, resumption="")])
        self.assertNotIn("解除時期は未定", no_date_desc)
        self.assertNotIn("限定出荷の期間", no_date_block)
        self.assertRegex(block, "1枚×70袋</dt><dd>出荷を停止予定")
        self.assertRegex(block, "7枚×10袋</dt><dd>限定出荷継続")
        self.assertIn("メーカー原文（2026年10月30日掲載）", block)
        self.assertIn("2026年9月のメーカー原文（2026年10月30日掲載）",
                      render([dict(notice, announced_at="2026-09")])[2])
        for result in (
            render([notice], trusted=False), render([notice], bulletins=None), render([notice], current=None),
            render([notice], current=dict(listing, url=notice["url"] + "2")),
            render([notice], current=dict(listing, announced_at="2026-11-01")),
            render([notice], bulletins={"items": [{"url": notice["url"], "sha256": "f" * 64}]}),
            render([notice, dict(notice, announced_at="2026-11", targets=[dict(target, packages=packages[:1])])]),
            render([notice, dict(notice, announced_at="2026-10-22")]),
        ):
            self.assertEqual(missing, result)

    def test_dated_reason_and_discontinuation_are_scoped_to_verified_packages(self):
        for key, status, official in (("3999001Q6029", "limited", "限定出荷"),
                                      ("2634710M1077", "limited", "限定出荷"),
                                      ("2499007F1021", "ok", "通常出荷")):
            row = dict(self.row(), YJコード=key, 供給状況=official)
            notice = dict(self.notice(), verified_at="2025-06-13", announced_at="2025-05",
                          event_type="limited" if status == "limited" else "discontinued",
                          title="限定出荷" if status == "limited" else "販売中止予定のご案内",
                          summary="在庫消尽後に販売終了予定。")
            notice["targets"] = [dict(notice["targets"][0], yj_code=key, scope="package", seller="",
                                      packages=[{"package": "100個", "supply": {"status": "unconfirmed", "plans": []}}])]
            stamp = "2025-06-12T08:00:00+09:00"
            pending = {"url": notice["url"], "sha256": notice["sha256"], "hash_status": "daily_limit",
                       "last_changed_at": "2025-05-08T12:00:00+09:00", "last_hash_success_at": stamp,
                       "last_document_attempt_at": stamp, "last_seen": stamp,
                       "review_status": "needs_review", "review_reason": "原典hashの今回確認が未完了。前回内容は保持"}
            def render(day, source=pending, trusted=True):
                return page_html(row, key, status, "2025-06-14", [], {key}, manufacturer_notices=[notice],
                                 manufacturer_bulletins={"checked_at": day, "items": [source]},
                                 supplemental_trusted=trusted, dataset_date="2025-06-14",
                                 version_metadata={"version": 202506140001, "mhlw_excel_date": "2025-06-11"})
            page = render(stamp, pending if status == "limited" else dict(pending, review_status="confirmed"))
            brief = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
            self.assertIn("100個", brief)
            self.assertIn("2025年5月", brief)
            self.assertIn(notice["url"], brief)
            self.assertIn(notice["reason"] if status == "limited" else notice["summary"], brief)
            title = re.search(r"<title>(.*?)</title>", page).group(1)
            self.assertIn("出荷調整" if key == "2634710M1077" else official, title)
            self.assertIn("理由" if status == "limited" else "販売中止予定", title)
            if status == "limited":
                self.assertIn("直近の自動照合は未実施", brief)
                self.assertIn("最新の原典は再確認待ち", page)
            else:
                self.assertLess(page.index("厚労省基準日　<time>2025-06-11</time>"), page.index(brief))
            for uncertain in (render(""), render(stamp, dict(pending, sha256="f" * 64)),
                              render(stamp, dict(pending, hash_status="error")),
                              render(stamp, dict(pending, last_changed_at="2025-06-14T01:00:00+09:00")),
                              render(stamp, dict(pending, last_document_attempt_at="2025-06-13T01:00:00+09:00")),
                              render(stamp, trusted=False)):
                self.assertNotIn('id="packageBriefTitle"', uncertain)

    def test_zestac_shows_manufacturer_reason_and_dated_plans_from_latest_notice(self):
        key = "2649865N1023"
        row = dict(self.row(), YJコード=key, 商品名="ゼスタッククリーム", 供給状況="②限定出荷（自社の事情）")
        notice = dict(self.notice(), title="販売中止のお知らせ", event_type="discontinued",
                      announced_at="2026-01", reason="原薬の安定調達が難しく、在庫消尽後に販売終了。")
        supply = {"status": "unconfirmed", "plans": [{"event": "discontinuation", "timing": "2026年6月"}]}
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{"package": "25g×10本", "supply": supply}])]
        notice["alternatives"] = [
            {"source_url": notice["url"], "target_yj_codes": [key], "products": [{"name": "メーカー指定候補"}]}
        ]
        def render(notices, bulletins={"items": []}):
            return page_html(row, key, "limited", "2026-11-22", [], {key},
                             manufacturer_notices=notices, manufacturer_bulletins=bulletins)
        page = render([notice])
        brief = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
        self.assertIn("販売中止の理由", re.search(r"<title>(.*?)</title>", page).group(1))
        for expected in (notice["reason"], "2026年1月", "25g×10本", "2026年6月",
                         "案内時点の予定", "実際の販売終了日は未確認", "メーカー指定候補"):
            self.assertIn(expected, brief)
        self.assertNotIn('id="packageBriefTitle"', render([notice], {"items": [{"url": notice["url"], "sha256": "f" * 64}]}))
        resumed = render([notice, dict(notice, announced_at="2026-11", event_type="resumed")])
        self.assertNotIn('id="packageBriefTitle"', resumed)
        self.assertNotIn("販売中止", re.search(r"<title>(.*?)</title>", resumed).group(1))

    def test_movicol_ld_summary_limits_the_reason_to_the_confirmed_seller_package(self):
        key = "2359110B1037"
        row = dict(self.row(), YJコード=key, 商品名="モビコール配合内用剤LD",
                   販売メーカー="EAファーマ", 製造メーカー="EAファーマ", 供給状況="②限定出荷")
        notice = dict(self.notice(), maker="EAファーマ", title="モビコールの限定出荷のお知らせ")
        target = dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                      seller="EAファーマ", packages=[{"package": "LD 100包"}])
        def render(seller):
            scoped = dict(notice, targets=[dict(target, seller=seller)])
            return page_html(row, key, "limited", "2026-11-23", [], {key},
                             manufacturer_notices=[scoped], manufacturer_bulletins={"items": []})
        page = render("EAファーマ")
        brief = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
        self.assertIn("対象包装　LD 100包", brief)
        self.assertIn("対象の販売元　EAファーマ", brief)
        self.assertNotIn('id="packageBriefTitle"', render("別の販売元"))

    def test_unverified_manufacturer_package_never_leads_search_metadata(self):
        row = dict(self.row(), 規格="10mg1錠")
        key = row["YJコード"]
        notice = dict(self.notice(), event_type="discontinued", title="販売中止予定のご案内")
        for trusted, bulletins in (
            (True, {"items": []}),
            (False, {"items": []}),
            (True, {"items": [{"url": notice["url"], "sha256": "f" * 64}]}),
        ):
            page = page_html(row, key, "limited", "2026-11-23", [], {key},
                             manufacturer_notices=[notice], manufacturer_bulletins=bulletins,
                             supplemental_trusted=trusted)
            title = re.search(r"<title>(.*?)</title>", page).group(1)
            self.assertTrue(title.startswith(f'{row["商品名"]}（10mg1錠）'), title)
            if trusted and not bulletins["items"]:
                self.assertLess(title.index("販売中止予定"), title.index("限定出荷"))
                self.assertIn("販売経路・包装別", title)
            else:
                self.assertNotIn("販売中止予定", title)

    def test_limited_pages_promote_scoped_notice_without_inventing_package_timing(self):
        key = self.row()["YJコード"]
        row = dict(self.row(), 供給状況="②限定出荷（自社の事情）")
        notice = self.notice()
        notice["targets"][0]["packages"].append({
            "package": "100T", "supply": {"status": "limited", "status_text": "限定出荷",
                                         "plans": [{"event": "shipment_resumption", "timing": "2027年2月頃"}]},
        })
        notice["expected_resumption"] = {"display": "2027年春頃"}
        notice["event_type"] = "supply"
        notice["targets"][0]["summary"] = "この品目の出荷量は通常です。"
        url = "https://www.mhlw.go.jp/content/10800000/261120iyakuhinkyoukyu.xlsx"
        def render(notices, bulletins=None, trusted=True):
            return page_html(row, key, "limited", "2026-11-23", [], {key}, dataset_date="2026-11-23",
                             version_metadata={"version": "20261123", "mhlw_excel_date": "2026-11-20"},
                             mhlw_source={"url": url, "excel_date": "2026-11-20"},
                             manufacturer_notices=notices, manufacturer_bulletins=bulletins,
                             supplemental_trusted=trusted)
        page = render([notice], {"items": []})
        summary = page.split('id="limitedManufacturerTitle"', 1)[1].split("</section>", 1)[0]
        for value in ("500T", "100T", "販売元", "日本薬品工業", "製造工程上", "2027年2月頃",
                      "2027年春頃", "2026年10月", "この品目の出荷量は通常", notice["url"]):
            self.assertIn(value, summary)
        self.assertIn(f'href="{url}"', page.split("</section>", 1)[0])
        self.assertLess(page.index(summary), page.index('id="manufacturerNoticesTitle"'))
        changed = {"items": [{"url": notice["url"], "sha256": "f" * 64}]}
        self.assertNotIn('id="limitedManufacturerTitle"', render([notice], changed))
        manually_changed = dict(notice, observed_source_sha256="f" * 64)
        self.assertIn("メーカーの供給案内は原典の再確認待ち", render([manually_changed], {"items": []}))
        newer = dict(notice, announced_at="2026-11-11", url="https://example.test/latest.pdf")
        review = {"items": [{"url": newer["url"], "sha256": "f" * 64}]}
        self.assertNotIn('id="limitedManufacturerTitle"', render([notice, newer], review))
        only_start = dict(self.notice(), effective_at="2026-10-30")
        start_summary = render([only_start], {"items": []}).split('id="limitedManufacturerTitle"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn("2026-10-30", start_summary)
        self.assertNotIn('id="limitedManufacturerTitle"', render([notice], {"items": []}, False))
        self.assertIn("確認済みのメーカー供給案内は未掲載", render([], {"items": []}))

    def test_antebate_shows_current_outlook_and_original_covered_packs_separately(self):
        key = "2646730Q1026"
        row = dict(self.row(), 商品名="アンテベートローション0.05%", YJコード=key,
                   供給状況="④限定出荷（その他）", 理由="１．需要増",
                   **{"解除・解消見込み": "ウ. 未定", "出荷量状況": "A．出荷量通常"})
        notice = dict(self.notice(), resumption="目途が立ち次第案内", maker_supply_status={"volume": "A 出荷量通常"})
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[
                                      {"package": "10g×10本", "unified_product_code": "158143215"},
                                      {"package": "10g×50本", "unified_product_code": "158143239"},
                                  ])]
        url = "https://www.mhlw.go.jp/content/10800000/261120iyakuhinkyoukyu.xlsx"
        def render(source_date="2026-11-20", trusted=True):
            return page_html(row, key, "limited", "2026-11-23", [], {key},
                             manufacturer_notices=[notice], manufacturer_bulletins={"items": []},
                             supplemental_trusted=trusted,
                             dataset_date="2026-11-23",
                             version_metadata={"version": "20261123", "mhlw_excel_date": "2026-11-20"},
                             mhlw_source={"url": url, "excel_date": source_date})
        page = render()
        official = page.split("<h2>厚労省の供給状況</h2>", 1)[1].split("</section>", 1)[0]
        self.assertIn("ウ. 未定", official)
        self.assertIn("１．需要増", official)
        self.assertIn(f'href="{url}"', official)
        brief = page.split('id="packageBriefTitle"', 1)[1].split("</section>", 1)[0]
        for value in ("10g×10本", "158143215", "10g×50本", "158143239", "目途が立ち次第案内"):
            self.assertIn(value, brief)
        self.assertNotIn(url, render("2026-11-19"))
        self.assertNotIn('id="packageBriefTitle"', render(trusted=False))

    def test_lagnos_distinguishes_published_item_volume_from_manufacturer_pack_volume(self):
        key = "3999001Q6029"
        row = dict(self.row(), 商品名="ラグノスNF経口ゼリー分包12g", YJコード=key,
                   供給状況="②限定出荷（自社の事情）", 出荷量状況="B．出荷量減少")
        notice = dict(self.notice(), manufacturer_volume="Aプラス 出荷量増加",
                      manufacturer_status="②限定出荷（自社の事情）", resumption="限定出荷解除日 未定",
                      summary="メーカーの月平均出荷量を基準にしています。")
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{
                                      "package": "12g×84包", "unified_product_code": "086220569",
                                  }])]
        def render(trusted):
            return page_html(row, key, "limited", "2026-11-23", [], {key}, supplemental_trusted=trusted,
                             manufacturer_notices=[notice], manufacturer_bulletins={"items": []})
        page = render(True)
        official = page.split("<h2>厚労省の供給状況</h2>", 1)[1].split("</section>", 1)[0]
        self.assertIn("<dt>出荷量</dt><dd>B．出荷量減少</dd>", official)
        self.assertNotIn("Aプラス", official)
        brief = page.split('id="packageBriefTitle"', 1)[1].split("</section>", 1)[0]
        for value in ("12g×84包", "086220569", "Aプラス 出荷量増加", "月平均出荷量",
                      "2026年10月13日", "未定"):
            self.assertIn(value, brief)
        self.assertNotIn("B．出荷量減少", brief)
        self.assertNotIn('id="packageBriefTitle"', render(False))

    def test_bonzol_separates_the_exact_package_plan_from_the_pricing_deadline(self):
        keys = {"2499007F1021": ("100mg", "128-62031-9"), "2499007F2028": ("200mg", "128-62036-4")}
        for key, (strength, product_code) in keys.items():
            with self.subTest(strength=strength):
                row = dict(self.row(), 商品名=f"ボンゾール錠{strength}", YJコード=key)
                notice = dict(self.notice(), announced_at="2026-11", event_type="discontinued",
                              title="ボンゾール錠の販売中止予定", summary="両規格は在庫消尽後に販売終了します。")
                notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                          scope="package", seller="", packages=[{
                                              "package": "PTP100錠", "unified_product_code": product_code,
                                              "supply": {"status": "unconfirmed", "plans": [
                                                  {"event": "stock_depletion", "timing": "2026年12月末頃"}]},
                                          }])]
                page = page_html(row, key, "ok", "2026-11-23", [], set(keys),
                                 manufacturer_notices=[notice], manufacturer_bulletins={"items": []})
                brief = page.split('id="packageBriefTitle"', 1)[1].split("</section>", 1)[0]
                self.assertIn("対象包装　PTP100錠", brief)
                self.assertIn(product_code, brief)
                self.assertIn("2026年12月末頃", brief)
                self.assertNotIn("2027年3月31日", brief)
                pricing = page.split('id="pricingTransitionTitle"', 1)[1].split("</section>", 1)[0]
                self.assertIn("2027年3月31日", pricing)
                self.assertIn("ymente261112.pdf#page=3", pricing)
                self.assertNotIn("延長を申請", pricing)

    def test_package_timings_keep_their_order_and_use_a_shared_nowrap_rule(self):
        timings = ["2027年1月頃", "2027年3月頃"]
        packages = [{"package": name, "supply": {"status": "unconfirmed",
                     "plans": [{"event": "stock_depletion", "timing": timing}]}}
                    for name, timing in zip(("100個", "500個"), timings)]
        for key in ("1172014F1043", "2646725N1150"):
            with self.subTest(yj=key):
                row = dict(self.row(), YJコード=key)
                notice = dict(self.notice(), event_type="discontinued", title="販売中止のお知らせ")
                notice["targets"] = [dict(notice["targets"][0], yj_code=key, scope="product",
                                          seller="", summary="在庫消尽次第、販売中止", packages=packages)]
                page = page_html(row, key, "ok", "2026-12-12", [], {key},
                                 manufacturer_notices=[notice], manufacturer_bulletins={"items": []})
                self.assertEqual(re.findall(r'<span class="package-timing">(.*?)</span>', page), timings)
                self.assertIn(".package-timing{white-space:nowrap}", page)
                self.assertNotIn('style="white-space:nowrap"', page)

    def test_tagamet_shows_the_verified_pack_and_estimate_before_freshness(self):
        key = "2325001F1211"
        row = dict(self.row(), 商品名="タガメット錠200mg", YJコード=key, 供給状況="通常出荷")
        notice = dict(self.notice(), announced_at="2026-05", event_type="discontinued",
                      title="タガメット錠200mgの販売中止予定", reason="在庫の出荷終了に合わせて販売中止予定")
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{
                                      "package": "PTP100錠", "supply": {"status": "unconfirmed",
                                          "plans": [{"event": "stock_depletion", "timing": "2027年1月頃"}]},
                                  }])]
        def render(bulletins):
            return page_html(row, key, "ok", "2026-11-23", [], {key},
                             manufacturer_notices=[notice], manufacturer_bulletins=bulletins)
        page = render({"items": []})
        brief = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
        self.assertIn("対象包装　PTP100錠", brief)
        self.assertIn("出荷終了見込みは2027年1月頃", brief)
        self.assertIn("実際の販売終了日は未確認", brief)
        self.assertLess(page.index(brief), page.index('id="itemFreshnessTitle"'))
        description = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
        self.assertLess(description.index("2027年1月頃"), description.index("通常出荷"))
        self.assertNotIn('id="packageBriefTitle"', render({
            "items": [{"url": notice["url"], "sha256": "f" * 64}],
        }))

    def test_juvela_search_description_keeps_official_reason_before_packaging_notice(self):
        key = "2649805M1026"
        row = dict(self.row(), 商品名="ユベラ軟膏", YJコード=key,
                   規格="１ｇ", 理由="２．原材料調達上の問題", 供給状況="②限定出荷")
        notice = dict(self.notice(), title="ユベラ軟膏の包装別案内", event_type="stopped")
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{
                                      "package": "280g［56gチューブ×5］",
                                      "supply": {"status": "stopped", "status_text": "出荷停止・供給停止", "plans": []},
                                  }, {
                                      "package": "500gボトル",
                                      "supply": {"status": "limited", "status_text": "限定出荷", "plans": []},
                                  }])]
        page = page_html(row, key, "limited", "2026-11-23", [], {key},
                         manufacturer_notices=[notice], manufacturer_bulletins={"items": []})
        title = re.search(r"<title>(.*?)</title>", page).group(1)
        desc = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
        self.assertIn("公表理由・包装別案内", title)
        self.assertLess(desc.index("公表理由は「２．原材料調達上の問題」"), desc.index("500gボトル"))
        self.assertIn("280g［56gチューブ×5］：出荷停止・供給停止", desc)
        self.assertIn("500gボトル：限定出荷", desc)
        brief = re.search(r'<section class="package-brief".*?</section>', page, re.S).group()
        self.assertIn("<dt>280g［56gチューブ×5］</dt><dd>出荷停止・供給停止</dd>", brief)
        self.assertIn("<dt>500gボトル</dt><dd>限定出荷</dd>", brief)
        self.assertIn("案内時点の出荷対応", brief)
        self.assertIn("現在の包装別の出荷状況は未確認", brief)
        self.assertLess(page.index(brief), page.index('id="manufacturerNoticesTitle"'))

    def test_duphaston_packages_require_current_normal_status_and_exact_pack_note(self):
        key = "2478003F1031"
        row = dict(self.row(), 商品名="デュファストン錠５ｍｇ", YJコード=key, 供給状況="①通常出荷")
        url = "https://www.mhlw.go.jp/content/10800000/261201iyakuhinkyoukyu.xlsx"
        note = "100錠（PTP）包装のみ出荷停止"
        source = {"url": url, "excel_date": "2026-12-01", "package_supply_notes": {key: note}}
        version = {"version": 202612010930, "mhlw_excel_date": "2026-12-01"}

        def render(meta, **changes):
            return page_html(dict(row, **changes), key, "ok", "2026-12-01", [], {key},
                             dataset_date="2026-12-01", version_metadata=version, mhlw_source=meta)

        page = render(source)
        section = re.search(r'<section class="stbox official-packages".*?</section>', page, re.S).group()
        self.assertIn("PTP100錠（10錠×10）</dt><dd>出荷停止", section)
        self.assertIn("PTP140錠（14錠×10）</dt><dd>通常出荷", section)
        self.assertIn("電子添文「22. 包装」（PMDA）", section)
        self.assertIn("2026-12-01", section)
        self.assertIn(f'href="{url}"', section)
        self.assertLess(page.index(section), page.index('id="itemFreshnessTitle"'))
        self.assertIn("PTP100錠は出荷停止・140錠は通常出荷", re.search(r'<title>(.*?)</title>', page).group(1))
        self.assertTrue(should_generate(row, key, set(), {}, {}, package_note=note))
        self.assertFalse(should_generate(row, key, set(), {}, {}))
        for omitted in (render(None), render(dict(source, package_supply_notes={})),
                        render(dict(source, url="https://example.com/sheet.xlsx")),
                        render(dict(source, excel_date="2026-11-30")), render(source, 供給状況="⑤供給停止")):
            self.assertNotIn('id="officialPackagesTitle"', omitted)
        changed = render(dict(source, package_supply_notes={key: "140錠（PTP）包装のみ出荷停止"}))
        self.assertIn("140錠（PTP）包装のみ出荷停止", changed)
        self.assertNotIn("PTP140錠（14錠×10）", changed)
        self.assertNotIn("PTP140錠（14錠×10）", render(source, 商品名="別の品目"))

    def test_item_release_outlook_is_scoped_to_its_yj_and_matching_official_workbook(self):
        key = "2359110B1037"
        row = dict(self.row(), 商品名="モビコール配合内用剤ＬＤ", YJコード=key, 供給状況="②限定出荷（自社の事情）",
                   代替候補="解除/解消見込み: ア. あり / 出荷量状況: B．出荷量減少")
        url = "https://www.mhlw.go.jp/content/10800000/261120iyakuhinkyoukyu.xlsx"
        source = {"url": url, "excel_date": "2026-11-20", "release_outlooks": {key: "2027年3月", "2649805M1026": "2027年6月"}}
        version = {"version": 202611230542, "mhlw_excel_date": "2026-11-20"}

        def render(meta, **changes):
            return page_html(dict(row, **changes), key, "limited", "2026-11-23", [], {key},
                             dataset_date="2026-11-23", version_metadata=version, mhlw_source=meta)

        page = render(source)
        summary = re.search(r'<section class="summary".*?</section>', page, re.S).group()
        self.assertIn("解除見込み（品目全体）", summary)
        self.assertIn("2027年3月", summary)
        self.assertIn(f'href="{url}"', summary)
        self.assertIn('href="limited.html?outlook=1">解除見込みのある限定出荷品を見る</a>', summary)
        self.assertIn("包装ごとの再開時期はメーカー案内をご確認ください", summary)
        self.assertNotIn("2027年6月", summary)
        self.assertIn("2027年4月", render(dict(source, release_outlooks={key: "2027年4月"})))
        for omitted in (render(None), render(dict(source, excel_date="2026-11-19")),
                        render(dict(source, release_outlooks={})),
                        render(source, 供給状況="①通常出荷"),
                        render(dict(source, url="//example.test/file.xlsx")),
                        render(source, 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: B．出荷量減少")):
            self.assertNotIn("2027年3月", omitted)
            self.assertNotIn("limited.html?outlook=1", omitted)

    def test_stopped_resolution_outlook_uses_public_date_and_keeps_packaging_separate(self):
        row = dict(self.row(), 供給状況="⑤供給停止",
                   代替候補="解除/解消見込み: ア. あり / 出荷量状況: C．出荷停止")
        key = row["YJコード"]
        url = "https://www.mhlw.go.jp/content/10800000/261120iyakuhinkyoukyu.xlsx"
        source = {"url": url, "excel_date": "2026-11-20", "release_outlooks": {key: "2027年4月"}}
        version = {"version": 202611230542, "mhlw_excel_date": "2026-11-20"}
        notice = dict(self.notice(), event_type="stopped")
        notice["targets"][0]["packages"][0]["supply"] = {
            "status": "stopped", "status_text": "出荷停止",
            "plans": [{"event": "shipment_resumption", "timing": "2027年6月頃"}],
        }

        def render(meta, **changes):
            return page_html(dict(row, **changes), key, "stopped", "2026-11-23", [], {key},
                             dataset_date="2026-11-23", version_metadata=version, mhlw_source=meta,
                             manufacturer_notices=[notice], manufacturer_bulletins={"items": []})

        page = render(source)
        outlook = re.search(r'<div class="official-resolution-outlook">.*?</div>', page, re.S).group()
        for expected in ("解消見込み（品目全体）", "2027年4月", "2026-11-20", f'href="{url}"'):
            self.assertIn(expected, outlook)
        self.assertNotIn("2027年6月頃", outlook)
        self.assertIn('href="stopped.html?outlook=1">解消見込みのある供給停止品を見る</a>', outlook)
        self.assertIn("出荷再開予定：2027年6月頃", page[page.index('id="manufacturerNoticesTitle"'):])
        self.assertIn("2027年5月", render(dict(source, release_outlooks={key: "2027年5月"})))
        for omitted in (render(dict(source, excel_date="2026-11-19")), render(dict(source, release_outlooks={})),
                        render(source, 代替候補="解除/解消見込み: ウ. 未定 / 出荷量状況: C．出荷停止")):
            self.assertNotIn("official-resolution-outlook", omitted)
            self.assertNotIn("stopped.html?outlook=1", omitted)

    def test_hilnamin_tablet_metadata_uses_only_latest_exact_packaging_status(self):
        key = "1172014F2139"
        row = dict(self.row(), 商品名="ヒルナミン錠（25mg）", YJコード=key,
                   規格="25mg1錠", 供給状況="④限定出荷（その他）")
        notice = dict(self.notice(), title="ヒルナミン錠の包装別情報", event_type="limited",
                      announced_at="2026-11-16")
        target = dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                      scope="package", seller="", packages=[
                          {"package": "PTP100錠", "supply": {
                              "status": "stopped", "status_text": "出荷停止", "plans": [
                                  {"event": "shipment_resumption", "timing": "2027年1月頃"}]}},
                          {"package": "瓶1000錠", "supply": {
                              "status": "limited", "status_text": "限定出荷", "plans": []}},
                      ])
        notice["targets"] = [target]
        older = dict(notice, url="https://example.test/older.pdf", announced_at="2026-09",
                     event_type="resumption_planned", title="2027年3月頃に再開予定の案内")
        def render(bulletins):
            return page_html(row, key, "limited", "2026-11-23", [], {key},
                             manufacturer_notices=[older, notice], manufacturer_bulletins=bulletins)
        page = render({"items": []})
        section = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
        desc = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
        self.assertIn("2026年11月16日", desc)
        self.assertIn("PTP100錠：出荷停止", desc)
        self.assertIn("瓶1000錠：限定出荷", desc)
        self.assertIn("厚労省公表区分は「限定出荷」", desc)
        title = re.search(r"<title>(.*?)</title>", page).group(1)
        self.assertLess(title.index("PTP100錠の出荷停止"), title.index("限定出荷"))
        intro = page.split('<section class="summary"', 1)[0].split('<div class="intro">', 1)[1]
        self.assertIn("メーカー案内（2026年11月16日）　PTP100錠の出荷停止", intro)
        self.assertIn("PTP100錠：出荷停止<br>出荷再開予定　2027年1月頃", section)
        self.assertNotIn("瓶1000錠の出荷停止", title + intro)
        self.assertNotIn("2027年3月", section + desc)
        self.assertNotIn('id="packageBriefTitle"', render({
            "items": [{"url": notice["url"], "sha256": "f" * 64}],
        }))

    def test_hilnamin_powder_promotes_actual_depletion_above_normal_mhlw_status(self):
        key = "1172014B2056"
        row = dict(self.row(), 商品名="ヒルナミン散５０％", YJコード=key, 供給状況="①通常出荷")
        notice = dict(self.notice(), id="december", event_type="discontinued", announced_at="2026-12-01")
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{"package": "瓶500g", "supply": {
                                      "status": "normal", "status_text": "販売中止（2026年10月に在庫消尽）",
                                      "plans": []}}])]
        notice["targets"][0].pop("summary", None)
        previous = dict(notice, id="september", announced_at="2026-09", url="https://example.test/sept.pdf")
        page = page_html(row, key, "ok", "2026-12-02", [], {key},
                         manufacturer_notices=[previous, notice], manufacturer_bulletins={"items": []})
        self.assertEqual(page.count('id="packageBriefTitle"'), 1)
        top = page.split('<h1>', 1)[1].split('<div class="stbox status-ok">', 1)[0]
        self.assertIn("瓶500g：販売中止（2026年10月に在庫消尽）", top)
        self.assertIn("2026年12月1日", top)
        self.assertIn(f'href="{notice["url"]}"', top)
        self.assertLess(page.index('data-notice-id="december"'), page.index('data-notice-id="september"'))

    def test_kenacort_metadata_labels_the_increase_as_a_dated_supply_plan(self):
        key = "2454402A3033"
        row = dict(self.row(), 商品名="ケナコルト-A40mg", YJコード=key, 供給状況="②限定出荷")
        notice = dict(self.notice(), title="今後の供給予定について", announced_at="2026-10",
                      summary="2026年12月から通常出荷時の約30％に増量予定。限定出荷は継続。")
        notice["targets"] = [dict(notice["targets"][0], yj_code=key, product_name=row["商品名"],
                                  scope="package", seller="", packages=[{"package": "10バイアル"}])]
        def render(bulletins):
            return page_html(row, key, "limited", "2026-11-23", [], {key},
                             manufacturer_notices=[notice], manufacturer_bulletins=bulletins)
        page = render({"items": []})
        description = re.search(r'<meta name="description" content="([^"]*)">', page).group(1)
        for text in ("厚労省公表区分は「限定出荷」", "2026年10月", "10バイアル", "約30％に増量予定"):
            self.assertIn(text, description)
        section = re.search(r'<section class="package-brief[^>]*>.*?</section>', page, re.S).group()
        self.assertIn("限定出荷は継続", section)
        self.assertIn(notice["url"], section)
        self.assertNotIn('id="packageBriefTitle"', render({
            "items": [{"url": notice["url"], "sha256": "f" * 64}],
        }))

    def test_future_recovery_is_explicitly_a_plan_without_changing_current_supply(self):
        row = dict(self.row(), 供給状況="②限定出荷（自社の事情）")
        notice = self.notice()
        notice.update(event_type="resumption_planned", resumption={"text": "2026年10月中旬より通常出荷再開予定"})
        output = page_html(row, row["YJコード"], "limited", "2026-10-14", [], {row["YJコード"]},
                           manufacturer_notices=[notice])
        self.assertIn("厚労省：限定出荷", output)
        self.assertIn("2026年10月中旬より通常出荷再開予定", output)
        self.assertIn("再開の実施日は確認できていません", output)
        self.assertNotIn("厚労省：通常出荷", output)

    def test_indication_groups_candidate_conditions_and_target_filter_are_preserved_and_escaped(self):
        notice = self.notice()
        notice["alternatives"] = [
            {"indication": "慢性便秘症（器質的疾患による便秘を除く）", "type": "別成分の参考候補",
             "products": [{"name": "候補<錠>", "yj_code": "2344009F1035"}],
             "cautions": ["候補の在庫は未確認"]},
            {"indication": "高アンモニア血症に伴う症候の改善", "type": "同一般名・含有量の異なる候補",
             "products": [{"name": "ラクツロース・シロップ60%「コーワ」"}],
             "cautions": ["慢性便秘症の場合は変更調剤できません", "成分含有量が異なるため処方元への確認が必要"]},
            {"indication": "別規格のみ", "products": [{"name": "非対象の候補"}],
             "target_yj_codes": ["2329028F2216"]}]
        notice["reason"] = '</p><script>alert(1)</script>'
        output = manufacturer_notices_html(self.row(), [notice], catalog_yj_codes={"2344009F1035"})
        self.assertIn("慢性便秘症（器質的疾患による便秘を除く）", output)
        self.assertIn("高アンモニア血症に伴う症候の改善", output)
        self.assertIn("慢性便秘症の場合は変更調剤できません", output)
        self.assertIn("候補&lt;錠&gt;", output)
        self.assertIn("&lt;/p&gt;&lt;script&gt;", output)
        self.assertNotIn("<script>", output)
        self.assertNotIn("非対象の候補", output)
        self.assertIn('https://kyokyu-navi.jp/#item=2344009F1035', output)

    def test_manual_notice_lastmod_is_not_advanced_by_generation_or_daily_attempt(self):
        row, notice = self.row(), self.notice()
        self.assertEqual("2026-11-24", item_page_lastmod(row, manufacturer_notices=[notice]))
        notice["listed_at"] = "2026-11-25"
        self.assertEqual("2026-11-24", item_page_lastmod(row, manufacturer_notices=[notice]))
        notice["content_updated_at"] = "2026-11-26"
        self.assertEqual("2026-11-26", item_page_lastmod(row, manufacturer_notices=[notice]))
        notice["targets"][0]["product_name"] = "別の品目"
        self.assertEqual("2026-11-24", item_page_lastmod(row, manufacturer_notices=[notice]))


    def test_discontinuation_timing_device_candidate_and_no_candidate_statement_are_not_reinterpreted(self):
        notice = self.notice()
        notice["event_type"] = "discontinued"
        notice["targets"][0]["planned_timing"] = "2027年12月"
        notice["alternatives"] = [{"type": "医療機器の参考候補", "products": [
            {"name": "候補医療機器", "product_kind": "medical_device", "source_class": "IV 高度管理医療機器",
             "scope": "一部包装のみ"}]},
            {"type": "メーカー回答", "products": [], "no_alternative_statement": "了承を得られている代替候補製品はありません"}]
        output = manufacturer_notices_html(self.row(), [notice])
        self.assertIn("販売中止予定時期：2027年12月", output)
        self.assertNotIn("再開・解除に関する案内：2027年12月", output)
        self.assertIn("医療機器（IV 高度管理医療機器）", output)
        self.assertIn("対象規格・包装：一部包装のみ", output)
        self.assertIn("了承を得られている代替候補製品はありません", output)
        self.assertNotIn("候補医療機器</a>", output)
        notice["targets"][0]["planned_timing"] = "出荷停止中"
        self.assertIn("メーカーが案内した状況：出荷停止中", manufacturer_notices_html(self.row(), [notice]))

    def test_recall_lots_are_limited_to_the_current_strength_and_resumption_keeps_approximate_precision(self):
        row = dict(self.row(), 商品名='ゾニサミドOD錠25mgTRE「サンド」', 製造メーカー="サンド", 販売メーカー="サンド")
        notice = self.notice()
        notice["maker"] = "サンド"
        notice["targets"][0].update(product_name=row["商品名"], maker="サンド")
        notice.update(event_type="recall", recall_class="II", recall_started_at="2026-10-13",
                      recall_scope="一部包装・対象ロット", lots=[
                          {"strength": "25mg", "package": "PTP100錠", "lot": "L0002"},
                          {"strength": "50mg", "package": "PTP100錠", "lot": "L0003"}])
        output = manufacturer_notices_html(row, [notice])
        self.assertIn("自主回収区分：クラスII｜回収開始日：2026-10-13", output)
        self.assertIn("対象ロット：L0002", output)
        self.assertNotIn("L0003", output)
        notice.update(event_type="stopped", expected_resumption={"display": "2027年春頃予定"})
        output = manufacturer_notices_html(row, [notice])
        self.assertIn("出荷再開見込み（メーカー予定）：2027年春頃予定", output)
        self.assertNotIn("2027-03-01", output)

    def test_full_verification_timestamp_is_accepted_but_no_timezone_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manufacturer_notices.json"
            notice = self.notice()
            notice["verified_at"] = "2026-10-14T01:09:07+09:00"
            path.write_text(json.dumps({"schema_version": 1, "notices": [notice]}), encoding="utf-8")
            self.assertEqual([notice], load_manufacturer_notices(path))
            self.assertIn("原文確認日：2026-10-14", manufacturer_notices_html(self.row(), [notice]))
            notice["verified_at"] = "2026-10-14T01:09:07"
            path.write_text(json.dumps({"schema_version": 1, "notices": [notice]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manufacturer_notices(path)


    def test_removed_candidate_keeps_historical_name_without_current_item_link(self):
        notice = self.notice()
        notice["alternatives"] = [{"type": "原典の参考候補", "products": [
            {"name": "収録済み候補錠", "yj_code": "2344009F1035"},
            {"name": "削除された候補錠", "yj_code": "2344009F1086", "archived_from_csv_at": "2026-10-14"}]}]
        output = manufacturer_notices_html(self.row(), [notice], catalog_yj_codes={"2344009F1035"})
        self.assertIn('href="https://kyokyu-navi.jp/#item=2344009F1035"', output)
        self.assertIn("削除された候補錠", output)
        self.assertIn("現在のCSVに収録なし・原典記載の過去候補", output)
        self.assertNotIn('#item=2344009F1086', output)
        restored = manufacturer_notices_html(self.row(), [notice], catalog_yj_codes={"2344009F1035", "2344009F1086"})
        self.assertIn('#item=2344009F1086', restored)

    def test_changed_source_replaces_reason_and_candidates_with_recheck_warning(self):
        notice = self.notice()
        notice["alternatives"] = [{"products": [{"name": "以前の参考候補", "yj_code": "2344009F1035"}]}]
        bulletins = {"schema_version": 1, "items": [{"url": notice["url"], "sha256": "b" * 64}]}
        self.assertTrue(manufacturer_notice_changed(notice, bulletins))
        output = manufacturer_notices_html(self.row(), [notice], catalog_yj_codes={"2344009F1035"}, bulletins=bulletins)
        self.assertIn("原典更新を検出・再確認待ち", output)
        self.assertNotIn(notice["reason"], output)
        self.assertNotIn("以前の参考候補", output)
        self.assertNotIn('#item=2344009F1035', output)
        self.assertIn(notice["url"], output)
        bulletins["items"][0].pop("sha256")
        self.assertFalse(manufacturer_notice_changed(notice, bulletins))
        self.assertIn(notice["reason"], manufacturer_notices_html(self.row(), [notice], bulletins=bulletins))

    def test_optional_bulletins_missing_is_not_a_claim_of_matching_hash(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manufacturer_bulletins.json"
            self.assertIsNone(load_manufacturer_bulletins(path))
            path.write_text(json.dumps({"schema_version": 1, "items": [{"url": self.notice()["url"], "sha256": "a" * 64}]}), encoding="utf-8")
            self.assertFalse(manufacturer_notice_changed(self.notice(), load_manufacturer_bulletins(path)))
            path.write_text(json.dumps({"schema_version": 1, "items": [{"url": "javascript:alert(1)", "sha256": "a" * 64}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manufacturer_bulletins(path)

    def test_unfinished_source_review_warns_without_claiming_source_changed(self):
        notice = self.notice()
        unavailable = manufacturer_notices_html(self.row(), [notice], bulletins=None)
        self.assertIn("原典の再確認状況を取得できませんでした", unavailable)
        self.assertIn(notice["reason"], unavailable)
        bulletin = {"schema_version": 1, "items": [{"url": notice["url"],
                    "sha256": notice["sha256"], "review_status": "needs_review",
                    "review_reason": "原典hashの今回確認が未完了。前回内容は保持"}]}
        output = manufacturer_notices_html(self.row(), [notice], bulletins=bulletin)
        self.assertIn("最新の原典は再確認待ちです", output)
        self.assertIn(notice["reason"], output)
        self.assertNotIn("原典更新を検出", output)
        bulletin["items"][0]["sha256"] = None
        self.assertIn("最新の原典は再確認待ちです", manufacturer_notices_html(self.row(), [notice], bulletins=bulletin))
        bulletin["items"][0]["review_reason"] = "検証済み原典registryへの登録がない"
        self.assertNotIn("最新の原典は再確認待ちです", manufacturer_notices_html(self.row(), [notice], bulletins=bulletin))
        bulletin["items"][0]["review_reason"] = "原典hashの今回確認が未完了。前回内容は保持"
        bulletin["items"][0]["url"] = "https://example.test/other.pdf"
        self.assertNotIn("最新の原典は再確認待ちです", manufacturer_notices_html(self.row(), [notice], bulletins=bulletin))
        bulletin["items"][0].update(url=notice["url"], sha256="b" * 64)
        changed = manufacturer_notices_html(self.row(), [notice], bulletins=bulletin)
        self.assertIn("原典更新を検出", changed)
        self.assertNotIn(notice["reason"], changed)


    def lifecycle(self):
        row, notice = self.row(), self.notice()
        return {"product_name": row["商品名"], "maker": notice["maker"],
                "state": "discontinuation_announced", "announced_at": "2026-10",
                "verified_at": "2026-10-14", "source_url": notice["url"],
                "source_title": "前回の販売中止案内", "supply_end_source_url": notice["url"],
                "supply_end_expected": "2027-12", "supply_end_note": "在庫により前後する以前の条件",
                "supply_end_packages": ["以前の100錠包装"], "supply_end_verified_at": "2026-10-14"}

    def test_lifecycle_hash_guard_is_ephemeral_and_requires_known_url_hash_mismatch(self):
        notice, lifecycle = self.notice(), self.lifecycle()
        before = json.dumps(lifecycle, ensure_ascii=False, sort_keys=True)
        changed = {"items": [{"url": notice["url"], "sha256": "b" * 64}]}
        display = lifecycle_for_display(lifecycle, [notice], changed)
        self.assertTrue(display["source_changed"])
        self.assertEqual(before, json.dumps(lifecycle, ensure_ascii=False, sort_keys=True))
        self.assertFalse(lifecycle_verification_is_recent(display, "2026-10-14"))
        self.assertEqual("", lifecycle_end_details(display))
        alternate_source = dict(lifecycle, source_url="https://example.test/other.pdf")
        self.assertTrue(lifecycle_for_display(alternate_source, [notice], changed)["source_changed"])
        for observations in (None, {"items": []}, {"items": [{"url": notice["url"]}]},
                             {"items": [{"url": notice["url"], "sha256": "a" * 64}]},
                             {"items": [{"url": "https://example.test/unrelated.pdf", "sha256": "b" * 64}]}):
            with self.subTest(observations=observations):
                self.assertIs(lifecycle, lifecycle_for_display(lifecycle, [notice], observations))
        self.assertIs(lifecycle, lifecycle_for_display(lifecycle, [], changed))

    def test_changed_lifecycle_page_hides_current_assertion_end_conditions_and_packages(self):
        row, notice, lifecycle = self.row(), self.notice(), self.lifecycle()
        bulletins = {"items": [{"url": notice["url"], "sha256": "b" * 64}], "checked": "2026-10-20"}
        output = page_html(row, row["YJコード"], "ok", "2026-10-20", [], {row["YJコード"]},
                           lifecycle=lifecycle, supplemental_checked_date="2026-10-14",
                           manufacturer_notices=[notice], manufacturer_bulletins=bulletins)
        self.assertIn("厚労省：通常出荷", output)
        self.assertIn("メーカー公式：原典更新・再確認待ち", output)
        self.assertIn("前回の公表年月日：2026-10", output)
        self.assertNotIn("メーカー公式：販売中止の案内あり", output)
        self.assertNotIn("メーカー：販売中止の案内あり", output)
        for value in ("終了予定時期：", "2027-12", lifecycle["supply_end_note"], lifecycle["supply_end_packages"][0], "終了予定の原文確認日"):
            self.assertNotIn(value, output)
        self.assertEqual("2026-11-24", item_page_lastmod(row, lifecycle, manufacturer_notices=[notice], manufacturer_bulletins=bulletins))
        self.assertIn('"dateModified":"2026-11-24"', output)

    def test_changed_lifecycle_hub_is_pending_and_does_not_search_stale_end_details(self):
        row, notice = self.row(), self.notice()
        lifecycle = lifecycle_for_display(self.lifecycle(), [notice], {"items": [{"url": notice["url"], "sha256": "b" * 64}]})
        labels = supplemental_labels(row, lifecycle, reference_date="2026-10-14")
        self.assertEqual(["メーカー原典更新・再確認待ち"], labels)
        entry = {"key": row["YJコード"], "name": row["商品名"], "maker": notice["maker"],
                 "status": "ok", "updated": "2026-07-07", "lifecycle": lifecycle,
                 "lifecycle_current": False, "supplements": labels, "hubs": ["supplemental"]}
        self.assertEqual("maker-notices", supplemental_bucket(entry))
        output = hub_html("supplemental", [entry], "2026-10-14")
        self.assertIn("メーカー原典更新・再確認待ち", output)
        self.assertIn("現在の厚労省区分：通常出荷", output)
        for value in ("終了予定時期：", "2027-12", lifecycle["supply_end_note"], lifecycle["supply_end_packages"][0]):
            self.assertNotIn(value, output)
        entry["status"] = "ended"
        self.assertEqual("sales-notices", supplemental_bucket(entry))

    def test_fresh_lifecycle_verification_with_partial_health_does_not_claim_seven_day_age(self):
        row, lifecycle = self.row(), self.lifecycle()
        health = {"checked": "2026-10-14", "sources": [{"source": "parse_towa", "ok": True}],
                  "last_attempt": {"checked": "2026-10-14", "status": "partial", "sources": [
                      {"source": "parse_kemifa", "ok": False, "retained": True, "error": "timeout"}]}}
        discrepancy = {"source": {"mhlw_note": "2026年10月14日", "manufacturer_checked_through": "2026-10-14"}}
        context = supplemental_context(health, discrepancy, "2026-10-14")
        self.assertTrue(lifecycle_verification_is_recent(lifecycle, context["checked"]))
        self.assertFalse(context["trusted"])
        output = page_html(row, row["YJコード"], "ok", "2026-10-14", [], {row["YJコード"]},
                           lifecycle=lifecycle, supplemental_checked_date=context["checked"],
                           supplemental_trusted=context["trusted"], supplemental_warning=context["warning"])
        self.assertIn("案内の最終確認日：2026-10-14", output)
        self.assertIn("案内の確認状態が完全でない、確認日が古い、または確認日を取得できません", output)
        self.assertNotIn("確認日が7日以上前のため", output)
        self.assertNotIn("メーカー公式：販売中止の案内あり", output)
        self.assertIn("厚労省：通常出荷", output)
        self.assertIn('"dateModified":"2026-11-24"', output)
        entry = {"key": row["YJコード"], "name": row["商品名"], "maker": lifecycle["maker"],
                 "status": "ok", "updated": "2026-07-07", "lifecycle": lifecycle,
                 "lifecycle_current": False, "supplements": supplemental_labels(
                     row, lifecycle, reference_date=context["checked"], trusted=context["trusted"]),
                 "hubs": ["supplemental"]}
        hub = hub_html("supplemental", [entry], "2026-10-14")
        self.assertIn("案内の確認状態が完全でない、確認日が古い、または確認日を取得できません", hub)
        self.assertNotIn("案内の確認が古い、または確認状態が不明", hub)
        self.assertIn("案内の最終確認：2026-10-14", hub)

    def test_partial_latest_collection_retains_last_complete_date_and_warns_with_attempt_date(self):
        health = {"checked": "2026-10-08", "sources": [{"source": "parse_towa", "ok": True}],
                  "last_attempt": {"checked": "2026-10-14", "status": "partial", "sources": [
                      {"source": "parse_towa", "ok": False, "retained": True, "error": "timeout"}]}}
        discrepancy = {"source": {"mhlw_note": "2026年10月14日", "manufacturer_checked_through": "2026-10-08"}}
        context = supplemental_context(health, discrepancy, "2026-10-14")
        self.assertEqual("2026-10-08", context["checked"])
        self.assertFalse(context["trusted"])
        self.assertIn("2026-10-14", context["warning"])
        self.assertIn("東和薬品", context["warning"])
        health["last_attempt"]["status"] = "success"
        health["last_attempt"]["sources"][0]["ok"] = True
        self.assertTrue(supplemental_context(health, discrepancy, "2026-10-14")["trusted"])


class DatasetSourceDateTests(unittest.TestCase):
    import_date = "2026-10-14"
    row = {"商品名": "日付検証錠", "供給状況": "限定出荷",
           "更新日": "2024/03/11", "ステータス更新日": "2024/03/12",
           "YJコード": "1234567F1234", "製造メーカー": "検証製薬"}

    def version(self, source="2026-10-08", imported="2026-10-14"):
        return {"note": imported + "厚労省データ反映", "mhlw_excel_date": source,
                "version": imported.replace("-", "") + "0300"}

    def page(self, metadata=None, imported="2026-10-14"):
        return page_html(self.row, "1234567F1234", "limited", "2099-01-01", [],
                         {"1234567F1234"}, dataset_date=imported,
                         version_metadata=metadata)

    def visible_date_block(self, output):
        return re.search(r'<p class="dataset-context">(.*?)</p>', output, re.S).group(1)

    def test_explicit_source_date_is_distinct_from_import_and_item_dates(self):
        metadata = self.version()
        self.assertEqual("2026-10-08", mhlw_excel_date(metadata, self.import_date))
        output = self.page(metadata)
        block = self.visible_date_block(output)
        self.assertIn('class="mhlw-excel-date" aria-live="polite">2026-10-08</span>', block)
        self.assertIn('class="dataset-date" aria-live="polite">2026-10-14</span>', block)
        self.assertIn("サイト取込日", block)
        self.assertIn("HTML生成時の確認情報です", block)
        self.assertNotIn("2024-03-11", block)
        self.assertNotIn("2099-01-01", block)
        self.assertIn("<th scope=\"row\">更新日</th><td>2024/03/11</td>", output)
        self.assertIn("2024-03-12", output)

    def test_legacy_missing_source_does_not_guess_from_import_or_row(self):
        for metadata in (None, {}, {"version": 202610080000},
                         {"note": "2026年10月14日厚労省データ反映"}):
            with self.subTest(metadata=metadata):
                self.assertEqual("", mhlw_excel_date(metadata, self.import_date))
                block = self.visible_date_block(self.page(metadata))
                self.assertIn('class="mhlw-excel-date" aria-live="polite">確認できません</span>', block)
                self.assertIn('class="dataset-date" aria-live="polite">2026-10-14</span>', block)

    def test_source_validation_rejects_invalid_after_import_and_mixed_metadata(self):
        for value in (None, False, 20261008, "", "2026/10/08", "2026-10-8",
                      "2026-02-30", "0000-10-08", "2026-10-08T00:00:00Z", " 2026-10-08",
                      "２０２６-１０-０８", "2026-10-15", "2099-10-08"):
            with self.subTest(source=value):
                self.assertEqual("", mhlw_excel_date(self.version(value), self.import_date))
        for metadata in ([self.version()], self.version(imported="2026-10-08"),
                         {"mhlw_excel_date": "2026-10-08"}):
            with self.subTest(metadata=metadata):
                self.assertEqual("", mhlw_excel_date(metadata, self.import_date))
        self.assertEqual("2026-10-14", mhlw_excel_date(self.version("2026-10-14"), self.import_date))
        self.assertEqual("2024-02-29", mhlw_excel_date(self.version("2024-02-29", "2024-03-01"), "2024-03-01"))

    def test_import_date_accepts_only_typed_metadata_and_real_calendar_dates(self):
        for metadata, expected in (
            ({"note": "2026年10月14日厚労省データ反映"}, "2026-10-14"),
            ({"version": 202610140514}, "2026-10-14"),
            ({"version": "202610140514"}, "2026-10-14"),
            ({"note": ["2026年10月14日"], "version": 202610140514}, "2026-10-14"),
            ({"note": "2024年2月29日"}, "2024-02-29"),
            ({"note": "2026年2月30日"}, ""),
            ({"note": "2026年2月30日", "version": 202610140514}, ""),
            ({"note": "2026年13月14日"}, ""),
            ({"note": "0000年10月14日"}, ""),
            ({"version": 202602300000}, ""),
            ({"note": ["2026年10月14日厚労省データ反映"]}, ""),
            ({"note": {"value": "2026年10月14日"}}, ""),
            ({"note": 20261014}, ""),
            ({"version": [202610140514]}, ""),
            ({"version": {"value": "2026年10月14日"}}, ""),
            ({"version": True}, ""),
            (None, ""), ([{"note": "2026年10月14日"}], ""),
        ):
            with self.subTest(metadata=metadata):
                self.assertEqual(expected, version_date(metadata))

    def test_nojs_invalid_import_metadata_shows_both_dates_unknown(self):
        for metadata in (
            {"note": "2026年2月30日厚労省データ反映", "mhlw_excel_date": "2026-02-28"},
            {"note": ["2026年10月14日厚労省データ反映"], "mhlw_excel_date": "2026-10-08"},
            {"version": [202610140514], "mhlw_excel_date": "2026-10-08"},
            [{"note": "2026年10月14日厚労省データ反映"}],
        ):
            with self.subTest(metadata=metadata):
                imported = version_date(metadata)
                output = self.page(metadata, imported=imported)
                block = self.visible_date_block(output)
                self.assertEqual(2, block.count("確認できません"))
                self.assertNotIn("2026-02-30", block)
                self.assertNotIn("2026-10-14", block)

    def test_source_validation_does_not_depend_on_generation_or_device_clock(self):
        metadata = self.version("2099-10-08", "2099-10-14")
        self.assertEqual("2099-10-08", mhlw_excel_date(metadata, "2099-10-14"))

    def test_index_and_all_five_hubs_show_both_dates_without_advancing_metadata(self):
        entry = {"key": "1234567F1234", "name": "日付検証錠", "maker": "検証製薬",
                 "status": "limited", "updated": "2024-03-11", "supplements": [],
                 "hubs": list(ITEM_HUB_SLUGS)}
        for slug in ITEM_HUB_SLUGS:
            with self.subTest(slug=slug):
                old = hub_html(slug, [entry], self.import_date)
                output = hub_html(slug, [entry], self.import_date, self.version())
                block = self.visible_date_block(output)
                self.assertIn(">2026-10-08</span>", block)
                self.assertIn(">2026-10-14</span>", block)
                self.assertIn("HTML生成時の確認情報です", block)
                self.assertEqual(re.findall(r'"dateModified":"([^"]+)"', old),
                                 re.findall(r'"dateModified":"([^"]+)"', output))
        output = index_html([entry], self.import_date, self.version())
        self.assertIn(">2026-10-08</span>", self.visible_date_block(output))
        self.assertIn(">2026-10-14</span>", self.visible_date_block(output))
        for metadata in (None, self.version("2026-10-15"), self.version(imported="2026-10-08")):
            self.assertIn('class="mhlw-excel-date" aria-live="polite">確認できません</span>',
                          self.visible_date_block(index_html([entry], self.import_date, metadata)))

    def test_date_display_does_not_change_item_publication_or_sitemap_dates(self):
        old = self.page()
        output = self.page(self.version())
        self.assertEqual(re.findall(r'"dateModified":"([^"]+)"', old),
                         re.findall(r'"dateModified":"([^"]+)"', output))
        self.assertEqual([item_page_lastmod(self.row)],
                         re.findall(r'"dateModified":"([^"]+)"', output))
        sitemap = sitemap_xml({"1234567F1234": item_page_lastmod(self.row)}, "2099-01-01")
        self.assertIn("items/1234567F1234.html</loc><lastmod>" + item_page_lastmod(self.row) + "</lastmod>", sitemap)
        self.assertNotIn("items/1234567F1234.html</loc><lastmod>2099-01-01", sitemap)

    def run_version_check(self, received, *, output=None, mode="success", expire=False,
                          late="", clock="2026-10-14T12:00:00+09:00"):
        output = self.page(self.version()) if output is None else output
        script = re.search(r'<script>\s*(\(function\(\).*?)</script>', output, re.S).group(1)
        initial = {}
        for selector in ("dataset-date", "mhlw-excel-date", "dataset-date-context",
                         "current-dataset-date", "current-mhlw-excel-date", "current-dataset-status"):
            initial["." + selector] = re.findall(
                r'<span class="' + selector + r'"[^>]*>(.*?)</span>', output, re.S)
        initial_warning = re.search(r'<p id="datasetWarningText">(.*?)</p>', output, re.S)
        runner = r"""
const fs = require('fs'),vm = require('vm');
const input = JSON.parse(fs.readFileSync(0,'utf8'));
const nodes = Object.fromEntries(Object.entries(input.initial).map(([key,values])=>[key,values.map(textContent=>({textContent}))]));
const warning = {hidden:input.warningHidden},warningText = {textContent:input.warningText};
const timers = new Map(),deadlines=[],requests=[],unhandled=[];let serial=0,finishHeaders,failHeaders,finishBody,failBody;
process.on('unhandledRejection',error=>unhandled.push(error.message));
global.document = {getElementById:id=>id==='datasetWarning'?warning:id==='datasetWarningText'?warningText:null,querySelectorAll:selector=>nodes[selector]||[]};
global.localStorage = {getItem:()=> '[]'};global.addEventListener=()=>{};
Date.now=()=>Date.parse(input.clock);
global.setTimeout=(callback,ms)=>{deadlines.push(ms);timers.set(++serial,callback);return serial;};
global.clearTimeout=id=>timers.delete(id);
const response=()=>({ok:input.mode!=='http-error',headers:{get:()=>input.mode==='cached'?'cache':null},json:()=>{
 if(input.mode==='json-error')return Promise.reject(new SyntaxError('invalid JSON'));
 if(input.mode==='body-pending')return new Promise((resolve,reject)=>{finishBody=resolve;failBody=reject;});
 return Promise.resolve(input.received);
}});
global.fetch=(url,options)=>{
 requests.push({url,options});
 if(input.mode==='network-error')return Promise.reject(new Error('network'));
 if(input.mode==='headers-pending')return new Promise((resolve,reject)=>{finishHeaders=resolve;failHeaders=reject;});
 return Promise.resolve(response());
};
const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve();await new Promise(resolve=>setImmediate(resolve));};
const state=()=>({values:Object.fromEntries(Object.entries(nodes).map(([key,values])=>[key,values.map(node=>node.textContent)])),warning:{hidden:warning.hidden,text:warningText.textContent}});
(async()=>{
 vm.runInThisContext(input.script);await settle();const beforeDeadline=state();
 if(input.expire){for(const callback of [...timers.values()])callback();await settle();}
 const afterDeadline=state();
 if(input.late==='success'){
  if(finishHeaders)finishHeaders(response());if(finishBody)finishBody(input.received);await settle();
  if(finishBody)finishBody(input.received);
 }else if(input.late==='reject'){
  if(failHeaders)failHeaders(new Error('late headers'));if(failBody)failBody(new Error('late body'));
 }
 await settle();
 process.stdout.write(JSON.stringify({beforeDeadline,afterDeadline,final:state(),deadlines,activeTimers:timers.size,requests:requests.map(r=>({url:r.url,cache:r.options.cache,hasSignal:r.options.signal instanceof AbortSignal,aborted:r.options.signal?.aborted})),unhandled}));
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        result = subprocess.run([shutil.which("node"), "-e", runner], input=json.dumps({
            "script": script, "received": received, "initial": initial, "mode": mode,
            "expire": expire, "late": late, "clock": clock,
            "warningHidden": bool(re.search(r'id="datasetWarning"[^>]*\bhidden\b', output)),
            "warningText": initial_warning.group(1) if initial_warning else "",
        }), capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)
        state = json.loads(result.stdout)
        self.assertEqual([], state["unhandled"])
        # Every outcome preserves the actual immutable HTML reference, including footer copies.
        for phase in ("beforeDeadline", "afterDeadline", "final"):
            for selector in (".dataset-date", ".mhlw-excel-date", ".dataset-date-context"):
                self.assertEqual(initial[selector], state[phase]["values"][selector])
        return state

    @unittest.skipUnless(shutil.which("node"), "Node.jsがありません")
    def test_generated_script_handles_old_invalid_mixed_cached_and_clock_cases(self):
        valid = self.version()
        invalid = [
            {"note": "2026年10月14日厚労省データ反映"},
            self.version("2026-02-30"), self.version("0000-10-08"), self.version("2026-10-15"),
            {"note": "2026年2月30日厚労省データ反映", "mhlw_excel_date": "2026-02-28", "version": 202602300300},
            {"mhlw_excel_date": "2026-10-08"},
            {"note": ["2026年10月14日"], "mhlw_excel_date": "2026-10-08"},
            {"version": [202610140300], "mhlw_excel_date": "2026-10-08"},
            {"version": True, "mhlw_excel_date": "2026-10-08"},
            [{"note": "2026年10月14日"}], {}, None,
            {**valid, "version": 9007199254740992}, {**valid, "version": "not-a-version"},
            {**valid, "version": 202610150300},
        ]
        for metadata in invalid:
            with self.subTest(metadata=metadata):
                state = self.run_version_check(metadata)
                self.assertEqual(["確認できません"], state["final"]["values"][".current-dataset-date"])
                self.assertFalse(state["final"]["warning"]["hidden"])
                self.assertIn("一致は未確認", state["final"]["warning"]["text"])
                self.assertEqual(0, state["activeTimers"])
        for mode in ("cached", "network-error", "http-error", "json-error"):
            with self.subTest(mode=mode):
                state = self.run_version_check(valid, mode=mode)
                self.assertEqual(["確認できません"], state["final"]["values"][".current-mhlw-excel-date"])
                self.assertEqual(["確認できません"], state["final"]["values"][".current-dataset-date"])
                self.assertFalse(state["final"]["warning"]["hidden"])
                self.assertIn("未確認", state["final"]["warning"]["text"])
                self.assertEqual(0, state["activeTimers"])
        for clock, message in (("2026-10-13T12:00:00+09:00", "端末日時"),
                               ("2026-10-22T12:00:00+09:00", "7日以上")):
            with self.subTest(clock=clock):
                state = self.run_version_check(valid, clock=clock)
                self.assertIn(message, state["final"]["warning"]["text"])
                self.assertFalse(state["final"]["warning"]["hidden"])
                if "端末日時" in message:
                    self.assertNotIn("7日以上", state["final"]["warning"]["text"])

    def test_page_reference_dates_and_recheck_link_precede_actions_without_js(self):
        output = self.page(self.version())
        self.assertIn('class="item-freshness"', output)
        self.assertLess(output.index('class="stbox '), output.index('class="item-freshness"'))
        self.assertLess(output.index('class="item-freshness"'), output.index('class="watch-card"'))
        self.assertEqual(1, output.count('<p class="dataset-context">'))
        self.assertIn('id="datasetWarning" role="status">', output)
        self.assertIn("このページの情報と現在のデータの一致は未確認です", output)
        self.assertIn('href="https://kyokyu-navi.jp/#item=1234567F1234" data-dsn-event="item-web-open">Web版で同じ品目', output)
        self.assertNotIn("生成日：", output)
        self.assertIn('rel="canonical" href="https://kyokyu-navi.jp/items/1234567F1234.html"', output)
        self.assertIn('localStorage.setItem("favDrugKeysV2"', output)

    @unittest.skipUnless(shutil.which("node"), "Node.jsがありません")
    def test_only_complete_same_generation_can_hide_the_item_warning(self):
        received = self.version()
        state = self.run_version_check(received)
        self.assertTrue(state["final"]["warning"]["hidden"])
        self.assertEqual(["2026-10-14"], state["final"]["values"][".current-dataset-date"])
        self.assertIn("供給内容は再取得していません", state["final"]["values"][".current-dataset-status"][0])
        variants = [
            {**received, "version": 202610141200},  # Same calendar date, different data generation.
            self.version("2026-10-09"),           # Same identifier, different source Excel date.
            self.version("2026-10-14", "2026-10-15"),
        ]
        for metadata in variants:
            with self.subTest(metadata=metadata):
                state = self.run_version_check(metadata)
                self.assertFalse(state["final"]["warning"]["hidden"])
                self.assertIn("一致は未確認", state["final"]["warning"]["text"])
                self.assertNotIn("新しい", state["final"]["warning"]["text"])
        for static in (None, {}, self.version(None), {**received, "version": None}):
            with self.subTest(static=static):
                state = self.run_version_check(received, output=self.page(static))
                self.assertFalse(state["final"]["warning"]["hidden"])
                self.assertIn("一致は未確認", state["final"]["warning"]["text"])
        state = self.run_version_check(received, output=self.page(received, imported=""))
        self.assertFalse(state["final"]["warning"]["hidden"])
        self.assertEqual(["確認できません", "確認できません"], state["final"]["values"][".dataset-date"])

    @unittest.skipUnless(shutil.which("node"), "Node.jsがありません")
    def test_version_deadline_covers_headers_body_and_late_results(self):
        for mode in ("headers-pending", "body-pending"):
            for late in ("success", "reject"):
                with self.subTest(mode=mode, late=late):
                    state = self.run_version_check(self.version(), mode=mode, expire=True, late=late)
                    self.assertEqual([30000], state["deadlines"])
                    self.assertEqual(0, state["activeTimers"])
                    self.assertEqual([{"url": "../version.json", "cache": "no-cache", "hasSignal": True, "aborted": True}], state["requests"])
                    self.assertIn("一致は未確認", state["afterDeadline"]["warning"]["text"])
                    self.assertIn("取得できません", state["afterDeadline"]["values"][".current-dataset-status"][0])
                    self.assertFalse(state["afterDeadline"]["warning"]["hidden"])
                    self.assertEqual(state["afterDeadline"], state["final"], "late completion must not overwrite the settled warning")




class ItemDescriptionTests(unittest.TestCase):
    def row(self, **overrides):
        return {
            "商品名": "確認用錠10mg", "製造メーカー": "確認用製薬",
            "供給状況": "限定出荷", "理由": "１．需要増",
            "解除・解消見込み": "ウ. 未定",
            "YJコード": "1234567F1234", "更新日": "2026/09/01",
            **overrides,
        }

    def render(self, row, status="limited", **options):
        return page_html(row, row["YJコード"], status, "2026-11-23", [],
                         {row["YJコード"]}, **options)

    def description(self, output):
        value = re.search(r'<meta name="description" content="([^"]*)">', output)
        self.assertIsNotNone(value)
        description = html.unescape(value.group(1))
        for attribute in ('property="og:description"', 'name="twitter:description"'):
            match = re.search(r'<meta ' + attribute + r' content="([^"]*)">', output)
            self.assertEqual(description, html.unescape(match.group(1)))
        graphs = [json.loads(block) for block in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', output)]
        page = next(graph for graph in graphs if graph.get("@type") == "WebPage")
        self.assertEqual(description, page["description"])
        return description

    def test_restricted_descriptions_put_official_answers_before_date_explanation(self):
        for status, label in (("limited", "限定出荷"), ("stopped", "供給停止"),
                              ("ended", "販売中止")):
            with self.subTest(status=status):
                row = self.row(供給状況=label)
                description = self.description(self.render(row, status))
                expected = (f'確認用錠10mg（確認用製薬）の厚生労働省公表データ上の供給区分は「{label}」'
                            '。公表理由は「１．需要増」。解除・解消見込みは「ウ. 未定」（公表区分）')
                self.assertTrue(description.startswith(expected), description)
                self.assertIn("原Excelの基準日・品目行の更新日はページ内で分けて", description)
                self.assertNotIn("同成分・同剤形のほかの品目", description)

    def test_missing_reason_release_and_dates_are_not_filled_from_generation_day(self):
        row = self.row(理由="", **{"解除・解消見込み": "", "更新日": ""})
        description = self.description(self.render(row))
        self.assertIn("公表理由は「記載なし」。解除・解消見込みは「記載なし」（公表区分）", description)
        self.assertNotIn("2026-11-23", description)
        self.assertNotIn("未定", description)
        self.assertNotIn("メーカー公式補足", description)

    def test_normal_shipment_with_delisting_does_not_gain_a_restart_claim(self):
        row = self.row(供給状況="通常出荷", 経過措置期限="2027/03/31")
        description = self.description(self.render(row, "ok"))
        self.assertIn('供給区分は「通常出荷」（薬価削除予定）', description)
        self.assertNotIn("公表理由は", description)
        self.assertNotIn("解除・解消見込みは", description)
        self.assertNotIn("販売中止", description)

    def test_search_metadata_distinguishes_edaravone_bag_from_ampoule(self):
        for code, name, spec, packaged_notice in (
            ("1190401A1112", "エダラボン点滴静注30mg「タカタ」", "30mg20mL1管", False),
            ("1190401G1050", "エダラボン点滴静注30mgバッグ「タカタ」", "30mg100mL1キット", True),
        ):
            with self.subTest(code=code):
                row = self.row(商品名=name, 規格=spec, 製造メーカー="高田製薬",
                               供給状況="通常出荷", YJコード=code)
                output = self.render(row, "ok")
                title = re.search(r"<title>(.*?)</title>", output).group(1)
                description = self.description(output)
                for value in (title, description):
                    self.assertTrue(value.startswith(f"{name}（{spec}）"), value)
                    if packaged_notice:
                        self.assertLess(value.index("販売中止"), value.index("通常出荷"))
                    else:
                        self.assertNotIn("販売中止", value)

    def test_unverified_and_changed_maker_labels_survive_without_becoming_official_status(self):
        row = self.row(供給状況="通常出荷")
        lifecycle = {
            "product_name": row["商品名"], "maker": row["製造メーカー"],
            "state": "discontinuation_announced", "announced_at": "2026-10-01",
            "verified_at": "2026-10-27", "source_url": "https://example.test/notice.pdf",
        }
        for changed, label in ((False, "メーカー：販売中止案内あり（要原文確認）"),
                               (True, "メーカー原典更新・再確認待ち")):
            with self.subTest(source_changed=changed):
                output = self.render(
                    row, "ok", lifecycle={**lifecycle, "source_changed": changed},
                    supplemental_checked_date="2026-10-27", supplemental_trusted=False)
                description = self.description(output)
                self.assertIn('供給区分は「通常出荷」', description)
                self.assertIn(f'メーカー公式補足は「{label}」', description)
                self.assertNotIn("メーカー：販売中止の案内あり", description)
                self.assertNotIn("解除・解消見込みは", description)

    def test_full_source_values_remain_escaped_and_equal_across_search_share_and_schema(self):
        unsafe = '原値" & <script>確認</script>「条件付き」'
        reason = unsafe + "長い原文条件" * 40
        row = self.row(商品名=unsafe, 製造メーカー=unsafe, 理由=reason,
                       **{"解除・解消見込み": unsafe})
        output = self.render(row)
        description = self.description(output)
        for value in (f"公表理由は「{reason}」", f"解除・解消見込みは「{unsafe}」"):
            self.assertIn(value, description)
        raw = re.search(r'<meta name="description" content="([^"]*)">', output).group(1)
        self.assertIn("&lt;script&gt;", raw)
        self.assertIn("&quot;", raw)
        self.assertNotIn("<script>", raw)


if __name__ == "__main__":
    unittest.main()
