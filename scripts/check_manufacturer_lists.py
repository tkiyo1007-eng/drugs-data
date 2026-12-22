#!/usr/bin/env python3
"""管理者向け。公式一覧の掲載差分だけを確認し、原文や公開データには触れない。"""
from __future__ import annotations

import argparse
import datetime as dt
from http.client import HTTPException
import json
import os
import re
from pathlib import Path
import time
from urllib.parse import quote, urlsplit

import fetch_manufacturer_bulletins as feeds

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
NETWORK = (OSError, HTTPException)
MAX_ROWS = 5000


def read_index(source, transport, sleep):
    # One delayed retry for a transient read error only. A gate, rate limit,
    # robots denial or malformed response is not a reason to retry or follow a redirect.
    retried = False

    def get(url, limit):
        nonlocal retried
        try:
            response = transport(url, limit)
            if response[0] not in (408, 500, 502, 504) or retried:
                return response
        except NETWORK:
            if retried:
                raise
        retried = True
        sleep(15)
        return transport(url, limit)

    raw, _ = feeds.Reader(get).get(source["index_url"], source, require_robots=True)
    rows = feeds.parse_index(raw, source)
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


def run(config, history, *, now, transport=feeds.fetch_http, sleep=time.sleep, on_failure=None):
    sources = {s["id"]: s for s in feeds.validate_config(config)["sources"]}
    now = now.astimezone(feeds.JST).replace(microsecond=0)
    stamp = now.isoformat()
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
        if previous:
            saved[key] = previous
            last = dt.datetime.fromisoformat(previous["success"]).astimezone(feeds.JST)
            lines += [f"前回成功 {last:%Y/%m/%d %H:%M}（日本時間）", ""]
        if not source or (source["maker"], source["parser"], source["index_url"]) != (maker, parser, index):
            problem = "登録先の変更。取得範囲を再確認してください"
        else:
            try:
                rows, retried = read_index(source, transport, sleep)
                entries = snapshot(rows, source, now.date().isoformat())
                added, revised = changes(entries, previous)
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
                    lines.append("再試行で取得しました。")
                if not previous:
                    lines.append("比較元がないため基準を保存しました。差分は未算出です。")
                else:
                    changed += len(added) + len(revised)
                    lines += [f"新規 **{len(added)}本**　改訂候補 **{len(revised)}本**", ""]
                    lines += report_changes(key, "新規", added)
                    lines += report_changes(key, "改訂候補", revised)
                continue
        failed += 1
        # Only the approved maker and a bounded reason, never remote text or a redirect URL.
        if on_failure:
            on_failure(f"::warning::{maker}　{problem}。差分未確認です。")
        lines.append(f"**未確認**　{problem}。差分は未算出です。")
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
    saved, summary, failed, changed = run(config, history, now=dt.datetime.now(feeds.JST), on_failure=print)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary)
    else:
        print(summary)
    if changed:
        print(f"::warning::メーカー一覧に新規・改訂候補が{changed}本あります。実行概要で確認してください。")
    if failed == len(APPROVED):
        raise SystemExit("対象一覧を取得できませんでした。前回記録を保持します。")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
