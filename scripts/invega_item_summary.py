"""規格別ページの見出しと検索用説明を、同じ確認済みメーカー案内から作る。"""

from html import escape
from unicodedata import normalize

from invega_notices import INVEGA_STRENGTHS, invega_date_label, invega_history_html, reviewed_invega


def invega_item_content(row, notices, bulletins):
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

    facts = []
    if depletion:
        facts.append(f'<p>PTP100錠のメーカー在庫消尽見込み　<strong>{escape(depletion)}</strong></p>')
    if restart_text:
        facts.append(f'<p>{escape(restart_text)}</p>')
    if current.changes and len(history.entries) > 1:
        facts.append(f'<p><strong>前回からの変更</strong>　{escape("／".join(current.changes))}</p>')
    source = (f'<a href="{escape(current.url)}" data-dsn-event="official-source-open">'
              f'{escape(notice["maker"])}の案内原文（{invega_date_label(current.date)}）</a>')
    field_report = ('<p><strong>現場からの報告</strong>　2026年12月、当サイトには3mg・6mg・9mg'
                    'すべてで入荷制限を受けているとの報告が寄せられました。</p>' if original_forecast else "")
    lead = ('<section class="stbox" aria-label="メーカーの出荷案内">'
            f'<h2>メーカー案内：{escape(heading)}</h2>{"".join(facts)}'
            f'<p>{source}　{comparison}</p>{field_report}</section>')
    return title, description, lead, timeline
