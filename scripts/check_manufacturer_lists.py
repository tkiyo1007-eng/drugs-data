#!/usr/bin/env python3
"""管理者向け。公式一覧の掲載差分だけを確認し、原文や公開データには触れない。"""
from __future__ import annotations

import argparse
import datetime as dt
from http.client import HTTPException
import json
import os
import re
import sys
from pathlib import Path
import time
from urllib.parse import quote, urlsplit

import fetch_manufacturer_bulletins as feeds
from fetch_maker_announcements import classify_event
from manufacturer_review_queue import REVIEW_ORDER, ReviewDocument, ReviewQueue, review_kind

ROOT = Path(__file__).resolve().parents[1]
# Daily sources are NOT implicitly permitted for additional checks. Re-review moved URLs.
APPROVED = {
    "sandoz": ("サンド", "sandoz_next", "https://www.sandoz.com/jp-ja/medical/product-notice/?tab=tab2",
               "https://sandoz-jp.cms.sandoz.com/sites/default/files/Media%20Documents/"),
    "sanwa": ("三和化学研究所", "html", "https://med.skk-net.com/significant/083786.html",
              "https://med.skk-net.com/significant/item/"),
}
MANUAL = {
    "pfizer": "robots.txtの許可範囲が未確認",
    "npi": "医療関係者の確認が必要",
    "daiichi": "医療関係者の確認が必要",
    "towa": "既存の日次収集で確認",
    "fuso-codeine": "特定の製品だけを日次確認",
}
# Link to the original entry page. Do not request these pages or link a redirect destination.
MANUAL_ENTRY = {
    "pfizer": "https://www.pfizermedicalinformation.jp/",
    "npi": "https://www.npi-inc.co.jp/medical/products",
    "daiichi": "https://www.medicalcommunity.jp/products/news",
    "towa": "https://med.towayakuhin.co.jp/medical/product/info.php?tab=5",
    "fuso-codeine": "https://www.fuso-pharm.co.jp/med/ph/products/33837/",
}
# These are human review links only. Do not add them to the automated sources.
PRIORITY_MANUAL = {
    "塩野義製薬": "https://med.shionogi.co.jp/news/package.html",
    "丸石製薬": "https://www.maruishi-pharm.co.jp/medical/information/info-category/distribution/",
    "EAファーマ": "https://www.eapharma.co.jp/medical/news",
}
NETWORK = (OSError, HTTPException)
MAX_ROWS = 5000


def manual_review(rows, day):
    lines = ["### 優先して手動で確認する公式一覧",
             "日付はサイトに登録済みの案内の掲載日です。各社の最新掲載日・最終巡回日ではありません。", ""]
    if not isinstance(rows, list):
        lines.append("**登録情報を読み取れません。公式一覧でご確認ください。**")
        rows = []
    for maker, index in PRIORITY_MANUAL.items():
        latest = ""
        for row in rows:
            if (not isinstance(row, dict) or row.get("maker") != maker or row.get("source_index_url") != index
                    or not isinstance(row.get("url"), str)):
                continue
            listed, verified = row.get("listed_at"), row.get("verified_at")
            try:
                link = urlsplit(row["url"])
                if (feeds.valid_date(listed) and feeds.valid_date(verified) and listed <= verified <= day
                        and feeds.is_official_maker_source(maker, link)
                        and not link.query and not link.fragment and link.netloc == link.hostname):
                    latest = max(latest, listed)
            except ValueError:
                continue
        lines.append(f"- [{maker}・公式一覧]({index})　登録済みの直近掲載日 {latest or '未確認'}")
    return lines


