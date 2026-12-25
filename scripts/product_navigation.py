"""公開済みの製品ページと、同じ品目・成分のページだけを結ぶ。"""
import html
import re
import unicodedata


NAVIGATION_EDIT_DATE = "2026-12-19"
COMPARISON_EDIT_DATE = "2026-12-21"
PACKAGE_COMPARISONS = frozenset({"xofluza", "vasomet", "antebate"})


def comparison_edit_date(slug):
    if slug in PACKAGE_COMPARISONS:
        return "2026-12-26"
    return "2026-12-22" if slug in {"erythrocin", "etanercept-nichiiko"} else COMPARISON_EDIT_DATE

# 厚労省CSVの販売名・規格をYJごとに突き合わせる。供給区分や更新日は固定しない。
# 同じ1gの坐剤と注腸、同じ10%の散と顆粒も別の品目として掲載する。
_STRENGTH_CATALOG = {
    "levotomin": ("レボトミン", "レボメプロマジンマレイン酸塩", "田辺ファーマ", "田辺ファーマ", {
        "1172014F1043": ("錠5mg", "5mg1錠"),
        "1172014F2120": ("錠25mg", "25mg1錠"),
        "1172014F3070": ("錠50mg", "50mg1錠"),
        "1172014B1033": ("散10%", "10%1g"),
        "1172014B2048": ("散50%", "50%1g"),
        "1172014D1077": ("顆粒10%", "10%1g"),
    }),
    "bonzol": ("ボンゾール", "ダナゾール", "田辺ファーマ", "田辺ファーマ", {
        "2499007F1021": ("錠100mg", "100mg1錠"),
        "2499007F2028": ("錠200mg", "200mg1錠"),
    }),
    "pentasa": ("ペンタサ", "メサラジン", "フェリング・ファーマ", "杏林製薬", {
        "2399009F1149": ("錠250mg", "250mg1錠"),
        "2399009F2030": ("錠500mg", "500mg1錠"),
        "2399009D2020": ("顆粒94%", "94%1g"),
        "2399715J1020": ("坐剤1g", "1g1個"),
        "2399715X1023": ("注腸1g", "1g1個"),
    }),
    "ludiomil": ("ルジオミール", "マプロチリン塩酸塩", "サンファーマ", "サンファーマ", {
        "1179008F1022": ("錠10mg", "10mg1錠"),
        "1179008F2029": ("錠25mg", "25mg1錠"),
    }),
    "rosuvastatin-sawai": ("ロスバスタチン「サワイ」", "ロスバスタチンカルシウム", "沢井製薬", "沢井製薬", {
        "2189017F1154": ("錠2.5mg", "2.5mg1錠"),
        "2189017F2150": ("錠5mg", "5mg1錠"),
        "2189017F3149": ("OD錠2.5mg", "2.5mg1錠"),
        "2189017F4145": ("OD錠5mg", "5mg1錠"),
    }),
    "candesartan-towa": ("カンデサルタン「トーワ」", "カンデサルタンシレキセチル", "東和薬品", "東和薬品", {
        "2149040F1301": ("錠2mg", "2mg1錠"),
        "2149040F2308": ("錠4mg", "4mg1錠"),
        "2149040F3304": ("錠8mg", "8mg1錠"),
        "2149040F4300": ("錠12mg", "12mg1錠"),
        "2149040F5056": ("OD錠2mg", "2mg1錠"),
        "2149040F6052": ("OD錠4mg", "4mg1錠"),
        "2149040F7059": ("OD錠8mg", "8mg1錠"),
        "2149040F8055": ("OD錠12mg", "12mg1錠"),
    }),
    "concerta-tablets": ("コンサータ錠", "メチルフェニデート塩酸塩", "ヤンセンファーマ", "ヤンセンファーマ", {
        "1179009G1022": ("18mg", "18mg1錠"),
        "1179009G2029": ("27mg", "27mg1錠"),
        "1179009G3025": ("36mg", "36mg1錠"),
    }),
    "azeptin": ("アゼプチン", "アゼラスチン塩酸塩", "エーザイ", "エーザイ", {
        "4490004F1021": ("錠0.5mg", "0.5mg1錠"),
        "4490004F2028": ("錠1mg", "1mg1錠"),
    }),
    "erythrocin": ("エリスロシン", {
        "6141004F1038": "エリスロマイシンステアリン酸塩",
        "6141004F2042": "エリスロマイシンステアリン酸塩",
        "6141001D1033": "エリスロマイシンエチルコハク酸エステル",
        "6141001R1120": "エリスロマイシンエチルコハク酸エステル",
        "6141001R2053": "エリスロマイシンエチルコハク酸エステル",
        "6141400D1031": "エリスロマイシンラクトビオン酸塩",
    }, "ヴィアトリス・ヘルスケア合同会社", "ヴィアトリス製薬合同会社", {
        "6141004F1038": ("錠100mg", "100mg1錠"),
        "6141004F2042": ("錠200mg", "200mg1錠"),
        "6141001D1033": ("W顆粒20%", "200mg1g"),
        "6141001R1120": ("ドライシロップ10%", "100mg1g"),
        "6141001R2053": ("ドライシロップW20%", "200mg1g"),
        "6141400D1031": ("点滴静注用500mg", "500mg1瓶"),
    }),
    "etanercept-nichiiko": ("エタネルセプトBS皮下注「日医工」",
                           "エタネルセプト(遺伝子組換え)[エタネルセプト後続2]", "日医工", "日医工", {
        "3999451G1030": ("10mgシリンジ1.0mL", "10mg1mL1筒"),
        "3999451G2037": ("25mgシリンジ0.5mL", "25mg0.5mL1筒"),
        "3999451G3033": ("50mgシリンジ1.0mL", "50mg1mL1筒"),
        "3999451G4030": ("50mgペン1.0mL", "50mg1mL1キット"),
    }),
    "xofluza": ("ゾフルーザ", "バロキサビル マルボキシル", "塩野義製薬", "塩野義製薬", {
        "6250047F1022": ("錠10mg", "10mg1錠"),
        "6250047F2029": ("錠20mg", "20mg1錠"),
        "6250047D1021": ("顆粒2%分包", "2%500mg1包"),
    }),
    "vasomet": ("バソメット", "テラゾシン塩酸塩水和物", "田辺ファーマ", "田辺ファーマ", {
        "2149023F1030": ("錠0.25mg", "0.25mg1錠"),
        "2149023F2037": ("錠0.5mg", "0.5mg1錠"),
        "2149023F3033": ("錠1mg", "1mg1錠"),
        "2149023F4030": ("錠2mg", "2mg1錠"),
    }),
    "antebate": ("アンテベート", "ベタメタゾン酪酸エステルプロピオン酸エステル", "鳥居薬品", "鳥居薬品", {
        "2646730M1059": ("軟膏0.05%", "0.05%1g"),
        "2646730N1054": ("クリーム0.05%", "0.05%1g"),
        "2646730Q1026": ("ローション0.05%", "0.05%1g"),
    }),
}
STRENGTH_SLUGS = frozenset(_STRENGTH_CATALOG)
STRENGTH_PRODUCTS = tuple(
    {"slug": slug, "label": label, "query": label.replace("「", " ").replace("」", "")}
    for slug, (label, *_) in _STRENGTH_CATALOG.items()
)


