"""同じ成分・規格の錠剤2品目。厚労省の品目区分と資料当時の包装情報を分ける。"""
from datetime import date
from html import escape
import re
from unicodedata import normalize

from item_supply_answers import notice_signature

EDITED = "2026-12-28"
LEVO = "1172014F2120"
HIL = "1172014F2139"
KEYS = frozenset({LEVO, HIL})
_INGREDIENT = "レボメプロマジンマレイン酸塩"
_PRODUCTS = {
    LEVO: ("レボトミン錠25mg", "田辺ファーマ", "levotomin"),
    HIL: ("ヒルナミン錠(25mg)", "共和薬品工業", "hilnamin"),
}
# 原文自体の変更と、同一の原文に対する照合内容の訂正を別々に検出する。
_REVIEWED = {
    LEVO: ("tanabe-levotomin-p20615-202607", "2026-07",
           "https://medical.tanabe-pharma.com/di/file/info/ifn_5716_P20615.pdf",
           "b0a6025caac737866fa8e1008546dc4ccb9c852b5df0707de995a5a122cd7f41",
           "ade2497be3d1d2853bea69670b644df60e0aafb424a5210e2205e1abd7283e27"),
    HIL: ("amel-hilnamin-tablets-current-packs-20261201", "2026-12-01",
          "https://www.amel-di.com/medical/di/download/supplystatuslist",
          "81be3bfdc4cb5161735d78ca83d124e9d00b42ced0eedae3e5cfcffb38e89484",
          "88c9a80de3df0a0772f85c347c8dc5309fac2414db73ec1eb77e19692ad62471"),
}


def _same_item(row, key):
    name, maker, _ = _PRODUCTS[key]
    fields = ("商品名", "製造メーカー", "販売メーカー", "一般名", "規格")
    return (row.get("YJコード", "").strip() == key and
            tuple(normalize("NFKC", row.get(f) or "").strip() for f in fields)
            == (name, maker, maker, _INGREDIENT, "25mg1錠"))


def _reviewed(pages, key, row, notices, bulletins):
    """新しい案内・同日別案内・原文の再確認待ちを、旧版で埋めない。"""
    ident, day, url, digest, signature = _REVIEWED[key]
    if bulletins is None:
        return None
    # 月だけの資料と同じ月の日付付き資料には前後を付けられない。
    recent = []
    for n in notices:
        when = n.get("announced_at")
        if not when:
            return None
        if when >= day or day.startswith(when):
            recent.append(n)
    if len(recent) != 1:
        return None
    doc = recent[0]
    if ((doc.get("id"), doc.get("announced_at"), doc.get("url"), doc.get("sha256"))
            != (ident, day, url, digest)):
        return None
    if sum(1 for t in doc.get("targets", []) if t.get("yj_code") == key) != 1:
        return None
    matches = pages.matching_manufacturer_notices(row, recent, bulletins)
    if (len(matches) != 1 or matches[0]["source_changed"]
            or pages.manufacturer_notice_needs_review(doc, bulletins)
            or notice_signature(doc, matches[0]["target"]) != signature):
        return None
    if any(i.get("url") == url and i.get("review_status") == "needs_review"
           for i in bulletins.get("items", [])):
        return None
    if any(check.get("url") == url and
           (check.get("status") != "ok" or check.get("sha256") != digest)
           for check in bulletins.get("document_checks", [])):
        return None
    return matches[0]


