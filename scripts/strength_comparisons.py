"""販売名・規格を確認した製品の比較表。厚労省の品目区分と過去の包装案内を分離する。"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

import xofluza_item
from comparison_watch import WATCH_STYLE, watch_control
from product_navigation import strength_rows
from generate_item_pages import (
    SAWAI_OD_RELEASE, STRENGTH_PACKAGE_SOURCES, TOWA_STRENGTH_LIST, confirmed_end_label,
    esc, is_mixed_sawai_notice, is_sawai_partial_end, item_key, manufacturer_notice_needs_review,
    matching_manufacturer_notices, package_jan_markup,
    notice_date_label, notice_package_names, strict_status, supply_metadata_values, towa_od_end, transition_html,
)


def historical_package_matches(slug, rows, notice_index, bulletins):
    """過去の案内だけを掲載する2製品。別資料や包装の追加は再確認後に扱う。"""
    expected = {
        "vasomet": ("tanabe-sales-discontinuation-p20575-202603", "discontinued", "2026-03",
                    "https://medical.tanabe-pharma.com/di/file/info/ifn_5676_P20575.pdf",
                    "fb71e59dd304b70d4ba94a7e2798d8718083a75fec7b348c05dc61b48aae37ed"),
        "antebate": ("torii-antebate-lotion-limited-202412", "limited", "2024-12",
                     "https://www.torii.co.jp/iyakuDB/data/notice/ant_2412.pdf",
                     "35013f60e8ac35fd25c4ee37b3af2c43f3914a586c66a9e7762a18bfcf5284b7"),
    }
    codes = {
        "2149023F1030": ["128-65028-6"], "2149023F2037": ["128-65029-3"],
        "2149023F3033": ["128-65034-7"], "2149023F4030": ["128-65038-5"],
        "2646730Q1026": ["158143215", "158143239"],
    }
    output = {}
    if slug not in expected:
        return output
    for row in rows:
        key = item_key(row)
        matches = matching_manufacturer_notices(row, notice_index.get(key, ()), bulletins)
        if len(matches) != 1:
            continue
        match = matches[0]
        notice, target = match["notice"], match["target"]
        fields = ("id", "event_type", "announced_at", "url", "sha256")
        if (match["source_changed"] or manufacturer_notice_needs_review(notice, bulletins)
                or tuple(notice.get(f) for f in fields) != expected[slug]
                or notice["maker"] != row["製造メーカー"]
                or any(c.get("url") == notice["url"] and
                       (c.get("status") != "ok" or c.get("sha256") != notice["sha256"])
                       for c in (bulletins or {}).get("document_checks", []))):
            continue
        boxes = target.get("packages", [])
        if (not all(isinstance(b, dict) for b in boxes)
                or [b.get("unified_product_code") for b in boxes] != codes.get(key)):
            continue
        labels = [b.get("package") for b in boxes]
        if slug == "vasomet":
            if target["scope"] != "product" or labels != ["PTP100錠（10錠×10）"]:
                continue
            supply = boxes[0].get("supply", {})
            month = "2026年10月頃" if key == "2149023F1030" else "2026年12月頃"
            if (supply.get("status") != "unconfirmed" or
                    supply.get("plans") != [{"event": "stock_depletion", "timing": month}]):
                continue
        elif (key != "2646730Q1026" or target["scope"] != "package" or labels != ["10g×10本", "10g×50本"]
              or any(b.get("supply", {}).get("status") != "limited" for b in boxes)):
            continue
        output[key] = match
    return output


def comparison_packages(product, rows, evidence, xofluza_panel, source_date):
    """品目の公表区分を包装に適用しない。JANは品目詳細と同じ検証・コピー部品を使う。"""
    links, blocks, assets = {}, [], ""
    for row in rows:
        key = item_key(row)
        name = esc(unicodedata.normalize("NFKC", row["商品名"]))
        assets, jan = package_jan_markup(row, key)
        # 軟膏・クリームは下の未確認表示を共通にし、同じ説明の6回繰り返しを防ぐ。
        compact = " data-compact-unavailable" if key in {"2646730M1059", "2646730N1054"} else ""
        jan = jan.replace(" data-detail", f' data-source-date="{esc(source_date or "")}"{compact} data-detail')
        message = "現在の包装別の出荷状況は未確認です。"
        labels = ("包装・JAN",)
        content = f'<h2>{name}</h2>'
        if product["slug"] == "xofluza" and xofluza_panel:
            if key == xofluza_item.KEY:
                labels = ("10錠は一時停止予定", "2錠は出荷継続")
                content = xofluza_panel
                message = ""
            else:
                message = "20mg錠の出荷案内の対象外です。" + message
        elif key in evidence:
            notice, target = evidence[key]["notice"], evidence[key]["target"]
            month = esc(notice_date_label(notice["announced_at"]))
            packs = esc("・".join(notice_package_names(target)))
            if product["slug"] == "vasomet":
                labels = (month, "販売中止案内・JAN")
                timing = esc(target["packages"][0]["supply"]["plans"][0]["timing"])
                note = (f'{packs}は在庫がなくなり次第、販売中止との案内です。'
                        f'当時の在庫消尽見込みは{timing}で、実際の終了日は未確認です。')
            else:
                labels = (month, "限定出荷案内・JAN")
                note = f'{packs}について、当時は限定出荷（その他）と案内されていました。'
            content += (f'<p class="sc-context">過去の案内　{esc(notice["maker"])}・{month}</p>'
                        f'<p>{note}</p><a href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
                        f'メーカーの原文　{esc(notice["title"])}</a>')
        planned = " data-planned" if key == xofluza_item.KEY and xofluza_panel else ""
        captions = "".join(f"<span>{text}</span>" for text in labels)
        links[key] = (f'<a class="sc-source" href="#packages-{key}"{planned} aria-label="{name}の{"、".join(labels)}">'
                      f'<span class="sc-captions">{captions}</span><span aria-hidden="true">↓</span></a>')
        text = f'<p class="sc-help">{message}</p>' if message else ""
        blocks.append(f'<div class="intent sc-pack" id="packages-{key}" tabindex="-1">'
                      f'{content}{text}{jan}<a class="packages-back" href="#comparison-{key}" '
                      f'aria-label="{name}の比較に戻る">比較に戻る</a></div>')
    return links, "".join(blocks), assets


PACKAGE_STYLE = """
.sc .sc-pack h2{font-size:18px;margin-bottom:8px}
.sc .sc-row a.sc-source{flex-wrap:nowrap;max-width:100%;font-size:14px}
.sc .sc-source>.sc-captions{display:flex;flex-wrap:wrap;gap:0 10px;text-decoration:none}
.sc .sc-captions>span{color:inherit;font-weight:700;text-decoration:underline}
.sc .sc-source[data-planned]{padding:4px 8px;border-radius:7px;
 background:#fff1e3;color:#823907;box-shadow:inset 0 0 0 1px #e5ad73}
.sc .sc-source[data-planned] span{color:inherit}
:root[data-winter-appearance="dark"] .sc .sc-source[data-planned]{
 background:#422e20;color:#ffdaa9;box-shadow:inset 0 0 0 1px #81562f}
.sc .sc-pack .issuer,.sc .sc-pack .links{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px}
.sc .sc-pack .original{background:#204fb7;color:#fff;border-radius:8px;padding:6px 12px;text-decoration:none}
.sc .sc-pack .pack-source a{display:flex}
.sc .sc-pack p{font-size:15px;line-height:1.65}.sc .sc-pack p.sc-help{margin:7px 0}
.sc .sc-pack .packages-back{font-size:14px}
.sc .sc-pack .sc-context{font-weight:700}
.sc .sc-pack dsn-package-jans:not(:empty){margin-top:8px}
"""


def short_name(label, row):
    base, quote, house = label.partition("「")
    return unicodedata.normalize('NFKC', row['商品名']).removeprefix(base).removesuffix(quote + house)


def split_strength(label, row):
    name = short_name(label, row)
    # 容量が同じでもデバイスが違う。販売名の末尾まで検証済みの規格から分ける。
    if label == "エタネルセプトBS皮下注「日医工」":
        device = re.fullmatch(r"(\d+mg)(シリンジ|ペン)\d+[.]\d+mL", name)
        if device:
            return device[2], device[1]
    if label == "エリスロシン" and name.startswith("ドライシロップ"):
        return "ドライシロップ", name.removeprefix("ドライシロップ")
    form = re.match(r'[^0-9]*', name)[0]
    return ("普通錠" if "「" in label and form == "錠" else form), name[len(form):]


def strength_names(label, rows):
    """実際に掲載する内訳から規格を組み立てる。欠けた規格を見出しに残さない。"""
    forms = {}
    for row in rows:
        form, amount = split_strength(label, row)
        forms.setdefault(form, []).append(amount)
    return '・'.join(form + '・'.join(amounts) for form, amounts in forms.items())


def status_text(row):
    raw = row.get("供給状況", "").strip()
    return re.sub(r'^[①-⑤]', '', raw) if strict_status(raw) else "公表区分未確認"


def notice_label(match):
    event = match["notice"]["event_type"]
    notice_id = match["notice"].get("id")
    if notice_id in {"viatris-erythro-reopening-202612", "viatris-erythro-iv-202604",
                     "nichiiko-etanercept-50-pen-202611", "nichiiko-etanercept-50-syringe-202609"}:
        packs = match["target"].get("packages", [])
        statuses = {p.get("supply", {}).get("status") for p in packs if isinstance(p, dict)}
        if statuses == {"normal"}:
            return "通常出荷へ"
        if statuses == {"limited"}:
            return "出荷再開・限定出荷" if notice_id == "nichiiko-etanercept-50-pen-202611" else "限定出荷継続"
    if notice_id == SAWAI_OD_RELEASE:
        return "限定出荷解除"
    if notice_id == TOWA_STRENGTH_LIST:
        return "包装別の出荷状況"
    if notice_id == "janssen-concerta-limited-202612":
        return "限定出荷継続"
    if confirmed_end_label(match["target"], match["notice"]):
        return "・".join(notice_package_names(match["target"])) + "の販売中止"
    if event == "discontinued" and "一部包装" in match["notice"].get("title", ""):
        return "一部包装の販売中止"
    return {"discontinued": "販売中止の案内", "limited": "限定出荷の案内"}.get(event, "包装別の案内")


def sales_history(current, matches, bulletins):
    """出荷一覧と販売終了は別の事実。同じ規格の確認済み資料を、資料別に区別する。"""
    if current["notice"].get("id") not in STRENGTH_PACKAGE_SOURCES:
        return None
    if bulletins is None:
        return ""
    sections = []
    active = set(notice_package_names(current["target"]))
    for match in sorted(matches, key=lambda m: m["notice"]["announced_at"], reverse=True):
        n, t = match["notice"], match["target"]
        if (n["event_type"] != "discontinued" or n["announced_at"] >= current["notice"]["announced_at"]
                or match["source_changed"] or manufacturer_notice_needs_review(n, bulletins)
                or t.get("seller") or t.get("yj_code") != current["target"]["yj_code"]):
            continue
        names = notice_package_names(t)
        if towa_od_end(n) and t["scope"] == "product" and set(names) == active:
            # 在庫終了予定月を出荷停止日や販売終了日の代わりに使わない。
            dates = {}
            for package in t["packages"]:
                for plan in package["supply"]["plans"]:
                    if plan["event"] == "stock_depletion":
                        dates.setdefault(plan["timing"], []).append(package["package"])
            body = "在庫限りで販売中止"
            if dates:
                body += "。在庫終了予定は" + "、".join(
                    "・".join(dates[day]) + "が" + day.removesuffix("（予定）") for day in sorted(dates))
            elif all("在庫なし" in p["supply"].get("note", "") for p in t["packages"]):
                body += "。上記の包装は当時「在庫なし」と記載"
        else:
            if is_mixed_sawai_notice(match):
                if not is_sawai_partial_end(match):
                    continue
                names = ["PTP140錠"]
            elif not confirmed_end_label(t, n):
                continue
            if not active.isdisjoint(names):
                continue
            body = "・".join(names) + "は販売中止（在庫消尽済み）"
        sections.append(f'<p class="sc-past"><a href="{esc(n["url"])}" data-dsn-event="official-source-open">'
                        f'{esc(notice_date_label(n["announced_at"]))}の販売中止案内</a><br>{esc(body)}。</p>')
    return "".join(sections)


def archived_package_notices(product, rows, evidence):
    """過去の回収と包装の記録。現在の出荷案内の件数や品目区分に転用しない。"""
    if product["slug"] not in ("azeptin", "pentasa"):
        return {}
    matched = {item_key(r): r for r in strength_rows(product, rows)}
    notices = {}
    if "4490004F2028" in matched:
        notices["4490004F2028"] = azeptin_end_notice()
    half = matched.get("4490004F1021")
    if half:
        # 回収情報は比較表の出荷案内欄や検索結果には出さない。
        note = ("この回収と現在の供給停止との関係は未確認です。"
                if strict_status(half.get("供給状況")) == "stopped"
                else "この回収記録から現在の包装別の出荷状況は判断できません。")
        notices["4490004F1021"] = ("", f"""<section class="intent sc-reference" id="azeptin-05mg-recall" tabindex="-1">
<h2>過去の回収（アゼプチン錠0.5mg）</h2>
<p>2019年1月8日、エーザイはPTP100錠とPTP500錠のうち、当時使用期限内だった全ロットの自主回収を開始しました。</p>
<p><strong>{note}</strong></p>
<a href="https://www.mhlw.go.jp/topics/bukyoku/iyaku/kaisyu/2018/kaisyuu2018-2-8643.html" data-dsn-event="official-source-open">厚生労働省の回収概要・対象ロット</a></section>""")
    if "2399715X1023" in matched:
        # 新しい出荷案内が登録されてもJAN欄から参照する履歴のリンク先は残す。
        has_notice = "2399715X1023" in evidence
        note = "" if has_notice else "<strong>この包装の現在の出荷状況は未確認です。</strong>"
        link = ('<a class="sc-source" href="#pentasa-enema-transfer">'
                '<span>製造販売元の変更</span><span>包装別の出荷状況は未確認 <span aria-hidden="true">↓</span></span></a>')
        section = f"""<section class="intent sc-reference" id="pentasa-enema-transfer" tabindex="-1">
<h2>ペンタサ注腸1gの製造販売元変更</h2>
<p><strong>注腸1g　100mLボトル×7本</strong></p>
<p>2025年7月1日、製造販売元が杏林製薬からフェリング・ファーマに変わりました。販売元は引き続き杏林製薬です。</p>
<p>資料の「2025年10月」は、新しい表示の製品の出荷開始予定です。{note}</p>
<a href="https://www.kyorin-medicalbridge.jp/product/information/files/202508pentasa_eneindicate.pdf" data-dsn-event="official-source-open">杏林製薬の表示変更案内（2025年8月・PDF）</a></section>"""
        notices["2399715X1023"] = ("" if has_notice else link, section)
    return notices


def azeptin_end_notice():
    # The original PDF (000008177) is no longer served. The dated index names both packs.
    # Wayback's rewritten view can redirect to a different year. Link the exact source HTML.
    url = ("https://web.archive.org/web/20210307121027id_/https://medical.eisai.jp/news/?clicklog=footer"
           "#:~:text=%E3%82%A2%E3%82%BC%E3%83%97%E3%83%81%E3%83%B3")
    link = ('<a class="sc-source" href="#azeptin-1mg-history">'
            '<span>一部包装の販売中止案内</span><span>2021年2月9日掲載 <span aria-hidden="true">↓</span></span></a>')
    section = f"""<section class="intent sc-reference" id="azeptin-1mg-history" tabindex="-1">
<h2>1mgの販売中止案内（2包装）</h2>
<ul><li>PTP280錠（28錠×10）</li><li>バラ500錠（ボトル）</li></ul>
<p><strong>PTP500錠</strong>はこの案内の対象外です。</p>
<p class="note">エーザイが2021年2月9日にお知らせ一覧に掲載しました。PDF本文と実際の販売終了日は未確認です。</p>
<a href="{esc(url)}" rel="noreferrer" data-dsn-event="official-source-open">エーザイのお知らせ一覧（保存版）</a></section>"""
    return link, section


def package_references(product, rows, evidence):
    """包装を特定できる資料。出荷案内の集計・リンク判定には含めない。"""
    if product["slug"] != "azeptin":
        return ""
    keys = {item_key(r) for r in strength_rows(product, rows)} - evidence.keys()
    details = {"4490004F1021": "0.5mg　PTP100錠・500錠",
               "4490004F2028": "1mg　PTP100錠・500錠・1,000錠"}
    title = "エーザイの電子添文（2024年6月改訂・2ページ）"
    url = "https://www.pmda.go.jp/PmdaSearch/iyakuDetail/ResultDataSetPDF/170033_4490004F1021_1_05#page=2"
    lines = "".join(f"<li>{esc(text)}</li>" for key, text in details.items() if key in keys)
    if not lines:
        return ""
    return ('<section class="intent sc-reference"><h2>資料に記載された包装</h2>'
            f'<ul>{lines}</ul><a href="{esc(url)}" data-dsn-event="official-source-open">{esc(title)}</a>'
            '<p class="note">この資料では、包装ごとの現在の出荷状況は確認できません。</p></section>')


def comparison_metadata(label, rows, evidence):
    # 規格名も出荷状況も現在表示できる行だけから作る。
    forms = list(dict.fromkeys(split_strength(label, row)[0] for row in rows))
    names = "・".join(forms) if len(forms) > 1 else strength_names(label, rows)
    summary = {}
    for row in rows:
        form = split_strength(label, row)[0] if "「" in label else ""
        summary.setdefault((form, status_text(row).split("（")[0]), []).append(row)
    status = '、'.join(f'{strength_names(label, group)}は{short}' for (_, short), group in summary.items())
    title = f"{label}{names if len(forms) == 1 else ''}の供給状況"
    has_end = any(m["notice"]["event_type"] == "discontinued" for m in evidence.values())
    if "「" in label:
        amounts = dict.fromkeys(split_strength(label, r)[1] for r in rows)
        title = f"{label}{'・'.join(amounts)}の供給状況｜{'・'.join(forms)}"
        if len(forms) > 1:
            title += "の比較"
    elif has_end:
        title += "と販売中止案内"
    if label == "ゾフルーザ" and len(forms) > 1:
        title = f"{label}{strength_names(label, rows)}の供給状況｜剤形・規格別比較"
    elif len(forms) > 1 and "「" not in label:
        axis = "剤形別" if label == "アンテベート" else "規格別"
        title += f"｜{names}の{axis}比較"
    title += "｜医薬品供給ナビ"
    # 包装別資料の対象範囲や時期を、現在の品目区分に転用しない。
    note = "規格ごとの出荷量と公表行の更新日を確認できます。"
    if evidence:
        packages = {p["package"] for m in evidence.values() for p in m["target"]["packages"]
                    if isinstance(p, dict) and p.get("package")}
        scope = next(iter(packages)) if len(packages) == 1 else "包装ごと"
        if "「" in label:
            note = f'{rows[0]["販売メーカー"]}の資料で包装別の案内も確認できます。'
        else:
            note = f'{rows[0]["販売メーカー"]}の原文で、{scope}の案内を確認できます。'
        if label == "アンテベート":
            note = "ローションの限定出荷は2024年12月の案内です。現在の包装別の出荷状況は未確認です。"
        elif label == "バソメット":
            note = "PTP100錠の販売中止案内と当時の在庫消尽見込みを掲載。実際の終了日は未確認です。"
    ingredient = f'（{rows[0]["一般名"]}）' if len({r["一般名"] for r in rows}) == 1 else ""
    description = f'{label}{ingredient}。厚労省の公表では{status}。{note}'
    return title, description


def row_date(row):
    try:
        return date.fromisoformat(row["更新日"].strip().replace('/', '-')).isoformat()
    except (KeyError, AttributeError, ValueError):
        return ""


def comparison_row(row, href, evidence, badges, *, history_link="", transition=None):
    name = unicodedata.normalize("NFKC", row["商品名"])
    key = item_key(row)
    status = strict_status(row.get('供給状況'))
    raw = status_text(row)
    short, _, qualifier = raw.partition("（")
    qualifier = f'<small>{esc(qualifier.removesuffix("）"))}</small>' if qualifier else ""
    volume = supply_metadata_values(row).get("出荷量状況") or "記載なし"
    volume = re.sub(r'^[A-D](?:プラス)?[.．]\s*', '', volume)
    emphasis = " sc-caution" if status == "ok" and volume in ("出荷量減少", "出荷停止") else ""
    updated = row_date(row)
    stamp = f'<time datetime="{updated}">{updated}</time>' if updated else '未確認'
    source = '<small class="sc-source">包装別案内は未確認</small>'
    if evidence:
        day = notice_date_label(evidence['notice']['announced_at'])
        text = notice_label(evidence)
        if evidence['notice']['event_type'] == "limited" and status != "limited":
            text = "過去の限定出荷案内"
        source = (f'<a class="sc-source" href="#packages-{key}" aria-label="{esc(name)}の{text}、{day}">'
                  f'<span>{text}</span><span>{day} <span aria-hidden="true">↓</span></span></a>')
    if history_link:
        source = source + history_link if evidence else history_link
    base, quote, house = name.partition("「")
    house_html = f'<span class="sc-house">{esc(quote + house)}</span>' if quote else ""
    return f"""<li class="sc-row" id="comparison-{key}" tabindex="-1">
<div class="sc-drug"><a class="sc-name" href="{esc(href)}" data-dsn-event="related-item-open">{esc(base)}{house_html}</a>
{source}</div>
<div class="sc-status"><strong class="sc-badge sc-{status}">{esc(short)}</strong>{qualifier}{badges}</div>
<div class="sc-date{emphasis}"><span>{esc(volume)}</span><small>公表行更新 {stamp}</small>{transition_html(transition)}</div>
{watch_control(key, name)}
</li>"""


def comparison_list(label, rows, entries, package_link):
    """同じmg数でも普通錠とOD錠を別の見出しにし、収録のある剤形にだけリンクする。"""
    labels = ('<div class="sc-labels" aria-hidden="true"><span>販売名・メーカー案内</span>'
              '<span>厚労省の区分</span><span>出荷量状況・更新日</span><span>監視リスト</span></div>')
    def listing(items):
        return f'{labels}<ul class="sc-list" role="list">{"".join(items)}</ul>'
    erythrocin = label == "エリスロシン"
    if "「" not in label and not erythrocin:
        return listing(entries)
    groups = {}
    for row, entry in zip(rows, entries):
        form, _ = split_strength(label, row)
        groups.setdefault(form, []).append(entry)
    sections, tabs = [], []
    for form, items in groups.items():
        # 成分名だけの検索は、他の成分も含む配合剤に一致する。販売名の剤形まで含める。
        base, _, house = label.partition("「")
        qualifier = ("錠" if form == "普通錠" else form)
        if form in {"シリンジ", "ペン"}:
            qualifier = " " + form
        query = (base + qualifier + " " + house.removesuffix("」")).strip()
        jan = package_link(query, f"{form}のJANを見る")
        anchor = "form-" + {"普通錠": "standard", "OD錠": "od", "シリンジ": "syringe", "ペン": "pen",
                            "錠": "tablet", "W顆粒": "granules", "ドライシロップ": "dry", "点滴静注用": "iv"}[form]
        generic = ""
        if erythrocin:
            names = dict.fromkeys(r["一般名"] for r in rows if split_strength(label, r)[0] == form)
            generic = f'<p class="sc-help">一般名　{esc("・".join(names))}</p>'
        tabs.append(f'<a href="#{anchor}">{esc(form)}へ<span aria-hidden="true">↓</span></a>')
        sections.append(f'<section aria-labelledby="{anchor}"><div class="sc-bar">'
                        f'<h3 class="sc-form" id="{anchor}" tabindex="-1">{esc(form)}<small>{len(items)}規格</small></h3>'
                        f'{jan}</div>{generic}{listing(items)}</section>')
    nav = f'<nav class="sc-jump" aria-label="剤形から選ぶ">{"".join(tabs)}</nav>' if len(tabs) > 1 else ""
    return nav + "".join(sections)


def comparison_intro(product, rows, source_date, source_page):
    label = product["label"]
    first = rows[0]
    generic = "剤形ごとの一般名を各欄に表示" if product["slug"] == "erythrocin" else first["一般名"]
    maker, seller = first["製造メーカー"], first["販売メーカー"]
    route = maker if maker == seller else f"製造 {maker} ／ 販売 {seller}"
    identity = f"{esc(generic)}　{esc(route)}"
    if product["slug"] == "pentasa" and maker != seller:
        identity = (f'<span>{esc(generic)}</span>　<span>製造 {esc(maker)}</span>'
                    f'　<span>販売 {esc(seller)}</span>')
    ref = (f'厚労省 {esc(source_date)}基準' if source_date else '厚労省の基準日未確認')
    return f"""<section class="sc-intro" aria-labelledby="sc-title">
<h1 id="sc-title">{esc(label)}<span>の供給状況</span></h1>
<p>{identity}</p>
<p class="sc-ref"><strong>{ref}</strong><a href="{esc(source_page)}" data-dsn-event="official-source-open">原表の掲載元<span aria-hidden="true">↗</span></a></p>
</section>"""


STYLE = """
.sc{--ink:var(--winter-ink,#142950);--sub:var(--winter-sub,#465b7e);--line:var(--winter-edge,#ccd9ef);
 --blue:var(--winter-link,#214db7);--sc-sheet:var(--winter-paper,#fff);--sc-hint:var(--winter-frost,#f4f8ff);
 font-variant-numeric:tabular-nums;overflow-wrap:anywhere;max-width:1000px}
.sc a{text-underline-offset:3px}.sc a:focus-visible,.sc button:focus-visible{outline:3px solid var(--blue);outline-offset:3px}

.sc .site{margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:4px;flex-wrap:wrap}
.sc .site a{min-height:44px;display:inline-flex;align-items:center;font-size:16px;text-decoration:none;color:var(--ink)}
.sc .site a:first-child::before{content:"";width:30px;height:30px;border-radius:9px;margin-right:7px;background:
 linear-gradient(white,white) center/5px 16px no-repeat,linear-gradient(white,white) center/16px 5px no-repeat,
 linear-gradient(145deg,#4f80f4,#214bbd)}
.sc .site a:last-child{color:var(--blue);font-size:14px}.sc .site a:hover,.sc-name:hover,.sc-source:hover{text-decoration:underline}
.sc-intro{background:var(--sc-sheet);padding:14px 22px 2px;border:1px solid var(--line);border-radius:14px;
 box-shadow:inset 4px 0 #4f80f4}.sc h1{font-size:clamp(23px,3vw,30px);margin:0}
.sc h1 span{display:inline-block}.sc-intro p{font-size:14px;color:var(--sub);margin:4px 0}
.sc .sc-intro h1#sc-title{font-size:clamp(1.3rem,6.6vw,1.875rem);line-height:1.35}
.sc-intro .sc-ref,.sc-tools{display:flex;flex-wrap:wrap;align-items:center;gap:0 16px}
.sc-intro .sc-ref{margin:0}.sc .sc-ref a{font-size:13px}.sc-ref strong{font-weight:600}
.sc-intro a,.sc-source,.sc-name,.sc-tools a,.sc .intent a{display:inline-flex;align-items:center;min-height:44px;flex-wrap:wrap;font-weight:700;font-size:14px}
.sc h2{font-size:19px;margin:16px 0 3px}.sc .sc-help{margin:0 0 10px;color:var(--sub);font-size:14px}
.sc .sc-bar,.sc .sc-form{display:flex;gap:10px;align-items:center;margin:0;scroll-margin-top:16px;font-size:18px}
.sc .sc-bar{justify-content:space-between;flex-wrap:wrap;margin:6px 0 0}
.sc .sc-bar a{display:inline-flex;align-items:center;font-size:14px;font-weight:700;min-height:44px}
.sc-form:before{content:"";background:#4f80f4;width:4px;height:1.1em;border-radius:2px}
.sc-form small{font-size:14px;color:var(--sub);font-weight:500}
.sc-jump{display:flex;flex-wrap:wrap;gap:10px}.sc-jump a{display:inline-flex;gap:10px;align-items:center;justify-content:center;
 min-height:44px;min-width:110px;font-size:15px;color:var(--blue);background:var(--sc-sheet);border:1px solid var(--line);
 border-radius:10px;font-weight:700;text-decoration:none}.sc-jump a:hover{text-decoration:underline}
.sc .sc-caution>span{font-weight:700;color:#854505;background:#fff0d5;border-radius:4px;padding:1px 5px}
.sc-list{list-style:none;margin:0;padding:0;background:var(--sc-sheet);border:1px solid var(--line);border-radius:14px}
.sc-row,.sc-labels{display:grid;grid-template-columns:1.55fr .83fr 1fr minmax(208px,.96fr);gap:4px 12px;align-items:center;padding:4px 18px}
.sc-labels{font-size:13px;color:var(--sub);font-weight:700}
.sc-row+.sc-row{border-top:1px solid var(--line)}
.sc-row:target,.sc [id^=packages-]:target{outline:2px solid var(--blue);outline-offset:2px;border-radius:10px}
.sc-row,.sc [id^=packages-],.sc #packageSnapshotTitle{scroll-margin-block-start:16px}
.sc-name{font-size:17px;font-weight:800;text-decoration:none;line-height:1.5;word-break:keep-all;overflow-wrap:anywhere}
.sc-name .sc-house{display:inline-block;font-size:.91em;max-width:100%}
.sc-source{gap:0 6px;font-size:13px;text-decoration:none;line-height:1.5}
.sc-source>span:first-child{text-decoration:underline}.sc-source>span+span{font-weight:500;color:var(--sub)}
.sc-drug{display:flex;flex-direction:column;align-items:flex-start}
.sc-row small,.sc .note{display:block;color:var(--sub);font-size:13px}
.sc-status,.sc-date{font-size:14px}.sc-badge{display:inline-block;font-size:15px;background:var(--sc-hint);
 border-radius:6px;padding:3px 10px;font-weight:800}
.sc-status .tag{display:block;width:fit-content;max-width:100%;margin-top:4px;white-space:normal}
.sc-row .recent-transition{display:flex;align-items:baseline;flex-wrap:wrap;flex-basis:100%;gap:0 10px;margin-top:3px;font-size:13px;color:var(--ink)}
.sc-ok{background:#dff6ec;color:#125c3f}.sc-limited{background:#fff0d5;color:#7d4600}
.sc-stopped,.sc-ended{background:#ffe6e8;color:#97232c}
.sc .intent{background:var(--sc-sheet);margin-top:20px}.sc .intent .sc-context{font-size:14px;color:var(--sub);margin:0}.sc .intent h2{margin-top:0}
.sc .intent h4{margin:12px 0 0}.sc .intent h4 a{font-size:16px}
.sc .intent .sc-past{font-size:14px;padding:0 12px 9px;background:var(--sc-hint);border-left:3px solid var(--line)}
.sc .intent .sc-past a{min-height:40px}.sc .sc-reference h2{font-size:17px}
.sc .intent ul{margin:0;padding-left:1.4em}.sc .intent p{margin:5px 0}
.sc .intent h3{border-top:1px solid var(--line);padding-top:15px;font-size:17px}
.sc .intent li{margin-bottom:6px;font-size:15px}.sc .page-share{margin:0}
.sc-tools{margin:15px 0}.sc-tools .page-share-status:empty{display:none}
.sc .sc-disclaimer{margin:8px 0 10px;color:var(--sub);font-size:13px}
@media(max-width:819px){
 .wrap.sc{padding:12px 12px 40px}.sc-labels{display:none}
 .sc .site{margin-bottom:6px}.sc-intro{padding:11px 14px 2px}.sc-intro p{font-size:13px;margin-bottom:0}
 .sc-row .sc-source{align-self:center}.sc-name .sc-house{font-size:14px;font-weight:600}
 .sc-jump{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.sc-jump a{min-width:0;gap:4px}.sc .sc-form{font-size:17px}
 .sc-row{grid-template-columns:minmax(0,1fr) minmax(108px,auto);grid-template-areas:'name status' 'date date' 'source watch';padding:6px 13px 10px;gap:3px 5px}
 .sc-drug{display:contents}.sc-name{grid-area:name;font-size:16px}.sc-source{grid-area:source}
 .sc-status{grid-area:status;text-align:end}.sc-date{grid-area:date;display:flex;flex-wrap:wrap;gap:0 10px;align-items:center}
 .sc-status .tag{margin-inline-start:auto;max-width:108px}
 .sc-row [data-comparison-watch]:not([hidden]){display:contents}
 .sc-row [data-watch-key]{grid-area:watch;justify-self:end;max-width:min(148px,43vw)}
 .sc-row [data-watch-link]{grid-row:4;grid-column:2;justify-self:end}
 .sc-row :is([role=status]:not(:empty),[data-watch-target]){grid-row:4;grid-column:1;font-size:13px;color:var(--sub)}
 .sc .intent{padding:15px}.sc .sc-help{font-size:13px}.sc-row small{font-size:12px}
 .sc-row .sc-date small{font-size:13px}.sc-date{margin-bottom:4px}
}
@media(max-width:370px){
 .sc-intro .sc-ref{gap:0 6px}.sc-intro .sc-ref,.sc .sc-ref a{font-size:12px}
 .sc-row{padding:7px 9px 10px}.sc-row [data-watch-key]{font-size:13px;padding-inline:5px}
 .sc-row .sc-name{font-size:15px}.sc-badge{font-size:14px;padding:3px 7px}
 .sc-row{grid-template-columns:1fr auto}.sc-row .sc-date small{font-size:12px}
}
@media(max-width:355px){
 .sc-row{grid-template-columns:minmax(0,1fr) auto;grid-template-areas:'name name' 'status watch' 'date date' 'source source'}
 .sc-status{text-align:left}.sc-status small{display:inline-block;margin-left:4px}.sc-date{margin:0}
 .sc-status .tag{margin-inline-start:0}
 .sc-row :is([role=status]:not(:empty),[data-watch-target],[data-watch-link]){grid-row:5}
 .sc-row [data-watch-key]{max-width:138px}
}
@media print{.sc [data-comparison-watch],.sc .page-share{display:none}.sc-row{break-inside:avoid}}
""" + WATCH_STYLE
