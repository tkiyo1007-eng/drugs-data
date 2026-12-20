"""規格別ページの見出しと検索用説明を、同じ確認済みメーカー案内から作る。"""

from datetime import date
from html import escape
from unicodedata import normalize

from invega_notices import INVEGA_STRENGTHS, MAKER, invega_date_label, invega_history_html, reviewed_invega


def is_invega_item(row):
    strength = INVEGA_STRENGTHS.get(row.get("YJコード"))
    return (strength is not None
            and (row.get("一般名") or "").strip() == "パリペリドン"
            and (row.get("製造メーカー") or "").strip() == MAKER
            and (row.get("販売メーカー") or "").strip() in {"", MAKER}
            and normalize("NFKC", row.get("商品名") or "").strip() == "インヴェガ錠" + strength)


def manual_invega_confirmation_note(row, notices, bulletins, as_of):
    """個別の手動確認と、補足データ全体の確認状態を混同しない。"""
    if bulletins is None or not is_invega_item(row):
        return ""
    history = reviewed_invega(row, notices, bulletins)
    if (history.current is None or history.review_note
            or any(entry.review_note for entry in history.entries)):
        return ""
    notice = history.current.notice
    if notice.get("collection_mode") != "manual":
        return ""
    try:
        checked = date.fromisoformat(notice.get("verified_at", ""))
        published = notice["announced_at"]
        published = date.fromisoformat(published + "-01" if len(published) == 7 else published)
        today = date.fromisoformat(as_of)
    except (TypeError, ValueError):
        return ""
    if not published <= checked <= today:
        return ""
    # 別包装の後続案内を含め、この品目の原典に実際の確認待ちがあれば残す。
    from generate_item_pages import matching_manufacturer_notices, manufacturer_notice_needs_review

    for match in matching_manufacturer_notices(row, notices, bulletins):
        source = match["notice"]
        if match["source_changed"] or manufacturer_notice_needs_review(source, bulletins):
            return ""
        for item in bulletins.get("items", []):
            if item.get("url") == source["url"] and (
                    item.get("review_status") != "confirmed" or item.get("hash_status") != "ok"):
                return ""
        for check in bulletins.get("document_checks", []):
            if check.get("url") == source["url"] and (
                    check.get("status") != "ok"
                    or (check.get("sha256") and check["sha256"] != source["sha256"])):
                return ""
    return (f"上記のメーカー案内は{invega_date_label(checked.isoformat())}に原文を手動確認した内容です。"
            "メーカー補足データ全体の確認は完了していません。"
            "個別の手動確認日と区別し、確認日以降の変更はメーカー原文でご確認ください。")


