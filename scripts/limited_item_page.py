"""Presentation for limited-shipment item pages and previously shared pilot URLs."""
from html import escape
from pathlib import Path
import re
from shutil import copyfile

from mhlw_supply_source import MHLW_SUPPLY_PAGE

PILOT_KEYS = ("2646730Q1026", "3179106F1039", "2359110B1037")
SITE = "https://kyokyu-navi.jp/"


def comparison_html(rows, note):
    if len(rows) < 2:
        return ""
    body = []
    for index, (name, href, spec, maker, status, reason, release) in enumerate(rows):
        label = escape(name)
        if index == 0:
            label += '<small>表示中の品目</small>'
        else:
            label = f'<a href="{escape(href)}" data-dsn-event="related-item-open">{label}</a>'
        identity = "｜".join(escape(x) for x in (spec, maker) if x)
        body.append(f'<tr><th scope="row">{label}<small>{identity}</small></th>'
                    f'<td>{escape(status)}</td><td>{escape(reason)}</td><td>{escape(release)}</td></tr>')
    return ('<section id="compare"><h2>同成分・同剤形の供給状況</h2>'
            f'<p>{escape(note)}適応・規格・剤形の互換性は必ず添付文書と医師・薬剤師の判断でご確認ください。</p>'
            '<section class="table-scroll" tabindex="0" aria-label="規格別比較表、横にスクロールできます">'
            '<table><thead><tr><th scope="col">品名・規格</th><th scope="col">出荷対応</th>'
            '<th scope="col">公表理由</th><th scope="col">解除・解消見込み</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></section></section>')


def other_forms_html(ingredient, form, rows, source_date):
    """別剤形は比較表から分け、説明も各品目も初期状態では折りたたむ。"""
    entries = []
    for name, href, spec, maker, status, reason, outlook in rows:
        identity = "｜".join(escape(value) for value in (spec, maker) if value)
        # 通常出荷で理由や解除時期が対象外の場合、原表の記号だけの行を作らない。
        facts = "".join(f'<span>{label}　{escape(value)}</span>'
                        for label, value in (("公表理由", reason), ("解除・解消見込み", outlook))
                        if value and value.strip() not in {"７．－", "エ. －"})
        entries.append(f'<li><a href="{escape(href)}" data-dsn-event="related-item-open">{escape(name)}</a>'
                       f'<span>{identity}</span><strong>{escape(status)}</strong>{facts}</li>')
    basis = escape(source_date) + "基準" if source_date else "基準日未確認"
    return ('<details id="other-forms"><summary>別の剤形を見る</summary>'
            f'<p><strong>{escape(ingredient)}の{escape(form)}（{len(rows)}品目）</strong></p>'
            f'<p>厚労省・品目全体　{basis}</p>'
            '<p>剤形・濃度・適応が異なることがあります。供給状況を確認するための一覧で、'
            '代替の可否や実在庫を示すものではありません。</p>'
            f'<ul>{"".join(entries)}</ul></details>')


OTHER_FORMS_STYLE = """<style>
#other-forms{margin:12px 0;scroll-margin:16px;border:1px solid var(--line);border-radius:12px;padding:0 16px;background:var(--paper,#fff);overflow-wrap:anywhere}
#other-forms summary{padding:12px 0;color:var(--blue);font-size:1rem;line-height:1.5;font-weight:700;cursor:pointer}
#other-forms :is(summary,a):focus-visible{outline:3px solid currentColor;outline-offset:2px}
#other-forms ul{list-style:none;padding:0;margin:10px 0}
#other-forms li{border-top:1px solid var(--line);padding-bottom:10px}
#other-forms a{display:inline-flex;align-items:center;min-height:44px;font-weight:700}
#other-forms :is(span,strong){display:block;font-size:.94rem}
</style>"""


