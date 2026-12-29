"""日次処理で採用した保存案内だけを比較する。ここからの外部アクセスはない。"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote, urlsplit

from fetch_maker_announcements import SOURCE_MAKERS, load_manual_announcements
from fetch_manufacturer_bulletins import JST, SHA, digest, valid_date
from manufacturer_review_queue import REVIEW_ORDER, ReviewDocument, ReviewQueue, review_kind
from validate_maker_announcements import validate_health_document
from validate_manufacturer_notices import is_official_maker_source

ROOT = Path(__file__).resolve().parents[1]


def source_document(maker, value):
    """Only link official PDFs or the Nipro document route. No query tokens, user info or raw markup."""
    if not isinstance(value, str) or len(value) > 1024 or re.search(r"[\x00-\x1f\x7f\\?#]", value):
        return None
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


def review(health, rows, previous, today, *, now=None, preview=False):
    if validate_health_document(health) or not health.get("last_attempt"):
        raise ValueError("収集状態が不正")
    attempt = health["last_attempt"]
    day = attempt["checked"]
    unavailable = ""
    if not 0 <= (today - dt.date.fromisoformat(day)).days <= 1:
        unavailable = f"保存情報の試行日 {day} は当日・前日の範囲外です。差分未確認。"
    elif attempt["status"] not in ("success", "partial"):
        unavailable = f"{day} の日次取得または検証が失敗したため、保存情報の差分は未確認です。"
    queue = ReviewQueue(previous, set(SOURCE_MAKERS.values()), now or dt.datetime.combine(today, dt.time(), JST),
                        read_only=preview or bool(unavailable))
    if unavailable:
        saved = previous.copy()
        return saved, "\n".join([*queue.finish(saved, preview=preview), unavailable]), 0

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
        # クエリ付き等で原文を直接案内できない場合も、確認の優先度は同じ。
        link = source_document(maker, row["url"]) or ""
        kind = review_kind(row.get("event_type"), row["title"])
        candidate_date = row.get("announced_at")
        hint = (list(REVIEW_ORDER).index(kind) if kind in REVIEW_ORDER else len(REVIEW_ORDER),
                REVIEW_ORDER.get(kind, "要確認"), candidate_date if valid_date(candidate_date) else "")
        documents.setdefault((maker, key), (link, set()))[1].add(hint)
        current[maker].setdefault(key, set()).add(digest([row["title"], row.get("announced_at")]))
    saved, changes, compared = {}, 0, 0
    verified = {}
    when = "当日" if day == today.isoformat() else "前日"
    lines = [f"取得日 {day}（{when}）。前回の保存記録との比較です。ここでは各社へ再アクセスしていません。",
             "自動照合した代表案内と未照合案内をURL単位で集計します。メーカー全件の新着や供給区分の変更数とは異なります。", ""]
    for maker, ok in by_maker.items():
        prior = previous.get(maker)
        old = prior.get("seen") if isinstance(prior, dict) else None
        if (isinstance(old, dict) and valid_date(prior.get("day")) and prior["day"] <= day
                and all(isinstance(k, str) and SHA.fullmatch(k) and isinstance(v, str) and SHA.fullmatch(v)
                        for k, v in old.items())):
            saved[maker] = {"day": prior["day"], "seen": old}
        if not ok:
            lines.append(f"- {maker}　取得失敗・採用未確認。差分未算出")
            continue
        seen = {k: digest(sorted(v)) for k, v in current[maker].items()}
        for k, fingerprint in seen.items():
            url, hints = documents[maker, k]
            rank, kind, date = next(iter(hints)) if len(hints) == 1 else (len(REVIEW_ORDER), "複数記載", "")
            age = (dt.date.fromisoformat(day) - dt.date.fromisoformat(date)).days if date else 0
            verified[maker, k, fingerprint] = ReviewDocument(rank, age, url, kind, date)
        if maker not in saved:
            note = "比較元を確認できず、差分未算出" if preview else "基準を保存。初回または比較元不明"
            lines.append(f"- {maker}　{note}")
        else:
            compared += 1
            new = len(seen.keys() - old.keys())
            revised = sum(seen[k] != old[k] for k in seen.keys() & old.keys())
            if new or revised:
                lines.append(f"- **{maker}**　新規 {new}本、改訂候補 {revised}本（前回取得日 {prior['day']}）")
                changes += new + revised
                for label, keys in (("新規", seen.keys() - old.keys()),
                                    ("改訂候補", {k for k in seen.keys() & old.keys() if seen[k] != old[k]})):
                    queue.add(maker, label, [(k, seen[k]) for k in keys], recheck=True)
        saved[maker] = {"day": day, "seen": seen}
    if compared == len(by_maker) and not changes:
        lines.append("今回、新たに検知した追加・改訂候補はありません。")
    lines.insert(2, f"比較できたメーカー　{compared}社／{len(by_maker)}社")
    if queue.pending:
        lines.insert(2, "新規は前回の保存対象になかったURLで、以前の案内も含みます。改訂候補は同じURLの見出しまたは日付の差分です。"
                     "候補の分類と参考日は見出しやファイル名からの自動抽出です。実施日・出荷状況は原文で確認してください。")
        lines.append("\n確認先　`maker_announcements.json` と `unmatched_maker_announcements.json` の該当メーカー。掲載前に原文を確認してください。")
    return saved, "\n".join([*queue.finish(saved, documents=verified, preview=preview), *lines]), changes


def write_summary(summary, heading="日次収集の保存結果"):
    message = f"## {heading}\n\n{summary}\n"
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(message)
    else:
        print(message)


def load_daily(*, committed=False):
    def read(name):
        if committed:
            # 取込直前のコア更新で確定済みのローカル版。浅い履歴でも親コミットは不要。
            return json.loads(subprocess.check_output(
                ["git", "show", "HEAD:" + name], cwd=ROOT, env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
                stderr=subprocess.DEVNULL, timeout=10))
        return json.loads((ROOT / name).read_text(encoding="utf-8"))

    # 日次の取得処理は手動登録を変更しない。比較の両側から同じ登録品目を除く。
    manual, _, _ = load_manual_announcements(ROOT / "manual_announcements.json", ROOT / "manual_announcement_groups.json")
    matched = read("maker_announcements.json")
    unmatched = read("unmatched_maker_announcements.json")
    if not isinstance(matched, dict) or not matched or not isinstance(unmatched, list):
        raise ValueError("保存案内の形式が不正")
    rows = [(v, True) for k, v in matched.items() if k not in manual]
    rows.extend((v, False) for v in unmatched)
    return read("maker_collection_health.json"), rows


def after_import(now):
    """日次の取込直後のみ。毎時監視のキャッシュ・確認IDを一切読み書きしない。"""
    baseline, previous_rows = load_daily(committed=True)
    health, rows = load_daily()
    if any(validate_health_document(h) or not h.get("last_attempt") for h in (baseline, health)):
        raise ValueError("収集状態が不正")
    old, new = baseline["last_attempt"], health["last_attempt"]
    old_day, new_day = (dt.date.fromisoformat(record["checked"]) for record in (old, new))
    if old_day > new_day or not 0 <= (now.date() - new_day).days <= 1:
        raise ValueError("取込日の前後関係または鮮度を確認できません")
    # 休日を挟む場合も、比較元は当時の取得成否と保存内容の一致を検査する。
    # 現行版の鮮度判定および毎時監視の判定は緩めない。
    before = review(baseline, previous_rows, {}, old_day, now=now, preview=True)[0]
    status = {"success": "取得成功", "partial": "一部取得失敗", "failed": "取得・検証失敗"}
    intro = (f"比較元　{old_day}（{status[old['status']]}） → 今回　{new_day}（{status[new['status']]}）\n\n"
             "毎時監視の確認待ちは変更しません。次の毎時監視と同じ候補が含まれることがあります。\n\n")
    if not before:
        write_summary(intro + "比較元に照合可能な取得記録がないため、差分未確認です。",
                      "メーカー案内の取込直後の確認")
        print("::warning::メーカー案内の比較元を確認できませんでした。")
        return
    _, summary, count = review(health, rows, before, now.date(), now=now, preview=True)
    write_summary(intro + summary, "メーカー案内の取込直後の確認")
    if count:
        print(f"::warning::取込直後の原文確認候補が{count}本あります。実行概要で確認してください。")


def main(path):
    try:
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(previous, dict):
            raise ValueError
    except ValueError:
        print("::warning::日次の比較記録を読み取れないため基準を作り直します。")
        previous = {}
    now = dt.datetime.now(JST)
    try:
        health, rows = load_daily()
        saved, summary, count = review(health, rows, previous, now.date(), now=now)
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
        if sys.argv[1:] == ["--after-import"]:
            after_import(dt.datetime.now(JST))
        else:
            main(Path(sys.argv[1]))
    except (ValueError, OSError, AttributeError, KeyError, TypeError, subprocess.SubprocessError):
        write_summary("保存情報を確認できません。差分未算出です。")
        raise SystemExit("日次の保存情報の読込・検証に失敗しました")
