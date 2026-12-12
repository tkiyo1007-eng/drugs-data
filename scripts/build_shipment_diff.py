"""Compare consecutive archived MHLW editions for the Web update panel.

Read-only input: local history of the supply CSV and associated source metadata.
Only the derived sidecar is written. Never rewrite the status event stream.
"""
import argparse
import csv
from datetime import date
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile

from validate_supply_data import validate_csv

CSV = "drugs_app_ready.csv"
VOLUMES = {"Aプラス．出荷量増加", "A．出荷量通常", "B．出荷量減少", "C．出荷停止"}
IDENTITY = ("商品名", "規格", "製造メーカー", "販売メーカー", "一般名")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot(read):
    raw = read(CSV)
    digest = sha256(raw).hexdigest()
    version, source, spec = (json.loads(read(f + ".json")) for f in
                             ("version", "mhlw_source", "specification_differences"))
    day = date.fromisoformat(source["excel_date"])
    require(day.isoformat() == version["mhlw_excel_date"] == spec["source_date"]
            and digest == spec["csv_sha256"] and source["sha256"] == spec["source_sha256"]
            and re.fullmatch("[0-9a-f]{64}", source["sha256"]),
            "原表の基準日・CSV・規格照合データの版が一致しません")
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / CSV
        target.write_bytes(raw)
        # Use the edition date, not the workstation clock, for historical inputs.
        errors, _ = validate_csv(target, today=day)
        require(not errors, " / ".join(errors))
    differences = spec.get("differences")
    require(spec.get("schema_version") == 1 and isinstance(differences, dict), "規格の照合情報が不正です")
    rows = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        key = row["YJコード"].strip()
        volume = row["代替候補"].partition("出荷量状況:")[2].strip()
        require(volume in VOLUMES or volume in {"D．薬価削除予定", "－"}, "未対応の出荷量状況")
        require(key and key not in rows, "品目ID不明又は重複")
        # The search CSV may keep a previous display specification. Also match
        # the original MHLW spec, so a retained label cannot hide a change.
        identity = tuple(row[k].strip() for k in IDENTITY)
        actual = identity[1]
        if key in differences:
            entry = differences[key]
            require(isinstance(entry, dict) and entry.get("retained") == actual
                    and isinstance(entry.get("source"), str), "原表との規格の対応が不正です")
            actual = entry["source"].strip()
        rows[key] = (identity + (actual,), row["供給状況"].strip(), volume)
    require(differences.keys() <= rows.keys(), "規格の照合情報に存在しない品目があります")
    return {"date": day.isoformat(), "csv": digest, "source": source["sha256"]}, rows


def compare(older, newer):
    old, before = older
    new, after = newer
    require(old["date"] < new["date"] and old["source"] != new["source"],
            "異なる原表2版を日付順に指定してください")
    rows = []
    count = 0
    for yj, (identity, status, volume) in sorted(after.items()):
        if not re.fullmatch("[0-9][A-Z0-9]{11}", yj) or yj not in before:
            continue
        previous, prev_status, prior = before[yj]
        if (not all(identity[:3]) or not identity[-1] or identity != previous or status != prev_status
                or prior not in VOLUMES or volume not in VOLUMES):
            continue
        count += 1
        if prior != volume:
            rows.append([yj, status, prior, volume])
    require(count > 0, "出荷量を比較できる共通品目がありません")
    return {"schema": 1, "previous": old, "current": new, "compared": count,
            "total": len(after), "changes": rows}


def build(repo, site):
    current = snapshot(lambda f: (site / f).read_bytes())

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    # Do not silently skip a corrupt edition, or compare a site with an
    # unrelated branch tip. Same-date reimports do not form a new interval.
    commits = git("log", "--first-parent", "-40", "--format=%H", "--", CSV, "mhlw_source.json")
    for i, commit in enumerate(commits.decode().splitlines()):
        edition = snapshot(lambda f: git("show", commit + ":" + f))
        if i == 0:
            require(edition[0] == current[0], "保存履歴の最新版と表示用CSVの版が異なります")
        if edition[0]["date"] != current[0]["date"]:
            return compare(edition, current)
    raise ValueError("前版を確認できません")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--history", type=Path, required=True)
    cli.add_argument("--site", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    args = cli.parse_args()
    data = build(args.history, args.site)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    # JS verifies the payload digest before parsing, including an empty diff.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    result = {"payload": payload, "sha256": sha256(payload.encode()).hexdigest()}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.output_dir, delete=False) as out:
        json.dump(result, out, ensure_ascii=False)
    Path(out.name).chmod(0o644)
    Path(out.name).replace(args.output_dir / "shipment-diff.json")
    print(data["previous"]["date"], "→", data["current"]["date"],
          "比較", data["compared"], "出荷量の変化", len(data["changes"]))


if __name__ == "__main__":
    main()
