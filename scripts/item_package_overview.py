"""問い合わせの多い製品の個別ページ。照合は検索・規格比較と同じ原文データから行う。"""
from html import escape
from urllib.parse import urlsplit

EDITED = "2026-12-24"
PRODUCTS = {"invega", "hilnamin", "movicol", "juvela-ointment", "ludiomil",
            "kenacort-a-injection", "teramuro"}


def for_pages(site, rows, notices, bulletins):
    # 個別ページは比較ページより先に生成する。前回の配信JSONは使用しない。
    from featured_package_guide import build_items, read_boxes, IDENTITY, text
    from generate_item_pages import ZICTOR_KEY

    keys = [(row.get("YJコード") or "").strip() for row in rows]
    # 追加で必要なJAN情報はジクトルのみ。全品目のJANをメモリに保持しない。
    boxes = read_boxes(site, {ZICTOR_KEY})
    items = build_items(site, rows, notices, bulletins)
    result = {key: item for key, item in items.items() if item["slug"] in PRODUCTS}
    # ジクトルの「70枚」は入数が2種類。JANの140枚にはどちらの案内も転用しない。
    if keys.count(ZICTOR_KEY) == 1:
        row = rows[keys.index(ZICTOR_KEY)]
        record = boxes.get(ZICTOR_KEY)
        same = record and all(record.get(k) == text(row.get(field)) for k, field in IDENTITY.items())
        result[ZICTOR_KEY] = dict(slug="zictor", has140=bool(same and any(
            text(box.get("package")) == "140枚" for box in record["boxes"])))
    return result


def reference(p):
    url = urlsplit(p["url"])
    if url.scheme != "https" or not url.hostname:
        raise ValueError("包装別案内の原文URLを確認してください")
    label = "旧添付文書" if p.get("sourceKind") == "archived-insert" else p.get("sourceIssuer", "原文")
    if label not in {"原文", "旧添付文書"}:
        label += "の原文"
    return (f'<a href="{escape(p["url"])}" data-dsn-event="official-source-open">'
            f'{escape(label)}（{escape(p["date"])}）</a>')


def details(p):
    status = p["status"]
    if p.get("referenceOnly"):
        return escape(p["note"]) or "現在の出荷状況は未確認です。"
    if not status:
        return "未確認"
    # 旧資料で確認した販売終了は履歴。出荷制限や消尽予定は現在の状態に置き換えない。
    if p["date"][:4] < EDITED[:4] and not status.startswith(("販売終了", "販売中止")):
        return f'<strong>現在の出荷状況は未確認</strong><small>当時の案内　{escape(status)}</small>'
    return f'<strong>{escape(status)}</strong>'


def table(item):
    packages = item["packages"]
    if not packages:
        return ""
    heading = "包装別の出荷状況"
    if any(p["status"].startswith(("販売中止", "販売終了")) for p in packages):
        heading += "と販売終了の記録"
    rows, sources = [], {}
    for p in packages:
        link = reference(p)
        sources.setdefault(link, len(sources) + 1)
        suffix = "".join(f'<small>{escape(plan["label"])}　{escape(plan["timing"])}</small>'
                         for plan in p["plans"])
        if item["slug"] == "ludiomil" and not p.get("referenceOnly") and p.get("note"):
            suffix += f'<small>{escape(p["note"])}</small>'
        label = escape(p["label"])
        if "移管前包装" in p["status"]:
            label += '<small>移管前</small>'
        elif p.get("seller"):
            label += f'<small>{escape(p["seller"])}販売</small>'
        rows.append((label, details(p) + suffix, sources[link]))

    def marker(n):
        return f'<sup>※{n}</sup>' if len(sources) > 1 else ""
    lines = "".join(f'<tr><th scope="row">{label}{marker(n)}</th><td>{answer}</td></tr>'
                    for label, answer, n in rows)
    links = "".join(f'<span>{marker(n)}{link}</span>' for link, n in sources.items())
    return ('<section id="package-supply" aria-labelledby="packHeading">'
            f'<h2 id="packHeading">{heading}</h2>'
            '<table aria-labelledby="packHeading"><thead><tr><th scope="col">包装</th>'
            f'<th scope="col">資料時点の案内</th></tr></thead><tbody>{lines}</tbody></table>'
            f'<div class="pack-source">{links}</div></section>')


