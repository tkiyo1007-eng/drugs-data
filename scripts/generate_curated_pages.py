#!/usr/bin/env python3
"""手動キュレーションしたニュース・注目製品から検索向け静的ページを生成する。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

import inquiry_item
from inquiry_products import is_inquiry_row
import strength_comparisons as strengths
import xofluza_item
from strength_pack_history import MHLW_SUPPLY_GUIDANCE_URL, item_context, levotomin_history
from comparison_watch import WATCH_HINT, WATCH_SCRIPT, WATCH_STYLE, comparison_controls
from jst_time import jst_today
from featured_package_guide import write_guide
from invega_notices import INVEGA_STRENGTHS, INSERT_V5, INSERT_V6, MAKER as INVEGA_MAKER, reviewed_invega
from generate_item_pages import (
    BOARD_ENTRY, BOARD_ENTRY_STYLE,
    dataset_dates_html, mhlw_excel_date, version_date, load_manufacturer_notices,
    load_status_changes, latest_changes_by_key, verified_transitions,
    load_manufacturer_bulletins, lifecycle_for_display, supplemental_context,
    load_zictor_listing, zictor_package_overview, reviewed_xofluza_set,
    manufacturer_notice_index, matching_manufacturer_notices, package_reference_only,
    is_sawai_partial_end, is_mixed_sawai_notice, society_listing, TOWA_STRENGTH_LIST,
    manufacturer_notice_needs_review, maker_tokens, notice_date_label, notice_package_names, valid_package_supply,
    PACKAGE_PLAN_LABELS, HILNAMIN_TABLETS, JUVELA_KEY, KENACORT_KEYS, item_workbook_url, official_item_outlook, strict_status, teramuro_strength,
)
from validate_shared_content import valid_topic_publisher_http_source
from product_navigation import (
    comparison_edit_date, PACKAGE_COMPARISONS, STRENGTH_PRODUCTS, STRENGTH_SLUGS, strength_rows,
    NAVIGATION_EDIT_DATE, comparison_axis, matching_product, navigation_html, product_link,
)

SITE_ROOT = "https://kyokyu-navi.jp/"
APP_ID = "6777696446"
APP_STORE = f"https://apps.apple.com/jp/app/id{APP_ID}"
MHLW_SUPPLY_URL = "https://iyakuhin-kyokyu.mhlw.go.jp/public/supply-status-list"
MHLW_PRICE_LIST_URL = "https://www.mhlw.go.jp/topics/2026/04/tp20260401-01.html"
PMDA_SEARCH_URL = "https://www.pmda.go.jp/PmdaSearch/iyakuSearch/"
PMDA_RECALL_URL = "https://www.pmda.go.jp/safety/info-services/drugs/calling-attention/recall-info/0002.html"
GUIDE_SLUG = "how-to-check-drug-supply"
GUIDE_UPDATED_AT = "2026-11-04"  # 一覧への導線と確認順序を追加した編集日
DISCONTINUATION_GUIDE_SLUG = "how-to-check-discontinuation-and-delisting"
DISCONTINUATION_GUIDE_PUBLISHED_AT = "2026-10-11"
DISCONTINUATION_GUIDE_UPDATED_AT = "2026-10-19"  # 品目別・規格別の確認入口を追加した編集日
WATCH_GUIDE_SLUG = "monitor-adopted-drugs"
WATCH_GUIDE_PUBLISHED_AT = "2026-09-26"
WATCH_GUIDE_UPDATED_AT = "2026-12-13"
TEMPLATE_UPDATED_AT = "2026-08-28"
PRODUCT_TEMPLATE_UPDATED_AT = "2026-09-06"
PRODUCT_INDEX_UPDATED_AT = NAVIGATION_EDIT_DATE
CATEGORY_TEMPLATE_UPDATED_AT = "2026-09-25"
REPORT_TEMPLATE_UPDATED_AT = "2026-09-25"
CATEGORY_MIN_ROWS = 3
# 成分（一般名）別ページ。3品目以上、または2品目以上で限定出荷・供給停止を含む成分だけを作り、
# 品目ページと内容が重なるだけの1品目ページは作らない。
INGREDIENT_TEMPLATE_UPDATED_AT = "2026-10-04"
INGREDIENT_MIN_ROWS = 3
INGREDIENT_MIN_ROWS_WITH_RESTRICTION = 2
MAX_INGREDIENT_PAGES = 3000
INGREDIENT_FORM_SPLIT_RE = re.compile(
    r"(?:ＯＤ錠|OD錠|錠|カプセル|細粒|顆粒|散|ドライシロップ|シロップ|内用液|内服液|テープ|パップ|軟膏|クリーム|"
    r"ローション|点眼液|点鼻液|注射液|注射用|点滴静注|静注|注|配合|ゼリー|ゲル|液|坐剤|吸入|貼付剤|外用)")
# 季節ごとに検索が増えやすい薬効分類（YJコード先頭3桁）。供給状況の予測ではなく入口の並び順だけに使う。
SEASONAL_CATEGORIES = {
    "autumn_winter": {"months": {10, 11, 12, 1, 2, 3},
                      "label": "感染症シーズンに確認が増える分類",
                      "codes": ("222", "223", "224", "114", "625", "613", "225", "441")},
    "spring_summer": {"months": {4, 5, 6, 7, 8, 9},
                      "label": "花粉・夏季に確認が増える分類",
                      "codes": ("449", "441", "131", "132", "114", "264")},
}
# 番号別ページへはカデュエットの比較ページから案内する。
CADUET_STRENGTH_SLUGS = frozenset(f"caduet-{number}" for number in range(1, 5))
PRODUCT_INDEX_SUMMARIES = {
    "caduet": "1〜4番の規格別比較",
    "juvela-ointment": "製品の供給状況",
    "kenacort-a-injection": "40mg/1mL・50mg/5mLの規格別",
    "hilnamin": "散・細粒・錠剤の規格別",
    "gentacin-ointment": "供給状況と公表理由",
}
INVEGA_FIRST_NOTICE = "janssen-invega-temporary-stop-202612"
INVEGA_PAGE_EDIT_DATE = "2026-12-12"  # 発売時の1000錠包装と出荷案内の対象を区別
HILNAMIN_PRODUCT = {"slug": "hilnamin", "label": "ヒルナミン", "query": "ヒルナミン"}
SUPPLY_COMPARISONS = {
    "juvela-ointment": ("包装別の供給情報", "280gのチューブ包装と500gボトルのメーカー案内"),
    "kenacort-a-injection": ("40mg・50mgの規格別",
                             "40mg/1mL（筋注用・関節腔内用）と50mg/5mL（皮内用・関節腔内用）の供給区分"),
    "hilnamin": ("散・細粒・錠剤の規格別",
                 "散50％、細粒10％、錠5mg・25mg・50mgの供給区分"),
}
PRIORITY_PRODUCT_EDIT_DATE = "2026-11-24"
KENACORT_TOPIC_SLUG = "kenacort-supply-plan-20261020"
# 規格選択はWeb専用。アプリと共用のfeatured_products.jsonには追加しない。
STRENGTH_HUBS = {
    "movicol": ("モビコール配合内用剤", ("LD", "HD")),
    "teramuro": ("テラムロ配合錠", ("AP", "BP")),
}
STRENGTH_HUB_EDIT_DATE = "2026-11-23"
MOVICOL_KEYS = {"2359110B1037", "2359110B2025"}
STATUS = {
    "ok": ("通常出荷", "#227D4F", "#E7F6EE", 0),
    "limited": ("限定出荷", "#9F5E11", "#FCF0DF", 1),
    "stopped": ("供給停止", "#B03434", "#FBE7E7", 2),
    "ended": ("販売中止", "#7A5E49", "#F2EBE4", 3),
}
SUPPLY_METADATA_RE = re.compile(
    r"^解除/解消見込み:\s*(.*?)\s*/\s*出荷量状況:\s*(.*)$")

# Search Consoleで実際に表示された検索意図だけを、既存の注目製品ページで補う。
# 文面は原因や代替適否を推測せず、CSVの公表値と公式確認手順へ誘導する。
PRODUCT_SEARCH_INTENTS = {
    "lulicon-cream": {
        "heading": "ルリコンクリームの出荷調整情報を確認する方へ",
        "intro": ("『なぜ』と検索する方に向け、厚生労働省公表データの供給区分・理由欄・"
                  "品目行の更新日を下にそのまま示します。表示されていない原因を推測で補いません。"),
        "alternative": True,
    },
    "zictor-tape-75mg": {
        "heading": "ジクトルテープの代替を検討する前に",
        "intro": ("現在の供給区分・理由・解除見込みを確認してください。品目詳細に"
                  "『同成分・同剤形』が表示される場合も、代替適否や実在庫を示すものではありません。"),
        "alternative": True,
    },
    "caduet": {
        "heading": "カデュエット配合錠1〜4番を規格別に確認",
        "intro": ("カデュエット配合錠は1〜4番で成分量が異なります。"
                  "各番号の現在区分と品目行の更新日を同じページで比較できます。"),
        "alternative": False,
    },
}
for _caduet_number in range(1, 5):
    PRODUCT_SEARCH_INTENTS[f"caduet-{_caduet_number}"] = {
        "heading": "カデュエット配合錠の出荷調整情報を確認する方へ",
        "intro": ("カデュエット配合錠は番号ごとに成分量が異なります。"
                  "検索語だけで一括判断せず、対象番号の現在区分と更新日を確認してください。"),
        "alternative": False,
    }


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def ld_json(value: object) -> str:
    """HTMLのscript要素を閉じられない形でJSON-LDを埋め込む。"""
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))


def norm(value: object) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).lower().strip()


def supply_metadata_values(row: dict[str, str]) -> dict[str, str]:
    """供給CSVの直接列と、旧互換の複合列から公表値を取り出す。"""
    values = {}
    for field in ("解除・解消見込み", "出荷量状況"):
        value = str(row.get(field) or "").strip()
        if value:
            values[field] = value
    legacy = str(row.get("代替候補") or "").strip()
    match = SUPPLY_METADATA_RE.match(legacy)
    if match:
        values.setdefault("解除・解消見込み", match.group(1).strip())
        values.setdefault("出荷量状況", match.group(2).strip())
    return values


def map_status(value: object) -> str:
    text = str(value or "")
    if "停止" in text:
        return "stopped"
    if "限定" in text:
        return "limited"
    if "中止" in text:
        return "ended"
    return "ok"


def item_key(row: dict[str, str]) -> str:
    yj = re.sub(r"[^0-9A-Za-z]", "", row.get("YJコード", "") or "")
    if yj:
        return yj
    seed = ((row.get("商品名") or "") + "|" + (row.get("規格") or "")).encode()
    return "x" + hashlib.sha1(seed).hexdigest()[:12]


def is_delist(row: dict[str, str]) -> bool:
    return ("薬価削除予定" in (row.get("代替候補") or "")
            or bool((row.get("経過措置期限") or "").strip()))


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} はオブジェクトである必要があります")
    return value


def load_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.DictReader(handle) if (row.get("商品名") or "").strip()]


def search_rows(rows: list[dict[str, str]], query: object) -> list[dict[str, str]]:
    terms = norm(query).split()
    if not terms:
        return []
    found = []
    for row in rows:
        haystack = norm(" ".join((row.get("商品名", ""), row.get("一般名", ""),
                                  row.get("製造メーカー", ""), row.get("販売メーカー", ""),
                                  row.get("YJコード", ""))))
        if all(term in haystack for term in terms):
            found.append(row)
    return sorted(found, key=lambda row: (-STATUS[map_status(row.get("供給状況"))][3],
                                          row.get("商品名") or ""))


def topic_related_rows(rows: list[dict[str, str]], topic: dict,
                       field: str = "queries") -> list[dict[str, str]]:
    """単一または複数の検索語から、ニュースに関係する品目を重複なく返す。

    field="target_queries" のときは記事の対象品目（例: 供給制限を受けた製品自体）を返す。
    """
    raw_queries = topic.get(field)
    if field == "target_queries":
        queries = raw_queries if isinstance(raw_queries, list) else []
    else:
        queries = raw_queries if isinstance(raw_queries, list) else [topic.get("query")]
    related: dict[str, dict[str, str]] = {}
    for query in queries:
        for row in search_rows(rows, query):
            related[item_key(row)] = row
    return sorted(related.values(), key=lambda row: (
        -STATUS[map_status(row.get("供給状況"))][3], row.get("商品名") or ""))


def normalize_date(value: object) -> str:
    text = str(value or "").strip().replace("/", "-").replace(".", "-")
    return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else ""


def common_head(title: str, description: str, canonical: str, kind: str,
                structured: list[dict]) -> str:
    graph = {"@context": "https://schema.org", "@graph": structured}
    return f"""<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="{kind}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{SITE_ROOT}og_image.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(description)}">
