"""公開済みの製品ページと、同じ品目・成分のページだけを結ぶ。"""
import html
import re
import unicodedata


NAVIGATION_EDIT_DATE = "2026-12-19"


def comparison_axis(slug, rows):
    if slug in {"caduet", "hilnamin", "kenacort-a-injection", "movicol", "invega"}:
        return "規格別"
    if slug == "teramuro":
        return "規格・販売元別"
    if len(rows) < 2:
        return ""
    makers = {(row.get("販売メーカー") or row.get("製造メーカー") or "").strip() for row in rows}
    if len(makers - {""}) > 1:
        return "メーカー別"
    specs = {(row.get("規格") or "").strip() for row in rows}
    return "規格別" if len(specs - {""}) > 1 else ""


def product_link(product, rows):
    slug = product["slug"]
    label = unicodedata.normalize("NFKC", product["label"])
    axis = comparison_axis(slug, rows)
    action = f"{axis}に比較" if axis else "見る"
    return slug, f"{label}の供給状況を{action}"


def matching_product(product, rows):
    """検索語がメーカー名・一般名にだけ一致した場合や複数成分の混在を除く。"""
    if not re.fullmatch(r"[a-z0-9-]+", product["slug"]):
        return False
    names = {(row.get("一般名") or "").strip() for row in rows}
    if len(names) != 1 or "" in names:
        return False
    label = compact_name(product["label"])
    # 似た名前の別製品へのリンクを防ぐ。ブランド名の後は規格か屋号に限る。
    suffix = {"teramuro": r"(?:ap|bp)「", "movicol": r"(?:ld|hd)$",
              "insulin-lispro-bs-solostar": "hu「", "hilnamin": r"(?:散|細粒|錠)"}.get(
                  product["slug"], r"(?:$|[0-9「])")
    prefix = re.compile(re.escape(label) + suffix)
    return bool(label) and all(prefix.match(compact_name(row["商品名"])) for row in rows)


def compact_name(value):
    return "".join(unicodedata.normalize("NFKC", value).lower().split())


def navigation_html(folder, links):
    if not links:
        return ""
    anchors = "".join(
        f'<a href="../{folder}/{html.escape(slug)}.html" data-dsn-event="related-item-open" '
        'style="display:inline-flex;align-items:center;min-height:44px;max-width:100%;'
        'font-weight:700;text-underline-offset:3px;overflow-wrap:anywhere">'
        f'{html.escape(text)}</a>' for slug, text in links)
    label = "製品の供給状況" if folder == "products" else "成分の供給状況"
    nav = (f'<nav aria-label="{label}" style="display:flex;flex-wrap:wrap;gap:0 20px">'
           f'{anchors}</nav>')
    if len(links) > 2:
        return (f'<details><summary style="padding:10px 0;cursor:pointer;font-weight:700">'
                f'製品ごとの供給状況を見る（{len(links)}件）</summary>{nav}</details>')
    return nav
