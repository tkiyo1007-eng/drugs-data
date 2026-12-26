"""問い合わせ品目の冒頭。厚労省の見込みと、日付付きのメーカー案内を区別する。"""
from html import escape

from inquiry_products import additional_sources, is_inquiry_row

EDITED = "2026-12-27"
SUPPLY = {"limited", "stopped", "supply", "resumed", "resumption_planned"}


# 同じ原文に中止対象と継続包装の両方がある。対象欄・検索説明だけを絞り、
# 本文の包装別詳細には、継続側も含む資料の記録を残す。
_MIXED = {
    ("shionogi-steroid-50ampoule-discontinuation-202601", "2456405D1027"): "087002676",
    ("shionogi-steroid-50ampoule-discontinuation-202601", "2456405D2023"): "087002690",
    ("sawai-aroti-limited-package-discontinuation-202305", "2123014F2228"): "080039136",
    ("towa-tamsulosin-od-02-package-consolidation-202206", "2590008F2162"): "155536065",
}


def action_target(notice, target):
    code = _MIXED.get((notice.get("id"), target.get("yj_code")))
    if not code:
        return target
    selected = [p for p in target["packages"] if isinstance(p, dict)
                and p.get("unified_product_code", "").replace("-", "") == code]
    return dict(target, packages=selected)


def forecast(status, release, outlook):
    if status not in {"limited", "stopped"}:
        return ""
    label = "解除見込み" if status == "limited" else "解消見込み"
    if outlook:
        period, url = outlook
        return (f'{label}　<a href="{escape(url)}" data-dsn-event="official-source-open">'
                f'{escape(period)}（原表）</a>')
    text = {"ウ. 未定": "未定", "エ. －": "時期の記載なし（－）",
            "ア. あり": "あり（具体的な時期は未確認）"}.get(release, release or "記載なし")
    return f'{label}　<strong>{escape(text)}</strong>'


def document(label, url, content, title=""):
    detail = f' title="{escape(title)}"' if title else ""
    return ('<div class="inq-source">' + content
            + f'<a href="{escape(url)}"{detail} data-dsn-event="official-source-open">{escape(label)} ↗</a></div>')


def notice_summary(match, valid_supply, plan_labels):
    notice, target = match["notice"], match["target"]
    sale = notice["event_type"] == "discontinued"
    # 見出しの「限定出荷解除」等が別規格向けの場合がある。対象行にある事実だけを使用。
    lines = {}
    seller = f'（{target["seller"]}取扱分）' if target.get("seller") else ""
    for p in action_target(notice, target)["packages"]:
        label = p["package"] if isinstance(p, dict) else p
        supply = p.get("supply") if isinstance(p, dict) else None
        parts = []
        if valid_supply(supply):
            if supply.get("reference_only"):
                parts.append(supply.get("note"))
            elif supply.get("status_text"):
                parts.append(supply["status_text"])
            parts.extend(f'{plan_labels[plan["event"]]}　{plan["timing"]}' for plan in supply["plans"])
        # 同一の中止案内には販売継続包装も載る。中止時期や区分のない包装を
        # 文書の種類だけで中止対象に含めない。
        if not parts:
            if notice.get("id") == "hisamitsu-menoaid-48-discontinued-20260525" and valid_supply(supply):
                parts.append(supply.get("note"))
            else:
                continue
        lines.setdefault(" ／ ".join(filter(None, parts)), []).append(label)
    heading = "販売中止の案内" if sale else "出荷に関する案内"
    if lines:
        body = "".join(f'<p><strong>{escape("・".join(labels))}</strong>　{escape(text)}</p>'
                       for text, labels in lines.items())
    else:
        body = '<p>包装別の出荷状況は未確認です。</p>'
    if any("予定" in text for text in lines) and sale:
        body += '<p><small>予定時期と実際の販売終了日は異なる場合があります。</small></p>'
    maker, day = notice["maker"], notice["announced_at"]
    label = f'{maker}の原文（{day}）'
    return document(label, notice["url"],
                    f'<p>{heading}{escape(seller)} <small>資料時点</small></p>{body}', notice.get("title", ""))


def sources(row, matches, trusted, review, valid_supply, plan_labels):
    if not trusted:
        return '<p>メーカー案内は原文を再確認中です。</p>'
    # 固定版の補足は、日付・出典付きの履歴としてだけ表示する。
    extras = additional_sources(row)
    results = [document(label, url, f'<p>{escape(note)}</p>') for label, url, note in extras]
    for kinds in (SUPPLY, {"discontinued"}):
        candidates = [m for m in matches if m["notice"]["event_type"] in kinds]
        if not candidates:
            continue
        day = max(m["notice"]["announced_at"] for m in candidates)
        for match in candidates:
            notice = match["notice"]
            if not day.startswith(notice["announced_at"]):
                continue
            # 変更された最新資料を除いて旧版を復活させない。
            if match["source_changed"] or review(notice):
                results.append('<p>メーカー原文の再確認待ちです。</p>')
                continue
            if (extras and not match["target"]["packages"] and kinds == SUPPLY
                    and day[:7] < "2026-12"):
                # 12月17日版を補足した東和薬品の旧一覧は重ねない。続報は残す。
                continue
            results.append(notice_summary(match, valid_supply, plan_labels))
    return "".join(results) or '<p>包装別の出荷状況は未確認です。</p>'


def summary(row, status, day, release, outlook, *, has_jan=False, documents=""):
    if not is_inquiry_row(row) or status not in ("limited", "stopped", "ok"):
        return ""
    label = {"limited": "限定出荷", "stopped": "供給停止", "ok": "通常出荷"}[status]
    timing = forecast(status, release, outlook)
    note = f'<span>{timing}</span>' if timing else '<span>包装により状況が異なる場合があります。</span>'
    jump = '<a href="#item-jans">包装別のJAN・コピーへ ↓</a>' if has_jan else ""
    return ('<section class="inq-answer" aria-label="品目全体の区分と包装の確認">'
            f'<div class="inq-key"><strong>{label}</strong>{note}</div>'
            f'<p class="inq-date">厚労省・品目全体　{escape(day or "基準日未確認")}'
            f'{"基準" if day else ""}</p>{documents}{jump}</section>')


STYLE = """<style>
.wrap .inq-answer{margin:12px 0;padding:10px 14px;border-left:4px solid #4f80f4;border-radius:6px;background:#eef5ff;color:#15365d;font-size:.95rem;line-height:1.55;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.wrap .inq-answer p{margin:0;color:inherit;font-size:inherit}
.wrap .inq-answer .inq-date,.wrap .inq-answer small{font-size:.86rem;color:#445e82}
.inq-answer .inq-key{display:flex;flex-wrap:wrap;gap:0 16px;align-items:baseline}
.inq-key>strong{font-size:1.04rem}
.inq-answer .inq-source{margin:7px 0 0;padding-top:7px;border-top:1px solid #bbcfea}
.wrap .inq-answer a{color:#184ba7;text-decoration:underline;text-underline-offset:3px;font-weight:700}
.inq-answer>a,.inq-answer .inq-source>a{display:inline-flex;align-items:center;min-height:44px}
.inq-answer a:focus-visible{outline:3px solid currentColor;outline-offset:2px}
@media(prefers-color-scheme:dark){
.wrap .inq-answer{background:#152e4f;color:#f4f8ff}
.wrap .inq-answer a{color:#a6d3ff}
.wrap .inq-answer .inq-date,.wrap .inq-answer small{color:#ccdef4}
.inq-answer .inq-source{border-color:#4c6788}}
</style>"""