def _packages(pages, key, match):
    if not match:
        return '<div class="lp-pending">包装別の案内は原文を再確認中です。</div>'
    doc = match["notice"]
    packages = match["target"]["packages"]
    day = pages.notice_date_label(doc["announced_at"])
    if key == LEVO:
        # 7月の資料にある「8月3日から通常出荷」は現在の出荷状況ではない。
        timing = packages[2]["supply"]["plans"][0]["timing"]
        lines = ('<p><b>PTP100錠・<span>PTP1,000錠</span></b>在庫消尽済み</p>'
                 f'<p><b>バラ1,000錠</b>当時の消尽予定は<span>{escape(timing)}。</span>包装別の現況は未確認です。</p>')
        source = "製造販売中止予定"
        kind = "PDF"
    else:
        ptp, bottle = packages
        timing = ptp["supply"]["plans"][0]["timing"]
        lines = (f'<p><b>PTP100錠</b>{escape(ptp["supply"]["status_text"])}。'
                 f'案内時の再開予定は<span>{escape(timing)}。</span>再開の実施は未確認です。</p>'
                 f'<p><b>瓶・バラ1,000錠</b>{escape(bottle["supply"]["status_text"])}</p>')
        source = "包装別の供給一覧"
        kind = "随時更新"
    return (f'<small class="lp-boxes">{escape(day)}<br>{source}</small>{lines}'
            f'<a class="lp-original" href="{escape(doc["url"])}" data-dsn-event="official-source-open" '
            f'aria-label="メーカー原文（{kind}）{escape(doc["maker"])} {escape(day)} {escape(doc["title"])}">'
            f'<span>メーカー原文</span><span>（{kind}）<span aria-hidden="true">↗</span></span></a>')


def _column(pages, current, key, row, match, jan_keys):
    name, maker, slug = _PRODUCTS[key]
    here = current == key
    target = "" if here else f"{key}.html"
    label = escape(name).replace("錠", "錠<wbr>")
    heading = (f'<span><span>{label}</span></span>' if here else
               f'<a href="{target}" data-dsn-event="related-item-open"><span>{label} ›</span></a>')
    raw = (row.get("供給状況") or "").strip()
    status = pages.strict_status(raw) if re.fullmatch(
        r"[①-⑤]?(通常出荷|限定出荷|供給停止|販売中止)(?:（[^（）]+）)?", raw) else ""
    text = pages.STATUSES[status]["label"] if status else "区分未確認"
    volume = pages.supply_metadata_values(row).get("出荷量状況", "")
    volume = re.sub(r"^[A-D](?:プラス)?[.．]\s*", "", volume)
    jan = (f'<a href="{target}#item-jans" aria-label="{escape(name)}の包装別JANとコピー">JAN・コピー</a>'
           if key in jan_keys else "")
    return (f'<div class="lp-drug"><div><h3>{heading}</h3><small>{maker}</small></div>'
            f'<div><strong class="lp-{status}">{text}</strong>'
            f'<small>{escape(volume)}</small></div>{_packages(pages, key, match)}'
            f'<div class="lp-links">{jan}<a href="../products/{slug}.html" '
            f'aria-label="{escape(name)}の全規格を見る" data-dsn-event="related-item-open">全規格を見る</a>'
            '</div></div>')


def build(rows, generated_keys, notice_index, bulletins, *, trusted, excel_date, jan_keys=frozenset()):
    """2ページを同時に生成できる時だけ、同じ並びで比較する。"""
    if not KEYS.issubset(generated_keys):
        return {}
    import generate_item_pages as pages

    pair = {}
    for row in rows:
        key = pages.item_key(row)
        if key not in KEYS:
            continue
        if key in pair or not _same_item(row, key):
            return {}
        pair[key] = row
    if pair.keys() != KEYS:
        return {}
    try:
        stamp = date.fromisoformat(excel_date).isoformat() + "基準"
    except (TypeError, ValueError):
        stamp = "基準日未確認"
    verified = {k: _reviewed(pages, k, row, notice_index.get(k, ()), bulletins) if trusted else None
                for k, row in pair.items()}
    start = ('<section id="comparison-25mg" aria-labelledby="lp-title">'
             '<h2 id="lp-title">25mg錠の供給状況を比較</h2>'
             f'<p>厚労省・品目全体　<span>{stamp}</span></p><div class="lp-grid">')
    end = ('</div><p>包装別の情報は各資料の時点です。卸・薬局の実在庫は未確認です。'
           '薬の切り替えを勧めるものではありません。</p></section>')
    return {current: start + "".join(_column(pages, current, k, pair[k], verified[k], jan_keys)
                                   for k in (LEVO, HIL)) + end for current in KEYS}


