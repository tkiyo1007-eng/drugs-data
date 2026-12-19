"""インヴェガ各規格の確認済みメーカー案内を、原文の公表日順に読む。"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from html import escape
from unicodedata import normalize


INVEGA_STRENGTHS = {"1179053G1023": "3mg", "1179053G2020": "6mg", "1179053G3026": "9mg"}
MAKER = "ヤンセンファーマ"
# 旧添付文書（MEDLEY掲載のメーカー作成PDF）。各版の1頁で承認番号、5頁で包装欄を照合。
# 改訂年月は資料の履歴。販売終了・出荷停止の日付や、その根拠として使用しない。
_INSERT_BASE = "https://s3-ap-northeast-1.amazonaws.com/medley-medicine/prescriptionpdf/800155_1179053G1023_1_"
INSERT_V5 = _INSERT_BASE + "10.pdf#page=5"
INSERT_V6 = _INSERT_BASE + "11.pdf#page=5"
# 旧添付文書にはJANの記載がない。既存索引で個別に確認したPTP1000錠だけに補足を出す。
INVEGA_1000_JANS = {"1179053G1023": "4987672105751", "1179053G2020": "4987672105775",
                    "1179053G3026": "4987672105799"}
SUPPLY_EVENTS = {"supply", "limited", "stopped", "resumed", "resumption_planned", "discontinued"}
EVENT_STATUS = {"limited": "限定出荷", "stopped": "出荷停止", "resumed": "出荷再開"}
FIELDS = (("stock_depletion", "在庫消尽見込み"), ("shipment_resumption", "出荷再開見込み"),
          ("status", "出荷対応"))
AMBIGUOUS = "公表日だけでは案内の前後を特定できません。"
PENDING = "メーカー原文を再確認中です。"


@dataclass(frozen=True)
class InvegaEntry:
    notice: dict
    stock_depletion: str = ""
    shipment_resumption: str = ""
    status: str = ""
    changes: tuple[str, ...] = ()
    context: str = ""
    review_note: str = ""

    @property
    def date(self):
        return self.notice["announced_at"]

    @property
    def url(self):
        return self.notice["url"]


@dataclass(frozen=True)
class InvegaHistory:
    entries: tuple[InvegaEntry, ...] = ()
    current: InvegaEntry | None = None
    review_note: str = ""


def _compact(text):
    return "".join(normalize("NFKC", text).split()).casefold()


def _pack_name(package):
    return _compact(package.get("package", "") if isinstance(package, dict) else package)


def _invega_target(target, issuer):
    strength = INVEGA_STRENGTHS.get(target.get("yj_code"))
    if not strength or (target.get("maker") or issuer) != MAKER:
        return False
    if _compact(target.get("product_name", "")) != _compact("インヴェガ錠" + strength):
        return False
    scope = target.get("scope")
    packages = target.get("packages") or []
    if scope == "product" and not packages:
        return True
    return scope in {"product", "package"} and any(_pack_name(p) == "ptp100錠" for p in packages)


def matching_invega_targets(notice):
    """確認済み台帳内の供給案内に限り、該当する品目全体・PTP100錠の対象を返す。"""
    if notice.get("maker") != MAKER or notice.get("event_type") not in SUPPLY_EVENTS:
        return ()
    return tuple(t for t in notice.get("targets", ()) if _invega_target(t, notice["maker"]))


def _entry(match, bulletins):
    from generate_item_pages import manufacturer_notice_needs_review

    notice, target = match["notice"], match["target"]
    if match["source_changed"] or manufacturer_notice_needs_review(notice, bulletins):
        return InvegaEntry(notice, review_note=PENDING)
    package = next((p for p in target.get("packages", ()) if isinstance(p, dict)
                    and _pack_name(p) == "ptp100錠"), {})
    supply = package.get("supply") or {}
    plans = {p["event"]: p["timing"] for p in supply.get("plans", ())}
    status = supply.get("status_text", "") if supply.get("status") != "unconfirmed" else ""
    if not supply:
        status = EVENT_STATUS.get(notice["event_type"], "")
    restart = plans.get("shipment_resumption", "")
    if not restart and notice["event_type"] in {"supply", "resumption_planned", "limited", "stopped"}:
        restart = (notice.get("expected_resumption") or {}).get("display", "")
    return InvegaEntry(notice, plans.get("stock_depletion", ""), restart, status)


def _changes(previous, entry):
    changes = []
    for field, label in FIELDS:
        old, new = getattr(previous, field), getattr(entry, field)
        if new and new != old:
            changes.append(f"{label}：{old} → {new}" if old else f"{label}：{new}（今回明記）")
        elif old and not new:
            changes.append(f"{label}：今回の案内に記載なし（前回は{old}）")
    return tuple(changes)


def _publication_window(entry):
    if len(entry.date) == 10:
        day = date.fromisoformat(entry.date)
        return day, day
    start = date.fromisoformat(entry.date + "-01")
    end = start.replace(day=monthrange(start.year, start.month)[1])
    # 掲載・原文確認時にはすでに存在したことだけを用い、公表日自体は月のまま表示する。
    for key in ("listed_at", "verified_at"):
        value = entry.notice.get(key)
        if not value or len(value) < 10:
            continue
        if "T" in value:
            observed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if observed.tzinfo:
                observed = observed.astimezone(timezone(timedelta(hours=9)))
            day = observed.date()
        else:
            day = date.fromisoformat(value)
        if start <= day < end:
            end = day
    return start, end


def _dated_groups(entries):
    windows = [(*_publication_window(e), e) for e in entries]
    windows.sort(key=lambda w: (w[0], w[1], w[2].notice["id"]))
    group = []
    end = date.min
    for earliest, latest, entry in windows:
        if group and earliest > end:
            yield group
            group = []
        group.append(entry)
        end = max(end, latest)
    if group:
        yield group


def reviewed_invega(row, notices, bulletins=None):
    """最新の原文が記載した値だけを現在欄に返す。予定の経過から実績を推測しない。"""
    if row.get("YJコード") not in INVEGA_STRENGTHS:
        return InvegaHistory()
    from generate_item_pages import matching_manufacturer_notices

    entries = [_entry(match, bulletins) for match in matching_manufacturer_notices(row, notices, bulletins)
               if match["target"] in matching_invega_targets(match["notice"])]
    history = []
    current = None
    review_note = ""
    for group in _dated_groups(entries):
        if len(group) > 1:
            review_note = AMBIGUOUS
            history.extend(replace(e, context=AMBIGUOUS) for e in group)
            current = None
            continue
        entry, = group
        review_note = entry.review_note
        if review_note:
            current = None
        else:
            if current:
                changes = _changes(current, entry)
                entry = replace(entry, changes=changes,
                                context="前回からの変更" if changes else "新たに確認できた変更はありません。")
            elif not history:
                entry = replace(entry, context="初回案内")
            else:
                entry = replace(entry, context="前回との比較はできません。")
            current = entry
        history.append(entry)
    return InvegaHistory(tuple(history), current, review_note)


def invega_date_label(value):
    parts = [int(part) for part in value.split("-")]
    return f"{parts[0]}年{parts[1]}月" + (f"{parts[2]}日" if len(parts) == 3 else "")


def invega_history_html(history):
    if not history.entries:
        return ""
    items = []
    for entry in reversed(history.entries):
        day = invega_date_label(entry.date)
        source = (f'<a href="{escape(entry.url, quote=True)}" data-dsn-event="official-source-open">'
                  f'{escape(entry.notice["title"])}</a>')
        facts = entry.changes
        if not facts and not entry.review_note:
            facts = tuple(f"{label}：{getattr(entry, field)}" for field, label in FIELDS if getattr(entry, field))
        details = "".join(f"<li>{escape(value)}</li>" for value in facts)
        description = " ".join(filter(None, (entry.context, entry.review_note)))
        items.append(f'<li><time datetime="{entry.date}">{day}</time>　{source}'
                     f'<p>{escape(description)}</p>' + (f"<ul>{details}</ul>" if details else "") + "</li>")
    return ('<section class="intent invega-history"><h2>メーカー案内の更新履歴</h2>'
            f'<ol>{"".join(items)}</ol></section>')
