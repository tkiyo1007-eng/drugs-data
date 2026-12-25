"""日次処理で採用した保存案内だけを比較する。ここからの外部アクセスはない。"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote, urlsplit

from fetch_maker_announcements import SOURCE_MAKERS, load_manual_announcements
from fetch_manufacturer_bulletins import JST, SHA, digest, valid_date
from manufacturer_review_queue import ReviewQueue
from validate_maker_announcements import validate_health_document
from validate_manufacturer_notices import is_official_maker_source

ROOT = Path(__file__).resolve().parents[1]
# 既存の一覧分類は確認の順番にだけ使う。公表区分や包装の判定には渡さない。
REVIEW_ORDER = {"stopped": "停止", "limited": "調整", "supply": "供給関連",
                "resumed": "再開", "package_discontinued": "包装中止",
                "discontinued": "販売中止", "handling_discontinued": "取扱中止"}


def source_document(maker, value):
    """Only link official PDFs or the Nipro document route. No query tokens, user info or raw markup."""
    try:
        url = urlsplit(value)
        # ニプロの公式資料は拡張子が付かない。公開一覧にある固定の文書パスに限定。
        nipro = (maker == "ニプロ" and url.hostname == "med.nipro.co.jp" and re.fullmatch(
            r"/sfsites/c/sfc/servlet[.]shepherd/version/download/[a-zA-Z0-9]{18}", url.path))
        if (url.netloc == url.hostname and is_official_maker_source(maker, url)
                and not url.query and not url.fragment and (url.path.lower().endswith(".pdf") or nipro)):
            return "https://" + url.hostname + quote(url.path, safe="/%.-_~")
    except ValueError:
        pass
    return None


def review(health, rows, previous, today, *, now=None):
    queue = ReviewQueue(previous, set(SOURCE_MAKERS.values()), now or dt.datetime.combine(today, dt.time(), JST))

    def unavailable(message):
        saved = previous.copy()
        return saved, "\n".join([*queue.finish(saved), message]), 0

    if validate_health_document(health) or not health.get("last_attempt"):
        raise ValueError("収集状態が不正")
    attempt = health["last_attempt"]
    day = attempt["checked"]
    if not 0 <= (today - dt.date.fromisoformat(day)).days <= 1:
        return unavailable(f"保存情報の試行日 {day} は当日・前日の範囲外です。差分未確認。")
    if attempt["status"] not in ("success", "partial"):
        return unavailable(f"{day} の日次取得または検証が失敗したため、保存情報の差分は未確認です。")

    accepted = {r["source"]: r for r in health["sources"]}
    attempted = {r["source"]: r for r in attempt["sources"]}
    by_maker = {}
    for source, maker in SOURCE_MAKERS.items():
        # 日医工は一覧と表が混在するので、2系統とも採用された時に限る。
        a, b = attempted.get(source, {}), accepted.get(source, {})
        ok = (a.get("ok") and b.get("ok") and not a.get("retained")
              and a.get("last_success") == b.get("last_success") == day
              and a.get("count") == b.get("count"))
        by_maker[maker] = by_maker.get(maker, True) and ok

    current = {maker: {} for maker in by_maker}
    documents = {}
    for row, matched in rows:
        maker = row["maker"]
        if not by_maker.get(maker) or (matched and row.get("checked") != day):
            continue
        key = digest(row["url"])
        link = source_document(maker, row["url"])
        if link:
            kind = row.get("event_type")
            candidate_date = row.get("announced_at")
            hint = (list(REVIEW_ORDER).index(kind) if kind in REVIEW_ORDER else len(REVIEW_ORDER),
                    REVIEW_ORDER.get(kind, "要確認"), candidate_date if valid_date(candidate_date) else "")
            documents.setdefault((maker, key), (link, set()))[1].add(hint)
        current[maker].setdefault(key, set()).add(digest([row["title"], row.get("announced_at")]))
    saved, changes = {}, 0
    when = "当日" if day == today.isoformat() else "前日"
    lines = [f"取得日 {day}（{when}）。前回の保存記録との比較です。ここでは各社へ再アクセスしていません。",
             "自動照合した代表案内と未照合案内をURL単位で集計します。メーカー全件の新着や供給区分の変更数とは異なります。", ""]
    for maker, ok in by_maker.items():
        prior = previous.get(maker)
        old = prior.get("seen") if isinstance(prior, dict) else None
        if (isinstance(old, dict) and valid_date(prior.get("day")) and prior["day"] <= day
                and all(SHA.fullmatch(k) and isinstance(v, str) and SHA.fullmatch(v) for k, v in old.items())):
            saved[maker] = {"day": prior["day"], "seen": old}
        if not ok:
            lines.append(f"- {maker}　取得失敗・採用未確認。差分未算出")
            continue
        seen = {k: digest(sorted(v)) for k, v in current[maker].items()}
        if maker not in saved:
            lines.append(f"- {maker}　基準を保存。初回または比較元不明")
        else:
            new = len(seen.keys() - old.keys())
            revised = sum(seen[k] != old[k] for k in seen.keys() & old.keys())
            if new or revised:
                lines.append(f"- **{maker}**　新規 {new}本、改訂候補 {revised}本（前回取得日 {prior['day']}）")
                changes += new + revised
                for label, keys in (("新規", seen.keys() - old.keys()),
                                    ("改訂候補", {k for k in seen.keys() & old.keys() if seen[k] != old[k]})):
                    queue.add(maker, label, [(k, seen[k]) for k in keys])
                    entries = []
                    for k in keys:
                        if (maker, k) not in documents:
                            continue
                        url, hints = documents[maker, k]
                        rank, kind, date = next(iter(hints)) if len(hints) == 1 else (-1, "複数記載", "")
                        age = (dt.date.fromisoformat(day) - dt.date.fromisoformat(date)).days if date else 0
                        entries.append((rank, age, url, kind, date))
                    for i, (_, _, url, kind, date) in enumerate(sorted(entries)[:10], 1):
                        lines.append(f"  - {label}の公式資料　[原文{i}]({url})　{kind}候補　参考日 {date or '不明'}")
        saved[maker] = {"day": day, "seen": seen}
    if len(lines) == 3:
        lines.append("今回、新たに検知した追加・改訂候補はありません。")
    if changes:
        lines.insert(2, "新規は前回の保存対象になかったURLで、以前の案内も含みます。改訂候補は同じURLの見出しまたは日付の差分です。"
                     "候補の分類と参考日は見出しやファイル名からの自動抽出です。実施日・出荷状況は原文で確認してください。")
        lines.append("\n確認先　`maker_announcements.json` と `unmatched_maker_announcements.json` の該当メーカー。掲載前に原文を確認してください。")
    return saved, "\n".join([*queue.finish(saved), *lines]), changes


def write_summary(summary):
    message = f"## 日次収集の保存結果\n\n{summary}\n"
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(message)
    else:
        print(message)


def main(path):
    def read(name):
        return json.loads((ROOT / name).read_text(encoding="utf-8"))

    try:
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(previous, dict):
            raise ValueError
    except ValueError:
        print("::warning::日次の比較記録を読み取れないため基準を作り直します。")
        previous = {}
    now = dt.datetime.now(JST)
    try:
        manual, _, _ = load_manual_announcements(ROOT / "manual_announcements.json", ROOT / "manual_announcement_groups.json")
        rows = [(v, True) for k, v in read("maker_announcements.json").items() if k not in manual]
        rows.extend((v, False) for v in read("unmatched_maker_announcements.json"))
        saved, summary, count = review(read("maker_collection_health.json"), rows, previous, now.date(), now=now)
    except (ValueError, OSError, AttributeError, KeyError, TypeError):
        queue = ReviewQueue(previous, set(SOURCE_MAKERS.values()), now, read_only=True)
        write_summary("\n".join([*queue.finish({}), "保存情報を確認できません。差分未算出です。"]))
        raise SystemExit("日次の保存情報の読込・検証に失敗しました")
    write_summary(summary)
    if count:
        print(f"::warning::日次収集の保存案内に新規・改訂候補が{count}本あります。実行概要で確認してください。")
    if saved != previous:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except (ValueError, OSError, AttributeError, KeyError, TypeError):
        write_summary("保存情報を確認できません。差分未算出です。")
        raise SystemExit("日次の保存情報の読込・検証に失敗しました")