def invega_item_content(row, notices, bulletins, *, limited_source_date=""):
    if row.get("YJコード") not in INVEGA_STRENGTHS:
        return None
    history = reviewed_invega(row, notices, bulletins)
    if not history.entries and not history.review_note:
        return None

    name = normalize("NFKC", row["商品名"]).strip()
    comparison = '<a href="../products/invega.html">3規格を比較</a>'
    timeline = invega_history_html(history)
    current = history.current
    if current is None:
        title = f"{name}の供給状況とメーカー案内｜医薬品供給ナビ"
        description = f"{name}（PTP100錠）。{history.review_note}"
        lead = ('<section class="stbox" aria-label="メーカーの出荷案内"><h2>メーカー案内の確認状況</h2>'
                f'<p>{escape(history.review_note)}</p><p>{comparison}</p></section>')
        return title, description, lead, timeline

    notice = current.notice
    depletion = current.stock_depletion
    restart = current.shipment_resumption
    original_forecast = (notice["id"] == "janssen-invega-temporary-stop-202612"
                         and depletion and not current.status)
    if original_forecast:
        title = f"{name}の出荷停止予定｜PTP100錠は{depletion}に在庫消尽見込み｜医薬品供給ナビ"
        heading = "在庫消尽次第、出荷一時停止"
    elif current.status:
        heading = current.status
        title = f"{name}の供給状況｜PTP100錠のメーカー案内（{heading}）｜医薬品供給ナビ"
    elif depletion:
        heading = "メーカー在庫の消尽見込み"
        title = f"{name}の供給状況｜PTP100錠は{depletion}に在庫消尽見込み｜医薬品供給ナビ"
    elif restart:
        heading = "出荷再開の見通し"
        title = f"{name}の出荷再開見込み｜PTP100錠のメーカー案内｜医薬品供給ナビ"
    else:
        heading = notice["title"]
        title = f"{name}の供給状況とメーカー案内｜医薬品供給ナビ"

    description = f"{name}のPTP100錠"
    description += f"は、{depletion}にメーカー在庫が尽きる見込みです。" if depletion else "の出荷案内。"
    if current.status:
        description += f"メーカー案内の出荷状況は「{current.status}」です。"
    elif not depletion and not restart:
        description += f'{invega_date_label(current.date)}の案内「{notice["title"]}」を掲載しています。'
    if notice.get("reason"):
        description += f'{notice["maker"]}の案内では、{notice["reason"]}'
    if restart == "日程が確定次第案内（再開まで約8か月の見込み）":
        restart_text = "再開まで約8か月を見込んでおり、具体的な日程は未定です。"
    elif restart:
        restart_text = f"出荷再開の見通しは{restart}です。"
    else:
        restart_text = ""
    description += restart_text

    # 原表が限定出荷のときだけ、原表の日付と初回案内の対象包装を並べる。
    # 新たな原文が届いたら、初回の停止条件も再開見込みも引き継がない。
    highlight_pack = original_forecast and limited_source_date and is_invega_item(row)
    if highlight_pack:
        followup = "と再開見通し" if restart_text else ""
        title = f"{name}は限定出荷｜PTP100錠の出荷停止予定{followup}｜医薬品供給ナビ"
        heading = "PTP100錠の出荷停止予定"
        stop = "メーカー在庫がなくなり次第、特約店への出荷を一時停止する予定です。"
        description = (f"{name}（パリペリドン）は厚労省の{limited_source_date}版で限定出荷。"
                       f"{notice['maker']}のPTP100錠は{depletion}に在庫消尽の見込みです。"
                       f"{stop}{restart_text}")

    facts = []
    if highlight_pack:
        facts.append(f'<p>在庫消尽の見込み　<strong>{escape(depletion)}</strong></p>'
                     f'<p>{escape(stop)}</p>')
    elif depletion:
        facts.append(f'<p>PTP100錠のメーカー在庫消尽見込み　<strong>{escape(depletion)}</strong></p>')
    if restart_text:
        facts.append(f'<p>{escape(restart_text)}</p>')
    if current.changes and len(history.entries) > 1:
        facts.append(f'<p><strong>前回からの変更</strong>　{escape("／".join(current.changes))}</p>')
    source_label = "メーカー原文" if highlight_pack else notice["maker"] + "の案内原文"
    source = (f'<a href="{escape(current.url)}" data-dsn-event="official-source-open">'
              f'{escape(source_label)}（{invega_date_label(current.date)}）</a>')
    field_report = ('<p><strong>現場からの報告</strong>　2026年12月、当サイトには3mg・6mg・9mg'
                    'すべてで入荷制限を受けているとの報告が寄せられました。</p>' if original_forecast else "")
    prefix = "メーカー案内："
    if highlight_pack:
        prefix = ""
        field_report = ('<details><summary>現場からの入荷制限の報告</summary>'
                        f'{field_report}</details>')
        comparison = '<a href="../products/invega.html" data-dsn-event="related-item-open">3規格を比較</a>'
    lead = ('<section class="stbox" aria-label="メーカーの出荷案内">'
            f'<h2>{prefix}{escape(heading)}</h2>{"".join(facts)}'
            f'<p>{source}　{comparison}</p>{field_report}</section>')
    return title, description, lead, timeline