def panel(item, overview):
    """専用の案内はそのまま活用し、対象外の包装に限り補う。"""
    slug = item["slug"]
    if slug in {"ludiomil", "teramuro"}:
        return table(item)
    if slug == "movicol":
        return ""  # LD・HDの専用表示にJANと注意を集約済み。
    if slug == "invega":
        # 100錠は既存の規格別案内がページ先頭にある。
        old = [p for p in item["packages"] if p.get("referenceOnly")
               and p.get("sourceKind") == "archived-insert" and p["label"] == "PTP1000錠"]
        if len(old) != 1:
            return ""
        return ('<section id="package-supply" aria-labelledby="packHeading">'
                '<h2 id="packHeading">PTP1,000錠の記録</h2>'
                f'<p>{details(old[0])}</p><div class="pack-source">{reference(old[0])}</div></section>')
    if not overview:
        return ""
    if slug == "zictor" and item["has140"]:
        overview = overview.replace('</dl>', '</dl><p><strong>140枚</strong>　現在の包装別の出荷状況は未確認です。</p>', 1)
    return overview.replace('<section ', '<section id="package-supply" ', 1)


STYLE = """<style>
main .card #package-supply{margin:12px 0 16px;padding:12px clamp(10px,2vw,18px);border:1px solid #b6cbee;border-top:3px solid #4f80f4;border-radius:12px;overflow-wrap:anywhere}
#package-supply .pack-source{gap:0 1em;justify-content:flex-start;color:inherit}
#package-supply .pack-source span{max-width:100%}
#package-supply .pack-source a{line-height:1.45;padding-block:4px}
#package-supply table{border-collapse:collapse;width:100%}
#package-supply table th{white-space:normal;width:36%}
#package-supply table th+th{width:auto}
#package-supply table :is(td,th){text-align:left;line-height:1.55;padding:7px 6px;border-bottom:1px solid #bfd1ee}
#package-supply sup{font-size:.75rem;white-space:nowrap;margin-inline:3px}
#package-supply small{line-height:1.55;font-size:.875rem}
#package-supply tbody th small{font-weight:400}
#package-supply h2{padding:0;border:none}
#package-supply ul{margin:6px 0 0;list-style:none;padding:0}
#package-supply li,#package-supply .package-brief-lines>div{border-top:1px solid #b6cbee;padding-block:7px;line-height:1.55}
#package-supply li::first-line{font-weight:700}
#package-supply .pack-jan-link{display:flex;align-items:center;min-height:44px;width:fit-content;font-weight:700;font-size:.9375rem}
#item-jans{scroll-margin-top:16px}
main .summary p>a[data-dsn-event="official-source-open"],main .summary p>a[href="limited.html?outlook=1"]{display:inline-flex;align-items:center;min-height:44px}
.card #package-supply .pack-source+ h2+table th:first-child{width:51%}
html.season-winter[data-winter-appearance="dark"] main .card .stbox.delist-box{color:#ffdfb4}
#package-supply .pack-source sup{display:inline-block}
#package-supply .pack-source a{vertical-align:middle}
#package-supply table tbody :is(td,th):not(:first-child){text-align:left}
#package-supply .pack-source a:focus-visible,#package-supply .pack-jan-link:focus-visible{outline:3px solid currentColor;outline-offset:2px}
@media(max-width:480px){main .card #package-supply{margin-inline:-6px}#package-supply table :is(td,th){padding-inline:3px}}
html.season-winter[data-winter-appearance="dark"] :is(main .card #package-supply,#package-supply table :is(td,th)){border-color:#486388}
</style>"""