def overview_html(row, name, maker, release, source_date, imported, version, updated,
                  delist, notices, shortcuts, spec_note, discontinuation_labels=(), package_overview="",
                  strength_selector="", *, product_supply_link="", item_release_outlook=None,
                  shipment_volume="", source_workbook="", notice_status="", maker_lead="", watch_control="",
                  group_od_name=False, ingredient_link="", link_to_listing=False, packaging_first=False):
    # Keep strength units together even on narrow screens.
    microgram = r"[μµ][ｇg]" if group_od_name else r"[μµ]g"
    name = re.sub(rf"[０-９0-9]+(?:[．.][０-９0-9]+)?(?:[％%]|[ｍm][ｇg]|{microgram})|(?:ＬＤ|ＨＤ|LD|HD)$",
                  r'<span class="strength">\g<0></span>', escape(name))
    if group_od_name:
        # 剤形、規格、屋号がそれぞれ途中で折り返されないようにする。
        name = re.sub(r"(?:ＯＤ|OD)錠[０-９0-9]*|「[^」]{1,6}」",
                      r'<span class="strength">\g<0></span>', name)
    source_links = []
    for match in notices:
        notice = match["notice"]
        label = "更新された原文" if match["source_changed"] else "原文"
        source_links.append(f'<a class="source-link" data-dsn-event="official-source-open" href="{escape(notice["url"])}">'
                            f'{escape(notice["maker"])}の{label} <small>文書 {escape(notice["announced_at"])}</small></a>')
    if any(m["notice"]["url"].startswith("https://www.torii.co.jp/iyakuDB/") for m in notices):
        source_links.append('<small>鳥居薬品のサイトで職種の確認があります。</small>')
    sources = "" if package_overview else f'<div class="sources">{"".join(source_links)}</div>'
    lead_packages = ""
    if packaging_first:
        lead_packages, package_overview = package_overview, ""
    links = ''.join(f'<a href="#{anchor}">{label}</a>' for anchor, label in shortcuts)
    yj = escape(row.get("YJコード") or "")
    code = f'<span>YJ {yj}</span>' if yj else ''
    caution = '<span class="caution">薬価削除予定</span>' if delist else ''
    manufacturer_status = "".join(
        f'<p><strong class="caution">{escape(label)}</strong></p>' for label in discontinuation_labels)
    release_fact = f'<div><dt>解除・解消見込み</dt><dd>{escape(release or "記載なし")}</dd></div>'
    item_date = f'品目行の更新日 {escape(updated or "記載なし")}'
    shipment_fact = ""
    details_item_date = item_date + "<br>"
    if shipment_volume:
        shipment_fact = (f'<div><dt>出荷量</dt><dd>{escape(shipment_volume)}</dd>'
                         f'<dd><small>{item_date}</small></dd></div>')
        details_item_date = ""
    workbook_link = ""
    if link_to_listing and not item_release_outlook:
        workbook_link = (f'<p class="workbook-listing"><a class="source-link" href="{MHLW_SUPPLY_PAGE}" '
                         'data-dsn-event="official-source-open">厚労省の原表掲載ページ</a></p>')
    elif source_workbook and not item_release_outlook:
        workbook_link = (f'<p><a href="{escape(source_workbook)}" data-dsn-event="official-source-open">'
                         '厚労省原表（Excel）</a></p>')
    release_source = ""
    if item_release_outlook:
        period, url = item_release_outlook
        release_fact = f'<div><dt>解除見込み（品目全体）</dt><dd>{escape(period)}</dd></div>'
        release_source = ('<p><small>包装ごとの再開時期はメーカー案内をご確認ください。'
                          f'<a href="{escape(url)}" data-dsn-event="official-source-open">厚労省原表（Excel）</a></small></p>'
                          '<p><a href="limited.html?outlook=1">解除見込みのある限定出荷品を見る</a></p>')
    manufacturer_note = f'<p><small>{escape(notice_status)}</small></p>' if notice_status else ""
    return f'''<div class="intro"><p class="maker">{escape(maker)}</p><h1>{name}</h1>
<p class="spec">{ingredient_link}<b>{escape(row.get("規格") or "規格の記載なし")}</b> {code}</p>{manufacturer_status}{strength_selector}{spec_note}</div>{maker_lead}{product_supply_link}{lead_packages}
<section class="summary" data-version="{escape(version)}" data-spec-note="{int(bool(spec_note))}" data-source="{escape(source_date)}" data-imported="{escape(imported)}">
<div class="watch-heading"><h2>厚労省の供給状況</h2>{watch_control}</div>
<div class="statusline"><strong class="status limited">{escape(row["供給状況"])}</strong>{caution}
<span>厚労省基準日 <time>{escape(source_date or "確認できません")}</time></span></div>
<dl class="facts"><div><dt>公表理由</dt><dd>{escape(row.get("理由") or "記載なし")}</dd></div>
{release_fact}{shipment_fact}</dl>{release_source}{workbook_link}
<details><summary>出典と日付</summary><p>{details_item_date}サイト取込日 {escape(imported or "確認できません")}<br>
<a href="https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html" data-dsn-event="official-source-open">厚生労働省の公表ページ</a></p></details>
<p id="freshness" role="status">表示は上記基準日時点です。</p>{manufacturer_note}</section>{package_overview}
<div class="actions"><button type="button" id="share" hidden>この品目を共有</button></div>
<p id="feedback" role="status"></p><textarea id="manualCopy" aria-label="コピー用の共有文" readonly hidden></textarea>
<nav class="jumps" aria-label="この品目の情報">{links}<a href="#itemDetails">品目の詳細</a></nav>
{sources}'''


def prepare_assets(site):
    source = Path(__file__).resolve().parents[1] / "items"
    dest = site / "items"
    if dest.resolve() != source:
        (dest / "trial").mkdir(parents=True, exist_ok=True)
        for asset in ("trial/trial.css", "trial/trial.js", "limited-detail.css"):
            copyfile(source / asset, dest / asset)


def write_pilot_links(folder, entries):
    """Previously shared URLs resolve to the current canonical item, including after recovery."""
    folder.mkdir(parents=True, exist_ok=True)
    available = {e["key"]: e for e in entries}
    items = []
    for key in PILOT_KEYS:
        path = folder / f"{key}.html"
        if key not in available:
            path.unlink(missing_ok=True)
            continue
        name = escape(available[key]["display_name"])
        href = "../" + key + ".html"
        path.write_text(f'''<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,follow">
<link rel="canonical" href="{SITE}items/{key}.html"><meta http-equiv="refresh" content="0;url={href}">
<title>{name}｜医薬品供給ナビ</title></head><body><main><a href="{href}">{name}の品目ページを開く</a></main></body></html>
''', encoding="utf-8")
        items.append(f'<li><a href="{href}">{name}</a></li>')
    (folder / "index.html").write_text(f'''<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,follow">
<link rel="stylesheet" href="trial.css"><title>品目ページのご案内｜医薬品供給ナビ</title></head><body>
<header><div class="bar"><a class="brand" href="../../"><span aria-hidden="true">✚</span>医薬品供給ナビ</a></div></header>
<main class="intro"><h1>品目ページのご案内</h1><p>試用版のデザインを限定出荷の品目ページに採用しました。</p>
<ul>{''.join(items)}</ul><a href="../limited.html">限定出荷の品目一覧を開く</a></main></body></html>
''', encoding="utf-8")
