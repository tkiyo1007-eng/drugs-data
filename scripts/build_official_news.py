#!/usr/bin/env python3
"""Build the Web news feed from sources already verified or attributed separately."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from fetch_pmda_recalls import CLASSES, JST, PMDA
from generate_item_pages import (load_manufacturer_bulletins, manufacturer_notice_changed,
                                 manufacturer_notice_needs_review, matching_manufacturer_notices,
                                 reviewed_xofluza)
from invega_notices import matching_invega_targets
from validate_manufacturer_notices import companion_document_errors, is_official_maker_source, valid_date
import xofluza_item

SUPPLY_URL = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html"
REPRINT_URL = re.compile(
    r"https://(?:pbs\.twimg\.com/media/[A-Za-z0-9_-]+\?format=png&name=large"
    r"|www\.jsge\.or\.jp/wp-content/uploads/\d{4}/\d{2}/[A-Za-z0-9_.-]+\.pdf)"
)
MAKER_LABELS = {
    "discontinued": "販売・製造中止の案内",
    "transitional_measure": "経過措置の案内",
    "package_discontinued": "包装の販売中止の案内",
    "handling_discontinued": "取扱中止の案内",
    "limited": "限定出荷の案内",
    "stopped": "供給停止の案内",
    "resumed": "出荷再開・解除の案内",
    "resumption_planned": "出荷再開予定の案内",
    "supply": "供給に関する案内",
    "recall": "自主回収の案内",
}


def read(site, file):
    return json.loads((site / file).read_text(encoding="utf-8"))


def supply_news(site):
    by_day = defaultdict(Counter)
    for row in read(site, "status_changes.json"):
        day = row["date"].replace("/", "-")
        old, new = row["from"][:1], row["to"][:1]
        if not valid_date(day) or old == new or old not in set("①②③④⑤") or new not in set("①②③④⑤"):
            continue
        by_day[day][new] += 1

    for day, counts in by_day.items():
        page = f"updates/{day}.html"
        if not (site / page).is_file():
            continue
        limited = sum(counts[key] for key in "②③④")
        parts = [f"{label}へ{count}品目" for label, count in (
            ("供給停止", counts["⑤"]), ("限定出荷", limited), ("通常出荷", counts["①"])
        ) if count]
        yield dict(date=day, kind="supply", tag="供給状況の変更", source="厚生労働省",
                   title=f"供給区分が変わった{sum(counts.values())}品目",
                   summary="、".join(parts) + "。", url=SUPPLY_URL, detail="/" + page,
                   date_label="変更検知")


def maker_news(site, explanations):
    entries = {}
    reviewed = read(site, "manufacturer_notices.json")["notices"]
    bulletins = load_manufacturer_bulletins(site / "manufacturer_bulletins.json")
    errors = companion_document_errors(reviewed)
    if errors:
        raise ValueError("; ".join(errors))
    paired = {(n["maker"], n["url"]): n for n in reviewed if n.get("companion_document")}
    companions = {(n["maker"], n["companion_document"]["url"]) for n in paired.values()}
    invega_sources = {}
    for notice in sorted(reviewed, key=lambda item: (item.get("verified_at", ""), item.get("announced_at", ""))):
        if matching_invega_targets(notice):
            invega_sources[(notice["maker"], notice["url"])] = notice
    events = read(site, "maker_announcement_events.json")
    for row in [*(item for group in events.values() for item in group), *reviewed]:
        maker, url, label = row.get("maker"), row.get("url"), MAKER_LABELS.get(row.get("event_type"))
        if not maker or not url or not label or not row.get("title"):
            continue
        if not is_official_maker_source(maker, urlsplit(url)):
            continue
        # An automated event for either recipient must not shadow the reviewed card.
        pair = paired.get((maker, url))
        if (maker, url) in companions or (pair and (
                row is not pair or manufacturer_notice_changed(row, bulletins)
                or manufacturer_notice_needs_review(row, bulletins))):
            continue
        note = explanations.get(url, {})
        invega = invega_sources.get((maker, url))
        # Do not let the daily headline alone restore a superseded or mismatched notice.
        xofluza = row if url in (xofluza_item.NOTICE, xofluza_item.STOCK_URL) else None
        if xofluza and not reviewed_xofluza(row, bulletins):
            continue
        # A hash-bound explanation applies only to the corresponding reviewed source.
        if note.get("sha256"):
            # 自動収集した見出しには、原文照合済みの要約を流用しない。
            source = pair or invega or xofluza or row
            if (source.get("sha256") != note["sha256"]
                    or not (pair or invega or xofluza or source.get("collection_mode") == "manual")
                    or manufacturer_notice_changed(source, bulletins)
                    or manufacturer_notice_needs_review(source, bulletins)
                    or any(c.get("url") == url and (c.get("status") != "ok" or c.get("sha256") != note["sha256"])
                           for c in (bulletins or {}).get("document_checks", []))):
                note = {}
        if invega is not None:
            # A feed event with the same URL is not a second reviewed notice.
            if (row is not invega or manufacturer_notice_changed(row, bulletins)
                    or manufacturer_notice_needs_review(row, bulletins)):
                continue
        # A package-level bulletin may cover multiple shipment statuses.
        label = MAKER_LABELS.get(note.get("event_type"), label)
        posted = note.get("posted_at") or row.get("listed_at")
        # An automatic event's date can come from a filename. Prefer it to
        # the first-seen day only when the publisher's title says the same.
        announced = row.get("announced_at")
        prefix = re.match(r"^(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})日?\s", row["title"].lstrip())
        titled_day = "-".join(part.zfill(2) for part in prefix.groups()) if prefix else None
        title_confirms_day = bool(announced and titled_day == announced)
        detected = row.get("first_seen") or entries.get(url, {}).get("date")
        day = posted or (announced if title_confirms_day else detected or announced)
        date_label = "掲載" if posted else "案内" if title_confirms_day or not detected else "確認"
        # 原文が月表記だけなら、既存の確認日を保持する。資料の確認日を実施日にしない。
        manual_note = bool(row.get("collection_mode") == "manual" and note.get("sha256") and note.get("summary"))
        if (manual_note and not posted and not detected and valid_date(announced, month=True)
                and len(announced) == 7 and valid_date(row.get("verified_at"))
                and row["verified_at"].startswith(announced)):
            day, date_label = row["verified_at"], "原文確認"
        if invega is not None and not posted:
            if valid_date(announced):
                day, date_label = announced, "案内"
            else:
                day, date_label = row.get("verified_at"), "原文確認"
        if not valid_date(day):
            continue
        # Keep one card per source. An editorial title can name multiple
        # products when the manufacturer's source is a shared list.
        if url in entries:
            old = entries[url]
            if not (row.get("listed_at") and old["date_label"] != "掲載"):
                if not (manual_note and not old["summary"] and old["source"] == maker):
                    continue
                day, date_label = old["date"], old["date_label"]
        editorial_title = note.get("title")
        title = editorial_title.strip() if isinstance(editorial_title, str) and editorial_title.strip() else row["title"]
        entries[url] = dict(date=day, kind="maker", tag=label, source=maker, title=title,
                            url=url, date_label=date_label,
                            summary=note.get("summary"))
        if pair:
            entries[url]["companion_url"] = pair["companion_document"]["url"]
        if invega is not None:
            entries[url]["product"] = "invega"
        reprint_url = note.get("reprint_url")
        if isinstance(reprint_url, str) and REPRINT_URL.fullmatch(reprint_url):
            entries[url]["reprint_url"] = reprint_url

    # An editorial URL pair can represent a single notice after a publisher moves a file.
    # Keep both if their displayed notice metadata diverges or the reviewed original is absent.
    for url, note in explanations.items():
        original = entries.get(note.get("duplicate_of"))
        duplicate = entries.get(url)
        if (original and original["summary"] and duplicate and not duplicate["summary"]
                and all(original[key] == duplicate[key] for key in ("source", "title", "date", "tag"))):
            del entries[url]
    return entries.values()


def recall_news(snapshot, explanations):
    for category, state in snapshot.items():
        if category not in CLASSES.values():
            continue
        for row in state["items"]:
            number = row["id"]
            expected_url = f"{PMDA}/rgo/MainServlet?recallno={number}"
            if not re.fullmatch(r"[123]-\d+", number) or row["url"] != expected_url:
                continue
            ended = row["ended"]
            yield dict(date=row["date"], kind="recall", tag=f"回収 クラス{category}" + ("・終了" if ended else ""),
                       source="PMDA", title=f'{row["title"]}（{row["maker"]}）',
                       summary=None if ended else explanations.get(expected_url, {}).get("summary"),
                       url=expected_url, date_label="掲載")


# 予定だけを示す原文は、現在の供給区分を持つ行に混ぜない。
# 原文・YJ・包装の組合せを限定し、在庫量や予定日から停止実績を推定しない。
UPCOMING_STOPS = {
    "pfizer-mtx-liquid-202612": (
        "e59dfa31f07f1291946cedee614792e72994639ebd35a2019c6e4da230258c74",
        {("4222400D1024", "114555106"), ("4222400D2020", "114552709")}, "出荷停止予定"),
    "sandoz-memantine-od-20261204": (
        "bf0ed3935b9813f6018251a8e8339c99b650c46001986996eafe0ec837bc1e4b",
        {("1190018F4162", "614426715")}, "出荷一時停止予定"),
}


def reviewed_packages(site, today):
    """A separate stream of human-reviewed package evidence, never auto headlines.

    Window and ordering use the review day. Preserve a month-only issue date
    as such. Match the same published YJ, name and manufacturer as item pages.
    """
    notices = read(site, "manufacturer_notices.json")["notices"]
    bulletins = load_manufacturer_bulletins(site / "manufacturer_bulletins.json")
    csv_path = site / "drugs_app_ready.csv"
    if not csv_path.is_file() or not bulletins or bulletins.get("status") not in ("ok", "partial"):
        return None
    by_yj = defaultdict(list)
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            by_yj[row["YJコード"]].append(row)

    first = (today - timedelta(days=29)).isoformat()
    end = today.isoformat()
    rows, skipped = [], set()
    stock_url = None
    latest = {}
    for n in notices:
        upcoming = UPCOMING_STOPS.get(n.get("id"))
        if not upcoming and n.get("event_type") not in ("supply", "stopped", "limited", "resumed", "resumption_planned"):
            continue
        checked = n.get("verified_at")
        issued = n.get("listed_at") or n.get("announced_at")
        if not (valid_date(checked) and first <= checked <= end
                and valid_date(issued, month=True) and first[:len(issued)] <= issued <= end):
            continue
        # A changed file is not the original even if the URL still resolves.
        url = n.get("url", "")
        # 在庫量の公表は出荷区分の更新ではない。照合済みなら24日の行に別の原文として添える。
        if url == xofluza_item.STOCK_URL and reviewed_xofluza(n, bulletins):
            stock_url = url
            continue
        xofluza = url in (xofluza_item.NOTICE, xofluza_item.STOCK_URL)
        if (not re.fullmatch(r"[0-9a-f]{64}", n.get("sha256", ""))
                or not is_official_maker_source(n["maker"], urlsplit(url))
                or (xofluza and not xofluza_item.is_reviewed_notice(n))
                or manufacturer_notice_changed(n, bulletins)
                or manufacturer_notice_needs_review(n, bulletins)
                or any(check.get("url") == url and
                       (check.get("status") != "ok" or check.get("sha256") != n["sha256"])
                       for check in bulletins.get("document_checks", []))):
            skipped.add(url)
        for t in n["targets"]:
            yj = t.get("yj_code", "")
            if not t.get("packages") or len(by_yj[yj]) != 1:
                continue
            row = by_yj[yj][0]
            if xofluza and not xofluza_item.matches(row):
                continue
            if not any(m["target"] is t for m in matching_manufacturer_notices(row, [n], bulletins)):
                continue
            packages = []
            for p in t["packages"]:
                code = (p.get("unified_product_code") or "").replace("-", "")
                identity = (yj, t.get("maker") or n["maker"], t.get("seller", ""),
                            code if re.fullmatch(r"[0-9]{9}", code) else p["package"])
                # Track even an unconfirmed replacement so older restrictions
                # are never promoted when the latest document needs review.
                if identity not in latest or issued > latest[identity]:
                    latest[identity] = issued
                detail = p.get("supply") or {}
                status = detail.get("status")
                if (upcoming and upcoming[0] == n["sha256"] and (yj, code) in upcoming[1]
                        and status == "unconfirmed" and detail.get("note") and detail.get("plans") == []):
                    packages.append(dict(identity=identity, name=p["package"], status="planned_stop",
                                         text=upcoming[2], note=detail["note"], plans=[]))
                    continue
                if xofluza and url not in skipped and p["package"] == "PTP10錠" and status == "unconfirmed":
                    # The letter gives a future interruption. Depletion dates alone never imply a stop.
                    packages.append(dict(identity=identity, name=p["package"], status="planned_stop",
                                         text="出荷一時停止予定", note=detail["note"], plans=detail["plans"]))
                    continue
                if status not in ("normal", "limited", "stopped") or not detail.get("status_text"):
                    continue  # a plan is not evidence of a current restriction or resumption
                packages.append(dict(identity=identity, name=p["package"], status=status, text=detail["status_text"],
                                     note=detail.get("note", ""), plans=detail.get("plans", [])))
            if packages:
                rows.append(dict(id=n["id"], yj=yj, name=row["商品名"], maker=t.get("maker") or n["maker"],
                                 issuer=n.get("source_issuer") or n["maker"], url=url, verified=checked,
                                 issued=issued, label="掲載" if n.get("listed_at") else "案内",
                                 seller=t.get("seller", ""), packages=packages))
    # Only replace an earlier record when the order is unambiguous.
    # A month and a day in the same month cannot be ordered.
    for row in rows:
        visible, plans = [], []
        for package in row["packages"]:
            newer = latest[package.pop("identity")]
            day = row["issued"]
            if day == newer or (len(day) == 7 and newer.startswith(day)):
                if package["status"] == "planned_stop":
                    plans.append(package)
                else:
                    visible.append(package)
        row["packages"] = visible
        if plans:
            # Keep the current-status array compatible with already-open Web clients.
            row["planned_packages"] = plans
    # 旧画面の rows は現在の状態が1包装以上ある契約を維持する。
    upcoming_rows = [r for r in rows if r["id"] in UPCOMING_STOPS and r.get("planned_packages")
                     and not r["packages"] and r["url"] not in skipped]
    rows = [row for row in rows if row["packages"] and row["url"] not in skipped]
    if stock_url:
        for row in rows:
            if row["url"] == xofluza_item.NOTICE and row.get("planned_packages"):
                row["stock_url"] = stock_url
    rows.sort(key=lambda r: (r["verified"], r["issued"]), reverse=True)
    result = dict(start=first, end=end, pending=len(skipped), rows=rows)
    if upcoming_rows:
        result["upcoming"] = upcoming_rows
    return result


def build(site, today):
    explanations = read(site, "official_news_explanations.json")
    recall = read(site, "pmda_recalls.json")["classes"]
    items = [*supply_news(site), *maker_news(site, explanations), *recall_news(recall, explanations)]
    first = (today - timedelta(days=29)).isoformat()
    recent = [item for item in items if first <= item["date"] <= today.isoformat()]
    priority = {"recall": 2, "maker": 1, "supply": 0}
    recent.sort(key=lambda item: (item["date"], priority[item["kind"]], bool(item.get("summary")), item["title"]),
                reverse=True)
    recall_ok = all(recall.get(key, {}).get("status") == "ok" and
                    valid_date(recall[key].get("last_success_date")) and
                    first <= recall[key]["last_success_date"] <= today.isoformat() and
                    (today - date.fromisoformat(recall[key]["last_success_date"])).days <= 2
                    for key in CLASSES.values())
    return dict(schema_version=1, pmda_status="ok" if recall_ok else "stale", items=recent,
                reviewed_packages=reviewed_packages(site, today))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path("."))
    args = parser.parse_args()
    report = build(args.site, datetime.now(JST).date())
    (args.site / "official_news.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