def daily_reference(path, now):
    """The last successful daily count is context, never a link-by-link comparison baseline."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = [s for s in data["sources"] if s["id"] == "sandoz"]
        if len(rows) != 1:
            return None
        row = rows[0]
        maker, _, index, _ = APPROVED["sandoz"]
        if (row["maker"] != maker or row["index_url"] != index
                or row["status"] not in ("ok", "failed") or not feeds.iso_day(row["last_success_at"])
                or type(row["count"]) is not int or not 0 < row["count"] <= MAX_ROWS):
            return None
        last = dt.datetime.fromisoformat(row["last_success_at"]).astimezone(feeds.JST)
        return (last, row["count"]) if last <= now else None
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None


def read_index(source, transport, sleep, report):
    # Shared budget for transient I/O and an explicitly identified empty public page.
    retried = False

    def retry(reason):
        nonlocal retried
        retried = True
        report(f"{reason}。15秒後に1回だけ再試行します。")
        sleep(15)

    def get(url, limit):
        try:
            response = transport(url, limit)
            if response[0] not in (408, 500, 502, 504) or retried:
                return response
        except NETWORK:
            if retried:
                raise
        retry("一時的な通信障害")
        return transport(url, limit)

    reader = feeds.Reader(get)

    def read():
        raw, _ = reader.get(source["index_url"], source, require_robots=True)
        return feeds.parse_index(raw, source)

    try:
        rows = read()
    except feeds.EmptySandozPage:
        if retried:
            raise
        retry("HTTP 200で一覧本文が空")
        rows = read()
    if not rows:
        raise LookupError("一覧を読み取れません")
    return rows, retried


def snapshot(rows, source, day):
    """Never persist titles, document URLs or PDF content. Hash normalized list metadata only."""
    entries = {}
    for row in rows:
        url = feeds.normalized_url(row["url"])
        parts = urlsplit(url)
        if (not feeds.in_scope(url, source["document_scope"]) or
                not url.startswith(APPROVED[source["id"]][3]) or parts.query or
                not parts.path.lower().endswith((".pdf", ".xlsx"))):
            raise ValueError("登録した原文の範囲外")
        key = feeds.digest(url)
        date = row["posted_at"]
        fingerprint = feeds.digest([row["title"], date])
        if key in entries and entries[key][0] != fingerprint:
            raise ValueError("同一の原文に異なる一覧記載")
        entries[key] = (fingerprint, date, url)
    if not 0 < len(entries) <= MAX_ROWS:
        raise ValueError("一覧の取得件数が不正")
    if source["id"] == "sandoz" and not any(
            feeds.valid_date(date) and date <= day for _, date, _ in entries.values()):
        raise ValueError("掲載日を確認できない")
    return entries


def prior_for(history, source_id, now):
    prior = history.get(source_id)
    if prior is None:
        return None
    if not isinstance(prior, dict) or set(prior) != {"seen", "success"}:
        raise ValueError("比較元が不正")
    seen = prior["seen"]
    if not isinstance(seen, dict) or not 0 < len(seen) <= MAX_ROWS or not all(
            isinstance(v, str) and feeds.SHA.fullmatch(k) and feeds.SHA.fullmatch(v)
            for k, v in seen.items()):
        raise ValueError("比較元の一覧が不正")
    if not feeds.iso_day(prior["success"]) or dt.datetime.fromisoformat(prior["success"]) > now:
        raise ValueError("比較元の日時が不正")
    return prior


def changes(entries, prior):
    if prior is None:
        return [], []
    seen = prior["seen"]
    if len(entries) * 2 < len(seen):
        raise ValueError("一覧件数が大幅に減少")
    added, revised = [], []
    for key, (fingerprint, date, url) in entries.items():
        if key not in seen:
            added.append((date, url))
        elif fingerprint != seen[key]:
            revised.append((date, url))
    return added, revised


def report_changes(source_id, label, rows):
    if not rows:
        return []
    dates = [date for date, _ in rows if feeds.valid_date(date)]
    if source_id == "sandoz":
        # The Sandoz terms allow counts and newest date only for unreviewed links.
        newest = max(dates, default="未確認")
        return [f"- {label} {len(rows)}本（最新掲載日 {newest}）。上の公式一覧から原文を確認してください。"]
    result = []
    for date, url in sorted(rows, key=lambda r: r[0] or "", reverse=True)[:20]:
        day = date if feeds.valid_date(date, month=True) else "未確認"
        safe_url = quote(url, safe="/:%-._~")
        result.append(f"- {label}　掲載日 {day}　[原文を確認]({safe_url})")
    if len(rows) > 20:
        result.append(f"- ほか{len(rows) - 20}本は公式一覧で確認してください。")
    return result


def run(config, history, *, now, transport=feeds.fetch_http, sleep=time.sleep, on_failure=None,
        daily=None, log=None, registered=None):
    sources = {s["id"]: s for s in feeds.validate_config(config)["sources"]}
    now = now.astimezone(feeds.JST).replace(microsecond=0)
    stamp = now.isoformat()
    queue = ReviewQueue(history, {v[0] for v in APPROVED.values()}, now)
    documents = {}
    lines = ["## メーカー公式一覧の確認", f"{now:%Y/%m/%d %H:%M}（日本時間）",
             "新規は前回の一覧になかったリンク、改訂候補は同じリンクの掲載日・見出しの変化です。"
             "本数はリンク単位です。出荷調整・停止の確定やPDF本文の変更を示すものではありません。"]
    saved = {}
    failed = changed = 0
    for key, (maker, parser, index, _) in APPROVED.items():
        source = sources.get(key)
        lines += ["", f"### {maker}　[公式一覧]({index})", ""]
        try:
            previous = prior_for(history, key, now)
        except ValueError:
            lines.append("**比較用の記録が不正です。** 今回の取得に成功した場合は基準を作り直します。")
            previous = None

        def report(message):
            lines.append(message)
            if log:
                log(f"{maker}　{message}")

        recovering = key == "sandoz" and history.get("sandoz_gap") is True
        reference = None
        if previous:
            saved[key] = previous
            last = dt.datetime.fromisoformat(previous["success"]).astimezone(feeds.JST)
            reference = (last, len(previous["seen"]), "毎時")
        if key == "sandoz" and daily and (not reference or daily[0] > reference[0]):
            reference = (*daily, "日次")
        prior_note = "前回成功の記録なし"
        if reference:
            last, total, origin = reference
            prior_note = f"前回成功 {last:%Y/%m/%d %H:%M}（日本時間・{origin}）{total}本"
            lines += [prior_note, ""]
        if not source or (source["maker"], source["parser"], source["index_url"]) != (maker, parser, index):
            problem = "登録先の変更。取得範囲を再確認してください"
        else:
            try:
                rows, retried = read_index(source, transport, sleep, report)
                entries = snapshot(rows, source, now.date().isoformat())
                if reference and len(entries) * 2 < reference[1]:
                    raise ValueError("一覧件数が大幅に減少")
                added, revised = changes(entries, previous)
            except feeds.EmptySandozPage as exc:
                problem = str(exc)
            except NETWORK:
                problem = "通信失敗"
            except feeds.CollectionError as exc:
                if "robots" in str(exc):
                    problem = "robots.txtの許可を確認できません"
                elif re.fullmatch(r"取得失敗 HTTP [0-9]{3}", str(exc)):
                    problem = str(exc)
                elif "自動通過しない" in str(exc):
                    problem = "転送先や確認画面を手動で確認してください"
                else:
                    problem = "取得不可・一覧形式の変更"
            except LookupError:
                problem = "公式ページから供給案内を読み取れません。公式一覧をご確認ください"
            except (ValueError, TypeError, RecursionError):
                problem = "一覧形式・取得件数・掲載日を要確認"
            else:
                saved[key] = {"success": stamp, "seen": {k: v[0] for k, v in entries.items()}}
                if retried:
                    report("再試行で取得しました。")
                if key == "sandoz":
                    latest = max(day for _, day, _ in entries.values()
                                 if feeds.valid_date(day) and day <= now.date().isoformat())
                    report(f"取得 {len(entries)}本　最新掲載日 {latest}")
                if key == "sanwa":
                    # サンドは本数と最新日のみ。三和の原文リンクは既存どおり検知時の概要に限定。
                    for row in rows:
                        k = feeds.digest(feeds.normalized_url(row["url"]))
                        fingerprint, date, _ = entries[k]
                        code = review_kind(classify_event(row["title"]), row["title"])
                        rank = list(REVIEW_ORDER).index(code) if code in REVIEW_ORDER else len(REVIEW_ORDER)
                        documents[maker, k, fingerprint] = ReviewDocument(
                            rank, 0, "", REVIEW_ORDER.get(code, "要確認"),
                            date if feeds.valid_date(date, month=True) else "",
                            fallback="原文は検知時の概要から確認")
                if not previous or recovering:
                    cause = "復旧後の初回のため" if recovering else "比較元がないため"
                    report(f"{cause}基準を保存しました。差分は未算出です。")
                else:
                    changed += len(added) + len(revised)
                    report(f"比較完了　新規 **{len(added)}本**　改訂候補 **{len(revised)}本**")
                    lines.append("")
                    for label, candidates in (("新規", added), ("改訂候補", revised)):
                        keys = (feeds.digest(url) for _, url in candidates)
                        queue.add(maker, label, [(k, entries[k][0]) for k in keys], recheck=key == "sanwa")
                        lines += report_changes(key, label, candidates)
                continue
        failed += 1
        if key == "sandoz":
            saved["sandoz_gap"] = True
            lines.append("次の定期監視で再確認します。復旧時は比較基準を保存し、次の取得から差分を確認します。")
        # Only the approved maker and a bounded reason, never remote text or a redirect URL.
        if on_failure:
            on_failure(f"::warning::{maker}　{problem}。差分未確認です。{prior_note}。手動確認先 {index}")
        lines.append(f"**未確認**　{problem}。差分は未算出です。")
    lines[2:2] = ["", *queue.finish(saved, documents=documents), "", *manual_review(registered, now.date().isoformat()),
                  "", "### 毎時監視の結果", ""]
    lines += ["", "### 毎時の確認対象外", ""]
    for key, reason in MANUAL.items():
        if key in sources:
            name = "".join(c for c in sources[key]["maker"] if c.isalnum() or c == "ー")
            entry = MANUAL_ENTRY[key]
            if entry in (sources[key].get("link_base"), sources[key].get("index_url")):
                lines.append(f"- [{name}]({entry})　{reason}（手動確認）")
            else:
                lines.append(f"- {name}　確認先が変わりました。登録情報をご確認ください。")
    lines += ["", "掲載前に原文と後続の案内で規格、対象包装、実施日を照合してください。自動掲載・X投稿はありません。", ""]
    return saved, "\n".join(lines), failed, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads((ROOT / "manufacturer_feed_sources.json").read_text(encoding="utf-8"))
    path = args.state_dir / "listing-hashes.json"
    try:
        history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(history, dict):
            raise ValueError("比較元が不正")
    except ValueError:
        print("::warning::比較記録が読み取れません。取得に成功した一覧だけ基準を作り直します。")
        history = {}
    now = dt.datetime.now(feeds.JST)
    daily = daily_reference(ROOT / "manufacturer_bulletins.json", now)
    try:
        registered = json.loads((ROOT / "manufacturer_notices.json").read_text(encoding="utf-8"))["notices"]
    except (OSError, ValueError, KeyError, TypeError):
        registered = None

    def write_log(line):
        sys.stdout.write(line + "\n")
        sys.stdout.flush()

    saved, summary, failed, changed = run(config, history, now=now, daily=daily, on_failure=print, registered=registered,
                                          log=write_log if os.environ.get("GITHUB_STEP_SUMMARY") else None)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary)
    else:
        print(summary)
    if changed:
        print(f"::warning::メーカー一覧に新規・改訂候補が{changed}本あります。実行概要で確認してください。")
    if failed == len(APPROVED):
        if saved.get("sandoz_gap") and any(saved.get(key) for key in APPROVED):
            # Keep all prior hashes on total failure, but do not diff across an outage.
            path.write_text(json.dumps(saved, sort_keys=True), encoding="utf-8")
        raise SystemExit("対象一覧を取得できませんでした。前回記録を保持します。")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
