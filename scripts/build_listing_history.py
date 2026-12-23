"""Track Web first listings and the last change of major supply class by source edition.

Run after version/spec generation. The normal path needs only HEAD and the new
working files. --rebuild replays the archived editions (see DATA_PIPELINE.md).
"""
import argparse
import csv
from datetime import date
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile

from build_shipment_diff import CSV, require, snapshot
from validate_supply_data import ALLOWED_STATUSES

FILE = "listing_history.json"
SOURCE = "mhlw_source.json"
SPEC = "specification_differences.json"
YJ = re.compile("[0-9][A-Z0-9]{11}")
# These anchors define the reproducible bootstrap range, not the first listing
# dates. The older extracts lack specification proof and are exclusion-only.
KNOWN = "267058d4d90349fc9965461b8653d4d2b5d03973"
BASE = "9832879d2f6fe61cef5320eefd14cdf94a635d2e"


def major(status):
    require(status in ALLOWED_STATUSES, "供給区分が不正です")
    return "限定" if status[0] in "②③④" else status[0]


def eligible(key, identity):
    # The selling company may be blank. It must still agree between editions.
    return YJ.fullmatch(key) and all(identity[:3]) and all(identity[4:])


def baseline(edition, known):
    meta, rows = edition
    return {"schema": 1, "since": meta["date"], "current": meta, "first": {}, "changes": {},
            "retired": sorted(k for k in known - rows.keys() if YJ.fullmatch(k))}


def validate(ledger, edition):
    meta, rows = edition
    start, end = ledger["since"], meta["date"]
    require(ledger["schema"] == 1 and ledger["current"] == meta and
            date.fromisoformat(start).isoformat() == start <= end, "掲載履歴の前版が一致しません")
    absent = ledger["retired"]
    require(isinstance(absent, list) and len(set(absent)) == len(absent)
            and all(YJ.fullmatch(k) and k not in rows for k in absent), "既知YJの記録が不正です")
    for kind in ("first", "changes"):
        require(isinstance(ledger[kind], dict), "掲載履歴の形式が不正です")
        for key, value in ledger[kind].items():
            require(key in rows and eligible(key, rows[key][0]), "掲載履歴と対象品目が一致しません")
            if kind == "changes":
                day, before, after = value
                require(major(before) != major(after) == major(rows[key][1])
                        and ledger["first"].get(key, start) < day, "掲載履歴と供給区分が一致しません")
            else:
                day = value
            require(date.fromisoformat(day).isoformat() == day and start < day <= end,
                    "掲載履歴の基準日が範囲外です")


def advance(ledger, older, newer):
    validate(ledger, older)
    old, before = older
    new, after = newer
    day = new["date"]
    repeated = day == old["date"]
    require(old["date"] <= day and repeated == (old["source"] == new["source"]),
            "原表の日付または版が逆転・重複しています")
    if repeated:
        require(before.keys() == after.keys() and all(before[k][1] == after[k][1] for k in before),
                "同一原表で収録品目または供給区分が変わっています")
    retired = set(ledger["retired"])
    out = baseline(newer, retired | before.keys())
    out["since"] = ledger["since"]
    matched = 0
    for key, (identity, status, _) in after.items():
        if not eligible(key, identity):
            continue
        if key not in before:
            if key not in retired:
                out["first"][key] = day
            continue
        previous, prior, _ = before[key]
        if previous != identity:
            continue
        matched += 1
        if key in ledger["first"]:
            out["first"][key] = ledger["first"][key]
        if major(prior) != major(status):
            out["changes"][key] = [day, prior, status]
        elif key in ledger["changes"]:
            out["changes"][key] = ledger["changes"][key]
    require(matched > 0, "連続する原表で同一品目を確認できません")
    validate(out, newer)
    return out


def build(repo, rebuild=False):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    def read(commit, name):
        return git("show", commit + ":" + name)

    def archived(commit):
        return snapshot(lambda name: read(commit, name))

    def commits(base, *files):
        return git("log", "--first-parent", "--reverse", "--format=%H", base, "--", *files).decode().splitlines()

    if rebuild:
        known = set()
        for commit in [KNOWN] + commits(KNOWN + ".." + BASE, CSV):
            for row in csv.DictReader(io.StringIO(read(commit, CSV).decode("utf-8-sig"))):
                key = row["YJコード"].strip()
                if YJ.fullmatch(key):
                    known.add(key)
        last = archived(BASE)
        ledger = baseline(last, known)
        pending = commits(BASE + "..HEAD", CSV, SOURCE, SPEC)
    else:
        ledger = json.loads(read("HEAD", FILE))
        last = archived("HEAD")
        pending = []
        if ledger["current"] != last[0]:
            # A manual CSV correction or failed optional job may have left the
            # sidecar behind. Replay all intervening versions, never jump a gap.
            for commit in reversed(commits("HEAD", CSV, SOURCE, SPEC)):
                spec = json.loads(read(commit, SPEC))
                if (spec["csv_sha256"] == ledger["current"]["csv"]
                        and spec["source_sha256"] == ledger["current"]["source"]
                        and spec["source_date"] == ledger["current"]["date"]):
                    last = archived(commit)
                    break
                pending.append(commit)
            pending.reverse()
        validate(ledger, last)

    # Keep the final corrected extract for each day. Never silently cross
    # conflicting originals for a single date.
    editions = {}
    for commit in pending:
        source = json.loads(read(commit, SOURCE))
        day, sha = source["excel_date"], source["sha256"]
        require(not editions or day >= next(reversed(editions)), "原表の順序が不正です")
        require(day not in editions or editions[day][0] == sha, "同日に異なる原表があります")
        editions[day] = (sha, commit)
    for _, commit in editions.values():
        current = archived(commit)
        ledger = advance(ledger, last, current)
        last = current
    current = snapshot(lambda name: (repo / name).read_bytes())
    return advance(ledger, last, current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    ledger = build(args.repo, args.rebuild)
    dest = args.repo / FILE
    with tempfile.NamedTemporaryFile("w", dir=args.repo, delete=False, encoding="utf-8") as out:
        json.dump(ledger, out, ensure_ascii=False, sort_keys=True, indent=1)
        out.write("\n")
    Path(out.name).chmod(0o644)
    Path(out.name).replace(dest)
    print(ledger["since"], "→", ledger["current"]["date"],
          "初回掲載日", len(ledger["first"]), "直近の大区分変更", len(ledger["changes"]))


if __name__ == "__main__":
    main()