STYLE = """<style>
#comparison-25mg{--lp-paper:#fff;--lp-ink:#152e51;--lp-muted:#435c7a;--lp-link:#184ca8;--lp-line:#c7d8ec;
margin:14px 0;padding:clamp(8px,2vw,16px);color:var(--lp-ink);background:var(--lp-paper);border:1px solid var(--lp-line);
border-radius:12px;scroll-margin-top:14px;line-height:1.48;font-size:.92rem;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#comparison-25mg h2,#comparison-25mg h3,#comparison-25mg p,#comparison-25mg small{
padding:0;margin:0;color:inherit;font-size:inherit;line-height:inherit;border:0}
#comparison-25mg h2{font-size:1.08rem}#comparison-25mg h3{font-size:1rem}
#comparison-25mg small,#comparison-25mg>p{display:block;font-size:.85rem;color:var(--lp-muted)}
#comparison-25mg .lp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin:10px 0 6px;
border-block:1px solid var(--lp-line)}
#comparison-25mg .lp-drug{min-width:0;display:grid;gap:5px;padding:9px 0 0;align-items:start}
#comparison-25mg .lp-drug:first-child{padding-right:9px;border-right:1px solid var(--lp-line)}
#comparison-25mg .lp-drug+.lp-drug{padding-left:9px}
@supports(grid-template-rows:subgrid){#comparison-25mg .lp-drug{grid-row:span 7;grid-template-rows:subgrid}
#comparison-25mg .lp-pending{grid-row:span 4}}
#comparison-25mg strong{display:inline-block;border-radius:5px;padding:3px 8px;background:#eef4fb;color:#1e436e}
#comparison-25mg .lp-limited{color:#854907;background:#fff1dc}
#comparison-25mg .lp-stopped,#comparison-25mg .lp-ended{color:#9b2635;background:#ffeaef}
#comparison-25mg .lp-ok{color:#176741;background:#e2f7ec}
#comparison-25mg .lp-boxes{border-top:1px dashed var(--lp-line);padding-top:6px}
#comparison-25mg b{display:block}#comparison-25mg p,#comparison-25mg b,#comparison-25mg small{text-wrap:pretty}#comparison-25mg p span{display:inline-block;max-width:100%}
#comparison-25mg>p:last-child{text-wrap:balance}
#comparison-25mg h3>span{display:flex;align-items:center;min-height:44px}
#comparison-25mg a{display:inline-flex;min-height:44px;align-items:center;font-weight:700;
color:var(--lp-link);font-size:inherit;text-decoration:underline;text-underline-offset:3px}
#comparison-25mg a:focus-visible{outline:3px solid var(--lp-link);outline-offset:2px}
#comparison-25mg .lp-links{display:flex;gap:0 14px;flex-wrap:wrap;align-items:center;font-size:.85rem}
#comparison-25mg .lp-original{display:flex;flex-wrap:wrap;align-self:stretch;justify-content:center;padding:4px;min-height:44px;
line-height:1.4;text-align:center;background:#1d4fab;color:white;border-radius:8px;text-decoration:none;box-sizing:border-box}
@media(max-width:480px){
#comparison-25mg .lp-original{flex-direction:column;font-size:.86rem}
#comparison-25mg .lp-links{justify-content:space-around}
#comparison-25mg .lp-drug{font-size:.88rem}}
@media(max-width:360px){
#comparison-25mg .lp-drug:first-child{padding-right:4px}
#comparison-25mg .lp-drug+.lp-drug{padding-left:4px}
#comparison-25mg .lp-boxes{font-size:.8rem}
#comparison-25mg .lp-original span[aria-hidden]{display:none}}
@media(prefers-color-scheme:dark){#comparison-25mg{--lp-paper:#12223d;--lp-ink:#f0f5ff;--lp-muted:#c5d6f0;--lp-link:#a8d2ff;--lp-line:#476080}}
.season-winter #comparison-25mg{--lp-paper:var(--winter-paper);--lp-ink:var(--winter-ink);--lp-muted:var(--winter-sub);
--lp-link:var(--winter-link);--lp-line:var(--winter-edge)}
</style>"""