def strength_rows(product, rows):
    """原表に一意に存在し、品目情報が一致した規格だけを掲載順で返す。"""
    catalog = _STRENGTH_CATALOG.get(product.get("slug"))
    if not catalog or product.get("label") != catalog[0]:
        return []
    return match_strength_definition(catalog, rows)


def match_strength_definition(catalog, rows):
    """新規の比較候補も、公開生成と同じ照合を通す。"""
    label, ingredient, maker, seller, strengths = catalog
    base, quote, house = label.partition("「")
    by_yj = {}
    for row in rows:
        key = (row.get("YJコード") or "").strip()
        if key in strengths:
            # 不一致行を先に取り除くと、同じYJの重複を見逃す。
            by_yj[key] = None if key in by_yj else row
    matched = []
    fields = ("商品名", "規格", "一般名", "製造メーカー", "販売メーカー")
    for key, (suffix, spec) in strengths.items():
        row = by_yj.get(key)
        # 同一ブランドでも塩・エステルの異なる製品は規格ごとに一般名を照合する。
        generic = ingredient[key] if isinstance(ingredient, dict) else ingredient
        expected = (base + suffix + quote + house, spec, generic, maker, seller)
        if row and all(compact_name(row.get(field) or "") == compact_name(value)
                       for field, value in zip(fields, expected)):
            matched.append(row)
    return matched


def comparison_axis(slug, rows):
    if len(rows) >= 2 and slug in {"xofluza", "antebate"}:
        return "剤形別" if slug == "antebate" else "剤形・規格別"
    if slug in STRENGTH_SLUGS:
        return "規格別" if len(rows) >= 2 else ""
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
    if product["slug"] in STRENGTH_SLUGS:
        return bool(rows) and len(strength_rows(product, rows)) == len(rows)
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


_NAV_STYLE = "display:flex;flex-wrap:wrap;gap:0 20px"
_LINK_STYLE = ("display:inline-flex;align-items:center;min-height:44px;max-width:100%;"
               "font-weight:700;text-underline-offset:3px;overflow-wrap:anywhere")
_SUMMARY_STYLE = "padding:10px 0;cursor:pointer;font-weight:700"
NAVIGATION_CSS = (f"nav.supply-navigation{{{_NAV_STYLE}}}nav.supply-navigation a{{{_LINK_STYLE}}}"
                  f"summary.supply-navigation-title{{{_SUMMARY_STYLE}}}")


def navigation_html(folder, links, *, use_classes=False):
    if not links:
        return ""
    nav_attr = 'class="supply-navigation"' if use_classes else f'style="{_NAV_STYLE}"'
    link_attr = "" if use_classes else f' style="{_LINK_STYLE}"'
    anchors = "".join(
        f'<a href="../{folder}/{html.escape(slug)}.html" data-dsn-event="related-item-open"{link_attr}>'
        f'{html.escape(text)}</a>' for slug, text in links)
    label = "製品の供給状況" if folder == "products" else "成分の供給状況"
    nav = f'<nav aria-label="{label}" {nav_attr}>{anchors}</nav>'
    if len(links) > 2:
        title_attr = 'class="supply-navigation-title"' if use_classes else f'style="{_SUMMARY_STYLE}"'
        return (f'<details><summary {title_attr}>'
                f'製品ごとの供給状況を見る（{len(links)}件）</summary>{nav}</details>')
    return nav
