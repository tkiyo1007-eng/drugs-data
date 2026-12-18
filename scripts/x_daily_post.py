#!/usr/bin/env python3
"""供給状況の変更をXへ投稿する（日別・週次まとめ・月次レポートの案内のみ）。

- 日別：最新の変更日を1回（従来どおり）
- 週次：前週（月〜日、日本時間）に変更記録があれば、月〜水曜の実行で1回
- 月次：reports/YYYY-MM.json が作成されてから7日以内に1回

- 投稿するのは status_changes.json に変更記録がある日だけ。記録がない日・取得に
  失敗した日は投稿しない（「変更なし」「供給問題なし」と誤認させないため）。
- 件数は厚労省公表データ上の区分変更の集計で、代替薬の推奨や在庫の断定は書かない。
- 同じ日付は二度投稿しない（x_post_log.json）。初回有効化時に過去分をまとめて
  流さないよう、実行日から MAX_AGE_DAYS を超える変更日は投稿しない。
- 認証情報は環境変数（GitHub Secrets）からだけ読み、ログや出力に書かない。

使い方:
  python3 scripts/x_daily_post.py build --out /tmp/x_post.json   # 文面を作るだけ
  python3 scripts/x_daily_post.py post --plan /tmp/x_post.json    # 投稿して記録
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from jst_time import jst_today
import manufacturer_x_plan

SITE_URL = "https://kyokyu-navi.jp/"
LOG_PATH = Path("x_post_log.json")
MAX_AGE_DAYS = 3
MAX_WEIGHTED_LENGTH = 280
X_URL_LENGTH = 23  # t.co短縮後の長さ
POST_ENDPOINT = "https://api.x.com/2/tweets"
ME_ENDPOINT = "https://api.x.com/2/users/me"
CREDENTIAL_ENV = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
URL_PATTERN = re.compile(r"https?://\S+")


def category(status: str) -> str | None:
    if "通常出荷" in status:
        return "ok"
    if "供給停止" in status:
        return "stopped"
    if "限定出荷" in status:
        return "limited"
    return None


def supply_hashtags(*, stopped: int, limited: int) -> str:
    """集計された変更に合う検索語を使う。供給停止から製造中止は推定しない。"""
    topic = "#出荷停止" if stopped > 0 else "#限定出荷" if limited > 0 else "#医薬品供給"
    return "#出荷調整 " + topic


def _weigh(text: str) -> int:
    total = 0
    for char in text:
        code = ord(char)
        light = code <= 4351 or 8192 <= code <= 8205 or 8208 <= code <= 8223 or 8242 <= code <= 8247
        total += 1 if light else 2
    return total


def weighted_length(text: str) -> int:
    """Xの文字数計算（twitter-text v3）。URLは23文字、CJK等は2文字として数える。"""
    total, position = 0, 0
    for match in URL_PATTERN.finditer(text):
        total += _weigh(text[position:match.start()]) + X_URL_LENGTH
        position = match.end()
    return total + _weigh(text[position:])


def load_log(path: Path | None = None) -> dict:
    path = path or LOG_PATH
    if not path.exists():
        return {"posted": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("posted"), list):
        raise ValueError(f"{path}: 形式が不正です")
    return data


def build_plan(changes: list, log: dict, today: dt.date) -> dict:
    if not isinstance(changes, list) or not changes:
        return {"action": "skip", "reason": "変更履歴が空、または取得できません"}
    dates = sorted({entry.get("date") for entry in changes if isinstance(entry, dict)
                    and isinstance(entry.get("date"), str)}, reverse=True)
    if not dates:
        return {"action": "skip", "reason": "変更履歴に日付がありません"}
    latest = dates[0]
    try:
        latest_date = dt.datetime.strptime(latest, "%Y/%m/%d").date()
    except ValueError:
        return {"action": "skip", "reason": f"変更日の形式が不正です: {latest}"}
    if latest_date > today:
        return {"action": "skip", "reason": f"変更日 {latest} が実行日より未来です"}
    if (today - latest_date).days > MAX_AGE_DAYS:
        return {"action": "skip", "reason": f"最新の変更日 {latest} が{MAX_AGE_DAYS}日より前です"}
    if latest in posted_keys(log):
        return {"action": "skip", "reason": f"{latest} は投稿済みです"}

    entries = [entry for entry in changes if entry.get("date") == latest]
    counts = Counter()
    for entry in entries:
        before, after = category(str(entry.get("from", ""))), category(str(entry.get("to", "")))
        if before is None or after is None:
            return {"action": "skip", "reason": f"未対応の供給区分を含むため投稿しません: {entry.get('yj')}"}
        if after == "limited" and before != "limited":
            counts["limited"] += 1
        elif after == "stopped" and before != "stopped":
            counts["stopped"] += 1
        elif after == "ok":
            counts["ok"] += 1
        else:
            counts["other"] += 1

    iso = latest_date.isoformat()
    url = f"{SITE_URL}updates/{iso}.html"
    lines = [f"【医薬品の供給状況の変更】{latest_date.month}月{latest_date.day}日の更新分（厚労省公表データ）",
             f"変更があった医薬品：{len(entries)}品目"]
    for key, label in (("limited", "限定出荷へ"), ("stopped", "供給停止へ"),
                       ("ok", "通常出荷へ"), ("other", "その他の区分変更")):
        if counts[key]:
            lines.append(f"・{label}：{counts[key]}品目")
    lines += ["品目の一覧▶ " + url,
              supply_hashtags(stopped=counts["stopped"], limited=counts["limited"])]
    text = "\n".join(lines)
    length = weighted_length(text)
    if length > MAX_WEIGHTED_LENGTH:
        return {"action": "skip", "reason": f"文字数が上限を超えます（{length}）"}
    return {"action": "post", "kind": "daily", "key": latest, "date": latest, "url": url,
            "text": text, "weighted_length": length}


def posted_keys(log: dict) -> set[str]:
    return {str(item.get("key") or item.get("date")) for item in log["posted"] if isinstance(item, dict)}


def count_transitions(entries: list) -> Counter | None:
    counts = Counter()
    for entry in entries:
        before, after = category(str(entry.get("from", ""))), category(str(entry.get("to", "")))
        if before is None or after is None:
            return None
        if after == "limited" and before != "limited":
            counts["limited"] += 1
        elif after == "stopped" and before != "stopped":
            counts["stopped"] += 1
        elif after == "ok":
            counts["ok"] += 1
        else:
            counts["other"] += 1
    return counts


def finalize(plan: dict) -> dict:
    length = weighted_length(plan["text"])
    if length > MAX_WEIGHTED_LENGTH:
        return {"action": "skip", "kind": plan["kind"], "reason": f"文字数が上限を超えます（{length}）"}
    return {**plan, "action": "post", "weighted_length": length}


def build_weekly_plan(changes: list, log: dict, today: dt.date) -> dict:
    if today.weekday() > 2:
        return {"action": "skip", "kind": "weekly", "reason": "週次まとめは月〜水曜の実行だけ投稿します"}
    start = today - dt.timedelta(days=today.weekday() + 7)
    end = start + dt.timedelta(days=6)
    key = f"weekly:{start.isoformat()}"
    if key in posted_keys(log):
        return {"action": "skip", "kind": "weekly", "reason": f"{start}の週は投稿済みです"}
    entries = []
    for entry in changes if isinstance(changes, list) else []:
        try:
            day = dt.datetime.strptime(str(entry.get("date")), "%Y/%m/%d").date()
        except ValueError:
            continue
        if start <= day <= end:
            entries.append(entry)
    if not entries:
        return {"action": "skip", "kind": "weekly", "reason": f"{start}〜{end}の変更記録がないため投稿しません"}
    counts = count_transitions(entries)
    if counts is None:
        return {"action": "skip", "kind": "weekly", "reason": "未対応の供給区分を含むため投稿しません"}
    days = len({entry["date"] for entry in entries})
    detail = "・".join(f"{label}{counts[key_]}" for key_, label in (
        ("limited", "限定出荷へ"), ("stopped", "供給停止へ"), ("ok", "通常出荷へ"), ("other", "その他")) if counts[key_])
    url = f"{SITE_URL}updates/index.html"
    text = "\n".join((
        f"【先週のまとめ】{start.month}/{start.day}〜{end.month}/{end.day}の医薬品供給状況（厚労省公表データ）",
        f"区分が変わった医薬品：{len(entries)}品目（{days}日分の更新）",
        detail,
        "日別の一覧▶ " + url,
        supply_hashtags(stopped=counts["stopped"], limited=counts["limited"]),
    ))
    return finalize({"kind": "weekly", "key": key, "url": url, "text": text})


def build_monthly_plan(reports_dir: Path, log: dict, today: dt.date) -> dict:
    paths = sorted(reports_dir.glob("*.json")) if reports_dir.is_dir() else []
    if not paths:
        return {"action": "skip", "kind": "monthly", "reason": "月次レポートがまだありません"}
    report = json.loads(paths[-1].read_text(encoding="utf-8"))
    month, snapshot = report.get("month"), report.get("snapshot_date")
    try:
        snapshot_date = dt.date.fromisoformat(str(snapshot))
    except ValueError:
        return {"action": "skip", "kind": "monthly", "reason": "レポートの作成日が不正です"}
    key = f"monthly:{month}"
    if key in posted_keys(log):
        return {"action": "skip", "kind": "monthly", "reason": f"{month}のレポートは告知済みです"}
    if not 0 <= (today - snapshot_date).days <= 7:
        return {"action": "skip", "kind": "monthly", "reason": f"{month}のレポート作成から7日を超えています"}
    changes = report.get("changes") or {}
    year, number = str(month).split("-")
    top = "、".join(item["name"] for item in (report.get("top_new_restriction_categories") or [])[:2])
    url = f"{SITE_URL}reports/{month}.html"
    lines = [f"【医薬品供給レポート {year}年{int(number)}月】",
             f"区分が変わった医薬品：{changes.get('items', 0)}品目"
             f"（限定出荷へ{changes.get('to_limited', 0)}・供給停止へ{changes.get('to_stopped', 0)}・通常出荷へ{changes.get('to_ok', 0)}）"]
    if top:
        lines.append(f"新たな制限が多かった分類：{top}")
    lines += ["薬効分類別の動向・公表区分の件数▶ " + url,
              supply_hashtags(stopped=changes.get("to_stopped", 0), limited=changes.get("to_limited", 0))]
    return finalize({"kind": "monthly", "key": key, "url": url, "text": "\n".join(lines)})


def oauth1_header(method: str, url: str, credentials: dict) -> str:
    params = {
        "oauth_consumer_key": credentials["X_API_KEY"],
        "oauth_nonce": secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_token": credentials["X_ACCESS_TOKEN"],
        "oauth_version": "1.0",
    }
    quote = lambda value: urllib.parse.quote(str(value), safe="~")
    base = "&".join((method.upper(), quote(url),
                     quote("&".join(f"{quote(k)}={quote(v)}" for k, v in sorted(params.items())))))
    key = f"{quote(credentials['X_API_SECRET'])}&{quote(credentials['X_ACCESS_TOKEN_SECRET'])}"
    params["oauth_signature"] = base64.b64encode(
        hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{quote(k)}="{quote(v)}"' for k, v in sorted(params.items()))


def post_to_x(text: str, credentials: dict) -> str:
    body = json.dumps({"text": text}, ensure_ascii=False).encode()
    request = urllib.request.Request(POST_ENDPOINT, data=body, method="POST", headers={
        "Authorization": oauth1_header("POST", POST_ENDPOINT, credentials),
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"Xへの投稿に失敗しました（HTTP {error.code}）: {detail}") from None
    post_id = (data.get("data") or {}).get("id")
    if not post_id:
        raise RuntimeError("Xの応答に投稿IDがありません")
    return str(post_id)


def load_credentials() -> tuple[dict, list[str]]:
    """Secretsを読み、貼り付け時に紛れ込みやすい前後の空白・改行を取り除く。"""
    credentials = {name: (os.environ.get(name) or "").strip() for name in CREDENTIAL_ENV}
    return credentials, [name for name, value in credentials.items() if not value]


def whoami(credentials: dict) -> str:
    """投稿せずに認証だけ確認し、認証されたアカウントのユーザー名を返す。"""
    request = urllib.request.Request(ME_ENDPOINT, method="GET", headers={
        "Authorization": oauth1_header("GET", ME_ENDPOINT, credentials),
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"Xの認証に失敗しました（HTTP {error.code}）: {detail}") from None
    username = (data.get("data") or {}).get("username")
    if not username:
        raise RuntimeError("Xの応答にユーザー名がありません")
    return str(username)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--changes", type=Path, default=Path("status_changes.json"))
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--today", type=dt.date.fromisoformat, default=None)
    build.add_argument("--reports", type=Path, default=Path("reports"))
    build.add_argument("--manufacturer", action="store_true")
    sub.add_parser("whoami")
    post = sub.add_parser("post")
    post.add_argument("--plan", type=Path, required=True)
    post.add_argument("--log", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.command == "whoami":
        credentials, missing = load_credentials()
        if missing:
            print(f"❌ 認証情報が未設定です: {', '.join(missing)}", file=sys.stderr)
            return 1
        try:
            print(f"✅ 認証成功: @{whoami(credentials)} として投稿できます（書き込み権限は投稿時に確認）")
        except RuntimeError as error:
            print(f"❌ {error}", file=sys.stderr)
            print("   コンシューマーキーとアクセストークンが同じアプリの最新の組か、前後に空白がないかを確認してください。",
                  file=sys.stderr)
            return 1
        return 0

    if args.command == "build":
        changes = json.loads(args.changes.read_text(encoding="utf-8"))
        log, today = load_log(), args.today or jst_today()
        posts = [build_plan(changes, log, today), build_weekly_plan(changes, log, today),
                 build_monthly_plan(args.reports, log, today)]
        posts[0].setdefault("kind", "daily")
        if args.manufacturer:
            posts.append(manufacturer_x_plan.build(Path('.'), log, today, finalize))
        plan = {"posts": posts}
        args.out.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    posts = [item for item in plan.get("posts", []) if item.get("action") == "post"]
    for item in plan.get("posts", []):
        if item.get("action") != "post":
            print(f"投稿しません（{item.get('kind')}）: {item.get('reason')}")
    if not posts:
        return 0
    credentials, missing = load_credentials()
    if missing:
        print(f"❌ 認証情報が未設定です: {', '.join(missing)}", file=sys.stderr)
        return 1
    for item in posts:
        log = load_log(args.log)
        if item["key"] in posted_keys(log):
            print(f"{item['key']} は投稿済みのため中止します")
            continue
        if item["kind"] == "manufacturer":
            current = manufacturer_x_plan.build(Path('.'), log, jst_today(), finalize)
            if current.get('action') != 'post' or current != item:
                raise ValueError('メーカー速報の当日確認・配信上限・文面が一致しません')
            manufacturer_x_plan.verify_published(item)
            # Persist before sending: an uncertain network result must not be retried.
            pending = {'key': item['key'], 'kind': 'manufacturer', 'post_day': item['post_day'],
                       'document_key': item['document_key'], 'state': 'pending'}
            if 'companion_document' in item:
                pending['companion_sha256'] = item['companion_document']['sha256']
            log['posted'].insert(0, pending)
            (args.log or LOG_PATH).write_text(json.dumps(log, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            manufacturer_x_plan.reserve_remote(args.log or LOG_PATH)
            log = load_log(args.log)
            reserved = next((r for r in log['posted'] if r.get('key') == item['key']
                             and r.get('state') == 'pending' and r.get('document_key') == item['document_key']
                             and r.get('companion_sha256') == pending.get('companion_sha256')), None)
            without_reservation = {'posted': [r for r in log['posted'] if r.get('key') != item['key']]}
            refreshed = manufacturer_x_plan.build(Path('.'), without_reservation, jst_today(), finalize)
            if reserved is None or refreshed != item:
                raise ValueError('予約保存後にメーカー速報の承認設定・当日確認・文面が変更されました')
            manufacturer_x_plan.verify_published(item)
        post_id = post_to_x(item["text"], credentials)
        record = {"key": item["key"], "kind": item["kind"], "post_id": post_id,
                  "posted_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        if item["kind"] == "daily":
            record["date"] = item["date"]
        if item['kind'] == 'manufacturer':
            log['posted'] = [r for r in log['posted'] if r.get('key') != item['key']]
            record.update(post_day=item['post_day'], document_key=item['document_key'], state='posted')
            if 'companion_document' in item:
                record['companion_sha256'] = item['companion_document']['sha256']
        log["posted"].insert(0, record)
        # Uncertain manufacturer sends and document dedup keys are never discarded.
        maker_records = [r for r in log['posted'] if r.get('kind') == 'manufacturer']
        ordinary_records = [r for r in log['posted'] if r.get('kind') != 'manufacturer'][:200]
        log['posted'] = maker_records + ordinary_records
        # 1件ごとに保存し、途中で失敗しても成功分を二重投稿しない
        (args.log or LOG_PATH).write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"✅ 投稿しました: {item['key']}（ID {post_id}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
