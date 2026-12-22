"""問い合わせ規格の照合とレビュー用比較表。標準出力のみで、掲載データは更新しない。"""
import argparse
import re
import unicodedata
from pathlib import Path
from pprint import pformat

from generate_curated_pages import (
    STYLE, absolute_product_row_url, load_json, product_package_snapshot, row_link,
)
from generate_item_pages import (
    esc, featured_item_links, is_invega_item, item_key, load_csv, load_manufacturer_notices,
    load_manufacturer_bulletins, manufacturer_notice_index, mhlw_excel_date, PRODUCT_SUPPLY_LINKS,
    strength_groups, teramuro_strength, version_date,
)
from mhlw_supply_source import MHLW_SUPPLY_PAGE
from product_navigation import STRENGTH_PRODUCTS, STRENGTH_SLUGS, match_strength_definition, strength_rows
from strength_comparisons import STYLE as TABLE_STYLE, comparison_intro, comparison_row, comparison_list


def candidate(rows, requested, label):
    """1規格から同一剤形の候補を抽出。複数指定時はその集合に限定し、混在時は全件保留。"""
    if not requested or len(set(requested)) != len(requested):
        raise ValueError("YJコードは重複なく指定してください")
    indexed = {item_key(row): row for row in rows}
    group = strength_groups(rows, set(indexed)).get(requested[0], [])
    if not set(requested).issubset({key for key, _, _ in group}):
        raise ValueError("同一製品・同一剤形の規格違いと照合できません。重複、不明な区分、メーカーも確認してください")
    selected = [indexed[key] for key, _, _ in group if len(requested) == 1 or key in requested]
    if any(item_key(row) in PRODUCT_SUPPLY_LINKS or is_invega_item(row)
           or teramuro_strength(row["商品名"]) for row in selected):
        raise ValueError("専用ページがある製品です。既存の規格比較をご確認ください")
    for product in STRENGTH_PRODUCTS:
        if strength_rows(product, selected):
            raise ValueError(f'比較ページに登録済みです。products/{product["slug"]}.html を確認してください')
    base, quote, house = label.partition("「")
    if not base or quote and not re.fullmatch("[^「」]+」", house):
        raise ValueError("製品名と屋号を確認してください")
    suffixes = {}
    for row in selected:
        name = unicodedata.normalize("NFKC", row["商品名"])
        if not name.startswith(base) or not name.endswith(quote + house):
            raise ValueError(f'{name} と製品名・屋号が一致しません')
        suffix = name.removeprefix(base).removesuffix(quote + house)
        # 未対応の剤形を錠剤のボタンにまとめない。別剤形は個別に原文を確認する。
        if not re.match(r"^(?:OD錠|錠|カプセル|顆粒|細粒|散|坐剤|注腸)?[0-9]", suffix) or (
                "「" in suffix or quote and not re.match(r"^(?:OD)?錠[0-9]", suffix)):
            raise ValueError(f'{name} の剤形・規格は個別確認が必要です')
        suffixes[item_key(row)] = (suffix, unicodedata.normalize("NFKC", row["規格"]))
    first = selected[0]
    definition = (label, first["一般名"], first["製造メーカー"], first["販売メーカー"], suffixes)
    if match_strength_definition(definition, rows) != selected:
        raise ValueError("公開用の販売名・一般名・規格・製造販売元照合に失敗しました")
    return definition, selected


def preview(site, requested, label, slug):
    if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in STRENGTH_SLUGS
            or (site / "products" / f"{slug}.html").exists()
            or any(p["slug"] == slug for p in load_json(site / "featured_products.json")["products"])):
        raise ValueError("新しいURL名を指定してください。使用済みの名前や不正な文字は使えません")
    version = load_json(site / "version.json")
    day = mhlw_excel_date(version, version_date(version))
    if not day:
        raise ValueError("厚労省の原表基準日を確認できません")
    definition, rows = candidate(load_csv(site / "drugs_app_ready.csv"), requested, label)
    if featured_item_links(site, rows, {item_key(row) for row in rows}):
        raise ValueError("既存の製品ページがあるため、対象の規格をご確認ください")
    keys = {item_key(row) for row in rows if (site / "items" / f"{item_key(row)}.html").is_file()}
    evidence = {}
    snapshot, _ = product_package_snapshot(
        rows, manufacturer_notice_index(load_manufacturer_notices(site / "manufacturer_notices.json")),
        load_manufacturer_bulletins(site / "manufacturer_bulletins.json"), keys, include_details=True,
        link_comparison=True, show_package_notes=True, comparison_evidence=evidence)
    entries = [comparison_row(row, absolute_product_row_url(row_link(row, keys)),
                              evidence.get(item_key(row)), "") for row in rows]
    intro = comparison_intro({"label": label, "slug": slug}, rows, day, MHLW_SUPPLY_PAGE)
    table = comparison_list(label, rows, entries, lambda *_: "")
    snippet = esc(f"{slug!r}: " + pformat(definition, sort_dicts=False) + ",")
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="robots" content="noindex,nofollow"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>照合用・未公開｜{esc(label)}</title><style>{STYLE}{TABLE_STYLE}
@media(min-width:820px){{.sc-row,.sc-labels{{grid-template-columns:1.55fr .83fr 1fr}}}}
.sc-labels span:last-child{{display:none}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}}</style></head>
<body><main class="wrap sc"><p>照合用・未公開　販売名から公開サイトへ移動できます。</p>
{intro}<h2>同じ剤形の規格候補</h2>{table}
<p>品目区分と包装別案内は別の情報です。掲載前に販売中止・包装の範囲と最新の原文を確認してください。</p>
{snapshot}<h2>規格定義の候補</h2><pre>{snippet}</pre></main></body></html>'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=Path("."))
    parser.add_argument("--label", required=True, help="規格・剤形を除いた製品名（屋号を含む）")
    parser.add_argument("--slug", required=True, help="未使用の比較ページ名")
    parser.add_argument("yj", nargs="+", help="1件なら同じ剤形を抽出。複数指定時は指定規格のみ")
    args = parser.parse_args()
    try:
        print(preview(args.site, args.yj, unicodedata.normalize("NFKC", args.label), args.slug))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