<meta name="twitter:image" content="{SITE_ROOT}og_image.png">
<script type="application/ld+json">{ld_json(graph)}</script>
<script src="../analytics.js"></script>"""


STYLE = """
:root{--blue:#2F63E8;--ink:#14213D;--sub:#5A6B8C;--line:#E3EAF6}
*{box-sizing:border-box}body{margin:0;font-family:"Hiragino Sans","Yu Gothic",Meiryo,sans-serif;color:var(--ink);background:#F6F9FE;line-height:1.75}
.wrap{max-width:900px;margin:auto;padding:22px 18px 60px}.site a,.crumb a,a{color:var(--blue)}.site{font-weight:800;margin-bottom:14px}.crumb{font-size:12px;color:var(--sub);margin-bottom:18px}
.hero,.card{background:#fff;border:1px solid var(--line);border-radius:18px;padding:26px 24px;box-shadow:0 10px 32px rgba(47,99,232,.06)}
.eyebrow{font-size:11px;font-weight:900;letter-spacing:.08em;color:var(--blue)}h1{font-size:clamp(23px,4vw,34px);line-height:1.45;margin:7px 0 12px}h2{font-size:19px;margin:34px 0 12px}.lede{font-size:15px;color:var(--sub)}
.points{margin:18px 0 0;padding:16px 20px 16px 38px;background:#F2F6FE;border-radius:14px}.points li+li{margin-top:6px}.source{margin-top:18px;font-size:13px}.source a{font-weight:700}
.summary{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}.chip,.tag{display:inline-block;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:800}.tag{margin-left:7px}
.products{display:grid;gap:9px}.product{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(120px,.8fr) auto;gap:12px;align-items:center;padding:13px 15px;background:#fff;border:1px solid var(--line);border-radius:13px}.product a{font-weight:750;text-decoration:none}.meta{font-size:12px;color:var(--sub)}
.intent{margin-top:28px;padding:22px;border-radius:16px;background:#FFF;border:1px solid var(--line)}.intent h2{margin:0 0 9px}.intent h3{font-size:15px;margin:20px 0 8px}.evidence{display:grid;gap:9px;margin-top:14px}.evidence-item{padding:13px 15px;border-radius:12px;background:#F6F9FE;border:1px solid var(--line)}.evidence-item strong{display:block}.evidence-item span{display:block;font-size:12.5px;color:var(--sub);margin-top:3px}.safety{padding:12px 14px;border-radius:12px;background:#FFF4E8;border:1px solid #F1C69E;color:#69360E;font-size:12.5px}.official-links{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}.official-links a{font-weight:700}
.page-share{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:20px 0}.page-share button{min-height:44px;padding:9px 18px;border:1px solid #B9C9EA;border-radius:999px;background:#fff;color:var(--blue);font:inherit;font-weight:800;cursor:pointer}.page-share button:focus-visible{outline:3px solid rgba(47,99,232,.35);outline-offset:2px}.page-share-status{margin:0;min-height:1.7em;font-size:12px;color:var(--sub)}
.cta{margin-top:28px;padding:22px;border-radius:16px;background:linear-gradient(135deg,#2F63E8,#4F80F4);color:#fff}.cta a{display:inline-block;background:#fff;border-radius:999px;padding:9px 18px;text-decoration:none;font-weight:800;margin-top:8px}.list{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}.list a{display:block;background:#fff;border:1px solid var(--line);border-radius:13px;padding:14px;text-decoration:none;font-weight:750}.list small{display:block;color:var(--sub);font-weight:500;margin-top:4px}
.note,footer{font-size:12px;color:var(--sub)}footer{text-align:center;margin-top:36px}footer a{color:var(--sub)}
@media(max-width:640px){.hero,.card{padding:21px 18px}.product{grid-template-columns:1fr}.tag{margin:5px 5px 0 0}}
"""

PRODUCT_ENTRY_STYLE = """
.product-entry{display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:18px}.product-entry a{display:inline-flex;align-items:center;min-height:44px;font-size:14px;font-weight:700;text-underline-offset:3px}.product-entry a:first-child{padding:8px 16px;border-radius:12px;background:#1B3FA0;color:#fff;text-decoration:none}.product-entry a:focus-visible{outline:3px solid #2F63E8;outline-offset:3px}
"""


def analytics_footer() -> str:
    return '<script data-goatcounter="https://kt1007.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'


def share_control(label: str = "このページを共有") -> str:
    """analytics.jsの固定イベントだけを使う静的ページ共通の共有UI。"""
    return (f'<div class="page-share"><button type="button" data-dsn-share-page>'
            f'{esc(label)}</button><p class="page-share-status" role="status" '
            'aria-live="polite"></p></div>')


def row_link(row: dict[str, str], generated_keys: set[str]) -> str:
    key = item_key(row)
    if key in generated_keys:
        return f"../items/{key}.html"
    return "../#item=" + quote(key, safe="")


def product_row_link(product: dict, row: dict[str, str],
                     generated_keys: set[str]) -> str:
    """集約ページで依存先の番号別ページがある場合は、そちらを巡回対象にする。"""
    if product.get("slug") == "caduet":
        match = re.search(r"([1-4])番", norm(row.get("商品名")))
        if match:
            return f"caduet-{match.group(1)}.html"
    return row_link(row, generated_keys)


def absolute_product_row_url(href: str) -> str:
    """products/配下の相対リンクをJSON-LD用の公開URLにする。"""
    if href.startswith("../"):
        return SITE_ROOT + href.removeprefix("../")
    return SITE_ROOT + "products/" + href


def lifecycle_badges(row, item_lifecycle, *, show_issuer=False):
    future = item_lifecycle.get("state") == "discontinuation_announced" and not item_lifecycle.get('source_changed')
    badges = ""
    if is_delist(row):
        badges += '<span class="tag" style="color:#7A5E49;background:#F2EBE4">薬価削除予定</span>'
    if future:
        issuer = "メーカー発表<br>" if show_issuer else ""
        badges += f'<span class="tag" style="color:#A03030;background:#FBE7E7">{issuer}販売中止予定</span>'
    if item_lifecycle.get('source_changed'):
        badges += '<span class="tag" style="color:#9F5E11;background:#FCF0DF">メーカー原典更新・再確認待ち</span>'
    return badges


def status_attributes(status, package_detail):
    if package_detail:
        return f'data-supply="{status}"'
    _, color, bg, _ = STATUS[status]
    return f'style="color:{color};background:{bg}"'


INQUIRY_STYLE = """
.product>div{min-width:0;overflow-wrap:anywhere}
.product .notice-line{grid-column:1/-1;border-top:1px solid var(--line);font-size:14px;padding:7px 0 0}
.notice-line a,.product .packages-back{display:inline-flex;align-items:center;min-height:44px;font-size:14px;
text-decoration:underline;text-underline-offset:3px;overflow-wrap:anywhere}
.notice-line p{margin:0 0 4px}.notice-line .inq-source+.inq-source{border-top:1px solid var(--line);padding-top:8px}
.inquiry-outlook{display:block;margin-top:6px;font-size:14px;font-weight:700}
.inquiry-outlook a{text-decoration:underline}
@media(min-width:641px){.product{grid-template-columns:minmax(0,1.6fr) minmax(125px,.75fr) minmax(155px,1fr)}}
"""


def inquiry_outlook(row, source_date, mhlw_source):
    """包装別の予定から、品目全体の見込みを補完しない。"""
    if not is_inquiry_row(row):
        return ""
    release = supply_metadata_values(row).get("解除・解消見込み")
    outlook = official_item_outlook(row, item_key(row), release, source_date, mhlw_source)
    return inquiry_item.forecast(strict_status(row.get("供給状況")), release, outlook)


def inquiry_documents(rows, notice_index, bulletins, trusted):
    """専用の包装比較がない製品だけ、個別ページと同じ原文と対象包装を使う。"""
    documents = {}
    for row in rows:
        if not is_inquiry_row(row):
            continue
        key = item_key(row)
        matches = matching_manufacturer_notices(row, notice_index.get(key, ()), bulletins)
        documents[key] = inquiry_item.sources(
            row, matches, trusted and bulletins is not None,
            lambda notice: manufacturer_notice_needs_review(notice, bulletins),
            valid_package_supply, PACKAGE_PLAN_LABELS)
    return documents


def product_rows_html(rows: list[dict[str, str]], generated_keys: set[str],
                      lifecycle: dict[str, dict], product: dict | None = None, *,
                      link_strengths=False, package_keys=frozenset(), package_detail=None, controls=None,
                      outlooks=None, documents=None) -> str:
    cards = []
    for row in rows:
        status = map_status(row.get("供給状況"))
        key = item_key(row)
        badges = f'<span class="tag" {status_attributes(status, package_detail)}>{STATUS[status][0]}</span>'
        badges += lifecycle_badges(row, lifecycle.get(key, {}))
        maker = (row.get("販売メーカー") or row.get("製造メーカー") or "").strip()
        spec = (row.get("規格") or "").strip()
        updated = (row.get("更新日") or "").replace("/", "-")
        href = (product_row_link(product, row, generated_keys)
                if product else row_link(row, generated_keys))
        anchor = f' id="comparison-{esc(key)}" tabindex="-1"' if link_strengths else ""
        packaging = (f'<a class="packages-back" href="#packages-{esc(key)}" '
                     f'aria-label="{esc(row.get("商品名"))}のメーカー包装別案内">包装別案内を見る</a>'
                     if key in package_keys else "")
        if package_detail and key == package_detail[0] and key in generated_keys:
            packaging = (f'<a class="package-detail" href="{href}#package-supply" '
                         f'data-dsn-event="related-item-open">{esc(package_detail[1])}</a>')
        outlook = (outlooks or {}).get(key)
        if outlook:
            badges += f'<span class="inquiry-outlook">{outlook}</span>'
        document = (documents or {}).get(key)
        details = f'<div class="notice-line">{document}</div>' if document else ""
        cards.append(f"""<div class="product"{anchor}>
  <div><a href="{href}" data-dsn-event="related-item-open">{esc(row.get('商品名'))}</a><div class="meta">{esc(spec)}</div>{packaging}</div>
  <div class="meta">{esc(maker)}<br>更新 {esc(updated)}</div><div>{badges}</div>{details}{(controls or {}).get(row.get("YJコード"), "")}
</div>""")
    return "".join(cards)


def product_seo_metadata(product: dict, rows: list[dict[str, str]], suffix: str) -> tuple[str, str]:
    """実際の検索意図に応えるが、現在区分や原因をタイトルで推測しない。"""
    slug, label = product["slug"], product["label"]
    if slug in SUPPLY_COMPARISONS:
        variant, detail = SUPPLY_COMPARISONS[slug]
        return (f"{label}の出荷調整・供給状況｜{variant}｜医薬品供給ナビ",
                f"{label}の出荷調整を確認。{detail}を掲載し、品目ページから出典を確認できます。")
    if slug == "lulicon-cream":
        current = STATUS[map_status(rows[0].get("供給状況"))][0]
        release = supply_metadata_values(rows[0]).get("解除・解消見込み", "記載なし")
        if current in {"限定出荷", "供給停止", "販売中止"}:
            title = f"{label}はなぜ{current}？公表理由と供給状況｜医薬品供給ナビ"
        else:
            title = f"{label}の現在の供給状況と公表理由｜医薬品供給ナビ"
        description = (f"{label}の現在の供給区分、公表上の理由、解除・解消見込み「{release}」、品目行の更新日を確認できます。"
                       "同成分・同剤形は確認候補として掲載し、代替適否や実在庫は示しません。")
        return title, description
    if slug == "zictor-tape-75mg":
        release = supply_metadata_values(rows[0]).get("解除・解消見込み", "記載なし")
        return (
            f"{label}の出荷調整・供給状況｜代替検討前の確認事項｜医薬品供給ナビ",
            (f"{label}の現在の供給区分、公表上の理由、解除・解消見込み「{release}」を確認。"
             "候補表示がある場合も、適応・規格・実在庫を専門職と確認してください。"),
        )
    if slug == "caduet":
        return (
            "カデュエット配合錠1〜4番の供給状況｜規格別に出荷調整情報を確認｜医薬品供給ナビ",
            ("カデュエット配合錠1〜4番の現在の供給区分と品目行の更新日を規格別に比較。"
             "番号ごとに成分量が異なるため、出荷調整の有無は対象品目ごとに確認します。"),
        )
    if slug.startswith("caduet-"):
        return (
            f"{label}の現在の供給状況｜出荷調整情報を確認｜医薬品供給ナビ",
            (f"{label}の現在の供給区分と品目行の更新日を確認できます。"
             "番号ごとに成分量が異なるため、対象規格を分けて掲載しています。"),
        )
    axis = comparison_axis(slug, rows)
    if axis == "規格別":
        return (f"{label}の{suffix}｜医薬品供給ナビ",
                f"{label}の供給状況を規格別に確認。厚生労働省が公表した{len(rows)}品目の供給区分と更新日を一覧で比較できます。")
    if not axis:
        return (f"{label}の{suffix}｜医薬品供給ナビ",
                f"{label}の供給状況を確認。厚生労働省が公表した供給区分と品目の更新日を掲載しています。")
    return (
        f"{label}の{suffix}｜医薬品供給ナビ",
        (f"{label}に該当する{len(rows)}品目の通常出荷・限定出荷・供給停止・販売中止予定を"
         "メーカー別に確認できます。厚生労働省公表データを毎日更新。"),
    )


def product_intent_html(product: dict, rows: list[dict[str, str]],
                        generated_keys: set[str]) -> str:
    """需要が確認できた製品だけに、推測を含まない検索意図別の説明を付ける。"""
    intent = PRODUCT_SEARCH_INTENTS.get(product["slug"])
    if not intent:
        return ""
    evidence = []
    for row in rows:
        reason = str(row.get("理由") or "").strip()
        if norm(reason) in {"", "-", "－", "7.-", "7.－"}:
            reason = "記載なし"
        updated = normalize_date(row.get("更新日")) or "確認できません"
        release = supply_metadata_values(row).get("解除・解消見込み", "記載なし")
        href = product_row_link(product, row, generated_keys)
        evidence.append(
            f'<div class="evidence-item"><strong><a href="{href}" '
            f'data-dsn-event="related-item-open">'
            f'{esc(row.get("商品名"))}</a></strong>'
            f'<span>厚労省公表の供給区分：{esc(row.get("供給状況") or "確認できません")}</span>'
            f'<span>公表上の理由：{esc(reason)}</span>'
            f'<span>解除・解消見込み：{esc(release)}</span>'
            f'<span>この品目行の更新日：{esc(updated)}</span></div>'
        )
    alternative = ""
    if intent["alternative"]:
        alternative = (
            '<p class="safety"><strong>代替薬の推薦ではありません。</strong> '
            '「同成分・同剤形」は公開データから機械的に範囲を絞った確認候補です。'
            '適応症、規格・用量、投与経路、製剤特性、患者の状態、実在庫を確認し、'
            '医師・薬剤師等の専門職が判断してください。</p>'
        )
    comparison = ""
    if product["slug"] == "lulicon-cream":
        comparison = ('<p><a href="../topics/lulicon-alternatives-20260911.html">'
                      'ルリコンクリーム・軟膏の代替候補と変更時の注意を見る</a></p>')
    if product["slug"].startswith("caduet-"):
        comparison = ('<p><a href="caduet.html" data-dsn-event="related-item-open">'
                      'カデュエット配合錠1〜4番の規格別比較を見る</a></p>')
    return f'''<section class="intent">
<h2>{esc(intent["heading"])}</h2><p>{esc(intent["intro"])}</p>
<h3>現在の公表内容</h3><div class="evidence">{"".join(evidence)}</div>
<p class="note">「理由」は厚生労働省公表データの記載をそのまま表示しています。
品目行の更新日が古い場合や、実際の受注可否を確認するときは公式システム・メーカー・卸の最新情報もご確認ください。</p>
{alternative}
{comparison}
<div class="official-links"><a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムで確認</a>
<a href="../guides/{GUIDE_SLUG}.html">出荷調整情報の確認手順</a></div>
</section>'''


def guide_page() -> str:
    """供給情報の出典と代替検討の境界を説明する、1本だけの恒久ガイド。"""
    canonical = f"{SITE_ROOT}guides/{GUIDE_SLUG}.html"
    title = "医薬品の出荷調整・限定出荷を公式情報で確認する方法｜医薬品供給ナビ"
    description = ("医薬品の出荷調整、限定出荷・供給停止の違いと、出荷量区分「出荷停止」の確認方法を整理します。"
                   "理由・解除見込みは厚労省とメーカー原文で確認し、実在庫や入手可否とは分けて扱います。")
    article = {
        "@type": "Article", "headline": title, "description": description,
        "datePublished": TEMPLATE_UPDATED_AT, "dateModified": GUIDE_UPDATED_AT,
        "inLanguage": "ja", "mainEntityOfPage": canonical,
        "author": {"@type": "Organization", "name": "医薬品供給ナビ運営者"},
        "publisher": {"@type": "Organization", "name": "医薬品供給ナビ"},
    }
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "供給情報の確認ガイド", "item": canonical},
    ]}
    return f'''<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, "article", [article, breadcrumb])}<style>{STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › 供給情報の確認ガイド</nav><main>
<article class="hero"><p class="eyebrow">EVERGREEN GUIDE</p><h1>医薬品の出荷調整・限定出荷を公式情報で確認する方法</h1>
<p class="lede">出荷調整の意味、現在の供給状況、理由や解除見込みを、出典の役割を分けて確認します。</p>
<p class="note">一覧は厚生労働省の公表区分を品目単位でまとめたものです。原Excelの基準日・品目行の更新日・メーカー案内の日付を分けて確認し、実際の在庫や受注可否は卸・メーカーへお確かめください。</p>
{share_control("この確認ガイドを共有")}</article>
<nav class="intent" aria-labelledby="guidePathsTitle"><h2 id="guidePathsTitle">目的に合う確認先を選ぶ</h2>
<div class="list">
<a href="../items/limited.html">出荷調整（限定出荷）の医薬品一覧<small>厚生労働省公表データで限定出荷の品目を確認</small></a>
<a href="../items/stopped.html">供給停止の医薬品一覧<small>限定出荷と分けて供給停止の品目を確認</small></a>
<a href="../items/recent-restrictions.html">最近の限定出荷・供給停止への変更<small>直近30日以内の公表区分変更を確認</small></a>
<a href="{DISCONTINUATION_GUIDE_SLUG}.html">販売中止・製造中止・薬価削除の確認ガイド<small>一部包装中止や経過措置期限を、現在の供給区分と分けて確認</small></a>
<a href="../ingredients/index.html">成分（一般名）別の供給状況<small>同じ成分の品目を規格・メーカー別に確認</small></a>
<a href="../#demo" data-dsn-event="search-cta-open">薬品名・成分名・メーカー名・YJコードから検索<small>Web版で対象品目を探し、理由やメーカー案内を確認</small></a>
</div></nav>
<section class="intent" id="supply-status"><h2>出荷調整とは</h2>
<p>医薬品の出荷調整に関する情報は、薬ごとの「出荷対応」の区分で確認できます。厚生労働省の公表では、全ての受注に対応できない「限定出荷」と、供給を停止している「供給停止」を分けて扱います。</p>
<h3>限定出荷と供給停止の違い</h3>
<p>厚生労働省の区分では、限定出荷は自社の事情・他社品の影響・その他の理由により、全ての受注には対応できない状態です。供給停止は、供給を停止している状態です。どちらも実際の流通在庫や施設ごとの入手可否を示すものではありません。</p>
<p class="source">区分の出典：<a href="{MHLW_SUPPLY_GUIDANCE_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の医薬品供給状況に関する情報</a></p>
<h3 id="shipment-volume">出荷停止と供給停止は、どの列を見るか</h3>
<p>厚生労働省の「C．出荷停止」は「出荷量」の区分で、市場に出荷していない状況を指します。「⑤供給停止」は「出荷対応」の区分で、供給を停止している状況です。別の列の情報なので、出荷量の表示だけで現在の出荷対応を置き換えません。</p>
<p>「出荷停止」の案内を見た場合は、対象品目・規格・包装を特定し、厚労省の原典で「出荷対応」と「出荷量」をそれぞれ確認してください。供給ナビでは薬品名やYJコードで検索して品目詳細の出荷量状況を確認できます。製造・販売の終了、再開日、実在庫や入手可否は、この区分だけでは判断できません。</p>
<h3 id="resumption">いつまで続くかを確認するには</h3>
<p>品目ごとに厚生労働省の「解除・解消見込み」欄と、メーカー公式案内の対象包装・更新日を確認します。見込みの有無の区分だけから具体的な日付を決めず、「未定」や記載のない再開時期を推測で補いません。出荷再開の案内があっても、各施設への入荷時期や実在庫は卸・メーカーにも確認してください。</p>
<p class="source">現在の公表内容：<a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムで品目名・YJコードを確認</a></p></section>
<section class="intent" id="package-check"><h2>同じ薬でも包装ごとに状況が違うときは</h2>
<p>同じ販売名・規格でも、包装ごとにメーカーの案内が異なる場合があります。厚生労働省の供給区分は品目単位なので、その区分だけでは個々の包装の受注可否は分かりません。</p>
<ol><li><strong>品目を特定する：</strong>販売名、メーカー、規格、YJコードを確認します。</li>
<li><strong>包装を照合する：</strong>メーカー原文に記載された包装の種類と数量、対象範囲を確認します。情報のない包装は未確認です。</li>
<li><strong>日付と予定を分ける：</strong>文書日と原文確認日を見て、在庫消尽・出荷再開などの予定を実施済みと決めつけません。</li>
<li><strong>入手できるか確認する：</strong>実際の在庫や受注可否は、取引先の卸・メーカーへ確認します。</li></ol>
<p>包装別の案内を確認した例：<a href="../items/2649805M1026.html">ユベラ軟膏</a>、<a href="../items/2190102F1106.html">アマルエット配合錠2番「トーワ」</a>。各品目ページでは、原文の対象包装と確認日をご覧ください。案内は資料時点の情報で、現在の在庫を保証しません。</p></section>

<section class="intent"><h2>1. 現在の供給区分は厚生労働省データで確認</h2>
<p>厚生労働省「医療用医薬品供給状況」では、通常出荷・限定出荷・供給停止などの現在区分、理由、更新日を品目単位で確認します。医薬品供給ナビもこの公表値を意味を変えずに表示します。</p>
<div class="official-links"><a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムを開く</a></div></section>
<section class="intent" id="reasons"><h2>2. 「なぜ」は理由欄とメーカー原文を分けて確認</h2>
<p>公表データの理由欄は「需要増」「製造上の問題」などの区分であり、個別事情のすべてを説明するとは限りません。対象包装、開始時期、解除見込みはメーカー公式案内の原文も確認し、記載のない原因を推測しないことが重要です。</p>
<p><a href="../products/lulicon-cream.html" data-dsn-event="related-item-open">ルリコンクリーム1%の公表理由と供給状況を見る</a></p></section>
<section class="intent"><h2>3. 「代替」は同成分・同剤形だけで決めない</h2>
<p class="safety"><strong>同成分・同剤形の一覧は代替薬の推薦ではありません。</strong> 適応症、規格・用量、投与経路、製剤特性、患者の状態、実在庫を確認し、医師・薬剤師等の専門職が判断してください。</p>
<p><a href="../products/zictor-tape-75mg.html" data-dsn-event="related-item-open">ジクトルテープ75mgの供給状況と代替検討前の確認事項を見る</a></p></section>
<section class="intent"><h2>4. PMDAと供給情報の役割は異なる</h2>
<p>PMDAの医療用医薬品情報検索は、添付文書・インタビューフォーム・安全性情報を確認する場所です。現在の供給区分は厚生労働省の供給状況システム、個別の出荷案内はメーカー公式資料を確認します。自主回収などの安全性情報はPMDA情報もあわせて確認してください。</p>
<div class="official-links"><a href="{PMDA_SEARCH_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">PMDAの医療用医薬品情報検索を開く</a>
<a href="{PMDA_RECALL_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">PMDAの医薬品回収情報を確認</a>
<a href="../topics/alelock-5mg-class2-recall-20260817.html">アレロック錠5の自主回収情報を見る</a></div></section>
<section class="intent"><h2>5. 商品名・規格を特定してから確認</h2>
<p>配合剤や複数規格は、同じブランド名でも成分量が異なります。商品名だけで一括判断せず、YJコードや規格まで確認してください。</p>
<p><a href="../#q={quote("カデュエット配合錠", safe="")}" data-dsn-event="search-cta-open">カデュエット配合錠の全規格をWeb版で確認</a></p></section>
<p><a href="{WATCH_GUIDE_SLUG}.html">採用薬の供給状況をCSVでまとめて確認する方法</a></p>
<p class="note">本ガイドは情報源の使い分けを説明するもので、処方・調剤・代替選定その他の医療上の判断を行うものではありません。実際の入手可否は卸・メーカーにもご確認ください。</p>
</main><footer>最終更新：{GUIDE_UPDATED_AT}｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>'''


def discontinuation_guide_page() -> str:
    """終了に関するメーカー案内と、公表供給区分・薬価の期限を分ける確認ガイド。"""
    canonical = f"{SITE_ROOT}guides/{DISCONTINUATION_GUIDE_SLUG}.html"
    title = "医薬品の販売中止・製造中止・薬価削除を確認する方法｜医薬品供給ナビ"
    description = ("医薬品の販売中止・製造中止・製造販売中止、一部包装中止、供給停止、薬価削除予定の違いを整理します。"
                   "メーカー原文と厚生労働省資料で対象規格・包装・経過措置期限を確認する手順です。")
    article = {
        "@type": "Article", "headline": title, "description": description,
        "datePublished": DISCONTINUATION_GUIDE_PUBLISHED_AT,
        "dateModified": DISCONTINUATION_GUIDE_UPDATED_AT,
        "inLanguage": "ja", "mainEntityOfPage": canonical,
        "author": {"@type": "Organization", "name": "医薬品供給ナビ運営者"},
        "publisher": {"@type": "Organization", "name": "医薬品供給ナビ"},
    }
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "販売中止・薬価削除の確認ガイド", "item": canonical},
    ]}
    return f'''<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, "article", [article, breadcrumb])}<style>{STYLE}{CATEGORY_STYLE}
.term-table th:first-child{{white-space:nowrap;width:6em}}.term-table td{{overflow-wrap:anywhere}}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › 販売中止・薬価削除の確認ガイド</nav><main>
<article class="hero"><p class="eyebrow">EVERGREEN GUIDE</p><h1>医薬品の販売中止・製造中止・薬価削除を確認する方法</h1>
<p class="lede">メーカーの終了案内、厚生労働省の現在の供給区分、薬価基準の期限は、別の情報です。商品名・メーカー・規格・包装を特定し、原文と日付を分けて確認します。</p>
<p class="note">編集確認日：{DISCONTINUATION_GUIDE_UPDATED_AT}。この日付はガイドの説明と出典を確認した日で、個別品目の供給状況や販売終了を確認した日ではありません。</p>
{share_control("この確認ガイドを共有")}</article>
<nav class="intent" aria-labelledby="discontinuationPathsTitle"><h2 id="discontinuationPathsTitle">目的に合う確認先を選ぶ</h2>
<div class="list">
<a href="../items/supplemental.html">販売中止の案内・メーカー補足がある医薬品一覧<small>厚生労働省の現在区分と、メーカーの案内を分けて確認</small></a>
<a href="#manufacturing">製造中止の意味と確認事項<small>販売中止・供給停止とは別に、メーカー原文の対象規格と実施時期を確認</small></a>
<a href="../items/supplemental.html#price-info">薬価削除予定・経過措置のある品目<small>販売・製造の終了日とは別の情報。販売中止の掲載欄にも薬価情報を併記</small></a>
<a href="../items/limited.html">限定出荷の医薬品一覧<small>販売・製造終了の案内と、現在の出荷対応を混同しない</small></a>
<a href="{GUIDE_SLUG}.html">出荷調整・限定出荷の確認ガイド<small>理由や解除見込みの確認方法を読む</small></a>
<a href="../#demo" data-dsn-event="search-cta-open">薬品名・メーカー名・YJコードから検索<small>対象規格を特定して、詳細の公表値とメーカー案内を確認</small></a>
</div></nav>
<section class="intent"><h2>用語と確認する情報を分ける</h2>
<table class="cat-table term-table"><thead><tr><th scope="col">用語</th><th scope="col">原文で確認すること</th></tr></thead><tbody>
<tr id="manufacturing"><th scope="row">製造中止</th><td>製造を中止する旨のメーカー案内です。対象品目・規格・実施時期を確認し、販売の継続や流通在庫の消尽とは分けて扱います。</td></tr>
<tr id="manufacturing-sales"><th scope="row">製造販売中止</th><td>メーカーの製造販売終了に関する案内です。案内日、終了予定、実施済みの情報、在庫消尽時期を原文で確認します。この表現だけで承認整理や薬価削除済みまで判断しません。</td></tr>
<tr id="sales"><th scope="row">販売中止</th><td>販売終了の案内です。予定か実施済みか、対象が製品全体・特定規格・特定包装のどれかを確認します。販売移管や承継の案内は販売中止と分けて読みます。</td></tr>
<tr id="packaging"><th scope="row">一部包装中止</th><td>案内で指定された包装の終了です。他の包装・規格まで終了したり、同成分の医薬品がすべて中止になったりしたと解釈しません。</td></tr>
<tr id="stopped"><th scope="row">供給停止</th><td>厚生労働省の「出荷対応」⑤の区分です。この区分だけで製造・販売の終了や薬価削除済みとは判断できません。再開見込みも個別の記載を確認します。</td></tr>
<tr id="delisting"><th scope="row">薬価削除予定</th><td>厚生労働省の「出荷量」Dの区分です。薬価削除の承認を得て削除に向け対応している状態で、削除済みや削除日を示すものではありません。</td></tr>
<tr id="transition"><th scope="row">経過措置期限</th><td>薬価基準資料に記載される、経過措置として保険診療に用いることができる期限です。製品の使用期限、メーカーの最終出荷時期、流通在庫の消尽時期とは別です。</td></tr>
</tbody></table>
<p class="source">供給停止・薬価削除予定の区分：<a href="{MHLW_SUPPLY_GUIDANCE_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省「医療用医薬品供給状況報告」の用語説明</a>。経過措置による使用期限：<a href="{MHLW_PRICE_LIST_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">薬価基準収載品目リストの凡例</a>。</p>
<p class="source">メーカー案内の読み分けの例：<a href="https://medical.kyowakirin.co.jp/druginfo/drgdiscon/index.html" target="_blank" rel="noopener" data-dsn-event="official-source-open">協和キリンの販売中止品（予定）一覧</a>は、一部包装中止・販売移管・製造販売承認の承継を区別しています。<a href="https://www.med.kyorin-rmd.com/news/pdf/2024/250324chushi.pdf" target="_blank" rel="noopener" data-dsn-event="official-source-open">キョーリンリメディオの製造販売中止案内（2025年3月更新）</a>では、流通在庫切れの予想と経過措置の見込みが別に記載されています。過去の案内例は、現在の供給状況の根拠として用いません。</p>
</section>
<section class="intent"><h2>1. 商品名・メーカー・規格・包装を特定する</h2>
<p>商品名だけでなく、メーカー、含量、剤形、YJコードを確認します。一部包装の案内では、PTP100錠などの包装と商品コードも原文で照合します。成分名やブランド名が同じという理由で、別規格や他社品まで中止扱いにしません。</p>
</section>
<section class="intent"><h2>2. メーカーの案内日と終了時期を分けて読む</h2>
<p>案内の公開日・更新日、対象範囲、終了予定日、在庫消尽見込み、実施済みの記載をそれぞれ確認します。「在庫がなくなり次第」「予定」「未定」はその条件のまま読み、具体的な終了日や製造終了実績を推測で補いません。案内が更新されていないか、メーカー公式の製品情報・お知らせ一覧も確認してください。</p>
<p>供給ナビの一覧は確認先を探す入口です。メーカー補足の掲載がない場合も、販売・製造が継続している証明にはなりません。原文を取得できない場合は、その内容は未確認として扱います。</p>
</section>
<section class="intent"><h2>3. 現在の供給区分を別に確認する</h2>
<p>販売中止の案内があっても、在庫が残っている間の出荷対応は通常出荷や限定出荷の場合があります。厚生労働省の「出荷対応」「出荷量」、公表行の更新日、メーカーの案内を別々に確認します。供給停止を製造中止に、薬価削除予定を薬価削除済みに置き換えません。</p>
<p class="source">併記の例：<a href="https://med.sawai.co.jp/pdf/announce/announce20.pdf" target="_blank" rel="noopener" data-dsn-event="official-source-open">沢井製薬の製品供給状況一覧</a>では、出荷量・出荷対応と販売中止などの注記を別に記載しています。対象品目については最新のメーカー案内を確認してください。</p>
<div class="official-links"><a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムで現在の供給区分を確認</a></div>
</section>
<section class="intent"><h2>4. 薬価基準の適用日と経過措置期限を確認する</h2>
<p>薬価削除予定の表示だけから、削除日や保険診療上の期限を決めません。厚生労働省の薬価基準収載品目リストと告示を、適用日・商品名・コードまで照合し、該当する経過措置による使用期限を確認します。期限の記載がない場合は、未確認としてメーカーや公式窓口に確認してください。</p>
<p>現在の供給データに品目がないことだけでも、薬価削除済みや製造・販売終了済みとは断定できません。メーカー案内と薬価資料のどちらを確認したか、資料の適用日と確認日を残します。</p>
<div class="official-links"><a href="{MHLW_PRICE_LIST_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の薬価基準収載品目リスト・経過措置の凡例を確認</a></div>
<p class="note">リンク先の薬価資料は更新されます。確認する際は、ページに記載された適用日と、対象品目の経過措置による使用期限をそれぞれ確認してください。</p>
</section>
<section class="intent"><h2>5. 入手可否や薬の変更は別に確認する</h2>
<p>公表区分や終了予定は、各施設の実在庫や入荷時期を示すものではありません。対象包装の実際の入手可否は卸・メーカーに確認してください。</p>
<p class="safety">同成分の別製品が掲載されていても、代替薬の推薦ではありません。薬の中止・変更は、適応、用量、剤形、患者の状態などを確認し、医師・薬剤師等の専門職が判断してください。</p>
</section>
<section class="intent"><h2>品目別に現在区分と理由を確認する</h2>
<p>販売中止を調べる場合も、まず正式名・メーカー・規格を特定します。各ページでは厚生労働省の公表区分・理由と、収録できたメーカー原文・公表年月日・確認日を分けて表示しています。メーカー原文で確認できない終了理由は推測しません。</p>
<ul>
<li><a href="../items/2242001B2335.html">コデインリン酸塩散１％「フソー」の公表区分とメーカー案内</a></li>
<li><a href="../items/3339950R1142.html">ヘパリン類似物質外用泡状スプレー０．３％「ＰＰ」の公表区分と確認上の限界</a></li>
<li><a href="../items/2649805M1026.html">ユベラ軟膏の公表区分と理由</a></li>
<li><a href="../items/1172014F3070.html#productVariantsTitle">レボトミンの規格別供給状況</a></li>
</ul></section>
<p><a href="{WATCH_GUIDE_SLUG}.html">採用薬の供給状況をCSVでまとめて確認する方法</a></p>
<p class="note">本ガイドは情報源の使い分けを説明する非公式の確認ガイドです。個別品目の製造・販売終了実績、薬価削除済み、代替の適否を認定するものではありません。</p>
</main><footer>編集確認日：{DISCONTINUATION_GUIDE_UPDATED_AT}｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../">トップ</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>'''


def watch_guide_page() -> str:
    """採用品目CSVでの一括監視の使い方。Web版の実装（index.html）の文言・仕様に合わせる。"""
    canonical = f"{SITE_ROOT}guides/{WATCH_GUIDE_SLUG}.html"
    title = "採用薬の供給状況をまとめて確認する方法（CSVで一括監視）｜医薬品供給ナビ"
    description = ("薬局・病院の採用品目をCSVで読み込み、限定出荷・供給停止への変化を毎日まとめて確認する方法。"
                   "登録不要・無料で、ファイルは端末内だけで照合します。")
    article = {
        "@type": "Article", "headline": title, "description": description,
        "datePublished": WATCH_GUIDE_PUBLISHED_AT, "dateModified": WATCH_GUIDE_UPDATED_AT,
        "inLanguage": "ja", "mainEntityOfPage": canonical,
        "author": {"@type": "Organization", "name": "医薬品供給ナビ運営者"},
        "publisher": {"@type": "Organization", "name": "医薬品供給ナビ"},
    }
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "採用薬の一括監視ガイド", "item": canonical},
    ]}
    return f'''<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, "article", [article, breadcrumb])}<style>{STYLE}{CATEGORY_STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb"><a href="../">トップ</a> › 採用薬の一括監視ガイド</nav><main>
<article class="hero"><p class="eyebrow">HOW TO USE</p><h1>採用薬の供給状況をまとめて確認する方法</h1>
<p class="lede">採用品目をCSVで一度読み込めば、次回からは限定出荷・供給停止への変化を「監視」画面でまとめて確認できます。登録不要・無料です。</p>
<ul class="points"><li>CSVは端末内だけで照合し、外部へ送信しません</li><li>監視リストはこのブラウザ内に保存されます（アカウントは不要）</li><li>変化は厚生労働省公表データの日次の差分です</li></ul>
{share_control("このガイドを共有")}</article>
<section class="intent"><h2>1. 採用品目のCSVを用意する</h2>
<p>「商品名」「YJコード」「JANコード」のうち、少なくとも1列を入れて、UTF-8形式で保存します。同じ名前の薬が複数ある場合は、YJコードか販売包装のJANコードを添えてください。</p>
<table class="cat-table"><thead><tr><th scope="col">列の見出しの例</th><th scope="col">入力する内容</th></tr></thead>
<tbody><tr><td>商品名・品名・医薬品名・製品名</td><td>規格や屋号を含む販売名</td></tr><tr><td>YJコード</td><td>品目を識別するコード</td></tr><tr><td>JANコード</td><td>販売包装の13桁の番号</td></tr></tbody></table>
<p>「薬価基準収載医薬品コード」だけでは品目を特定できません。包装を照合するときは「包装」と「JANコード」を同じ行に入れます。監視の単位は品目です。</p>
<p class="note">1ファイル5MB・見出しを除いて10,000行までです。患者さんの情報など、照合に使わない列は事前に取り除いてください。</p></section>
<section class="intent"><h2>2. Web版の「監視」でCSVを読み込む</h2>
<p><a href="../#watchDashboard" data-dsn-event="search-cta-open">Web版の監視リスト</a>を開き、「リストを管理」の「CSVから追加・復元」でファイルを選びます。すべて一致すれば、そのまま登録されます。</p>
<p>商品名とコードが違う薬を示す場合などは、「保留した行と理由を見る」で行番号と原因を確認できます。確認画面では一致した品目だけを追加するか、「取り消す」を押してCSVを直してください。YJコードだけのリストに未収録のコードが混じっている場合は、一致分が自動で登録されます。</p></section>
<section class="intent"><h2>3. 登録した薬の供給状況を確認する</h2>
<p>「監視」を開くと、登録した薬の名前と規格、現在の供給区分が並びます。未確認の変更がある薬は先頭に表示されます。品目名を押すと詳細が開きます。</p>
<p>供給区分が変わった薬には「通常出荷 → 限定出荷」のように前後の区分が表示されます。変更を読み終えたら「確認済みにする」を押してください。</p>
<p class="safety">ここでの変更は厚生労働省が公表した供給区分の変化です。実在庫や入手可否を示すものではありません。代替の検討は、適応・用量・剤形などを確認し、医師・薬剤師が判断してください。</p></section>
<section class="intent"><h2>4. 院内・薬局内で共有する</h2>
<p>「変更を共有」または「文章をコピー」で、未確認の変更を最大30品目まで共有できます。前回の確認後に同じ薬の供給区分が何度か変わった場合は、途中の変更も共有文に入ります。</p></section>
<section class="intent"><h2>5. 監視リストを保存・別の端末へ移す</h2>
<p>「リストを管理」の「監視リストをCSV保存」で、YJコード・商品名・メーカー・供給状況・更新日をCSVに保存できます。ブラウザのデータを消すと監視リストも消えるため、定期的な保存をおすすめします。保存したCSVは、別の端末やブラウザで「CSVから追加・復元」に読み込めば元に戻せます。</p>
<p>スマートフォンでは「ホーム画面に追加」で、アプリのように開けます（対応するブラウザの場合）。</p></section>
<div class="cta"><strong>採用品目の監視を始める</strong><p>CSVがなくても、検索結果の★から1品目ずつ追加できます。</p><a href="../#watchDashboard" data-dsn-event="search-cta-open">Web版の監視画面を開く</a></div>
<p class="note">本ガイドはWeb版の使い方の説明で、処方・調剤・代替選定その他の医療上の判断を行うものではありません。</p>
</main><footer>最終更新：{WATCH_GUIDE_UPDATED_AT}｜<a href="{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>'''


PRICE_LIST_STYLE = """
.price-list .intent{margin-top:14px;padding:16px}.price-list h3{margin:0 0 4px}
.price-list p{margin:4px 0 10px;overflow-wrap:anywhere}
.price-list .cat-table{table-layout:fixed}.price-list .cat-table th,.price-list .cat-table td{padding:7px 6px;overflow-wrap:anywhere}
.price-list .cat-table th:nth-child(2){width:25%}.price-list .cat-table th:last-child{width:27%}
.price-list .cat-table .num{white-space:normal;font-variant-numeric:tabular-nums}
"""


def topic_price_list_html(products: list[dict]) -> str:
    cards = []
    for product in products:
        rows = "".join(
            f'<tr><th scope="row">{esc(row["name"])}</th><td>{esc(row["unit"])}</td>'
            f'<td class="num">{esc(row["price"])}円</td></tr>'
            for row in product["items"]
        )
        cards.append(f'<section class="intent"><h3>{esc(product["label"])}</h3>'
                     f'<p class="meta">成分名　{esc(product["ingredient"])}</p>'
                     f'<p>効能・効果の概要　{esc(product["indication"])}</p>'
                     f'<table class="cat-table" aria-label="{esc(product["label"])}の収載薬価">'
                     '<thead><tr><th scope="col">販売名</th><th scope="col">規格単位</th>'
                     '<th scope="col" class="num">薬価</th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></section>')
    return '<section class="price-list"><h2>製品別の規格・薬価</h2>' + "".join(cards) + '</section>'


NEW_LISTING_STYLE = """
.new-listing-jump{display:inline-flex;align-items:center;min-height:44px;font-weight:800;margin:5px 0 12px}
#newListingsTitle{scroll-margin-top:20px}
.listing-controls{display:flex;gap:12px;flex-wrap:wrap;align-items:end;margin:18px 0}
.listing-controls[hidden],.new-listings [hidden]{display:none}
.listing-controls label{display:grid;gap:4px;font-weight:700}
.listing-controls label:first-child{flex:1 1 16rem;min-width:0}
.listing-controls :is(input,select){min-height:44px;width:100%;padding:8px 12px;color:inherit;
  font:inherit;background:var(--card,#fff);border:1px solid #7791b6;border-radius:10px;box-sizing:border-box}
.new-listings h3{overflow-wrap:anywhere}
.new-listings .listing-card{margin:12px 0;padding:clamp(12px,3vw,20px)}
.listing-meta{display:block;margin-top:4px;font-size:.82rem;font-weight:500}
.listing-type{font-size:.8rem;margin-bottom:3px}
.new-listings .cat-table th:first-child{width:51%}
.new-listings .cat-table th:last-child{width:24%}
.new-listings .cat-table th,.new-listings .cat-table td{vertical-align:top}
"""


def topic_new_listings_html(rows: list[dict]) -> str:
    classifications = {
        "generic": "", "generic-star": "★ 後発医薬品",
        "originator": "先発医薬品（後発品なし）", "unspecified": "後発品区分の記載なし",
    }
    by_ingredient = {}
    for row in rows:
        by_ingredient.setdefault((row["category"], row["ingredient"]), []).append(row)
    groups = sorted(by_ingredient.items(), key=lambda entry: (
        -sum(row["classification"].startswith("generic") for row in entry[1]), entry[0]))
    cards = []
    for (category, ingredient), items in groups:
        rows_html = []
        for row in items:
            label = classifications[row["classification"]]
            marker = f'<small class="listing-meta">{esc(label)}</small>' if label else ""
            generic = str(row["classification"].startswith("generic")).lower()
            rows_html.append(
                f'<tr data-generic="{generic}"><th scope="row">{esc(row["name"])}'
                f'<small class="listing-meta">{esc(row["maker"])}</small>{marker}</th>'
                f'<td>{esc(row["unit"])}</td><td class="num">{esc(row["price"])}円</td></tr>'
            )
        cards.append(
            f'<section class="intent listing-card"><p class="listing-type">{esc(category)}</p>'
            f'<h3>{esc(ingredient)}</h3>'
            f'<table class="cat-table" aria-label="{esc(ingredient)}の収載薬価"><thead><tr>'
            '<th scope="col">販売名・メーカー</th><th scope="col">規格</th>'
            '<th scope="col" class="num">薬価</th></tr></thead>'
            f'<tbody>{"".join(rows_html)}</tbody></table></section>'
        )
    generics = sum(row["classification"].startswith("generic") for row in rows)
    return (
        '<section class="price-list new-listings" aria-labelledby="newListingsTitle">'
        '<h2 id="newListingsTitle">成分別の収載品目</h2>'
        '<div class="listing-controls" id="listingControls" hidden>'
        '<label>収載品目を検索<input id="listingSearch" type="search" placeholder="成分名・品目名・メーカー名"></label>'
        f'<label>表示範囲<select id="listingScope"><option value="generic">後発医薬品 {generics}品目</option>'
        f'<option value="all">全{len(rows)}品目</option></select></label></div>'
        '<p id="listingCount" role="status" aria-live="polite"></p>'
        f'{"".join(cards)}</section><script src="new-listings.js" defer></script>'
    )


TOPIC_SECTION_STYLE = """
.topic-section{margin-top:24px}.topic-section h2{margin-top:0}
.topic-section table{width:100%;table-layout:fixed;border-collapse:collapse;margin:16px 0;font-size:14px}
.topic-section caption{text-align:left;font-weight:700;margin-bottom:8px}
.topic-section th,.topic-section td{padding:12px 10px;border:1px solid var(--line);text-align:left;vertical-align:top;overflow-wrap:anywhere}
.topic-section th{font-weight:700}.topic-section thead{background:rgba(79,128,244,.08)}
.topic-section p{overflow-wrap:anywhere}
"""


def topic_sections_html(sections: list[dict]) -> str:
    """Render plain editorial text and a small accessible table; never accept raw HTML."""
    output = []
    for section in sections:
        paragraphs = "".join(f"<p>{esc(text)}</p>" for text in section.get("paragraphs", []))
        table = section.get("table")
        table_html = ""
        if table:
            headers = "".join(f'<th scope="col">{esc(text)}</th>' for text in table["headers"])
            rows = []
            for row in table["rows"]:
                cells = f'<th scope="row">{esc(row[0])}</th>'
                cells += "".join(f"<td>{esc(text)}</td>" for text in row[1:])
                rows.append(f"<tr>{cells}</tr>")
            table_html = (f'<table><caption>{esc(table["caption"])}</caption>'
                          f'<thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table>')
        after = "".join(f"<p>{esc(text)}</p>" for text in section.get("after", []))
        output.append(f'<section class="intent topic-section"><h2>{esc(section["heading"])}</h2>'
                      f'{paragraphs}{table_html}{after}</section>')
    return "".join(output)


def topic_page(topic: dict, related: list[dict[str, str]], generated_keys: set[str],
               lifecycle: dict[str, dict], updated_at: str,
               targets: list[dict[str, str]] | None = None,
               dataset_date: str = "", version_metadata=None) -> str:
    slug = topic["slug"]
    canonical = f"{SITE_ROOT}topics/{slug}.html"
    title = f"{topic['title']}｜医薬品供給ナビ"
    description = str(topic["lede"])
    published = normalize_date(topic["date"])
    article = {"@type": "Article", "headline": topic["title"], "description": description,
               "datePublished": published, "dateModified": normalize_date(topic.get("updated_at") or updated_at) or published,
               "mainEntityOfPage": canonical,
               "author": {"@type": "Organization", "name": "医薬品供給ナビ運営者"},
               "publisher": {"@type": "Organization", "name": "医薬品供給ナビ"}}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "話題のニュース", "item": SITE_ROOT + "topics/index.html"},
        {"@type": "ListItem", "position": 3, "name": topic["title"], "item": canonical}]}
    points = "".join(f"<li>{esc(point)}</li>" for point in topic.get("points") or [])
    source = topic["source"]
    publisher_sources = topic.get("publisher_http_sources")
    publisher_links = ""
    if isinstance(publisher_sources, list):
        publisher_links = "".join(
            f'<li><a href="{esc(item["url"])}" target="_blank" rel="noopener noreferrer" '
            f'data-dsn-event="official-source-open">{esc(item["name"])}</a></li>'
            for item in publisher_sources if valid_topic_publisher_http_source(slug, item)
        )
    publisher_html = (f'<section><h2>メーカーの原文</h2><ul>{publisher_links}</ul></section>\n'
                      if publisher_links else "")
    source_label = "参照" if publisher_links else "出典"
    notes = "".join(f'<p>{esc(note)}</p>' for note in topic.get("notes") or [])
    extra_sources = "".join(
        f'<p class="source">出典：<a href="{esc(item["url"])}" target="_blank" '
        f'rel="noopener" data-dsn-event="official-source-open">{esc(item["name"])}</a></p>'
        for item in topic.get("sources") or []
    )
    source_details = (f'<details><summary>出典を確認</summary>{extra_sources}</details>'
                      if extra_sources else "")
    sections = topic.get("sections") or []
    sections_html = topic_sections_html(sections)
    price_list = topic.get("price_list")
    new_listings = topic.get("new_listings")
    price_style = CATEGORY_STYLE + PRICE_LIST_STYLE if price_list or new_listings else ""
    prices_html = "\n" + topic_price_list_html(price_list) if price_list else ""
    notes_heading = ("出典と確認事項" if sections else
                     "保険適用と効能・効果の確認" if price_list else "変更前の確認事項")
    if new_listings:
        price_style += NEW_LISTING_STYLE
        prices_html = "\n" + topic_new_listings_html(new_listings)
        notes_heading = "薬価と後発品区分について"
    supplement = (f'<section class="intent"><h2>{notes_heading}</h2>'
                  f'{notes}{source_details}</section>') if notes or extra_sources else ""
    related_html = ""
    # 記事の対象品目（例: 供給制限を受けた製品）と、代替候補などの関連品目を分けて示す。
    # 対象品目を「関連品目」に混ぜると、製品自体が自分の関連品として見えてしまうため。
    targets = targets or []
    target_keys = {item_key(row) for row in targets}
    listing_jump = ('<a class="new-listing-jump" href="#newListingsTitle">収載品目の一覧へ ↓</a>'
                    if new_listings else "")
    product_link = ('<p class="source"><a href="../products/kenacort-a-injection.html#productItems" '
                    'data-dsn-event="related-item-open">ケナコルト40mg・50mgの供給状況を比較する</a></p>'
                    if slug == KENACORT_TOPIC_SLUG and KENACORT_KEYS.issubset(target_keys) else "")
    related = [row for row in related if item_key(row) not in target_keys]
    if targets or related:
        related_html += ('<section aria-label="供給情報の基準日">'
                         + dataset_dates_html(dataset_date, version_metadata)
                         + '<p class="note">以下はHTML生成時の公表区分です。現在の状況・包装別の在庫は各品目ページや原典で確認してください。本文は記事掲載時の案内です。</p></section>')
    if targets:
        related_html += (f'<h2>対象品目の現在の供給状況（{len(targets)}品目）</h2>'
                         '<p class="note">厚生労働省公表データの現在区分です。ニュース本文の将来予定とは別にご確認ください。</p>'
                         f'<div class="products">{product_rows_html(targets, generated_keys, lifecycle)}</div>')
    if related:
        label = str(topic.get("related_label") or "関連品目").strip()
        note = ('厚生労働省公表データの現在区分です。代替の可否や優先順位を示すものではありません。'
                if targets else '厚生労働省公表データの現在区分です。ニュース本文の将来予定とは別にご確認ください。')
        related_html += (f'<h2>{esc(label)}の現在の供給状況（{len(related)}品目）</h2>'
                         f'<p class="note">{note}</p>'
                         f'<div class="products">{product_rows_html(related, generated_keys, lifecycle)}</div>')
    section_style = TOPIC_SECTION_STYLE if sections else ""
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'article', [article, breadcrumb])}<style>{STYLE}{price_style}{section_style}</style><link rel="stylesheet" href="../top-navigation.css"></head><body>
<div class="wrap"><header class="site site-with-top"><a href="../">💊 医薬品供給ナビ</a><a class="top-link" href="../#top">トップへ</a></header>
<nav class="crumb"><a href="../">トップ</a> › <a href="index.html">話題のニュース</a> › {esc(topic['tag'])}</nav><main>
<article class="hero"><p class="eyebrow">{esc(topic['tag'])}｜{esc(topic['date'])}</p><h1>{esc(topic['title'])}</h1>
<p class="lede">{esc(topic['lede'])}</p>{listing_jump}{product_link}{f'<ul class="points">{points}</ul>' if points else ''}
{publisher_html}<p class="source">{source_label}：<a href="{esc(source['url'])}" target="_blank" rel="noopener" data-dsn-event="official-source-open">{esc(source['name'])}</a></p>
{share_control("この記事を共有")}</article>{sections_html}{prices_html}
{supplement}
{related_html}
<div class="cta"><strong>最新の供給状況を検索</strong><p>医薬品名・メーカー名・YJコードから、厚生労働省公表データを確認できます。</p><a href="../" data-dsn-event="topic-to-search">Web版で検索する</a></div>
</main><footer><p>ニュースは一次情報または信頼できる報道をもとに編集しています。必ず出典原文をご確認ください。</p><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


def item_scope_html(key, notice, target):
    """日付が異なる品目単位の資料と、旧案内の対象包装を分けて示す。"""
    labels = []
    source = None
    for field in ("packages", "reference_packages"):
        for box in target.get(field, []):
            if not isinstance(box, dict):
                continue
            code = (box.get("unified_product_code") or "").replace("-", "")
            label = box.get("package", "")
            scope = item_context(key, notice, code, label, field == "reference_packages")
            if scope:
                labels.append(label)
                source = scope
    if not source:
        return ""
    return (f'<p class="sc-past"><strong>{esc("・".join(labels))}<br>現在の出荷状況は未確認です。</strong><br>'
            f'品目全体（{esc(source["issuer"])}・{esc(notice_date_label(source["date"]))}版）<br>'
            f'{esc(source["finding"])}<br>'
            f'<a href="{esc(source["url"])}" data-dsn-event="official-source-open">{esc(source["link"])}</a></p>')


def product_package_snapshot(rows, notice_index, bulletins, generated_keys, *,
                             include_details=False, show_notice_details=False,
                             link_comparison=False, show_package_notes=False, lead_evidence=False,
                             comparison_evidence=None) -> tuple[str, set[str]]:
    """品目に一致する最新の包装別案内を、厚労省区分と区別して掲載する。"""
    groups = {}
    package_keys = set()
    if link_comparison:
        rows = sorted(rows, key=lambda row: item_key(row) not in HILNAMIN_TABLETS)
    for row in rows:
        key = item_key(row)
        matches = matching_manufacturer_notices(row, notice_index.get(key, ()), bulletins)
        # 移管の補足は別欄に載せ、移管前の包装に対する出荷案内も残す。
        matches = [match for match in matches
                   if not package_reference_only(match["target"])
                   and not (match["notice"].get("event_type") == "supply"
                            and match["target"]["scope"] == "product"
                            and not match["target"].get("packages"))]
        if not matches:
            continue
        latest = max(m["notice"]["announced_at"] for m in matches)
        current = [m for m in matches if latest.startswith(m["notice"]["announced_at"])]
        if len(current) != 1:
            continue
        sales = (strengths.sales_history(current[0], matches, bulletins)
                 if comparison_evidence is not None else None)
        if include_details and sales is None:
            # 同じ規格に別々の販売中止案内があるときも、包装が重ならなければ併記する。
            earlier_ends = [m for m in matches if m["notice"].get("event_type") == "discontinued"
                            and m["notice"]["announced_at"] < latest]
            if len(earlier_ends) == 1:
                end = earlier_ends[0]
                names = {norm(name) for name in notice_package_names(end["target"])}
                later = [m["target"] for m in matches
                         if m["notice"]["announced_at"] >= end["notice"]["announced_at"] and m is not end]
                if names and all(t["scope"] in {"package", "seller_route_and_package"}
                                 and names.isdisjoint(norm(name) for name in notice_package_names(t))
                                 for t in later):
                    current.append(end)
        for match in current:
            notice, target = match["notice"], match["target"]
            discontinuation = link_comparison and notice.get("event_type") == "discontinued"
            if (match["source_changed"] or manufacturer_notice_needs_review(notice, bulletins)
                    or not (target["scope"] in {"package", "seller_route_and_package"}
                            or (discontinuation and target["scope"] == "product"))):
                continue
            seller = target["seller"] if target["scope"] == "seller_route_and_package" else ""
            if seller and not maker_tokens(seller).issubset(maker_tokens(row.get("販売メーカー"))):
                continue
            partial_end = is_mixed_sawai_notice(match)
            if partial_end and not is_sawai_partial_end(match):
                # 販売継続の包装を一律に中止扱いしない。資料の変更時は要再照合。
                continue
            package_rows = []
            for package in target["packages"]:
                supply = package.get("supply") if isinstance(package, dict) else None
                if not valid_package_supply(supply):
                    continue
                if partial_end:
                    detail = ("販売中止（在庫消尽済み）" if package["package"] == "PTP140錠"
                              else "販売継続（2023年5月の案内時点）")
                    package_rows.append((f'{esc(package["package"])}：{detail}', ""))
                    continue
                status_text = supply.get("status_text") or ("販売中止案内の対象" if discontinuation else "")
                if not status_text:
                    continue
                details = [f'{esc(package["package"])}：{esc(status_text)}']
                if show_notice_details and package.get("unified_product_code"):
                    details.append(f'統一商品コード {esc(package["unified_product_code"])}')
                if include_details or link_comparison:
                    details.extend(f'{PACKAGE_PLAN_LABELS[plan["event"]]} {esc(plan["timing"].removesuffix("予定"))}'
                                   for plan in supply["plans"])
                note = supply.get("note", "") if show_package_notes else ""
                package_rows.append(("<br>".join(details), note))
            if not package_rows:
                continue
            if partial_end:
                for ref in target.get("reference_packages", []):
                    package_rows.append((f'{esc(ref["package"])}：販売継続（2023年5月の案内時点）', ""))
            if comparison_evidence is not None:
                # メタ情報と一覧も、実際に掲載できる包装の資料だけを使用。
                comparison_evidence.setdefault(key, match)
            notes = {note for _, note in package_rows}
            common_note = package_rows[0][1] if len(package_rows) > 1 and len(notes) == 1 else ""
            packages = []
            for details, note in package_rows:
                suffix = f'<br>{esc(note)}' if note and not common_note else ""
                packages.append(f'<li>{details}{suffix}</li>')
            note_html = f'<p class="note">{esc(common_note)}</p>' if common_note else ""
            href = esc(row_link(row, generated_keys))
            name = esc(row["商品名"])
            anchor = ""
            back_link = ""
            if include_details or link_comparison:
                if key not in package_keys:
                    package_keys.add(key)
                    anchor = f' id="packages-{esc(key)}" tabindex="-1"'
                back_link = (f'<a class="packages-back" href="#comparison-{esc(key)}" '
                             f'aria-label="{name}の比較カードに戻る">比較に戻る</a>')
            # 同じ出荷状況一覧の中にも、剤形ごとに対象や案内内容の異なる記録がある。
            record_id = (notice.get("id") or notice.get("title") or notice.get("event_type")) if link_comparison else None
            group = (notice["url"], notice["maker"], notice["announced_at"], seller, record_id)
            entries = groups.setdefault(group, (notice, []))[1]
            context = ""
            if comparison_evidence is not None:
                name = esc(unicodedata.normalize("NFKC", row["商品名"]))
                day = esc(notice_date_label(notice["announced_at"]))
                link_text = "原文を見る"
                if notice.get("id") == TOWA_STRENGTH_LIST:
                    link_text = "出荷一覧（Excel・随時更新）"
                    if target.get("summary"):
                        note_html += f'<p class="note">{esc(target["summary"])}</p>'
                scope_html = item_scope_html(key, notice, target)
                if target.get("reference_packages") and not partial_end and not scope_html:
                    note_html += '<p class="note">この中止案内から、ほかの包装の現在の出荷状況は判断できません。</p>'
                context = (scope_html + f'<p class="sc-context">{esc(seller or notice["maker"])}・{day}の案内時点　'
                           f'<a href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
                           f'{link_text}</a></p>')
            listing = f'<ul>{"".join(packages)}</ul>'
            detail = listing + note_html if comparison_evidence is not None else note_html + listing
            entries.append(f'<h4{anchor}><a href="{href}" data-dsn-event="related-item-open">{name}</a></h4>'
                           f'{context}{detail}{sales or ""}{back_link}')
    if not groups:
        return "", package_keys
    sections = []
    for (url, maker, day, seller, _), (notice, entries) in groups.items():
        timing = notice.get("resumption")
        summary = notice.get("summary")
        reason = notice.get("reason") if include_details or show_notice_details else None
        seller_html = f'<p class="note">対象の販売元　{esc(seller)}</p>' if seller else ""
        summary_html = f'<p>{esc(summary)}</p>' if summary else ""
        index_url = notice.get("source_index_url") if seller or include_details else None
        origin = "学会の掲載ページを確認" if society_listing(notice) else "メーカーの掲載元を確認"
        index_html = (f'・<a href="{esc(index_url)}" data-dsn-event="official-source-open">{origin}</a>'
                      if index_url else "")
        reason_label = "販売中止の理由" if notice.get("event_type") == "discontinued" else "限定出荷の理由"
        if comparison_evidence is not None:
            reason_label = "メーカーの説明"
        reason_html = f'<p><strong>{reason_label}</strong>　{esc(reason)}</p>' if reason else ""
        timing_html = f'<p>案内時点の見通し　{esc(timing)}</p>' if timing else ""
        if show_notice_details:
            date_text = "。".join(f"{label} {notice_date_label(notice[key])}"
                                  for key, label in (("listed_at", "メーカー公式掲載日"), ("verified_at", "原文確認日"))
                                  if notice.get(key))
            dates_html = f'<p class="note">{esc(date_text)}</p>' if date_text else ""
            summary_html = dates_html + summary_html + reason_html
            reason_html = ""
        group_title = notice.get("title") if link_comparison else ""
        label = f'　{esc(group_title)}' if group_title else f'の{esc(seller or maker)}の案内'
        issuer = notice.get("source_issuer")
        if issuer:
            source_title = (f"{issuer}の供給一覧（随時更新）" if notice.get("source_kind") == "rolling-list"
                            else f"{issuer}の案内原文")
            source_link = (f'<a href="{esc(url)}" target="_blank" rel="noopener" '
                           f'aria-label="{esc(source_title)}（別タブで開く）" data-dsn-event="official-source-open">'
                           f'{esc(source_title)} <span aria-hidden="true">↗</span></a>')
        else:
            source_link = f'<a href="{esc(url)}" data-dsn-event="official-source-open">メーカーの掲載資料を確認</a>'
        source = f'<p>{source_link}{index_html}</p>'
        if lead_evidence:
            listed = (f'<p class="note">メーカー公式掲載日 {esc(notice_date_label(notice["listed_at"]))}</p>'
                      if notice.get("listed_at") else "")
            reason_at_top = (f'<p><strong>出荷調整の理由</strong>　{esc(reason)}</p>' if reason else "")
            sections.append(f'<h3>{esc(notice_date_label(day))}{label}</h3>{seller_html}{listed}{source}'
                            f'{reason_at_top}{summary_html}{"".join(entries)}{timing_html}')
        else:
            sections.append(f'<h3>{esc(notice_date_label(day))}{label}</h3>{seller_html}{source if issuer else ""}'
                            f'{summary_html}{"".join(entries)}{reason_html}{timing_html}{"" if issuer else source}')
    return ('<section class="intent" aria-labelledby="packageSnapshotTitle">'
            '<h2 id="packageSnapshotTitle">メーカー案内の包装別情報</h2>'
            '<p class="note">収録した各資料の日付時点の案内です。現在の受注可否や在庫は各品目の原典でご確認ください。</p>'
            + "".join(sections) + '</section>', package_keys)


def package_search_link(query: str, label: str = "包装別のJANを確認・コピー") -> str:
    href = "../#q=" + quote(query, safe="") + "&view=packages"
    return f'<a href="{esc(href)}" data-dsn-event="search-cta-open">{esc(label)}</a>'


def ingredient_navigation(product, matched, ingredient_slugs, product_links):
    """製品ページの掲載行と一致する公開成分ページだけに相互リンクを張る。"""
    slug = product["slug"]
    if not matched:
        return ""
    if slug == "kenacort-a-injection":
        # ケナコルトは販売名に注射部位を含み、製品一覧の短縮名では照合できない。
        if not all(item_key(row) in KENACORT_KEYS for row in matched):
            return ""
    elif not matching_product(product, matched):
        return ""
    names = {(row.get("一般名") or "").strip() for row in matched}
    if len(names) != 1:
        return ""
    name = names.pop()
    if not name or name not in ingredient_slugs:
        return ""
    # パリペリドンは専用の入口がある。カデュエットは1〜4番の総合ページにまとめる。
    if slug != "invega" and slug not in CADUET_STRENGTH_SLUGS:
        product_links.setdefault(name, []).append(product_link(product, matched))
    return navigation_html("ingredients", [(ingredient_slugs[name], f"一般名「{name}」の供給状況を見る")])


def pentasa_granule_link(product, rows, generated_keys, evidence, item_dir):
    """顆粒の品目ページで4包装の比較を公開できたときだけ、表の先頭から直接案内する。"""
    key = "2399009D2020"
    if (product["slug"] != "pentasa" or item_dir is None or key not in generated_keys
            or key not in evidence or len(evidence[key]["target"]["packages"]) != 4
            or not any(item_key(row) == key for row in strength_rows(product, rows))):
        return ""
    target = item_dir / f"{key}.html"
    if not target.is_file() or 'id="package-supply"' not in target.read_text(encoding="utf-8"):
        return ""
    return (f'<a href="../items/{key}.html#package-supply" data-dsn-event="related-item-open">'
            'ペンタサ顆粒94%の分包4種類を比較<span aria-hidden="true">　›</span></a>')


def strength_comparison_page(product, rows, generated_keys, lifecycle, source_date,
                             snapshot, evidence, ingredient_link, collection, breadcrumb, transitions, item_dir=None,
                             outlooks=None):
    """同一ブランドの剤形・規格を見比べ、同じYJだけを監視リストに保存する。"""
    title, description = strengths.comparison_metadata(product['label'], rows, evidence)
    if product["slug"] == "xofluza" and snapshot:
        description = ("ゾフルーザ錠20mgのPTP10錠は出荷一時停止予定、PTP2錠は出荷継続。"
                       "10mg錠と顆粒は対象外です。塩野義製薬の原文、厚労省の品目別の供給区分と出荷量を比較できます。")
    granules = pentasa_granule_link(product, rows, generated_keys, evidence, item_dir) if snapshot else ""
    if granules:
        description += "顆粒94%の分包4種類は、杏林製薬が示した出荷量の区分を比較できます。"
    # 原表基準日の繰り上がりだけで毎日改訂扱いにしない。
    reviewed = levotomin_history(product, rows)
    more = ""
    if reviewed:
        more = '<div class="sc-tools"><a href="#levotomin-500g">散・顆粒10％の500g包装について</a></div>'
    elif snapshot and product["slug"] in {"ludiomil", "pentasa"}:
        more = f'<div class="sc-tools">{granules}<a href="#packageSnapshotTitle">メーカーの包装別一覧を見る</a></div>'
    has_context = any(item_scope_html(key, m["notice"], m["target"]) for key, m in evidence.items())
    lastmod = max([comparison_edit_date(product["slug"]), "2026-12-22" if reviewed or has_context else ""] +
                  [transitions[item_key(row)][0] for row in rows if item_key(row) in transitions] +
                  [strengths.row_date(row) for row in rows] +
                  [normalize_date(m["notice"].get("content_updated_at")) for m in evidence.values()])
    # 原文の再確認中に直行リンクを外しても、比較ページの編集日は戻さない。
    if product["slug"] == "pentasa" and item_dir is not None:
        lastmod = max(lastmod, "2026-12-24")
    if outlooks and any(outlooks.values()):
        lastmod = max(lastmod, inquiry_item.EDITED)
    collection.update(name=title, description=description, dateModified=lastmod)
    head = common_head(title, description, collection["url"], 'website', [collection, breadcrumb])
    intro_style = (".sc-intro h1+p span{display:inline-block;max-width:100%;overflow-wrap:anywhere}"
                   if product["slug"] == "pentasa" else "")
    package_links, assets = {}, ""
    if product["slug"] in PACKAGE_COMPARISONS:
        package_links, snapshot, assets = strengths.comparison_packages(
            product, rows, evidence, snapshot if product["slug"] == "xofluza" else "", source_date)
        intro_style += strengths.PACKAGE_STYLE
        if product["slug"] == "xofluza":
            intro_style += xofluza_item.STOCK_STYLE
    # 厚労省は改版時に旧Excelを撤去するため、掲載元に誘導する。
    intro = strengths.comparison_intro(product, rows, source_date, MHLW_SUPPLY_GUIDANCE_URL)
    archived = strengths.archived_package_notices(product, rows, evidence)
    entries = []
    for row in rows:
        key = item_key(row)
        # 出荷量欄の「薬価削除予定」を二重表示しない。
        badges = lifecycle_badges({} if "薬価削除予定" in supply_metadata_values(row).get("出荷量状況", "")
                                  else row, lifecycle.get(key, {}), show_issuer=True)
        if outlook := (outlooks or {}).get(key):
            badges += f'<small>{outlook}</small>'
        entries.append(strengths.comparison_row(
            row, row_link(row, generated_keys), None if key in package_links else evidence.get(key), badges,
            transition=transitions.get(key),
            history_link=archived[key][0] if key in archived else package_links.get(key, "")))
    heading = "剤形・規格別の供給区分" if len(rows) > 1 else "品目の供給区分"
    jan_link = "" if package_links or "「" in product["label"] or product["slug"] == "erythrocin" else package_search_link(product["query"])
    status_links = "".join(f'<a href="../items/{kind}.html">{name}の品目一覧</a>'
                           for kind, name in (("limited", "限定出荷"), ("stopped", "供給停止"))
                           if any(strict_status(r.get("供給状況")) == kind for r in rows))
    body = f"""<!DOCTYPE html><html lang="ja"><head>
{head}{assets}{BOARD_ENTRY_STYLE}<style>{STYLE}{strengths.STYLE}{intro_style}</style></head><body>
<div class="wrap sc"><header class="site"><a href="../">医薬品供給ナビ</a><a href="index.html">注目製品一覧 <span aria-hidden="true">›</span></a></header>
<main>{intro}{more}
<section aria-labelledby="productItems">
<h2 id="productItems">{heading}</h2>
{WATCH_HINT}
{strengths.comparison_list(product['label'], rows, entries, package_search_link)}
<p class="sc-disclaimer">厚労省の区分は品目全体が対象です。通常出荷でも卸・薬局の在庫は別途ご確認ください。</p>
</section>
<div class="sc-tools">{jan_link}{ingredient_link}{share_control("比較を共有")}</div>
{BOARD_ENTRY.format(entry="product")}
{"".join(section for _, section in archived.values())}{strengths.package_references(product, rows, evidence)}{reviewed}
{snapshot}
<nav class="sc-tools" aria-label="ほかの品目を確認">{status_links}<a href="../categories/index.html">薬効分類別の供給状況</a><a href="{MHLW_SUPPLY_URL}" data-dsn-event="official-source-open">厚労省の公式システム</a></nav>
</main><footer><p>厚生労働省公表データとメーカー資料に基づく非公式情報です。</p>
<a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{WATCH_SCRIPT}{analytics_footer()}</body></html>"""
    return body, lastmod


def product_page(product: dict, rows: list[dict[str, str]], generated_keys: set[str],
                 lifecycle: dict[str, dict], *, package_brief=("", "", ""),
                 source_date="", package_snapshot="", package_keys=frozenset(),
                 mhlw_source=None, ingredient_link="", evidence=None, transitions=None, item_dir=None,
                 catalogue=None, documents=None) -> tuple[str, str]:
    slug, label = product["slug"], product["label"]
    if slug == "zictor-tape-75mg":
        label = unicodedata.normalize("NFKC", label)
        product = dict(product, label=label)
    canonical = f"{SITE_ROOT}products/{slug}.html"
    axis = comparison_axis(slug, rows)
    suffix = axis + "供給状況"
    title, description = product_seo_metadata(product, rows, suffix)
    lastmod = max((normalize_date(row.get("更新日")) for row in rows), default="")
    if ingredient_link or (slug not in SUPPLY_COMPARISONS and slug != "caduet" and axis != "メーカー別"):
        lastmod = max(lastmod, NAVIGATION_EDIT_DATE)
    hint, package_description, package_html = package_brief
    if package_html:
        title = f"{label}の出荷調整・供給状況｜{hint}｜医薬品供給ナビ"
        description = (f'{label}の厚労省公表区分は「{rows[0].get("供給状況") or "未確認"}」。'
                       '久光製薬の1枚包装・7枚包装の出荷状況と原文を確認できます。'
                       if slug == "zictor-tape-75mg" else package_description)
    if slug in SUPPLY_COMPARISONS or slug == "zictor-tape-75mg":
        lastmod = max(lastmod, source_date, PRIORITY_PRODUCT_EDIT_DATE)
    outlook_summary = ""
    if slug == "juvela-ointment" and len(rows) == 1 and item_key(rows[0]) == JUVELA_KEY:
        row = rows[0]
        status = row.get("供給状況") or "未確認"
        release = supply_metadata_values(row).get("解除・解消見込み")
        outlook = official_item_outlook(row, JUVELA_KEY, release, source_date, mhlw_source)
        if outlook:
            period, workbook = outlook
            action = "解除" if map_status(status) == "limited" else "解消"
            title = f"{label}の出荷調整・供給状況｜{action}見込みと包装別案内｜医薬品供給ナビ"
            description = (f'{label}の厚労省公表区分は「{status}」。'
                           f'品目全体の{action}見込みは{period}（{source_date}基準）。'
                           '包装別の情報はメーカー案内で確認できます。')
            outlook_summary = (f'<p class="product-outlook"><strong>{action}見込み（品目全体）　{esc(period)}</strong><br>'
                               f'<a href="{esc(workbook)}" data-dsn-event="official-source-open">厚労省原表（Excel）</a>'
                               '　包装ごとの再開時期はメーカー案内で確認できます。</p>')
    counts: dict[str, int] = {key: 0 for key in STATUS}
    for row in rows:
        counts[map_status(row.get("供給状況"))] += 1
    summary = "".join(f'<span class="chip" style="color:{STATUS[key][1]};background:{STATUS[key][2]}">{STATUS[key][0]} {count}</span>'
                      for key, count in counts.items() if count)
    item_list = {"@type": "ItemList", "name": label,
                 "numberOfItems": len(rows), "itemListElement": [
                     {"@type": "ListItem", "position": index,
                      "name": row.get("商品名"),
                      "url": absolute_product_row_url(
                          product_row_link(product, row, generated_keys))}
                     for index, row in enumerate(rows, 1)]}
    collection = {"@type": "CollectionPage", "name": title, "description": description,
                  "url": canonical, "mainEntity": item_list}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "注目製品", "item": SITE_ROOT + "products/index.html"},
        {"@type": "ListItem", "position": 3, "name": label, "item": canonical}]}
    outlooks = {item_key(row): inquiry_outlook(row, source_date, mhlw_source) for row in rows}
    if slug in STRENGTH_SLUGS:
        return strength_comparison_page(product, rows, generated_keys, lifecycle, source_date,
                                        package_snapshot, evidence or {}, ingredient_link, collection, breadcrumb,
                                        transitions or {}, item_dir, outlooks)
    query_link = "../#q=" + quote(product["query"], safe="")
    if slug == "caduet":
        lede = f"1〜4番の{len(rows)}品目を、規格ごとの現在の供給区分と更新日でまとめています。"
    elif axis:
        lede = f"{len(rows)}品目の供給区分と更新日を{axis}に比較できます。"
    else:
        lede = "厚生労働省が公表した供給区分と品目の更新日を確認できます。"
    if slug in SUPPLY_COMPARISONS:
        lede = f'{SUPPLY_COMPARISONS[slug][1]}を確認できます。'
        if source_date:
            lede += f' 厚労省の基準日 {esc(source_date)}。'
    items_heading = "<h2>該当品目</h2>"
    primary_link = (package_search_link(product["query"]) if slug in SUPPLY_COMPARISONS else
                    f'<a href="{esc(query_link)}" data-dsn-event="search-cta-open">この製品をWeb版で検索</a>')
    snapshot_before_items = ""
    if documents:
        section = f"{axis}の供給区分と包装別案内" if axis else "対象包装とメーカー案内"
        items_heading = f'<h2 id="productItems">{esc(section)}</h2>'
        jump = "対象包装・メーカー原文へ" if any('href="' in doc for doc in documents.values()) else "資料の確認状況へ"
        primary_link = f'<a href="#productItems">{jump}</a>' + package_search_link(product["query"])
    elif axis == "規格別" and slug != "caduet":
        items_heading = '<h2 id="productItems">規格別の品目</h2>'
        if slug == "kenacort-a-injection" and package_snapshot:
            title = f"{label}の出荷調整・供給状況｜40mg・50mgの規格別と出荷量｜医薬品供給ナビ"
            description = (f"{label}の40mg/1mLと50mg/5mLの厚労省公表区分を比較。"
                           "メーカーが公表した出荷量・限定出荷の理由・対象包装と原文も確認できます。")
            collection.update(name=title, description=description)
            primary_link = '<a href="#packageSnapshotTitle">メーカーの出荷案内・対象包装</a>' + primary_link
            package_snapshot += (f'<p class="source"><a href="../topics/{KENACORT_TOPIC_SLUG}.html" '
                                 'data-dsn-event="related-item-open">出荷量の変更を記事で確認</a></p>')
        primary_link = '<a href="#productItems">規格別の供給状況を見る</a>' + primary_link
    elif slug == "juvela-ointment" and len(rows) == 1:
        href = esc(product_row_link(product, rows[0], generated_keys))
        primary_link = f'<a href="{href}" data-dsn-event="related-item-open">ユベラ軟膏の品目詳細を見る</a>' + primary_link
        if package_snapshot:
            primary_link = '<a href="#packageSnapshotTitle">包装別の案内を見る</a>' + primary_link
            snapshot_before_items, package_snapshot = package_snapshot, ""
    limited_link = ("" if slug in SUPPLY_COMPARISONS
                    else '<a href="../items/limited.html">限定出荷の品目一覧</a>')
    # 包装の補足を見送った日も、確認先は品目詳細と厚労省原典のままにする。
    if (slug == "zictor-tape-75mg" and not package_html and len(rows) == 1
            and item_key(rows[0]) == "1147700S1028" and item_key(rows[0]) in generated_keys):
        href = esc(product_row_link(product, rows[0], generated_keys))
        primary_link = f'<a href="{href}" data-dsn-event="related-item-open">品目の詳細を見る</a>'
        items_heading += limited_link
        limited_link = ""
    public_source_url = MHLW_SUPPLY_URL
    summary = f'<div class="summary">{summary}</div>'
    if slug == "hilnamin":
        public_source_url = item_workbook_url(source_date, mhlw_source) or MHLW_SUPPLY_GUIDANCE_URL
        items_heading += f'<p>厚労省公表の品目別区分</p>{summary}'
        summary = ""
        if package_snapshot:
            lede = '共和薬品工業の包装別案内と、厚労省の品目別区分を確認できます。'
            if source_date:
                lede += f' 厚労省の基準日 {esc(source_date)}。'
            primary_link = '<a href="#packageSnapshotTitle">メーカーの包装別出荷状況を見る</a>' + primary_link
            snapshot_before_items, package_snapshot = package_snapshot, ""
    show_inquiry = bool(documents) or any(outlooks.values())
    if show_inquiry:
        lastmod = max(lastmod, inquiry_item.EDITED)
        if len(rows) == 1 and not package_html and (timing := outlooks.get(item_key(rows[0]))):
            if not outlook_summary:
                outlook_summary = f'<p class="inquiry-outlook">厚労省・品目全体　{timing}</p>'
            outlooks = {}
    hero_intro = f'''<p class="eyebrow">CURRENT SUPPLY STATUS</p><h1>{esc(label)}の{suffix}</h1>
<p class="lede">{lede}</p>{summary}{outlook_summary}
<nav class="product-entry" aria-label="この製品の供給情報を確認">
{primary_link}
<a href="{esc(public_source_url)}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚労省の原典で確認</a>
{limited_link}
</nav>'''
    extra_style = ""
    if slug == "juvela-ointment":
        extra_style = (
            '.product-outlook{margin:16px 0;padding:12px 14px;border:1px solid #c6d8f4;'
            'border-radius:12px;background:#f2f6ff;font-size:14px}'
            '.product-outlook strong{font-size:16px}'
            '.product-outlook a{display:inline-flex;align-items:center;min-height:44px}'
            '#packageSnapshotTitle{scroll-margin-block-start:16px}'
        )
    if slug == "hilnamin":
        links = "".join(
            f'<a href="#{"packages" if item_key(row) in package_keys else "comparison"}-{esc(item_key(row))}">'
            f'{esc(unicodedata.normalize("NFKC", row["商品名"]).removeprefix(label).replace("(", "").replace(")", ""))}</a>'
            for row in rows
        )
        hero_intro += f'<nav class="strength-links" aria-label="規格を選ぶ">{links}</nav>'
        extra_style = (
            '.strength-links{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}'
            '.strength-links a{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;'
            'border:1px solid var(--line);border-radius:10px;background:#fff;font-size:14px;font-weight:750}'
            '.packages-back{display:inline-flex;align-items:center;min-height:44px;font-size:13px;color:#244b9e}'
            '.product .packages-back{text-decoration:underline;text-underline-offset:3px}'
            '[id^="comparison-"],[id^="packages-"]{scroll-margin-block-start:16px}'
            '[id^="comparison-"]:target,[id^="packages-"]:target{outline:2px solid #2F63E8;outline-offset:3px}'
        )
    if show_inquiry:
        extra_style += INQUIRY_STYLE
        if documents:
            extra_style += ('.hero .eyebrow{display:none}.hero h1{font-size:clamp(21px,5.6vw,30px)}'
                            '.product-entry{gap:4px 14px}.hero .page-share{margin:10px 0 0}'
                            '#productItems{scroll-margin-top:14px}.hero .summary{margin:10px 0}')
            date_label = f"{source_date}基準" if source_date else "基準日未確認"
            items_heading += (f'<p class="lede">厚労省の区分・見込みは品目全体（{esc(date_label)}）です。'
                              'メーカー案内は各資料の日付時点の情報です。実際の出荷状況や在庫は取引先にご確認ください。</p>')
    items_section = ""
    controls = comparison_controls(rows, catalogue) if len(rows) > 1 else {}
    if controls:
        items_heading += WATCH_HINT
        extra_style += WATCH_STYLE
    if not package_html or len(rows) != 1 or is_delist(rows[0]) or lifecycle.get(item_key(rows[0])):
        cards = product_rows_html(rows, generated_keys, lifecycle, product, link_strengths=slug == "hilnamin",
                                  package_keys=package_keys, controls=controls,
                                  outlooks=outlooks, documents=documents)
        items_section = f'{items_heading}<div class="products">{cards}</div>'
    intent = product_intent_html(product, rows, generated_keys)
    if package_html:
        row = rows[0]
        status = esc(row.get("供給状況")) or "未確認"
        when = f"（{esc(source_date)}基準）" if source_date else ""
        href = esc(product_row_link(product, row, generated_keys))
        readable_name = unicodedata.normalize("NFKC", label)
        timing = outlooks.get(item_key(row))
        timing_html = f'<br>品目全体の{timing}' if timing else ""
        hero_intro = (f'<h1>{esc(readable_name)}<span class="phrase">の供給状況</span></h1>'
                      f'<p class="public-status"><strong>厚労省公表　{status}</strong>{when}{timing_html}</p>'
                      f'{package_html}<nav class="product-entry" aria-label="品目と原典">'
                      f'<a href="{href}" data-dsn-event="related-item-open">品目の詳細を見る</a>'
                      f'<a href="{MHLW_SUPPLY_URL}" data-dsn-event="official-source-open">厚労省の原典</a></nav>')
        extra_style = (
            ".hero .phrase{display:inline-block}.public-status{margin:10px 0 20px;color:#41361d}.public-status strong{display:block}"
            ".package-brief{padding:16px;background:#f2f6ff;border-radius:12px;overflow-wrap:anywhere}"
            ".package-brief h2{margin:0 0 8px}.package-brief dl{margin:12px 0}"
            ".package-brief dt{font-weight:700}.package-brief dd{margin:0 0 10px}"
            ".package-brief a{display:inline-flex;align-items:center;min-height:44px}"
            ".intent-details{margin:22px 0}.intent-details summary{padding:12px 0;font-weight:700;cursor:pointer}"
        )
        intent = f'<details class="intent-details"><summary>代替を検討するときの確認事項</summary>{intent}</details>'
    body = f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [collection, breadcrumb])}{BOARD_ENTRY_STYLE}<style>{STYLE}{PRODUCT_ENTRY_STYLE}{extra_style}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">注目製品</a> › {esc(label)}</nav><main>
<section class="hero">{hero_intro}
{share_control("この供給状況を共有")}</section>
{snapshot_before_items}{items_section}{ingredient_link}{package_snapshot}
{BOARD_ENTRY.format(entry="product")}
{intent}
<div class="cta"><strong>Web版で絞り込んで確認</strong><p>公表理由やメーカー案内を確認できます。同成分・同剤形の確認候補がある場合はあわせて表示します。</p><a href="{query_link}" data-dsn-event="search-cta-open">この製品を検索する</a></div>
</main><footer><p>厚生労働省公表データをもとにした非公式情報です。実際の流通状況は卸・メーカーにもご確認ください。</p><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{WATCH_SCRIPT if controls else ""}{analytics_footer()}</body></html>"""
    return body, lastmod


def teramuro_seller_picker(groups: dict[str, list[dict[str, str]]]) -> str:
    sellers = {}
    for strength, members in groups.items():
        for row in members:
            name = unicodedata.normalize("NFKC", row["商品名"])
            suffix = name.partition("「")[2].removesuffix("」")
            label = f"「{suffix}」" if suffix else "テラムロ配合錠"
            seller = (row.get("販売メーカー") or "").strip()
            status = strict_status(row.get("供給状況"))
            short_status = STATUS[status][0] if status else "公表区分未確認"
            accessible_label = esc(f"{label} {seller} {strength} {short_status}")
            link = (f'<a href="#comparison-{esc(item_key(row))}" aria-label="{accessible_label}">'
                    f'<strong>{strength}</strong> {short_status}</a>')
            sellers.setdefault((label, seller), []).append(link)
    if not sellers:
        return ""
    entries = "".join(
        f'<li><span><strong>{esc(label)}</strong> {esc(seller)}</span>'
        f'<div>{"".join(links)}</div></li>'
        for (label, seller), links in sellers.items()
    )
    return ('<details class="seller-picker"><summary>製品名・販売元で比較</summary>'
            f'<ul>{entries}</ul></details>')


def strength_hub_page(slug: str, rows: list[dict[str, str]], generated_keys: set[str],
                      source_date: str, *, package_snapshot="", package_keys=frozenset(),
                      mhlw_source=None, ingredient_link="") -> str:
    brand, strengths = STRENGTH_HUBS[slug]
    groups = {strength: [] for strength in strengths}
    grades = "|".join(norm(strength) for strength in strengths)
    selling_name = re.compile(rf"{re.escape(norm(brand))}\s*({grades})")
    for row in rows:
        name = row.get("商品名")
        if slug == "teramuro":
            strength = teramuro_strength(name)
        else:
            match = selling_name.fullmatch(norm(name))
            strength = match[1].upper() if match else ""
        if strength:
            groups[strength].append(row)
    grades_label = "・".join(strengths)
    heading = f"{brand}{grades_label}の出荷調整・供給状況"
    description = (f"{brand}{grades_label}の出荷調整を規格別に確認。厚生労働省の供給区分と、"
                   "各規格の品目ページで確認できるメーカー案内への入口を掲載しています。")
    if slug == "teramuro":
        description = "テラムロ配合錠AP・BPの出荷調整を販売元別に確認。厚生労働省の供給区分を比較し、各品目のメーカー案内に進めます。"
        if package_snapshot:
            description = "テラムロ配合錠AP・BPの供給状況を販売元別に比較。メーカーの出荷調整や販売中止の案内を、規格と対象包装ごとに確認できます。"
    if slug == "movicol" and package_snapshot:
        description = "モビコールLD・HDの出荷調整の理由、EAファーマ販売100包のメーカー原文、厚労省の規格別供給区分・解除見通しを確認できます。"
    title = f"{heading}{'｜販売元別' if slug == 'teramuro' else ''}｜医薬品供給ナビ"
    purpose = ('<p class="lede">厚労省の供給区分をAP・BPと販売元ごとに比較できます。'
               'メーカー資料がある品目は、該当する包装別案内も確認できます。</p>'
               if slug == "teramuro" else "")
    canonical = f"{SITE_ROOT}products/{slug}.html"
    sections, jump_links, items = [], [], []
    matched = [row for members in groups.values() for row in members]
    controls = comparison_controls(matched, rows)
    workbook = ""
    for strength, members in groups.items():
        if not members:
            continue
        anchor = strength.lower()
        cards = []
        for row in sorted(members, key=lambda item: norm(item.get("商品名"))):
            name = row["商品名"]
            href = row_link(row, generated_keys)
            maker = row.get("販売メーカー") or ""
            status = row.get("供給状況") or "公表区分未確認"
            key = item_key(row)
            comparison_id = f' id="comparison-{esc(key)}"' if slug == "teramuro" or key in package_keys else ""
            watch = controls.get(row.get("YJコード"), "")
            item_id = "" if key in package_keys or watch else comparison_id
            outlook_html = ""
            if (slug == "movicol" and key in MOVICOL_KEYS) or is_inquiry_row(row):
                release = supply_metadata_values(row).get("解除・解消見込み")
                outlook = official_item_outlook(row, key, release, source_date, mhlw_source)
                if outlook:
                    period, workbook = outlook
                    action = "解除" if map_status(status) == "limited" else "解消"
                    outlook_html = f'<span>{action}見込み（品目全体）　{esc(period)}</span>'
            if not outlook_html and (timing := inquiry_outlook(row, source_date, None)):
                # カード自体がリンク。見込みの原表はページ上部から開く。
                outlook_html = f'<span>品目全体の{timing}</span>'
            card = (f'<a class="strength-item"{item_id} href="{esc(href)}" data-dsn-event="related-item-open">'
                    f'<strong>{esc(name)}</strong><span>{esc(maker)}</span>'
                    f'<span class="supply">{esc(status)}</span>{outlook_html}</a>')
            if key in package_keys or watch:
                package = ('<a class="strength-packages" '
                           f'href="#packages-{esc(key)}" aria-label="{esc(name)}の包装別案内">包装別案内</a>'
                           if key in package_keys else "")
                card = f'<div class="strength-card"{comparison_id} tabindex="-1">{card}{package}{watch}</div>'
            cards.append(card)
            items.append({"@type": "ListItem", "position": len(items) + 1, "name": name,
                          "url": absolute_product_row_url(href)})
        label = f"{strength}の販売元" if slug == "teramuro" else strength
        overview = ""
        if slug == "teramuro":
            counts = {key: 0 for key in STATUS}
            for row in members:
                counts[map_status(row.get("供給状況"))] += 1
            text = "・".join(f"{STATUS[key][0]} {count}品目" for key, count in counts.items() if count)
            overview = f'<p class="note">厚労省の公表区分　{esc(text)}</p>'
        sections.append(f'<section aria-labelledby="{anchor}"><h2 id="{anchor}">{esc(label)}</h2>'
                        f'{overview}<div class="strength-list">{"".join(cards)}</div></section>')
        jump_links.append(f'<a href="#{anchor}">{esc(strength)}</a>')
    show_picker = len(jump_links) > 1
    if package_snapshot:
        jump_links.append('<a href="#packageSnapshotTitle">包装別のメーカー案内</a>')
    packaging_change = ""
    maker_supply_note = ""
    if slug == "teramuro":
        jump_links.append('<a href="#dsepPackagingTitle">DSEPの包装変更</a>')
        jump_links.append('<a href="#nigTransferTitle">NIGの販売元変更</a>')
        maker_supply_note = '''<section class="intent" aria-labelledby="makerSupplyTitle">
<h2 id="makerSupplyTitle">メーカーの出荷状況一覧</h2>
<h3 id="towaSupplyTitle">トーワの出荷状況</h3>
<p>東和薬品の2026年12月11日版では、AP・BPともに出荷量が<strong>減少</strong>し、出荷対応は<strong>限定出荷（自社の事情）</strong>です。解除見込み時期の記載はありません。</p>
<p><a href="https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=80558&amp;t=6#page=7" data-dsn-event="official-source-open">東和薬品の供給状況一覧（随時更新）</a></p>
<h3 id="sawaiSupplyTitle">サワイの出荷状況</h3>
<p>沢井製薬の2026年12月8日版では、AP・BPともに出荷量が<strong>減少</strong>し、出荷対応は<strong>限定出荷（他社品の影響）</strong>です。包装別の出荷状況と解除時期は記載されていません。</p>
<p><a href="https://med.sawai.co.jp/file/pr115_4577_1.pdf#page=8" data-dsn-event="official-source-open">沢井製薬の供給状況一覧（随時更新）</a></p>
</section>'''
        packaging_change = '''<section class="intent" aria-labelledby="dsepPackagingTitle">
<h2 id="dsepPackagingTitle">DSEPのAG呼称終了と包装変更</h2>
<p class="note">第一三共エスファの2026年11月17日掲載資料</p>
<ul><li><strong>AG呼称の使用終了</strong>　2027年1月1日から</li>
<li><strong>新包装の市場出荷</strong>　案内時点で時期は未公表。決まり次第、メーカーが案内します。</li></ul>
<h3>包装変更の対象</h3>
<ul><li><strong>AP</strong>　PTP100錠（081-186754）、PTP500錠（081-186761）</li>
<li><strong>BP</strong>　PTP100錠（081-186853）</li></ul>
<p>3包装とも包装工程の製造所が変更され、PTPシート裏面のロット番号が見やすくなります。個装箱の仕様と梱包箱のサイズ・積み付けも変更されます。</p>
<p><a href="https://med.daiichisankyo-ep.co.jp/information/files/2294/EPALL1N50401-1.pdf" data-dsn-event="official-source-open">第一三共エスファの原文PDFを確認</a></p>
</section>
<section class="intent" aria-labelledby="nigTransferTitle">
<h2 id="nigTransferTitle">NIGの販売元変更と包装コード</h2>
<p>販売元は2026年2月1日に武田薬品工業から日医工に移管されました。AP・BPのPTP100錠の日医工からの発売日は<strong>2026年2月9日</strong>です。</p>
<p><a href="https://www.nichiiko.co.jp/medicine/significant/data/20261210.pdf#page=5" data-dsn-event="official-source-open">日医工の12月10日版供給一覧（2026年）</a>では、AP・BPともに限定出荷（他社品の影響）です。移管後の包装別出荷状況は未確認です。</p>
<h3>統一商品コード（移管前 → 移管後）</h3>
<ul><li><strong>AP PTP100錠</strong>　123-87483-0 → 376-78452-8</li>
<li><strong>BP PTP100錠</strong>　123-87484-7 → 376-78462-7</li></ul>
<p><a href="https://www.nichiiko.co.jp/medicine/file/78450/information/GHI0312-01.pdf#page=5" data-dsn-event="official-source-open">日医工の販売元変更案内</a>・<a href="https://www.nichiiko.co.jp/medicine/file/78450/information/HL1012-03.pdf" data-dsn-event="official-source-open">発売日と包装情報の案内（2026年5月27日更新）</a></p>
</section>'''
    if not (show_picker or package_snapshot or packaging_change):
        jump_links.clear()
    if items:
        jump_links.append(package_search_link(brand))
    picker = (f'<nav class="strength-nav" aria-label="規格・包装の確認">{"".join(jump_links)}</nav>'
              if jump_links else "")
    seller_picker = teramuro_seller_picker(groups) if slug == "teramuro" else ""
    seller_style = (
        '.seller-picker{margin:12px 0}'
        '.seller-picker summary{min-height:44px;padding:10px 12px;border-radius:10px;'
        'background:#f2f6ff;color:#244b9e;font-weight:750;cursor:pointer}'
        '.seller-picker ul{list-style:none;margin:0;padding:0}'
        '.seller-picker li{padding:8px 0;border-bottom:1px solid var(--line)}'
        '.seller-picker li span{font-size:14px;overflow-wrap:anywhere}'
        '.seller-picker li div{display:flex;gap:6px;flex-wrap:wrap}'
        '.seller-picker a{display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:0 8px;'
        'border:1px solid var(--line);border-radius:8px;color:#244b9e;font-size:13px;text-underline-offset:2px}'
        if seller_picker else ""
    )
    if not sections:
        sections.append('<p>今回の公表データでは該当する品目を確認できません。</p>')
    workbook_link = (f' ・ <a href="{esc(workbook)}" data-dsn-event="official-source-open">厚労省原表（Excel）</a>'
                     if workbook else "")
    if package_snapshot and slug == "movicol":
        purpose = '<p class="lede">厚労省の品目全体の公表区分と、EAファーマの包装別案内を確認できます。</p>'
    collection = {"@type": "CollectionPage", "name": heading, "url": canonical,
                  "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": items}}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "最近お問い合わせの多い製品", "item": SITE_ROOT + "products/index.html"},
        {"@type": "ListItem", "position": 3, "name": brand, "item": canonical}]}
    package_style = (
        '.strength-card{display:grid;grid-template-columns:minmax(0,1fr) auto;background:#fff;'
        'border:1px solid var(--line);border-radius:12px}'
        '.strength-card .strength-item{border:0;border-radius:11px 0 0 11px;overflow-wrap:anywhere}'
        '.strength-packages{display:grid;place-items:center;min-height:44px;padding:0 10px;'
        'border-left:1px solid var(--line);color:#244b9e;font-size:13px;font-weight:700;white-space:nowrap}'
        '.packages-back{display:inline-flex;align-items:center;min-height:44px;color:#244b9e;font-size:13px}'
        '[id^="comparison-"],[id^="packages-"]{scroll-margin-block-start:16px}'
        '[id^="comparison-"]:target{outline:2px solid #346bd6;outline-offset:2px}'
        if slug == "teramuro" or package_keys or controls else ""
    )
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [collection, breadcrumb])}{BOARD_ENTRY_STYLE}<style>{STYLE}
.strength-nav{{display:flex;gap:10px;flex-wrap:wrap}}.strength-nav a{{display:inline-flex;min-height:44px;min-width:72px;justify-content:center;align-items:center;border:1px solid #9eb7ed;border-radius:10px;font-weight:750;color:#244b9e}}
.strength-list{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:8px}}.strength-item{{display:grid;gap:2px;padding:12px 16px;background:#fff;border:1px solid var(--line);border-radius:12px;color:var(--ink);text-decoration:none}}.strength-item strong{{color:#244b9e;text-decoration:underline;text-underline-offset:3px}}.strength-item span{{font-size:13px;color:var(--sub)}}.strength-item .supply{{color:var(--ink);font-weight:650}}a:focus-visible{{outline:3px solid #346bd6;outline-offset:2px}}
{package_style}{seller_style}{WATCH_STYLE if controls else ""}</style></head><body><div class="wrap"><header class="site"><a href="../">医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">注目製品</a> › {esc(brand)}</nav><main>
<header class="hero"><h1>{esc(heading)}</h1><p class="note">厚労省の公表データ　基準日 {esc(source_date or '未確認')}{workbook_link}</p>{purpose}{seller_picker}{picker}</header>
{package_snapshot if slug == "movicol" else ""}{WATCH_HINT if controls else ""}{"".join(sections)}{ingredient_link}{maker_supply_note}{package_snapshot if slug != "movicol" else ""}{packaging_change}
<p class="source"><a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公表情報を確認</a></p>

{BOARD_ENTRY.format(entry="product")}
{share_control("この供給状況を共有")}</main><footer><a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{WATCH_SCRIPT if controls else ""}{analytics_footer()}</body></html>"""


def invega_overview(histories):
    current = [h.current for h in histories.values() if h.current]
    original = (len(current) == len(INVEGA_STRENGTHS) and
                all(entry.notice["id"] == INVEGA_FIRST_NOTICE and entry.stock_depletion for entry in current))
    heading = "インヴェガ錠の出荷停止予定と再開の見通し" if original else "インヴェガ錠の供給状況と再開の見通し"
    if not original:
        summary = "インヴェガ錠（パリペリドン）PTP100錠のメーカー案内。"
        details = {}
        for key in INVEGA_STRENGTHS:
            entry = histories[key].current if key in histories else None
            if entry:
                facts = [entry.status, f"在庫消尽見込み {entry.stock_depletion}" if entry.stock_depletion else "",
                         f"再開予定 {entry.shipment_resumption}" if entry.shipment_resumption else ""]
                detail = "、".join(fact for fact in facts if fact) or "最新案内に時期の記載なし"
            else:
                detail = "最新の包装別案内を確認中"
            details.setdefault(detail, []).append(INVEGA_STRENGTHS[key])
        summary += "。".join(f'{"・".join(strengths)}は{detail}' for detail, strengths in details.items()) + "。"
        return heading, summary, original
    by_timing = {}
    for key, history in histories.items():
        by_timing.setdefault(history.current.stock_depletion, []).append(INVEGA_STRENGTHS[key])
    depletion = "、".join("・".join(strengths) + "が" + timing for timing, strengths in by_timing.items() if timing)
    description = "インヴェガ錠（パリペリドン）はメーカー在庫が尽き次第、特約店への出荷を一時停止する予定です。"
    if depletion:
        description += f"PTP100錠の在庫消尽は{depletion}の見込みです。"
    restarts = {entry.shipment_resumption for entry in current}
    if restarts == {"日程が確定次第案内（再開まで約8か月の見込み）"}:
        description += "再開まで約8か月を見込んでおり、再開日は未定です。"
    return heading, description, original


def invega_lastmod(histories):
    dates = [entry.notice["verified_at"] for h in histories.values() for entry in h.entries]
    return max([INVEGA_PAGE_EDIT_DATE, *dates])


def invega_change_list(histories):
    # 同じ原文で同じ変更があった規格は1行にまとめる。
    changes = {}
    for key, history in histories.items():
        for entry in history.entries:
            if entry.changes:
                changes.setdefault((entry.date, entry.url, tuple(entry.changes)), []).append(INVEGA_STRENGTHS[key])
    if not changes:
        return ""
    lines = []
    for (day, url, descriptions), strengths in sorted(changes.items(), reverse=True):
        lines.append(f'<li><a href="{esc(url)}" data-dsn-event="official-source-open">{esc(notice_date_label(day))}の案内</a>　'
                     f'{"・".join(strengths)}　{esc("／".join(descriptions))}</li>')
    return '<section class="intent"><h2>メーカー案内の変更履歴</h2><ul>' + "".join(lines) + '</ul></section>'


def invega_page(rows, generated_keys, source_date, mhlw_source, histories, *, ingredient_link=""):
    heading, description, original = invega_overview(histories)
    notice_heading = "メーカーの包装別案内"
    if original:
        maker = next(h.current.notice["maker"] for h in histories.values() if h.current)
        notice_heading = f"{maker}の出荷一時停止案内"
        description = f"{maker}の案内では、{description}"
    title = heading + "｜3mg・6mg・9mg｜医薬品供給ナビ"
    canonical = SITE_ROOT + "products/invega.html"
    structured = [
        {"@type": "WebPage", "url": canonical, "name": title, "description": description},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
            {"@type": "ListItem", "position": 2, "name": "注目製品", "item": SITE_ROOT + "products/index.html"},
            {"@type": "ListItem", "position": 3, "name": "インヴェガ錠", "item": canonical}]},
    ]
    records = {item_key(row): row for row in rows if item_key(row) in INVEGA_STRENGTHS}
    controls = comparison_controls([row for row in records.values() if invega_ingredient_rows([row])], rows)
    maker_rows = []
    public_rows = []
    restart_groups = {}
    sources = {}
    for key, strength in INVEGA_STRENGTHS.items():
        history = histories.get(key)
        entry = history.current if history else None
        if entry:
            sources[entry.notice["id"]] = entry
        timing = (entry.stock_depletion or "記載なし") if entry else "未確認"
        restart = (entry.shipment_resumption or "記載なし") if entry else "未確認"
        restart_groups.setdefault(restart, []).append(strength)
        row = records.get(key)
        name = esc(strength)
        status = "未確認"
        date_html = ""
        if row:
            name = (f'<a href="{esc(row_link(row, generated_keys))}" data-dsn-event="related-item-open" '
                    f'aria-label="インヴェガ錠{esc(strength)}の品目詳細">{name}</a>')
            status = esc(row.get("供給状況")) or "未確認"
            if outlook := inquiry_outlook(row, source_date, mhlw_source):
                status += f'<br>{outlook}'
            row_date = normalize_date(row.get("更新日"))
            if row_date:
                date_html = esc(row_date)
        maker_state = esc(entry.status) if entry and entry.status else ""
        state_cell = f'<br>{maker_state}' if maker_state else ""
        if history and history.review_note and not entry:
            state_cell = f'<br>{esc(history.review_note)}'
        maker_rows.append(f'<tr><th scope="row">{name}</th><td>{esc(timing)}{state_cell}</td></tr>')
        public_rows.append(f'<tr><th scope="row">{esc(strength)}</th><td>{status}</td><td>{date_html or "未確認"}</td></tr>')
        if key in controls:
            public_rows.append(f'<tr class="watch-row"><td colspan="3">{controls[key]}</td></tr>')
    workbook = item_workbook_url(source_date, mhlw_source)
    mhlw_url = workbook or MHLW_SUPPLY_GUIDANCE_URL
    mhlw_label = "厚労省の供給状況報告（Excel）" if workbook else "厚労省の供給状況報告"
    reason_lines = []
    source_lines = []
    for entry in sorted(sources.values(), key=lambda e: e.date, reverse=True):
        notice = entry.notice
        reason = notice.get("reason") or ""
        scope = "・".join(INVEGA_STRENGTHS[key] for key, h in histories.items()
                         if h.current and h.current.notice["id"] == notice["id"])
        label = f'{notice["maker"]}の案内原文（{notice_date_label(entry.date)}）'
        if reason:
            reason_lines.append(f'<p>{"" if original else esc(scope) + "　"}{esc(reason)}</p>')
        links = [f'<a href="{esc(entry.url)}" target="_blank" rel="noopener" aria-label="{esc(label)}（別タブで開く）" data-dsn-event="official-source-open">{esc(label)} <span aria-hidden="true">↗</span></a>']
        if notice["id"] == INVEGA_FIRST_NOTICE and notice.get("source_index_url"):
            links.append(f'<a href="{esc(notice["source_index_url"])}" data-dsn-event="official-source-open">学会の掲載ページ</a>')
        source_lines.append('<p class="source">' + ' ／ '.join(links) + '</p>')
    evidence = "".join(reason_lines) if sources else "<p>この包装の最新のメーカー案内は確認中です。</p>"
    heading_markup = ("インヴェガ錠の<span>出荷停止予定</span>と<span>再開の見通し</span>"
                      if original else esc(heading))
    maker_class = ""
    if original:
        stated = next(iter(sources.values())).notice.get("maker_supply_status", {})
        if stated.get("volume") and stated.get("handling"):
            maker_class = f'<p>メーカー案内の出荷量は{esc(stated["volume"])}、対応状況は{esc(stated["handling"])}です。</p>'
    restart_html = "".join(f'<p><strong>{esc("・".join(strengths))}</strong>　{esc(timing)}</p>'
                           for timing, strengths in restart_groups.items())
    # The same catalogue backs JAN and name search. Resolve an exact
    # strength/manufacturer before making a reference product clickable.
    candidate_ids = {drug.get("yj_code") for entry in sources.values()
                     for group in entry.notice.get("alternatives", [])
                     for drug in group.get("products", []) if drug.get("yj_code")}
    catalogue = {}
    for row in rows:
        key = row.get("YJコード")
        if key in candidate_ids:
            catalogue[key] = None if key in catalogue else row
    alternative_sections = []
    for entry in sources.values():
        for alternative in entry.notice.get("alternatives", []):
            links = []
            for drug in alternative.get("products", []):
                if not drug.get("name"):
                    continue
                label = esc(unicodedata.normalize("NFKC", drug["name"]))
                row = catalogue.get(drug.get("yj_code"))
                if (row and norm(row.get("商品名")) == norm(drug["name"])
                        and drug.get("maker") and norm(drug["maker"]) == norm(row.get("製造メーカー"))):
                    label = (f'<a href="{esc(row_link(row, generated_keys))}" '
                             f'data-dsn-event="related-item-open">{label}</a>')
                links.append(f"<li>{label}</li>")
            if links:
                alternative_sections.append(
                    f'<p>{esc(notice_date_label(entry.date))}　{esc(alternative.get("type") or "参考代替品")}。'
                    f'<a href="{esc(entry.url)}" data-dsn-event="official-source-open">メーカー原文</a></p>'
                    f'<details><summary>製品名と規格を見る</summary><ul>'
                    + "".join(links) + "</ul></details>")
    alternatives = ('<section class="intent"><h2>メーカーが挙げた参考代替品</h2>' + "".join(alternative_sections)
                    + '<p>切り替えの可否や用量は処方医が判断します。服用中の方は、薬がなくなる前に処方医や薬剤師にご相談ください。</p></section>'
                    if alternative_sections else "")
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, "website", structured)}
{BOARD_ENTRY_STYLE}<style>{STYLE}{WATCH_STYLE if controls else ""}
.hero h1 span{{display:inline-block}}
.supply-table{{width:100%;border-collapse:collapse;text-align:left;font-size:clamp(14px,2.5vw,16px);line-height:1.5}}
.supply-table caption{{text-align:left;font-size:18px;font-weight:700;margin:16px 0 8px}}
.supply-table th,.supply-table td{{padding:9px 6px;border-bottom:1px solid var(--line);vertical-align:middle}}
.supply-table thead th{{color:var(--sub);background:#f1f6fc;font-size:13px}}
.hero h2{{margin:16px 0 8px;font-size:18px}}.field-report{{margin:18px 0 0;padding:12px 14px;background:#f1f6fc;border-radius:10px}}.field-report strong{{display:block}}
.supply-table a,.jan-entry a{{display:inline-flex;align-items:center;min-height:44px}}.source a{{text-underline-offset:3px}}
</style></head><body><div class="wrap"><header class="site"><a href="../">医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">注目製品</a> › インヴェガ錠</nav>
<main><header class="hero"><h1>{heading_markup}</h1>
<h2>{esc(notice_heading)}</h2>{evidence}
<div class="jan-entry">{package_search_link("インヴェガ")}</div>
<table class="supply-table"><caption>メーカー在庫の消尽見込み（PTP100錠）</caption>
<thead><tr><th scope="col">規格</th><th scope="col">在庫消尽の見込み・出荷状況</th></tr></thead>
<tbody>{"".join(maker_rows)}</tbody></table>{maker_class}{"".join(source_lines)}
<p class="field-report"><strong>現場からの入荷情報</strong>2026年12月、当サイトには3mg・6mg・9mgすべてで入荷制限を受けているとの報告が寄せられました。</p>
</header><section class="intent"><h2>出荷再開の見通し</h2>{restart_html}</section>
{invega_change_list(histories)}<section class="intent"><h2>厚労省の品目別供給区分</h2>
<p class="source">厚労省原表の基準日　{esc(source_date or "未確認")}<br><a href="{esc(mhlw_url)}" data-dsn-event="official-source-open">{mhlw_label}</a></p>
{WATCH_HINT if controls else ""}<table class="supply-table" aria-label="規格ごとの公表区分と更新日"><thead><tr><th scope="col">規格</th><th scope="col">供給区分</th><th scope="col">公表行更新日</th></tr></thead>
<tbody>{"".join(public_rows)}</tbody></table>
{ingredient_link}</section>
{BOARD_ENTRY.format(entry="product")}
<details class="intent"><summary>PTP1000錠の取り扱い</summary>
<p><strong>3mg・6mg・9mgともに、1,000錠包装の販売終了時期と現在の出荷状況は未確認です。</strong>100錠包装の出荷予定は適用していません。</p>
<p>ヤンセンファーマの<a href="https://www.jnj.com/innovativemedicine/japan/press-release/20110117" data-dsn-event="official-source-open">2011年の発売資料</a>には、全3規格に1,000錠包装があります。その後、添付文書の包装欄が次のように変わりました。</p>
<ul><li><a href="{INSERT_V5}" data-dsn-event="official-source-open">2013年11月改訂・第5版</a><br>100錠と1,000錠（10錠×100）</li>
<li><a href="{INSERT_V6}" data-dsn-event="official-source-open">2017年11月改訂・第6版</a><br>100錠のみ</li>
<li><a href="https://www.pmda.go.jp/PmdaSearch/iyakuDetail/800155_1179053G1023_1_17#HDR_Package" data-dsn-event="official-source-open">2024年10月改訂・電子添文</a><br>PTP100錠のみ</li></ul>
<p class="source">第5版と第6版はMEDLEYに転載された旧添付文書の5ページです。改訂年月から販売終了日は特定できません。</p>
</details>{alternatives}{share_control("この供給状況を共有")}</main><footer><a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{WATCH_SCRIPT if controls else ""}{analytics_footer()}</body></html>"""


def list_page(kind: str, records: list[dict], updated_at: str, generated_keys: set[str] | None = None) -> str:
    topic = kind == "topics"
    heading = "話題のニュース" if topic else "最近お問い合わせの多い製品"
    description = ("医薬品の販売中止・販売移管・薬価・供給に関する話題を、出典付きでまとめています。"
                   if topic else "モビコール、ユベラ、テラムロ、ジクトルなどの供給状況を、規格や包装別に確認できます。")
    canonical = f"{SITE_ROOT}{kind}/index.html"
    links = []
    primary = []
    if not topic:
        keys = generated_keys or set()
        slugs = {record["slug"] for record in records}
        listed_in_primary = set()
        for slug, label, detail in (
            ("invega", "インヴェガ錠", "3mg・6mg・9mgの出荷停止予定と再開見通し"),
            ("movicol", "モビコール配合内用剤", "LD・HDの規格別"),
            ("juvela-ointment", "ユベラ軟膏", "包装別のメーカー案内"),
            ("teramuro", "テラムロ配合錠", "AP・BPと販売元別"),
            ("zictor-tape-75mg", "ジクトルテープ75mg", "供給状況と公表理由"),
        ):
            if slug not in STRENGTH_HUBS and slug not in slugs:
                continue
            listed_in_primary.add(slug)
            primary.append(f'<a href="{slug}.html">{label}<small>{detail}</small></a>')
        if "3179106F1039" in keys:
            links.append('<a href="../items/3179106F1039.html">ノイロビタン配合錠<small>包装別のメーカー案内</small></a>')
    for record in records:
        slug = record["slug"]
        if not topic and slug in STRENGTH_SLUGS and record.get("summary"):
            primary.append(f'<a href="{esc(slug)}.html">{esc(record["label"])}<small>{esc(record["summary"])}</small></a>')
            continue
        if topic:
            label, meta = record["title"], f"{record['date']}｜{record['tag']}"
        else:
            if slug in listed_in_primary or ("caduet" in slugs and slug in CADUET_STRENGTH_SLUGS):
                continue
            label = record["label"]
            meta = PRODUCT_INDEX_SUMMARIES.get(slug, record.get("summary", "製品の供給状況"))
        links.append(f'<a href="{esc(slug)}.html">{esc(label)}<small>{esc(meta)}</small></a>')
    listing = f'<h2>一覧</h2><div class="list">{"".join(links)}</div>'
    intro = (f'<p class="eyebrow">CURATED</p><h1>{heading}</h1><p class="lede">{description}</p>'
             f'<p class="note">最終更新：{esc(updated_at)}</p>\n{share_control("この一覧を共有")}')
    extra_style = ""
    if not topic:
        intro = f'<h1>{heading}</h1>'
        extra_style = '.other-products{margin:18px 0}.other-products summary{padding:12px 0;cursor:pointer;font-weight:700}.hero+.list{margin-top:16px}'
        listing = (f'<div class="list">{"".join(primary)}</div>'
                   f'<details class="other-products"><summary>その他の製品を見る</summary><div class="list">{"".join(links)}</div></details>'
                   + share_control("この一覧を共有"))
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": heading, "item": canonical}]}
    title = f"{heading}｜医薬品供給ナビ"
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [breadcrumb])}<style>{STYLE}{extra_style}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header><nav class="crumb"><a href="../">トップ</a> › {heading}</nav>
<main><section class="hero">{intro}</section>
{listing}</main><footer><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


INGREDIENT_DATE_STYLE = ".dataset-context{font-size:13px;color:var(--sub);margin:12px 0}"

CATEGORY_STYLE = """
.normal-list{margin:10px 0 0;padding:0;list-style:none;display:grid;gap:4px}.normal-list li{font-size:13px;padding:6px 2px;border-bottom:1px solid var(--line)}.normal-list li span{color:var(--sub);font-size:12px}
details.normal{margin-top:18px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 16px}details.normal summary{cursor:pointer;font-weight:800;min-height:32px}
.cat-table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:14px;overflow:hidden;font-size:13.5px}.cat-table th,.cat-table td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left}.cat-table td.num,.cat-table th.num{text-align:right;white-space:nowrap}.cat-table a{font-weight:750}
"""


def ingredient_groups(rows: list[dict[str, str]]) -> dict[str, dict]:
    """一般名（厚労省公表データの表記そのまま）ごとにまとめ、URL用の安定したslugを付ける。

    slugは成分のYJコード先頭7桁の最小値。同じ値になる別の一般名には名前のハッシュを付けて区別する。
    """
    by_name: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        name = (row.get("一般名") or "").strip()
        if name:
            by_name.setdefault(name, []).append(row)
    groups: dict[str, dict] = {}
    for name in sorted(by_name):
        group_rows = by_name[name]
        restricted = sum(map_status(row.get("供給状況")) in ("limited", "stopped") for row in group_rows)
        if not (len(group_rows) >= INGREDIENT_MIN_ROWS
                or (restricted and len(group_rows) >= INGREDIENT_MIN_ROWS_WITH_RESTRICTION)):
            continue
        codes = sorted((row.get("YJコード") or "").strip()[:7].lower() for row in group_rows
                       if re.fullmatch(r"[0-9a-z]{7}", (row.get("YJコード") or "").strip()[:7].lower()))
        base = codes[0] if codes else "x" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
        slug = base if base not in groups else f"{base}-{hashlib.sha1(name.encode('utf-8')).hexdigest()[:6]}"
        groups[slug] = {"slug": slug, "name": name, "rows": group_rows}
    return groups


def ingredient_brand_names(name: str, rows: list[dict[str, str]], limit: int = 5) -> list[str]:
    """会社名の「」が付かない販売名（先発品など）から、剤形・規格より前の名称を最大limit件返す。"""
    brands: list[str] = []
    for row in sorted(rows, key=lambda r: r.get("商品名") or ""):
        product = (row.get("商品名") or "").strip()
        if not product or "「" in product:
            continue
        brand = INGREDIENT_FORM_SPLIT_RE.split(product, maxsplit=1)[0].strip()
        if len(brand) >= 2 and brand not in brands and brand != name:
            brands.append(brand)
        if len(brands) >= limit:
            break
    return brands


PALIPERIDONE_STYLE = """
.hero{overflow-wrap:anywhere}.hero h1{margin-bottom:4px}.hero h1 span{display:inline-block}.eyebrow{margin:0}.ref-date{font-size:14px;color:var(--sub);margin:0 0 14px;display:flex;flex-wrap:wrap;gap:0 12px}
@media(max-width:360px){.hero h1{font-size:1.19rem}}
.public-brief{margin:12px 0 16px;font-size:16px}.public-brief b{display:block}
.strengths{display:grid;gap:8px}.strengths a{display:grid;grid-template-columns:1fr auto;align-items:center;gap:2px 8px;padding:10px 14px;border-radius:12px;border:1px solid #b2cafa;background:#f5f9ff;text-decoration:none}
.strengths a:hover{border-color:var(--blue)}.strengths strong{text-decoration:underline;text-underline-offset:3px}.strengths small{font-size:13px;color:var(--sub)}.strengths .reason{grid-column:1/-1}
.pack-guide{margin:18px 0 10px;padding-top:14px;border-top:1px solid var(--line)}.pack-guide h2{font-size:16px;margin:0}.pack-guide p{margin:4px 0;font-size:15px}
.pack-guide a,summary{display:flex;align-items:center;min-height:44px;font-weight:700;cursor:pointer;text-underline-offset:3px}summary{display:list-item;padding:10px 0;color:var(--sub);font-size:14px}
.cta{background:#214fc0}.cta a{color:#214fc0}.hero a:focus-visible,summary:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
@media(min-width:700px){.strengths{grid-template-columns:repeat(3,minmax(0,1fr))}.strengths a{grid-template-columns:1fr;justify-items:start;align-content:start;gap:6px}}
@media(max-width:460px){.wrap{padding:14px 12px 46px}.hero{padding:16px 14px}.strengths a{padding:9px 10px}.strengths small{grid-column:1/-1}.site,.crumb{margin-bottom:10px}}
@media(prefers-color-scheme:dark){:root{--ink:#edf4ff;--blue:#a8c8ff;--line:#3a5172;--sub:#c1d2e8}body{background:#101929}.hero,.page-share button{background:#18263e}.strengths a{background:#1b3151;border-color:#5275a7}.safety{background:#362919;color:#ffe3c1;border-color:#996b3c}}
"""


def invega_ingredient_rows(rows):
    """別の製品・剤形や重複を含む一般名一覧は、規格抜粋に置き換えない。"""
    matched = {}
    for row in rows:
        key = row.get("YJコード")
        strength = INVEGA_STRENGTHS.get(key)
        if (not strength or key in matched or norm(row.get("一般名")) != "パリペリドン"
                or norm(row.get("商品名")) != "インヴェガ錠" + strength
                or norm(row.get("製造メーカー")) != INVEGA_MAKER
                or norm(row.get("販売メーカー")) not in {"", INVEGA_MAKER}):
            return {}
        matched[key] = row
    return matched


def paliperidone_intro(rows, generated_keys, lifecycle, source_date, histories):
    """成分ページは厚労省の品目区分を先頭にし、包装ごとの予定は比較ページへつなぐ。"""
    strengths = "・".join(INVEGA_STRENGTHS[item_key(row)] for row in rows)
    product = norm(rows[0]["商品名"]).removesuffix(INVEGA_STRENGTHS[item_key(rows[0])])
    heading_html = f'パリペリドン<span>（{esc(product)}）</span><span>の供給状況</span>'
    statuses = [strict_status(row.get("供給状況")) for row in rows]
    reasons = [re.sub(r"^[０-９0-9]+[．.]\s*", "", (row.get("理由") or "").strip()) for row in rows]
    common_status = statuses[0] if len(set(statuses)) == 1 else ""
    common_reason = reasons[0] if common_status and len(set(reasons)) == 1 else ""
    main = f"{product}の供給区分（{strengths}）"
    if common_status:
        label = "限定出荷（出荷調整）" if common_status == "limited" else STATUS[common_status][0]
        main = f"{product}{strengths}は{label}です。"
    reason = f"公表理由は「{common_reason}」です。" if common_reason else ""
    subject = STATUS[common_status][0] if common_status else "供給区分"
    title = f"パリペリドン（{product}）{strengths}の{subject}" + ("と公表理由" if reason else "") + "｜医薬品供給ナビ"
    date = f"（原表基準日 {source_date}）" if source_date else ""
    description = f"パリペリドンの厚労省公表情報{date}。{main}{reason}" + ("" if common_status else "。")
    cards = []
    for row, status, published_reason in zip(rows, statuses, reasons):
        key = item_key(row)
        label, color, bg, _ = STATUS.get(status, ("未確認", "#42546c", "#e5ecf5", 0))
        badges = f'<span class="chip" style="color:{color};background:{bg}">{label}</span>'
        badges += lifecycle_badges(row, lifecycle.get(key, {}))
        updated = normalize_date(row.get("更新日")) or "未確認"
        detail = (f'<small class="reason">公表理由：{esc(published_reason or "未確認")}</small>'
                  if not common_reason and (published_reason or status in {"limited", "stopped"}) else "")
        cards.append(f'<a href="{esc(row_link(row, generated_keys))}" data-dsn-event="related-item-open">'
                     f'<strong>{esc(unicodedata.normalize("NFKC", row["商品名"]))}</strong>'
                     f'<span>{badges}</span><small>品目行の更新日 {esc(updated)}</small>{detail}</a>')
    current = {item_key(row): histories[item_key(row)] for row in rows if item_key(row) in histories}
    _, overview, original = invega_overview(current)
    if original:
        maker = f"{INVEGA_MAKER}は、PTP100錠の自社在庫がなくなり次第、特約店への出荷を一時停止する予定です。"
        comparison = "規格別の在庫消尽・出荷再開の見通しと原文"
        description += "PTP100錠の出荷停止予定と再開の見通しは規格比較へ。"
    else:
        maker = overview if any(h.current for h in current.values()) else "PTP100錠の最新の案内は未確認です。"
        comparison = "規格別のメーカー案内を確認"
        description += maker
    intro = (f'<p class="ref-date"><a href="{MHLW_SUPPLY_URL}" data-dsn-event="official-source-open">'
             f'厚労省の公表情報</a><span>原表基準日 {esc(source_date or "未確認")}</span></p>'
             f'<p class="public-brief"><b>{esc(main)}</b>{esc(reason)}</p>'
             f'<nav class="strengths" aria-label="規格別の品目詳細">{"".join(cards)}</nav>'
             f'<section class="pack-guide"><h2>メーカーの包装別案内</h2><p>{esc(maker)}</p>'
             f'<a href="../products/invega.html" data-dsn-event="related-item-open">{esc(comparison)}</a></section>')
    return title, description, heading_html, intro


BALOXAVIR_STYLE = xofluza_item.STOCK_STYLE + "".join(
    f'.chip[data-supply="{key}"],.tag[data-supply="{key}"]{{color:{color};background:{bg}}}'
    for key, (_, color, bg, _) in STATUS.items()
) + """
.hero{overflow-wrap:anywhere}.eyebrow{margin:0}.hero h1{font-size:clamp(1.25rem,4vw,1.9rem)}.hero h1 span{display:inline-block}
#xofluza-notice{padding:14px 16px;background:#f3f7ff;border:1px solid #b2cafa;border-left:4px solid #2f63e8;border-radius:12px;font-size:15px}
.hero h2{margin:0;font-size:17px;line-height:1.5}#xofluza-notice p{margin:6px 0 0}
#xofluza-notice h2,#xofluza-notice .scope{text-wrap:balance}
#xofluza-notice .issuer{color:var(--sub);font-size:14px;margin:0 0 4px;display:flex;flex-wrap:wrap;gap:0 12px}
#xofluza-notice .scope{border-top:1px solid var(--line);padding-top:8px;margin-top:10px;font-size:14px;word-break:keep-all;overflow-wrap:anywhere}
#xofluza-notice .links{display:flex;gap:4px 16px;flex-wrap:wrap;margin-top:10px}
#xofluza-notice a,.product a.package-detail{display:inline-flex;align-items:center;min-height:44px;max-width:100%;font-weight:700;color:var(--blue);text-decoration:underline;text-underline-offset:3px}
#xofluza-notice .original{background:#214fc0;color:white;padding:8px 16px;border-radius:9px;text-decoration:none}
.product a.package-detail{font-size:14px}a:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
.hero h2.public-heading{margin:20px 0 0}.cta{background:#214fc0}.cta a{color:#214fc0}
@media(max-width:460px){.wrap{padding:14px 12px 46px}.hero{padding:16px 14px}.site,.crumb{margin-bottom:10px}#xofluza-notice{padding:12px}#xofluza-notice .original{flex-basis:100%;justify-content:center}}
@media(prefers-color-scheme:dark){:root{--ink:#edf4ff;--blue:#a8c8ff;--line:#3a5172;--sub:#c1d2e8}body{background:#101929}.hero,.product,.page-share button{background:#18263e}#xofluza-notice{background:#1b3151;border-color:#5275a7;border-left-color:#9bb9fa}.safety{background:#362919;color:#ffe3c1;border-color:#996b3c}}
"""


def baloxavir_notice(rows, generated_keys, lifecycle, source_date, notices, bulletins, item_dir):
    """20mgの確認済み原文と個別ページが一致するときだけ、包装の違いを先に示す。"""
    key = xofluza_item.KEY
    if (key not in generated_keys or item_dir is None or lifecycle.get(key)
            or not reviewed_xofluza_set(notices, bulletins)):
        return ""
    # タイトルで列挙する他規格・剤形も現行の成分一覧に存在することを確認する。
    products = {(item_key(r), norm(r.get("商品名"))) for r in rows}
    if not {("6250047F1022", "ゾフルーザ錠10mg"), ("6250047D1021", "ゾフルーザ顆粒2%分包")} <= products:
        return ""
    matches = [r for r in rows if item_key(r) == key]
    if (len(matches) != 1 or not xofluza_item.matches(matches[0]) or is_delist(matches[0])
            or not xofluza_item.applies_to_summary(strict_status(matches[0].get("供給状況")), source_date)):
        return ""
    target = item_dir / f"{key}.html"
    if not target.is_file():
        return ""
    panel = target.read_text(encoding="utf-8").partition('id="package-supply"')[2].partition('</section>')[0]
    if any(f'href="{n["url"]}"' not in panel for n in notices):
        return ""
    return f"""<section id="xofluza-notice" aria-labelledby="xofluza-title">
<p class="issuer"><strong>塩野義製薬</strong><time datetime="{xofluza_item.EDITED}">2026年12月24日掲載</time></p>
<h2 id="xofluza-title">ゾフルーザ錠20mgの包装別案内</h2>
<p><strong>PTP10錠　出荷一時停止予定</strong><br>メーカーの在庫がなくなり次第（2027年1月上旬見込み）、2027年4月上旬までの予定です。出荷再開の確定日は示されていません。</p>
<p><strong>PTP2錠　出荷継続</strong><br>同じ20mgの2錠包装は、通常どおり出荷すると案内されています。</p>
<p>10mg錠と顆粒2%分包は、この案内の対象外です。</p>
<p class="scope">「{esc(xofluza_item.NOTICE_TITLE)}」</p>
<div class="links"><a class="original" href="{xofluza_item.NOTICE}" data-dsn-event="official-source-open">メーカーの原文を開く</a>
<a href="{row_link(matches[0], generated_keys)}#package-supply" data-dsn-event="related-item-open">20mgの出荷案内とJANコード</a></div>
{xofluza_item.stock_panel(detail=False) if len(notices) == 2 else ""}
</section>"""


def ingredient_page(group: dict, generated_keys: set[str], lifecycle: dict[str, dict],
                    category_codes: dict[str, str], dataset_date: str = "",
                    version_metadata=None, invega_histories=None, product_links=(), *,
                    notice_index=None, bulletins=None, item_dir=None) -> tuple[str, str]:
    slug, name, rows = group["slug"], group["name"], group["rows"]
    canonical = f"{SITE_ROOT}ingredients/{slug}.html"
    counts = category_counts(rows)
    order = lambda row: (-STATUS[map_status(row.get("供給状況"))][3],
                         -int(normalize_date(row.get("更新日")).replace("-", "") or 0),
                         row.get("商品名") or "")
    restricted = sorted((row for row in rows if map_status(row.get("供給状況")) in ("limited", "stopped")), key=order)
    others = sorted((row for row in rows if map_status(row.get("供給状況")) not in ("limited", "stopped")),
                    key=lambda row: row.get("商品名") or "")
    newest_row = max((normalize_date(row.get("更新日")) for row in rows), default="")
    lastmod = max(newest_row, INGREDIENT_TEMPLATE_UPDATED_AT)
    if product_links:
        lastmod = max(lastmod, *(comparison_edit_date(s) if s in STRENGTH_SLUGS else NAVIGATION_EDIT_DATE
                                  for s, _ in product_links))
    brands = ingredient_brand_names(name, rows)
    brand_text = f"（{'・'.join(brands)}など）" if brands else ""
    title = f"{name}の供給状況・出荷調整｜医薬品供給ナビ"
    description = (f"一般名「{name}」{brand_text}の医療用医薬品{len(rows)}品目について、厚生労働省公表データの現在の供給区分を一覧にしました。"
                   f"限定出荷{counts['limited']}品目・供給停止{counts['stopped']}品目。規格・メーカー・更新日も確認できます。")
    shortcuts = ""
    if name == "ラクツロース":
        by_key = {item_key(row): row for row in rows}
        products = [by_key[key] for key in ("3999001Q2058", "3999001Q6029") if key in by_key]
        if products:
            product_names = [unicodedata.normalize("NFKC", row["商品名"]) for row in products]
            brand_text = f"（{'、'.join(product_names)}など）"
            description = (f"{'、'.join(product_names)}など、ラクツロース{len(rows)}品目の出荷調整・供給状況。"
                           f"厚労省公表の限定出荷は{counts['limited']}品目、供給停止は{counts['stopped']}品目。"
                           "製品ごとの規格・公表理由やメーカー案内を確認できます。")
            links = "／".join(
                f'<a href="{row_link(row, generated_keys)}" data-dsn-event="related-item-open">{esc(label)}</a>'
                for row, label in zip(products, product_names)
            )
            shortcuts = f"<p>公表理由・メーカー案内へ：{links}</p>"
            lastmod = max(lastmod, "2026-11-13")
    heading_html = f"{esc(name)}の供給状況"
    intro = f'<p class="lede">一般名「{esc(name)}」{esc(brand_text)}の{len(rows)}品目について、厚生労働省公表データの現在の供給区分を一覧にしています。限定出荷・供給停止の品目を先に、公表されている品目行の更新日が新しい順に並べています。</p>'
    style = ""
    listed = restricted + others
    package_detail = None
    if slug == "6250047" and "".join(norm(name).split()) == "バロキサビルマルボキシル":
        notice = baloxavir_notice(rows, generated_keys, lifecycle, mhlw_excel_date(version_metadata, dataset_date),
                                 (notice_index or {}).get(xofluza_item.KEY, ()), bulletins, item_dir)
        if notice:
            title = "バロキサビル マルボキシル（ゾフルーザ）の供給状況｜錠10mg・20mg・顆粒2%分包｜医薬品供給ナビ"
            description = ("塩野義製薬の2026年12月24日付案内では、ゾフルーザ錠20mgのPTP10錠は出荷一時停止予定、PTP2錠は出荷継続。"
                           "バロキサビル マルボキシルの錠10mg・20mg・顆粒2%分包の厚労省公表区分を掲載。")
            if xofluza_item.STOCK_URL in notice:
                description = xofluza_item.with_stock_description(description)
            heading_html = '<span>バロキサビル マルボキシル</span><span>（ゾフルーザ）の供給状況</span>'
            intro = notice + '<h2 class="public-heading">厚労省の供給区分（品目全体）</h2><p class="lede">厚労省の区分は包装ごとの出荷状況や卸の在庫を示すものではありません。</p>'
            package_detail = (xofluza_item.KEY, "PTP10錠・2錠の出荷案内を見る")
            style = BALOXAVIR_STYLE
            lastmod = max(lastmod, xofluza_item.PAGE_EDITED)
    focused = slug == "1179053" and name == "パリペリドン" and invega_ingredient_rows(rows)
    if focused:
        listed = [focused[key] for key in INVEGA_STRENGTHS if key in focused]
        title, description, heading_html, intro = paliperidone_intro(
            listed, generated_keys, lifecycle, mhlw_excel_date(version_metadata, dataset_date),
            invega_histories or {})
        style = PALIPERIDONE_STYLE
        counts = {key: sum(strict_status(row.get("供給状況")) == key for row in rows) for key in STATUS}
        lastmod = max(lastmod, invega_lastmod(invega_histories or {}), NAVIGATION_EDIT_DATE, "2026-12-19")
    summary = "".join(f'<span class="chip" {status_attributes(key, package_detail)}>{STATUS[key][0]} {count}</span>'
                      for key, count in counts.items() if count)
    item_list = {"@type": "ItemList", "name": f"{name}の品目", "numberOfItems": len(rows),
                 "itemListElement": [{"@type": "ListItem", "position": index, "name": row.get("商品名"),
                                      "url": absolute_product_row_url(row_link(row, generated_keys))}
                                     for index, row in enumerate(listed[:100], 1)]}
    collection = {"@type": "CollectionPage", "name": title, "description": description,
                  "url": canonical, "dateModified": lastmod, "mainEntity": item_list}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "成分別の供給状況", "item": SITE_ROOT + "ingredients/index.html"},
        {"@type": "ListItem", "position": 3, "name": name, "item": canonical}]}
    restricted_html = (f'<div class="products">{product_rows_html(restricted, generated_keys, lifecycle, package_detail=package_detail)}</div>'
                       if restricted else '<p class="note">現在、この成分で限定出荷・供給停止と公表されている品目はありません（厚生労働省公表データの現在区分）。</p>')
    others_html = (f'<h2>通常出荷などの品目（{len(others)}品目）</h2>'
                   f'<div class="products">{product_rows_html(others, generated_keys, lifecycle, package_detail=package_detail)}</div>') if others else ""
    listing = f"""<h2>限定出荷・供給停止の品目（{len(restricted)}品目）</h2>
{restricted_html}
{others_html}"""
    dates = dataset_dates_html(dataset_date, version_metadata)
    context = f'{dates}\n<div class="summary">{summary}</div>'
    if focused:
        # 上部で全規格を表示済み。日付の説明と集計は必要な時だけ展開する。
        listing = ""
        missing = len(rows) - sum(counts.values())
        if missing:
            summary += f'<span class="chip">未確認 {missing}</span>'
        context = (f'<details><summary>集計と更新日の見方（{len(rows)}品目）</summary>'
                   f'<div class="summary">{summary}</div>{dates}</details>')
        product_links = [(slug, label) for slug, label in product_links if slug != "invega"]
    categories = sorted({(category_codes.get((row.get("薬効分類") or "").strip()), (row.get("薬効分類") or "").strip())
                         for row in rows if category_codes.get((row.get("薬効分類") or "").strip())})
    category_links = "／".join(f'<a href="../categories/{esc(code)}.html">{esc(cat)}</a>' for code, cat in categories)
    search_href = "../#q=" + quote(name, safe="")
    body = f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [collection, breadcrumb])}<meta name="apple-itunes-app" content="app-id={APP_ID}"><style>{STYLE}{CATEGORY_STYLE}{INGREDIENT_DATE_STYLE}{style}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">成分別の供給状況</a> › {esc(name)}</nav><main>
<section class="hero"><p class="eyebrow">成分（一般名）</p><h1>{heading_html}</h1>
{intro}
{context}{shortcuts}{navigation_html("products", product_links)}
<p class="safety">同じ成分でも、規格・剤形・適応・用法用量は品目ごとに異なります。この一覧は代替薬の推薦ではなく、実在庫や入手可否も示しません。切り替えは電子添文を確認のうえ、医師・薬剤師が判断してください。</p>
{share_control("この成分の供給状況を共有")}</section>
{listing}
<div class="cta"><strong>品目の詳細を確認</strong><p>公表理由・解除見込み・メーカー案内はWeb版の品目詳細で確認できます。</p><a href="{esc(search_href)}" data-dsn-event="search-cta-open">「{esc(name)}」をWeb版で検索する</a>
<p>繰り返し確認する品目は、iPhone版に登録して供給状況の変化を通知で確認できます（通知の許可が必要です）。</p><a href="{APP_STORE}" data-dsn-event="app-store-open">iPhone版を無料で入手</a></div>
<p class="note">{f'薬効分類：{category_links}。' if category_links else ''}一般名は厚生労働省公表データの「成分名」欄の表記です。品目行の最新更新日：{esc(newest_row or "不明")}。原典は<a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システム</a>でご確認ください。</p>
</main><footer><p>厚生労働省公表データをもとにした非公式情報です。実際の流通状況は卸・メーカーにもご確認ください。</p><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="index.html">成分別の供給状況</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""
    return body, lastmod


def ingredient_index_page(groups: dict[str, dict], newest_row: str,
                          dataset_date: str = "", version_metadata=None) -> str:
    canonical = f"{SITE_ROOT}ingredients/index.html"
    title = "成分別の医薬品供給状況（一般名で探す）｜医薬品供給ナビ"
    description = ("厚生労働省公表データの一般名（成分）ごとに、限定出荷・供給停止の品目数と一覧を確認できます。"
                   "同じ成分の先発品・後発品の供給区分をまとめて把握できます。")
    def counts_of(group: dict) -> dict[str, int]:
        return category_counts(group["rows"])
    with_restriction = sorted((g for g in groups.values() if counts_of(g)["limited"] + counts_of(g)["stopped"]),
                              key=lambda g: (-(counts_of(g)["limited"] + counts_of(g)["stopped"]), g["name"]))
    without = sorted((g for g in groups.values() if not counts_of(g)["limited"] + counts_of(g)["stopped"]),
                     key=lambda g: g["name"])
    rows_html = "".join(
        f'<tr><td><a href="{esc(g["slug"])}.html">{esc(g["name"])}</a></td>'
        f'<td class="num">{counts_of(g)["limited"]}</td><td class="num">{counts_of(g)["stopped"]}</td>'
        f'<td class="num">{len(g["rows"])}</td></tr>' for g in with_restriction)
    table = ('<table class="cat-table"><thead><tr><th scope="col">一般名</th><th scope="col" class="num">限定出荷</th>'
             '<th scope="col" class="num">供給停止</th><th scope="col" class="num">全品目</th></tr></thead>'
             f'<tbody>{rows_html}</tbody></table>')
    others = "".join(f'<li><a href="{esc(g["slug"])}.html">{esc(g["name"])}</a> <span>{len(g["rows"])}品目</span></li>'
                     for g in without)
    others_html = (f'<details class="normal"><summary>限定出荷・供給停止のない成分（{len(without)}成分）を表示</summary>'
                   f'<ul class="normal-list">{others}</ul></details>') if without else ""
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "成分別の供給状況", "item": canonical}]}
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [breadcrumb])}<meta name="apple-itunes-app" content="app-id={APP_ID}"><style>{STYLE}{CATEGORY_STYLE}{INGREDIENT_DATE_STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header><nav class="crumb"><a href="../">トップ</a> › 成分別の供給状況</nav>
<main><section class="hero"><p class="eyebrow">BY INGREDIENT</p><h1>成分別の医薬品供給状況</h1><p class="lede">{description}</p><p class="note">品目行の最新更新日：{esc(newest_row or "不明")}（{len(groups)}成分。{INGREDIENT_MIN_ROWS}品目以上、または限定出荷・供給停止を含む{INGREDIENT_MIN_ROWS_WITH_RESTRICTION}品目以上の成分を掲載）</p>
{dataset_dates_html(dataset_date, version_metadata)}
{share_control("この一覧を共有")}<p class="note">iPhoneでも品目名や成分名から検索できます。<a href="{APP_STORE}" data-dsn-event="app-store-open">iPhone版を無料で入手</a></p></section>
<h2>限定出荷・供給停止のある成分（{len(with_restriction)}成分・多い順）</h2>{table}
{others_html}
<p class="note">一般名は厚生労働省公表データの表記です。件数は現在の公表区分の集計で、実在庫や入手可否を示すものではありません。</p>
</main><footer><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


def dataset_month(site: Path) -> int:
    try:
        note = load_json(site / "version.json").get("note", "")
        match = re.search(r"(\d{4})年(\d{1,2})月", str(note))
        if match:
            return int(match.group(2))
    except (OSError, ValueError):
        pass
    return jst_today().month


def category_code(row: dict[str, str]) -> str:
    code = (row.get("YJコード") or "")[:3]
    return code if code.isdigit() else ""


def category_groups(rows: list[dict[str, str]]) -> dict[str, dict]:
    """薬効分類名とYJ先頭3桁の対応でまとめる。X始まりの内部IDは分類名から番号を引く。"""
    name_to_code: dict[str, str] = {}
    for row in rows:
        code, name = category_code(row), (row.get("薬効分類") or "").strip()
        if code and name:
            if name_to_code.setdefault(name, code) != code:
                raise ValueError(f"薬効分類「{name}」に複数の分類番号があります")
    groups: dict[str, dict] = {}
    for row in rows:
        name = (row.get("薬効分類") or "").strip()
        code = name_to_code.get(name)
        if code:
            groups.setdefault(code, {"code": code, "name": name, "rows": []})["rows"].append(row)
    return {code: group for code, group in groups.items() if len(group["rows"]) >= CATEGORY_MIN_ROWS}


def category_counts(rows: list[dict[str, str]]) -> dict[str, int]:
    counts = {key: 0 for key in STATUS}
    for row in rows:
        counts[map_status(row.get("供給状況"))] += 1
    return counts


def seasonal_codes(month: int) -> tuple[str, tuple[str, ...]]:
    for season in SEASONAL_CATEGORIES.values():
        if month in season["months"]:
            return season["label"], season["codes"]
    return "", ()


def category_page(group: dict, generated_keys: set[str], lifecycle: dict[str, dict],
                  ingredient_links: list[tuple[str, str]] | None = None,
                  dataset_date: str = "", version_metadata=None) -> tuple[str, str]:
    code, name, rows = group["code"], group["name"], group["rows"]
    canonical = f"{SITE_ROOT}categories/{code}.html"
    counts = category_counts(rows)
    restricted = sorted((row for row in rows if map_status(row.get("供給状況")) in ("limited", "stopped")),
                        key=lambda row: (-STATUS[map_status(row.get("供給状況"))][3],
                                         -int(normalize_date(row.get("更新日")).replace("-", "") or 0),
                                         row.get("商品名") or ""))
    normal = sorted((row for row in rows if map_status(row.get("供給状況")) not in ("limited", "stopped")),
                    key=lambda row: row.get("商品名") or "")
    # 表示はデータの日付だけ。テンプレート改訂日はサイトマップのlastmodにだけ使う。
    newest_row = max((normalize_date(row.get("更新日")) for row in rows), default="")
    lastmod = max(newest_row, CATEGORY_TEMPLATE_UPDATED_AT)
    title = f"{name}の供給状況（限定出荷・供給停止）｜医薬品供給ナビ"
    description = (f"厚生労働省公表データで「{name}」に分類される医療用医薬品{len(rows)}品目の現在の供給区分。"
                   f"限定出荷{counts['limited']}品目・供給停止{counts['stopped']}品目を、規格・メーカー・更新日とともに確認できます。")
    summary = "".join(f'<span class="chip" style="color:{STATUS[key][1]};background:{STATUS[key][2]}">{STATUS[key][0]} {count}</span>'
                      for key, count in counts.items() if count)
    item_list = {"@type": "ItemList", "name": f"{name}（限定出荷・供給停止）", "numberOfItems": len(restricted),
                 "itemListElement": [{"@type": "ListItem", "position": index, "name": row.get("商品名"),
                                      "url": absolute_product_row_url(row_link(row, generated_keys))}
                                     for index, row in enumerate(restricted[:100], 1)]}
    collection = {"@type": "CollectionPage", "name": title, "description": description,
                  "url": canonical, "dateModified": lastmod, "mainEntity": item_list}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "薬効分類別の供給状況", "item": SITE_ROOT + "categories/index.html"},
        {"@type": "ListItem", "position": 3, "name": name, "item": canonical}]}
    restricted_html = (f'<div class="products">{product_rows_html(restricted, generated_keys, lifecycle)}</div>'
                       if restricted else '<p class="note">現在、この分類で限定出荷・供給停止と公表されている品目はありません（厚生労働省公表データの現在区分）。</p>')
    normal_items = "".join(
        f'<li><a href="{row_link(row, generated_keys)}" data-dsn-event="related-item-open">{esc(row.get("商品名"))}</a> '
        f'<span>{esc((row.get("規格") or "").strip())}｜{esc((row.get("販売メーカー") or row.get("製造メーカー") or "").strip())}</span></li>'
        for row in normal)
    normal_html = (f'<details class="normal"><summary>通常出荷などの品目（{len(normal)}品目）を表示</summary>'
                   f'<ul class="normal-list">{normal_items}</ul></details>') if normal else ""
    ingredient_section = ""
    if ingredient_links:
        links = "".join(f'<li><a href="../ingredients/{esc(slug)}.html">{esc(name)}</a></li>'
                        for slug, name in ingredient_links)
        ingredient_section = (f'<details class="normal"><summary>この分類の成分別ページ（{len(ingredient_links)}成分）</summary>'
                              f'<ul class="normal-list">{links}</ul></details>')
    body = f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [collection, breadcrumb])}<style>{STYLE}{CATEGORY_STYLE}{INGREDIENT_DATE_STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">薬効分類別の供給状況</a> › {esc(name)}</nav><main>
<section class="hero"><p class="eyebrow">薬効分類 {esc(code)}</p><h1>{esc(name)}の供給状況</h1>
<p class="lede">厚生労働省公表データで「{esc(name)}」に分類される{len(rows)}品目の現在の供給区分です。限定出荷・供給停止の品目を先に、公表されている品目行の更新日が新しい順に並べています。</p>
{dataset_dates_html(dataset_date, version_metadata)}
<div class="summary">{summary}</div>
<p class="safety">同じ薬効分類でも、適応・用量・投与経路・製剤特性は品目ごとに異なります。この一覧は代替薬の推薦ではなく、実在庫や入手可否も示しません。</p>
{share_control("この分類の供給状況を共有")}</section>
<h2>限定出荷・供給停止の品目（{len(restricted)}品目）</h2>
{restricted_html}
{normal_html}
{ingredient_section}<div class="cta"><strong>品目名で詳しく確認</strong><p>公表理由・解除見込み・メーカー案内はWeb版の品目詳細で確認できます。</p><a href="../" data-dsn-event="search-cta-open">Web版で検索する</a></div>
<p class="note">分類は厚生労働省公表データの「薬効分類」欄とYJコード先頭3桁によるものです。品目行の最新更新日：{esc(newest_row or "不明")}。原典は<a href="{MHLW_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システム</a>でご確認ください。</p>
</main><footer><p>厚生労働省公表データをもとにした非公式情報です。実際の流通状況は卸・メーカーにもご確認ください。</p><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="index.html">薬効分類別の供給状況</a>｜<a href="../ingredients/index.html">成分別の供給状況</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""
    return body, lastmod


def category_index_page(groups: dict[str, dict], newest_row: str, month: int,
                        dataset_date: str = "", version_metadata=None) -> str:
    canonical = f"{SITE_ROOT}categories/index.html"
    title = "薬効分類別の医薬品供給状況（限定出荷・供給停止の件数）｜医薬品供給ナビ"
    description = ("厚生労働省公表データの薬効分類ごとに、限定出荷・供給停止の品目数と一覧を確認できます。"
                   "鎮咳剤・去たん剤・解熱鎮痛消炎剤・抗ウイルス剤など分類単位で供給状況を把握できます。")
    ordered = sorted(groups.values(), key=lambda g: (
        -(category_counts(g["rows"])["limited"] + category_counts(g["rows"])["stopped"]), g["code"]))

    def table(items: list[dict]) -> str:
        body_rows = []
        for group in items:
            counts = category_counts(group["rows"])
            body_rows.append(f'<tr><td><a href="{esc(group["code"])}.html">{esc(group["name"])}</a></td>'
                             f'<td class="num">{counts["limited"]}</td><td class="num">{counts["stopped"]}</td>'
                             f'<td class="num">{len(group["rows"])}</td></tr>')
        return ('<table class="cat-table"><thead><tr><th scope="col">薬効分類</th><th scope="col" class="num">限定出荷</th>'
                '<th scope="col" class="num">供給停止</th><th scope="col" class="num">全品目</th></tr></thead>'
                f'<tbody>{"".join(body_rows)}</tbody></table>')

    label, codes = seasonal_codes(month)
    seasonal = [groups[code] for code in codes if code in groups]
    seasonal_html = (f'<h2>{esc(label)}</h2><p class="note">時期により検索が増えやすい分類を先に並べています。供給状況の予測ではありません。</p>{table(seasonal)}'
                     if seasonal else "")
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "薬効分類別の供給状況", "item": canonical}]}
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [breadcrumb])}<style>{STYLE}{CATEGORY_STYLE}{INGREDIENT_DATE_STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header><nav class="crumb"><a href="../">トップ</a> › 薬効分類別の供給状況</nav>
<main><section class="hero"><p class="eyebrow">BY THERAPEUTIC CATEGORY</p><h1>薬効分類別の医薬品供給状況</h1><p class="lede">{description}</p><p class="note">品目行の最新更新日：{esc(newest_row or "不明")}（{len(groups)}分類。{CATEGORY_MIN_ROWS}品目以上の分類を掲載）</p>
{dataset_dates_html(dataset_date, version_metadata)}
{share_control("この一覧を共有")}</section>
{seasonal_html}
<h2>すべての薬効分類（限定出荷・供給停止の多い順）</h2>{table(ordered)}
<p class="note">分類は厚生労働省公表データの「薬効分類」欄によるものです。件数は現在の公表区分の集計で、実在庫や入手可否を示すものではありません。</p>
</main><footer><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


REPORT_STYLE = """
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:16px 0}.kpi{background:#F2F6FE;border-radius:14px;padding:14px 16px}.kpi strong{display:block;font-size:26px;line-height:1.2}.kpi span{font-size:12px;color:var(--sub)}
.bars{display:grid;gap:8px;margin-top:12px}.bar{display:grid;grid-template-columns:8.5em minmax(0,1fr) 4.5em;gap:10px;align-items:center;font-size:13px}.bar i{display:block;height:12px;border-radius:6px;background:#9BB9FA}.bar b{text-align:right}
.cite{background:#fff;border:1px dashed #B9C9EA;border-radius:12px;padding:12px 14px;font-size:12.5px;word-break:break-all}
"""


def month_label(month: str) -> str:
    year, number = month.split("-")
    return f"{year}年{int(number)}月"


def load_reports(site: Path) -> list[dict]:
    reports = []
    for path in sorted((site / "reports").glob("*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("schema_version") != 1 or report.get("month") != path.stem:
            raise ValueError(f"{path.name}: レポートの形式が不正です")
        reports.append(report)
    return sorted(reports, key=lambda report: report["month"], reverse=True)


def report_page(report: dict) -> str:
    month, label = report["month"], month_label(report["month"])
    canonical = f"{SITE_ROOT}reports/{month}.html"
    changes, snap = report["changes"], report["snapshot_status"]
    snapshot_date = report["snapshot_date"]
    title = f"医薬品供給レポート {label}｜限定出荷・供給停止の動向｜医薬品供給ナビ"
    description = (f"{label}に厚生労働省公表データ上で供給区分が変わった医療用医薬品は{changes['items']}品目"
                   f"（限定出荷へ{changes['to_limited']}・供給停止へ{changes['to_stopped']}・通常出荷へ{changes['to_ok']}）。"
                   "薬効分類別の動向と公表区分の件数を集計しています。")
    prev = report.get("previous_month")
    rows = [("限定出荷へ", "to_limited"), ("供給停止へ", "to_stopped"), ("通常出荷へ", "to_ok"), ("その他の区分変更", "other")]
    peak = max([changes[key] for _, key in rows] + [1])
    bars = "".join(f'<div class="bar"><span>{name}</span><i style="width:{changes[key] / peak * 100:.1f}%"></i><b>{changes[key]}品目</b></div>'
                   for name, key in rows)
    compare = ""
    if prev:
        compare = ('<table class="cat-table"><thead><tr><th scope="col">区分変更</th>'
                   f'<th scope="col" class="num">{esc(month_label(prev["month"]))}</th><th scope="col" class="num">{esc(label)}</th></tr></thead><tbody>'
                   + "".join(f'<tr><td>{name}</td><td class="num">{prev[key]}</td><td class="num">{changes[key]}</td></tr>' for name, key in rows)
                   + f'<tr><td>合計</td><td class="num">{prev["items"]}</td><td class="num">{changes["items"]}</td></tr></tbody></table>')
    categories = report.get("top_new_restriction_categories") or []
    def category_cell(item: dict) -> str:
        if item.get("code"):
            return f'<a href="../categories/{esc(item["code"])}.html">{esc(item["name"])}</a>'
        return esc(item["name"])

    category_rows = "".join(f'<tr><td>{category_cell(item)}</td><td class="num">{item["count"]}</td></tr>'
                            for item in categories)
    category_html = (f'<table class="cat-table"><thead><tr><th scope="col">薬効分類</th><th scope="col" class="num">通常出荷から制限へ</th></tr></thead><tbody>{category_rows}</tbody></table>'
                     if categories else '<p class="note">この月に通常出荷から限定出荷・供給停止へ変わった記録はありません（変更履歴の集計）。</p>')
    share = lambda value: f"{value / snap['total'] * 100:.1f}%" if snap["total"] else "—"
    crisis, resolution = report.get("crisis_index") or {}, report.get("resolution") or {}
    res_rows = "".join(
        f'<tr><td>{name}</td><td class="num">{esc((resolution.get(key) or {}).get("count", "—"))}</td>'
        f'<td class="num">{esc((resolution.get(key) or {}).get("medianDays", "—"))}日</td><td class="num">{esc((resolution.get(key) or {}).get("avgDays", "—"))}日</td></tr>'
        for name, key in (("限定出荷", "limited"), ("供給停止", "stopped")))
    citation = f"出典：医薬品供給ナビ「医薬品供給レポート（{label}）」（厚生労働省「医療用医薬品供給状況」公表データを集計） {canonical}"
    article = {"@type": "Article", "headline": f"医薬品供給レポート（{label}）", "description": description,
               "datePublished": snapshot_date, "dateModified": snapshot_date, "inLanguage": "ja",
               "mainEntityOfPage": canonical,
               "author": {"@type": "Organization", "name": "医薬品供給ナビ運営者"},
               "publisher": {"@type": "Organization", "name": "医薬品供給ナビ"}}
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "医薬品供給レポート", "item": SITE_ROOT + "reports/index.html"},
        {"@type": "ListItem", "position": 3, "name": label, "item": canonical}]}
    top3 = "、".join(f"{item['name']}（{item['count']}）" for item in categories[:3]) or "記録なし"
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'article', [article, breadcrumb])}<style>{STYLE}{CATEGORY_STYLE}{REPORT_STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header>
<nav class="crumb" aria-label="パンくず"><a href="../">トップ</a> › <a href="index.html">医薬品供給レポート</a> › {esc(label)}</nav><main>
<article class="hero"><p class="eyebrow">MONTHLY SUPPLY REPORT</p><h1>医薬品供給レポート（{esc(label)}）</h1>
<p class="lede">{esc(description)}</p>
<ul class="points"><li>{esc(label)}に供給区分が変わった品目：{changes['items']}品目（{changes['days_with_changes']}日分の更新）{f"、前月は{prev['items']}品目" if prev else ""}</li>
<li>通常出荷から制限へ変わった品目が多い薬効分類：{esc(top3)}</li>
<li>{esc(snapshot_date)}時点の公表区分：限定出荷{snap['limited']}品目（{share(snap['limited'])}）・供給停止{snap['stopped']}品目（{share(snap['stopped'])}）／全{snap['total']}品目</li></ul>
{share_control("このレポートを共有")}</article>
<h2>{esc(label)}の区分変更の内訳</h2><div class="card"><div class="bars">{bars}</div></div>
{f'<h2>前月との比較</h2>{compare}' if compare else ''}
<h2>通常出荷から限定出荷・供給停止へ変わった品目が多い薬効分類</h2>{category_html}
<h2>{esc(snapshot_date)}時点の公表区分</h2>
<div class="kpis"><div class="kpi"><strong>{snap['total']:,}</strong><span>全品目</span></div><div class="kpi"><strong>{snap['limited']:,}</strong><span>限定出荷（{share(snap['limited'])}）</span></div><div class="kpi"><strong>{snap['stopped']:,}</strong><span>供給停止（{share(snap['stopped'])}）</span></div><div class="kpi"><strong>{esc(crisis.get('score', '—'))}</strong><span>供給危機指数（{esc(crisis.get('level', '—'))}・{esc(crisis.get('date', ''))}）</span></div></div>
<p class="note">供給危機指数は（限定出荷×0.5＋供給停止×1.0）÷全品目×1000（上限100）で算出した医薬品供給ナビ独自の目安で、公的な指標ではありません。</p>
<h2>制限から通常出荷に戻るまでの日数（参考値）</h2>
<table class="cat-table"><thead><tr><th scope="col">制限の区分</th><th scope="col" class="num">件数</th><th scope="col" class="num">中央値</th><th scope="col" class="num">平均</th></tr></thead><tbody>{res_rows}</tbody></table>
<p class="note">{esc(resolution.get('updated_at', ''))}時点の集計。変更履歴の保持期間（直近90日）内に制限の開始と解除の両方が記録された品目だけが対象で、長期間続く制限は含まれないため短めに出ます。</p>
<h2>データの定義と引用</h2>
<p class="note">区分変更は日次更新で前回データとの差分として検出したもので、同じ品目が月内に複数回変わった場合はそれぞれ数えます。日付は変更を検出した日（日本時間）で、厚生労働省の公表日・メーカーの発表日とは異なる場合があります。数値は{esc(snapshot_date)}に固定し、以後更新しません。実在庫や入手可否を示すものではありません。</p>
<p class="cite">{esc(citation)}</p>
<p><a href="../updates/index.html">日別の供給変更ページ</a>｜<a href="../categories/index.html">薬効分類別の供給状況</a></p>
</main><footer><p>厚生労働省公表データをもとにした非公式の集計です。</p><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


def report_index_page(reports: list[dict]) -> str:
    canonical = f"{SITE_ROOT}reports/index.html"
    title = "医薬品供給レポート（月次）｜限定出荷・供給停止の動向｜医薬品供給ナビ"
    description = "厚生労働省公表データをもとに、医療用医薬品の供給区分の変化・薬効分類別の動向を毎月集計したレポートの一覧です。"
    links = "".join(f'<a href="{esc(report["month"])}.html">{esc(month_label(report["month"]))}のレポート'
                    f'<small>区分変更 {report["changes"]["items"]}品目｜{esc(report["snapshot_date"])}時点で固定</small></a>'
                    for report in reports)
    breadcrumb = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
        {"@type": "ListItem", "position": 2, "name": "医薬品供給レポート", "item": canonical}]}
    return f"""<!DOCTYPE html><html lang="ja"><head>
{common_head(title, description, canonical, 'website', [breadcrumb])}<style>{STYLE}</style></head><body>
<div class="wrap"><header class="site"><a href="../">💊 医薬品供給ナビ</a></header><nav class="crumb"><a href="../">トップ</a> › 医薬品供給レポート</nav>
<main><section class="hero"><p class="eyebrow">MONTHLY SUPPLY REPORT</p><h1>医薬品供給レポート（月次）</h1><p class="lede">{description}</p>
{share_control("レポート一覧を共有")}</section><h2>レポート一覧</h2><div class="list">{links}</div></main>
<footer><a href="../guides/{GUIDE_SLUG}.html">供給情報の確認ガイド</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer></div>
{analytics_footer()}</body></html>"""


