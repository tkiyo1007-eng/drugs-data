"""Create adjacent-edition MHLW outlook comparisons from saved Git data."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata

from build_shipment_diff import CSV, VOLUMES, require, snapshot as verified_edition

SOURCE = "mhlw_source.json"
MAX_EDITIONS = 15
YJ = re.compile(r"[0-9][A-Z0-9]{11}")
METADATA = re.compile(r"解除/解消見込み:\s*(ア\. あり|イ\. なし|ウ\. 未定|エ\. －)\s*/\s*出荷量状況:\s*(.+)")
# The source extractor admits relative as well as absolute periods. Preserve
# its wording; do not turn a month, quarter or estimate into a date.
PERIOD = re.compile(r"\d{4}\s*年|\d{1,2}\s*月|\d{4}\s*[-/]\s*\d{1,2}|\d+\s*(?:か月|ヶ月|カ月|箇月|週間|日以内)")


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def snapshot(read):
    raw, metadata = read(CSV), read(SOURCE)
    files = {CSV: raw, SOURCE: metadata}
    edition, rows = verified_edition(lambda name: files[name] if name in files else read(name))
    # The Excel digest alone cannot distinguish two extracts of the same file.
    edition.update(metadata=sha256(metadata).hexdigest(), total=len(rows))
    periods = json.loads(metadata).get("release_outlooks")
    require(isinstance(periods, dict) and periods.keys() <= rows.keys(), "見込み時期の収録情報が不正です")
    items = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        key = row["YJコード"].strip()
        identity, status, volume = rows[key]
        match = METADATA.fullmatch(row["代替候補"].strip())
        require(match and match[2] == volume, f"{key} 見込み区分が不正です")
        eligible = bool(YJ.fullmatch(key) and status[0] in "②③④⑤" and volume in VOLUMES)
        value = None
        if key in periods:
            period = periods[key]
            require(eligible and match[1] == "ア. あり" and isinstance(period, str)
                    and PERIOD.search(normalized(period)) and not normalized(period).startswith(("未定", "不明")),
                    f"{key} 見込み時期と公表区分が一致しません")
            value = period.strip()
        elif eligible and match[1] in {"イ. なし", "ウ. 未定"}:
            value = match[1][3:]
        # A missing period with ア.あり is not evidence of a change to 未定.
        if YJ.fullmatch(key) and all(identity[:3]) and identity[-1]:
            items[key] = (identity, status, value)
    return edition, items


def compare(before, after, linked):
    changes = []
    compared = 0
    for key in sorted(linked):
        identity, status, old = before[key]
        other, current, new = after[key]
        if identity != other or status != current or not old or not new:
            continue
        compared += 1
        if normalized(old) != normalized(new):
            changes.append([key, status, old, new])
    require(compared, "見込みを比較できる共通品目がありません")
    return {"compared": compared, "changes": changes}


def build(repo, site):
    current, items = snapshot(lambda name: (site / name).read_bytes())

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    commits = git("log", "--first-parent", "-60", "--format=%H", "--", CSV, SOURCE)
    editions, intervals = [], []
    linked = set(items)
    for commit in commits.decode().splitlines():
        def read(name):
            return git("show", commit + ":" + name)

        source = json.loads(read(SOURCE))
        if editions and source["excel_date"] == editions[-1]["date"]:
            # Only the final extraction for a given edition counts.
            require(source["sha256"] == editions[-1]["source"], "同じ基準日に異なる原表があります")
            continue
        if editions and "release_outlooks" not in source:
            break  # End coverage here. Never jump over an unavailable edition.
        edition, older = snapshot(read)
        if not editions:
            require(edition == current and older == items, "保存履歴の最新版と表示データが一致しません")
        else:
            require(edition["date"] < editions[-1]["date"]
                    and all(e["source"] != edition["source"] for e in editions),
                    "保存履歴の基準日または原表が重複・逆転しています")
            # Link each historical event to a current detail page only if
            # identity (including original spec) holds through every edition.
            linked = {key for key in linked if key in older and older[key][0] == items[key][0]}
            intervals.append(compare(older, items, linked))
        editions.append(edition)
        items = older
        if len(editions) == MAX_EDITIONS:
            break
    require(intervals, "見込みを照合できる連続した保存版がありません")
    return {"schema": 1, "editions": editions, "intervals": intervals}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--history", type=Path, required=True)
    cli.add_argument("--site", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    args = cli.parse_args()
    data = build(args.history, args.site)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    envelope = {"payload": payload, "sha256": sha256(payload.encode()).hexdigest()}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.output_dir, delete=False) as out:
        json.dump(envelope, out, ensure_ascii=False)
    Path(out.name).chmod(0o644)
    Path(out.name).replace(args.output_dir / "outlook-diff.json")
    editions = data["editions"]
    print(editions[-1]["date"], "→", editions[0]["date"], "保存版", len(editions),
          "見込みの変更", sum(len(i["changes"]) for i in data["intervals"]))


if __name__ == "__main__":
    main()
