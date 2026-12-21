#!/usr/bin/env python3
"""公開直後の新しい・更新されたページを IndexNow（Bing など）へ通知する。

2026-10 のアクセス解析では検索流入の約4割が Bing だった。sitemap の lastmod が
直近の日付（日本時間）のURLだけを送り、全件の再送は行わない。

IndexNow の鍵はプロトコル上公開するもの（サイト直下の <key>.txt に同じ値を置く）で、
秘密情報ではない。実送信は --submit を付けたときだけで、既定は送信内容の表示のみ。

usage:
  python3 scripts/indexnow_submit.py               # 試運転（送信しない）
  python3 scripts/indexnow_submit.py --expect-url /products/levotomin.html  # 通知漏れを事前確認
  python3 scripts/indexnow_submit.py --submit      # 送信
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

from jst_time import jst_today

SITE_HOST = "kyokyu-navi.jp"
SITE_ROOT = f"https://{SITE_HOST}/"
ENDPOINT = "https://api.indexnow.org/indexnow"
SITEMAPS = ("sitemap.xml", "sitemap-items.xml", "sitemap-updates.xml", "sitemap-curated.xml")
MAX_URLS = 10000  # IndexNow の1リクエスト上限
KEY_RE = re.compile(r"^[0-9a-f]{32}$")
URL_RE = re.compile(r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]+)</lastmod>)?", re.S)


def find_key(site: Path) -> str:
    """サイト直下の鍵ファイル（<32桁hex>.txt、中身も同じ値）を1つだけ見つける。"""
    keys = [p.stem for p in site.glob("*.txt") if KEY_RE.match(p.stem)
            and p.read_text(encoding="utf-8").strip() == p.stem]
    if len(keys) != 1:
        sys.exit(f"IndexNow の鍵ファイルが1つに定まりません（{len(keys)}件）")
    return keys[0]


def select_urls(site: Path, since: dt.date, today: dt.date) -> tuple[list[str], dict[str, tuple[str, str]]]:
    """送信順・上限を適用した対象と、それ以外の自サイトURLの除外理由を返す。"""
    urls: list[str] = []
    seen: set[str] = set()
    excluded = {}
    for name in SITEMAPS:
        path = site / name
        if not path.exists():
            continue
        for loc, lastmod in URL_RE.findall(path.read_text(encoding="utf-8")):
            loc = loc.strip()
            if not loc.startswith(SITE_ROOT) or loc in seen:
                continue
            stamp = lastmod.strip()
            try:
                # このサイトの sitemap はすべて YYYY-MM-DD。先頭10文字だけで判定しない。
                modified = dt.date.fromisoformat(stamp)
                if stamp != modified.isoformat():
                    raise ValueError
            except ValueError:
                excluded[loc] = ("日付不正" if stamp else "lastmodなし", "")
                continue
            if modified < since:
                excluded[loc] = ("期間外", stamp)
            elif modified > today:
                excluded[loc] = ("未来日", stamp)
            elif len(urls) >= MAX_URLS:
                excluded[loc] = ("件数上限", "")
            else:
                seen.add(loc)
                excluded.pop(loc, None)
                urls.append(loc)
    return urls, excluded


def recent_urls(site: Path, since: dt.date) -> list[str]:
    return select_urls(site, since, jst_today())[0]


def expected_url(value: str) -> str:
    path = value.removeprefix(SITE_ROOT.rstrip("/"))
    if not path.startswith("/") or re.search(r"[?#\s\\]|//|/\.{1,2}(/|$)", path):
        raise argparse.ArgumentTypeError(f"{SITE_ROOT} 配下の公開URLか / で始まるパスを指定してください")
    return SITE_ROOT.rstrip("/") + path


def show_targets(urls: list[str]) -> None:
    groups = Counter()
    products = []
    others = []
    for url in urls:
        directory, separator, _ = url[len(SITE_ROOT):].partition("/")
        groups[directory + "/" if separator else "/"] += 1
        (products if directory == "products" else others).append(url)
    if groups:
        print("内訳　" + "、".join(f"{name} {count}件" for name, count in groups.items()))
    # 先頭20件が品目別URLだけでも、規格比較を含む製品ページはすべて概要に残す。
    for url in products + others[:20]:
        print(f"- {url}")
    if len(others) > 20:
        print(f"ほか{len(others) - 20}件")


def build_payload(key: str, urls: list[str]) -> dict:
    return {"host": SITE_HOST, "key": key, "keyLocation": f"{SITE_ROOT}{key}.txt", "urlList": urls}


def submit(payload: dict) -> int:
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path("."))
    parser.add_argument("--days", type=int, default=1, help="今日（日本時間）から何日前までの lastmod を送るか")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true", help="実際に送信する（既定は試運転）")
    mode.add_argument("--expect-url", action="append", type=expected_url,
                      help="指定URLが対象に含まれなければ失敗（複数指定可、送信なし）")
    args = parser.parse_args()

    key = find_key(args.site)
    today = jst_today()
    since = today - dt.timedelta(days=max(0, args.days))
    urls, excluded = select_urls(args.site, since, today)
    print(f"対象: lastmod {since} ～ {today}（日本時間） {len(urls)}件")
    show_targets(urls)
    issues = Counter(reason for reason, _ in excluded.values()
                     if reason in {"日付不正", "未来日", "件数上限"})
    for issue, count in issues.items():
        print(f"::warning::IndexNowの対象から除外　{issue} {count}件")
    if args.expect_url:
        expected = set(args.expect_url)
        missing = expected.difference(urls)
        print(f"試運転　指定URL {len(expected)}件のうち対象外 {len(missing)}件（送信なし）")
        for url in sorted(missing):
            reason, stamp = excluded.get(url, ("サイトマップに記載なし", ""))
            print(f"- {url}　{reason} {stamp}".rstrip())
        return int(bool(missing))
    if not urls:
        print("送信対象なし")
        return 0
    if not args.submit:
        print("試運転のため送信しません")
        return 0
    status = submit(build_payload(key, urls))
    # 200: 受理 / 202: 受理（鍵の確認待ち）。それ以外は失敗として扱う
    print(f"IndexNow 応答: HTTP {status}")
    return 0 if status in (200, 202) else 1


if __name__ == "__main__":
    raise SystemExit(main())