def sitemap(topic_dates: dict[str, str], product_dates: dict[str, str],
            guide_dates: dict[str, str] | None = None,
            category_dates: dict[str, str] | None = None,
            report_dates: dict[str, str] | None = None,
            ingredient_dates: dict[str, str] | None = None) -> str:
    topic_latest = max(topic_dates.values(), default="")
    product_latest = max(PRODUCT_INDEX_UPDATED_AT, max(product_dates.values(), default=""))
    entries = [("topics/index.html", topic_latest), ("products/index.html", product_latest)]
    entries += [(f"topics/{slug}.html", date) for slug, date in topic_dates.items()]
    entries += [(f"products/{slug}.html", date) for slug, date in product_dates.items()]
    entries += [(f"guides/{slug}.html", date) for slug, date in (guide_dates or {}).items()]
    if category_dates:
        entries.append(("categories/index.html", max(category_dates.values())))
        entries += [(f"categories/{code}.html", date) for code, date in sorted(category_dates.items())]
    if ingredient_dates:
        entries.append(("ingredients/index.html", max(ingredient_dates.values())))
        entries += [(f"ingredients/{slug}.html", date) for slug, date in sorted(ingredient_dates.items())]
    if report_dates:
        entries.append(("reports/index.html", max(report_dates.values())))
        entries += [(f"reports/{month}.html", date) for month, date in sorted(report_dates.items())]
    body = "".join(f"  <url><loc>{SITE_ROOT}{esc(path)}</loc>{f'<lastmod>{esc(date)}</lastmod>' if date else ''}</url>\n"
                   for path, date in entries)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'{body}</urlset>\n')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="drugs_app_ready.csv")
    parser.add_argument("--site", default=".")
    parser.add_argument("--max-pages", type=int, default=400)
    parser.add_argument("--month", type=int, default=None, help="季節の並び順の確認用（既定はversion.jsonのデータ月）")
    args = parser.parse_args()
    site = Path(args.site)
    rows = load_rows(Path(args.csv))
    # 日付表示はversionに明記された確認情報だけ。品目行や生成日の補完はしない。
    try:
        version_doc = load_json(site / "version.json")
    except (OSError, ValueError):
        version_doc = {}
    if not isinstance(version_doc, dict):
        version_doc = {}
    dataset_date = version_date(version_doc)
    topics_doc = load_json(site / "industry_topics.json")
    products_doc = load_json(site / "featured_products.json")
    topics = topics_doc.get("topics") or []
    products = [p for p in products_doc.get("products") or [] if p["slug"] != "invega"]  # 専用比較ページを生成
    hilnamin_rows = [row for row in rows if norm(row.get("商品名")).startswith("ヒルナミン")]
    if hilnamin_rows and not any(p["slug"] == "hilnamin" for p in products):
        products.append(HILNAMIN_PRODUCT)
    # 既存のWeb専用比較と同様に、iOS共通の注目製品リストは変更しない。
    comparison_rows = {}
    for product in STRENGTH_PRODUCTS:
        # コンサータ錠など共通リストにある製品は、既存URLのまま比較表を掲載する。
        shared = [p for p in products if p["slug"] == product["slug"]]
        if shared and (len(shared) != 1 or any(shared[0].get(k) != v for k, v in product.items())):
            raise ValueError(f"{product['slug']}: 規格比較と共有製品の定義が一致しません")
        matched = strength_rows(product, rows)
        if matched:
            comparison_rows[product["slug"]] = matched
            if not shared:
                products.append(dict(product))
        elif shared or (site / "products" / f"{product['slug']}.html").exists():
            raise ValueError(f"{product['label']}の品目が照合できません。比較対象のYJと販売名を確認してください")
    groups = category_groups(rows)
    if len(topics) + len(products) + len(STRENGTH_HUBS) + len(groups) + 3 > args.max_pages:
        raise ValueError("生成対象が安全上限を超えています")
    ingredients = ingredient_groups(rows)
    if len(ingredients) > MAX_INGREDIENT_PAGES:
        raise ValueError(f"成分別ページが安全上限（{MAX_INGREDIENT_PAGES}）を超えています: {len(ingredients)}")
    category_code_by_name = {group["name"]: code for code, group in groups.items()}
    ingredient_links_by_category: dict[str, list[tuple[str, str]]] = {}
    for slug, ingredient in ingredients.items():
        for code in sorted({category_code_by_name.get((row.get("薬効分類") or "").strip()) for row in ingredient["rows"]} - {None}):
            ingredient_links_by_category.setdefault(code, []).append((slug, ingredient["name"]))
    generated_keys: set[str] = set()
    keys_path = site / "items" / "keys.json"
    if keys_path.exists():
        generated_keys = set(json.loads(keys_path.read_text(encoding="utf-8")))
    lifecycle: dict[str, dict] = {}
    lifecycle_path = site / "product_lifecycle.json"
    if lifecycle_path.exists():
        lifecycle = load_json(lifecycle_path).get("products") or {}
    notices = load_manufacturer_notices(site / 'manufacturer_notices.json')
    bulletins = load_manufacturer_bulletins(site / 'manufacturer_bulletins.json')
    notice_index = manufacturer_notice_index(notices)
    lifecycle = {key: lifecycle_for_display(value, notices, bulletins) for key, value in lifecycle.items()}

    topic_dir, product_dir, guide_dir = site / "topics", site / "products", site / "guides"
    topic_dir.mkdir(exist_ok=True)
    product_dir.mkdir(exist_ok=True)
    guide_dir.mkdir(exist_ok=True)
    topic_dates: dict[str, str] = {}
    for topic in topics:
        related = topic_related_rows(rows, topic)
        targets = topic_related_rows(rows, topic, "target_queries")
        (topic_dir / f"{topic['slug']}.html").write_text(
            topic_page(topic, related, generated_keys, lifecycle, topics_doc.get("updated_at", ""), targets,
                       dataset_date, version_doc),
            encoding="utf-8")
        topic_dates[topic["slug"]] = max(
            normalize_date(topic.get("date")), TEMPLATE_UPDATED_AT)
        if topic["slug"] == KENACORT_TOPIC_SLUG:
            topic_dates[topic["slug"]] = max(topic_dates[topic["slug"]], normalize_date(topic.get("updated_at")))
    product_dates: dict[str, str] = {}
    ingredient_slugs = {group["name"]: slug for slug, group in ingredients.items()}
    product_links: dict[str, list[tuple[str, str]]] = {}
    source_date = mhlw_excel_date(version_doc, dataset_date)
    transitions = {}
    if dataset_date and source_date and (site / "status_changes.json").is_file():
        events = load_status_changes(site / "status_changes.json")
        latest = latest_changes_by_key(events, {item_key(row): row for row in rows})
        transitions = verified_transitions(rows, latest, dataset_date)
    try:
        mhlw_source = load_json(site / "mhlw_source.json")
    except (OSError, ValueError):
        mhlw_source = None
    guide_date = source_date if isinstance(mhlw_source, dict) and mhlw_source.get("excel_date") == source_date else ""
    write_guide(site, rows, notice_index, bulletins, guide_date)
    try:
        health = load_json(site / "maker_collection_health.json")
        differences = load_json(site / "supply_discrepancies.json")
        trusted = bool(dataset_date and supplemental_context(health, differences, dataset_date)["trusted"])
    except (OSError, ValueError):
        trusted = False
    for product in products:
        slug = product["slug"]
        if slug in comparison_rows:
            matched = comparison_rows[slug]
        else:
            matched = hilnamin_rows if slug == "hilnamin" else search_rows(rows, product.get("query"))
        if not matched:
            raise ValueError(f"{product['slug']}: CSVに一致する品目がありません")
        brief = ("", "", "")
        if product["slug"] == "zictor-tape-75mg" and len(matched) == 1 and dataset_date:
            brief = zictor_package_overview(matched[0], notices, bulletins, trusted=trusted,
                                            latest_listing=load_zictor_listing(site))
        evidence = {} if slug in comparison_rows else None
        snapshot, package_keys = (product_package_snapshot(
            matched, notice_index, bulletins, generated_keys,
            show_notice_details=product["slug"] == "kenacort-a-injection",
            link_comparison=slug == "hilnamin" or evidence is not None,
            show_package_notes=slug in {"pentasa", "ludiomil", "hilnamin", "juvela-ointment", "levotomin", "candesartan-towa",
                                        "erythrocin", "etanercept-nichiiko"},
            include_details=evidence is not None, comparison_evidence=evidence)
            if slug not in PACKAGE_COMPARISONS and (slug in SUPPLY_COMPARISONS or evidence is not None)
            else ("", set()))
        if slug == "xofluza":
            # 25日の在庫案内だけを「最新の出荷案内」として扱わない。成分ページと同じ原文照合を使う。
            snapshot = baloxavir_notice(matched, generated_keys, lifecycle, source_date,
                                        notice_index.get(xofluza_item.KEY, ()), bulletins, site / "items")
        elif slug in PACKAGE_COMPARISONS:
            evidence = strengths.historical_package_matches(slug, matched, notice_index, bulletins)
        ingredient_link = ingredient_navigation(product, matched, ingredient_slugs, product_links)
        axis = comparison_axis(product["slug"], matched)
        product["summary"] = f"{axis}の供給状況" if axis else "製品の供給状況"
        documents = {}
        if slug not in STRENGTH_SLUGS and slug not in SUPPLY_COMPARISONS and slug != "zictor-tape-75mg":
            documents = inquiry_documents(matched, notice_index, bulletins, trusted)
        page, lastmod = product_page(product, matched, generated_keys, lifecycle, documents=documents,
                                     package_brief=brief, source_date=source_date, package_snapshot=snapshot,
                                     package_keys=package_keys, mhlw_source=mhlw_source,
                                     ingredient_link=ingredient_link, evidence=evidence, transitions=transitions,
                                     item_dir=site / "items", catalogue=rows)
        if evidence is not None:
            product["summary"] = strengths.strength_names(product["label"], matched) + "の供給状況"
        (product_dir / f"{product['slug']}.html").write_text(page, encoding="utf-8")
        curated_date = normalize_date(products_doc.get("updated_at"))
        product_dates[slug] = (lastmod if slug in STRENGTH_SLUGS else
                               max(lastmod, curated_date, TEMPLATE_UPDATED_AT, PRODUCT_TEMPLATE_UPDATED_AT))
        if product["slug"] == "lulicon-cream":
            product_dates[product["slug"]] = max(product_dates[product["slug"]], "2026-09-11")
    invega_rows = [row for row in rows if item_key(row) in INVEGA_STRENGTHS]
    invega_histories = {item_key(row): reviewed_invega(row, notices, bulletins) for row in invega_rows}
    if invega_rows or (product_dir / "invega.html").exists():
        invega_product = {"slug": "invega", "label": "インヴェガ錠"}
        ingredient_link = ingredient_navigation(invega_product, invega_rows, ingredient_slugs, product_links)
        (product_dir / "invega.html").write_text(
            invega_page(rows, generated_keys, source_date, mhlw_source, invega_histories,
                        ingredient_link=ingredient_link), encoding="utf-8")
        product_dates["invega"] = max(source_date, inquiry_item.EDITED, invega_lastmod(invega_histories),
                                      NAVIGATION_EDIT_DATE if ingredient_link else "")
        products.append(invega_product)
    for slug in STRENGTH_HUBS:
        snapshot = ""
        package_keys = set()
        notice_rows = []
        if slug == "teramuro":
            notice_rows = [row for row in rows if teramuro_strength(row.get("商品名"))]
            snapshot, package_keys = product_package_snapshot(
                notice_rows, notice_index, bulletins, generated_keys, include_details=True)
        elif slug == "movicol":
            notice_rows = [row for row in rows if item_key(row) in MOVICOL_KEYS]
            snapshot, package_keys = product_package_snapshot(
                notice_rows, notice_index, bulletins, generated_keys,
                include_details=True, show_package_notes=True, lead_evidence=True)
        ingredient_link = ingredient_navigation({"slug": slug, "label": STRENGTH_HUBS[slug][0]},
                                                notice_rows, ingredient_slugs, product_links)
        (product_dir / f"{slug}.html").write_text(
            strength_hub_page(slug, rows, generated_keys, source_date,
                              package_snapshot=snapshot, package_keys=package_keys,
                              mhlw_source=mhlw_source, ingredient_link=ingredient_link), encoding="utf-8")
        product_dates[slug] = max(source_date, STRENGTH_HUB_EDIT_DATE,
                                  NAVIGATION_EDIT_DATE if ingredient_link else "")
        if slug in {"teramuro", "movicol"}:
            product_dates[slug] = max(product_dates[slug], PRIORITY_PRODUCT_EDIT_DATE)
        if slug == "movicol":
            product_dates[slug] = max(product_dates[slug], "2026-12-10")
        if slug == "teramuro":
            product_dates[slug] = max(product_dates[slug], inquiry_item.EDITED)
    (guide_dir / f"{GUIDE_SLUG}.html").write_text(
        guide_page(), encoding="utf-8")
    (guide_dir / f"{WATCH_GUIDE_SLUG}.html").write_text(watch_guide_page(), encoding="utf-8")
    (guide_dir / f"{DISCONTINUATION_GUIDE_SLUG}.html").write_text(
        discontinuation_guide_page(), encoding="utf-8")
    (topic_dir / "index.html").write_text(
        list_page("topics", topics, max(
            normalize_date(topics_doc.get("updated_at")), TEMPLATE_UPDATED_AT)), encoding="utf-8")
    (product_dir / "index.html").write_text(
        list_page("products", products, max(
            normalize_date(products_doc.get("updated_at")), TEMPLATE_UPDATED_AT, PRODUCT_TEMPLATE_UPDATED_AT),
                  generated_keys), encoding="utf-8")
    category_dir = site / "categories"
    category_dir.mkdir(exist_ok=True)
    category_dates: dict[str, str] = {}
    for code, group in groups.items():
        page, lastmod = category_page(group, generated_keys, lifecycle,
                                      sorted(ingredient_links_by_category.get(code, []), key=lambda item: item[1]),
                                      dataset_date=dataset_date, version_metadata=version_doc)
        (category_dir / f"{code}.html").write_text(page, encoding="utf-8")
        category_dates[code] = lastmod
    for stale in category_dir.glob("*.html"):
        if stale.stem != "index" and stale.stem not in groups:
            stale.unlink()  # 3品目未満になった分類はサイトマップと同時に外す
    # 実行日ではなくデータ（version.json）の日付で季節を決め、同じデータから同じHTMLを再生成できるようにする。
    month = args.month or dataset_month(site)
    (category_dir / "index.html").write_text(
        category_index_page(groups, max((normalize_date(row.get("更新日")) for group in groups.values()
                                         for row in group["rows"]), default=""), month,
                            dataset_date=dataset_date, version_metadata=version_doc),
        encoding="utf-8")
    ingredient_dir = site / "ingredients"
    ingredient_dir.mkdir(exist_ok=True)
    ingredient_dates: dict[str, str] = {}
    for slug, ingredient in ingredients.items():
        page, lastmod = ingredient_page(
            ingredient, generated_keys, lifecycle, category_code_by_name,
            dataset_date=dataset_date, version_metadata=version_doc, invega_histories=invega_histories,
            product_links=product_links.get(ingredient["name"], ()),
            notice_index=notice_index, bulletins=bulletins, item_dir=site / "items")
        (ingredient_dir / f"{slug}.html").write_text(page, encoding="utf-8")
        ingredient_dates[slug] = lastmod
    for stale in ingredient_dir.glob("*.html"):
        if stale.stem != "index" and stale.stem not in ingredients:
            stale.unlink()  # 掲載条件を外れた成分はサイトマップと同時に外す
    (ingredient_dir / "index.html").write_text(
        ingredient_index_page(ingredients, max((normalize_date(row.get("更新日")) for group in ingredients.values()
                                                for row in group["rows"]), default=""),
                              dataset_date=dataset_date, version_metadata=version_doc),
        encoding="utf-8")
    reports = load_reports(site) if (site / "reports").is_dir() else []
    report_dates: dict[str, str] = {}
    for report in reports:
        (site / "reports" / f"{report['month']}.html").write_text(report_page(report), encoding="utf-8")
        report_dates[report["month"]] = max(report["snapshot_date"], REPORT_TEMPLATE_UPDATED_AT)
    if reports:
        (site / "reports" / "index.html").write_text(report_index_page(reports), encoding="utf-8")
    (site / "sitemap-curated.xml").write_text(
        sitemap(topic_dates, product_dates,
                {GUIDE_SLUG: GUIDE_UPDATED_AT, WATCH_GUIDE_SLUG: WATCH_GUIDE_UPDATED_AT,
                 DISCONTINUATION_GUIDE_SLUG: DISCONTINUATION_GUIDE_UPDATED_AT},
                category_dates, report_dates, ingredient_dates),
        encoding="utf-8")
    print(f"生成: ニュース{len(topics)}件、注目製品{len(products)}件、恒久ガイド3件、薬効分類{len(groups)}件、成分{len(ingredients)}件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
