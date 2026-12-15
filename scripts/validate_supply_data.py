#!/usr/bin/env python3
"""医薬品供給CSVを公開前に検査する。"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from jp_business_days import business_days_between
from jst_time import jst_today


REQUIRED_COLUMNS = (
    "商品名", "一般名", "製造メーカー", "販売メーカー", "供給状況", "理由",
    "代替候補", "更新日", "今回更新", "YJコード", "薬効分類", "規格", "薬価",
    "経過措置期限", "ステータス更新日",
)
NON_EMPTY_COLUMNS = ("商品名", "一般名", "製造メーカー", "供給状況", "更新日", "YJコード", "薬効分類")
ALLOWED_STATUSES = {
    "①通常出荷",
    "②限定出荷（自社の事情）",
    "③限定出荷（他社品の影響）",
    "④限定出荷（その他）",
    "⑤供給停止",
}
ALLOWED_REASONS = {
    "１．需要増",
    "２．原材料調達上の問題",
    "３．製造トラブル（製造委託を含む）",
    "４．品質トラブル（製造委託を含む）",
    "５．行政処分（製造委託を含む）",
    "６．薬価削除",
    "７．－",
    "８．その他の理由",
}
ALLOWED_RELEASE_OUTLOOKS = {"ア. あり", "イ. なし", "ウ. 未定", "エ. －"}
ALLOWED_SHIPMENT_VOLUMES = {
    "Aプラス．出荷量増加",
    "A．出荷量通常",
    "B．出荷量減少",
    "C．出荷停止",
    "D．薬価削除予定",
}
# 厚労省原本の⑰空欄は既存取込処理が「－」として保持する。
# 通常出荷等の区分ではない。列ずれ・一括欠損を通さないため率も検査する。
MISSING_SHIPMENT_VOLUME = "－"
MAX_MISSING_SHIPMENT_VOLUME_RATE = 0.1
MAX_OVERALL_MISSING_SELLER_RATE = 4.5
MISSING_HEADROOM_WARNING = 30
SUPPLY_METADATA_PATTERN = re.compile(
    r"解除/解消見込み:\s*(.*?)\s*/\s*出荷量状況:\s*(.*)\Z")
YJ_PATTERN = re.compile(r"(?:[0-9A-Z]{12}|X[0-9]{5})\Z")
MAKER_NOISE_MARKER = "本注意事項等情報を使用している製造販売業者一覧表"


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y/%m/%d").date()
    except ValueError:
        return None


def missing_changes(rows, previous_csv, min_rows, max_rows):
    """今回の空欄を品目IDで分類。過去データが不完全なら推定しない。"""
    columns = ("販売メーカー", "薬価")

    def by_id(records):
        items = {}
        for row in records:
            key = (row.get("YJコード") or "").strip()
            if not YJ_PATTERN.fullmatch(key) or key in items or None in row:
                return None
            if any(row.get(field) is None for field in columns):
                return None
            items[key] = {field for field in columns if not row[field].strip()}
        return items if items and min_rows <= len(items) <= max_rows else None

    try:
        with Path(previous_csv).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            headers = reader.fieldnames or []
            if len(set(headers)) != len(headers):
                return None
            previous = by_id(reader)
    except (OSError, UnicodeError, csv.Error):
        return None
    current = by_id(rows)
    if not previous or not current:
        return None
    changes = {}
    for field in columns:
        missing = {key for key, fields in current.items() if field in fields}
        new = len(missing - previous.keys())
        lost = sum(field not in previous[key] for key in missing & previous.keys())
        changes[field] = (new, lost, len(missing) - new - lost)
    return changes


def validate_csv(path, *, today=None, min_rows=10000, max_rows=30000, max_age_days=10,
                 max_missing_sales_maker_rate=None, max_missing_price_rate=None,
                 reject_maker_noise=True, max_age_business_days=None,
                 reviewed_missing_sales=None, previous_csv=None):
    errors = []
    today = today or jst_today()
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = reader.fieldnames or []
            if len(headers) != len(set(headers)):
                duplicates = sorted(name for name, count in Counter(headers).items() if count > 1)
                errors.append("CSVヘッダーが重複しています: " + ", ".join(duplicates))
            missing = [name for name in REQUIRED_COLUMNS if name not in headers]
            if missing:
                errors.append("必須列がありません: " + ", ".join(missing))
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        return [f"CSVを読み込めません: {exc}"], {"rows": 0}

    if not min_rows <= len(rows) <= max_rows:
        errors.append(f"品目数が許容範囲外です: {len(rows):,}件（{min_rows:,}〜{max_rows:,}件を想定）")

    for column in NON_EMPTY_COLUMNS:
        if column not in headers:
            continue
        empty = [index + 2 for index, row in enumerate(rows) if not (row.get(column) or "").strip()]
        if empty:
            errors.append(f"{column}が空の行が{len(empty):,}件あります: "
                          + ", ".join(map(str, empty[:5])) + ("…" if len(empty) > 5 else ""))

    statuses = Counter((row.get("供給状況") or "").strip() for row in rows)
    unknown = sorted(status for status in statuses if status and status not in ALLOWED_STATUSES)
    if unknown:
        errors.append("未対応の供給状況があります: "
                      + ", ".join(f"{status} ({statuses[status]:,}件)" for status in unknown))

    reasons = Counter((row.get("理由") or "").strip() for row in rows)
    unknown_reasons = sorted(reason for reason in reasons if reason not in ALLOWED_REASONS)
    if unknown_reasons:
        errors.append("未対応または空の理由区分があります: "
                      + ", ".join(f"{reason or '空欄'} ({reasons[reason]:,}件)"
                                  for reason in unknown_reasons))

    malformed_metadata = []
    release_outlooks = Counter()
    shipment_volumes = Counter()
    for index, row in enumerate(rows, start=2):
        value = (row.get("代替候補") or "").strip()
        match = SUPPLY_METADATA_PATTERN.fullmatch(value)
        if not match:
            malformed_metadata.append((index, value))
            continue
        release_outlooks[match.group(1).strip()] += 1
        shipment_volumes[match.group(2).strip()] += 1
    if malformed_metadata:
        errors.append(
            f"解除見込み・出荷量の複合形式が不正な行が{len(malformed_metadata):,}件あります: "
            + ", ".join(f"{line}行目={value!r}" for line, value in malformed_metadata[:5]))
    unknown_release = sorted(value for value in release_outlooks
                             if value not in ALLOWED_RELEASE_OUTLOOKS)
    if unknown_release:
        errors.append("未対応の解除・解消見込み区分があります: "
                      + ", ".join(f"{value} ({release_outlooks[value]:,}件)"
                                  for value in unknown_release))
    unknown_volume = sorted(value for value in shipment_volumes
                            if value not in ALLOWED_SHIPMENT_VOLUMES
                            and value != MISSING_SHIPMENT_VOLUME)
    if unknown_volume:
        errors.append("未対応の出荷量状況区分があります: "
                      + ", ".join(f"{value} ({shipment_volumes[value]:,}件)"
                                  for value in unknown_volume))

    missing_volume = shipment_volumes[MISSING_SHIPMENT_VOLUME]
    missing_volume_rate = missing_volume / len(rows) * 100 if rows else 0.0
    if missing_volume_rate > MAX_MISSING_SHIPMENT_VOLUME_RATE:
        errors.append(
            f"出荷量状況の記載なし率が上限を超えています: "
            f"{missing_volume:,}/{len(rows):,}件（{missing_volume_rate:.3f}%、"
            f"上限 {MAX_MISSING_SHIPMENT_VOLUME_RATE:.1f}%）")

    yj_values = []
    bad_yj = []
    for index, row in enumerate(rows, start=2):
        value = (row.get("YJコード") or "").strip()
        if value:
            yj_values.append(value)
            if not YJ_PATTERN.fullmatch(value):
                bad_yj.append((index, value))
    if bad_yj:
        errors.append(f"YJコード形式が不正な行が{len(bad_yj):,}件あります: "
                      + ", ".join(f"{line}行目={value}" for line, value in bad_yj[:5]))
    duplicate_yj = [(value, count) for value, count in Counter(yj_values).items() if count > 1]
    if duplicate_yj:
        errors.append("YJコードが重複しています: "
                      + ", ".join(f"{value} ({count}件)" for value, count in duplicate_yj[:5]))

    if reject_maker_noise:
        maker_noise = []
        for index, row in enumerate(rows, start=2):
            for column in ("製造メーカー", "販売メーカー"):
                value = (row.get(column) or "").strip()
                if MAKER_NOISE_MARKER in value:
                    maker_noise.append((index, column))
        if maker_noise:
            errors.append(
                f"メーカー欄に外部文書の説明文が混入した行が{len(maker_noise):,}件あります: "
                + ", ".join(f"{line}行目 {column}" for line, column in maker_noise[:5]))

    invalid_prices = []
    for index, row in enumerate(rows, start=2):
        value = (row.get("薬価") or "").strip()
        if not value:
            continue
        try:
            if Decimal(value) <= 0:
                invalid_prices.append((index, value))
        except InvalidOperation:
            invalid_prices.append((index, value))
    if invalid_prices:
        errors.append(
            f"薬価が正の数値ではない行が{len(invalid_prices):,}件あります: "
            + ", ".join(f"{line}行目={value!r}" for line, value in invalid_prices[:5]))

    newest_dates = []
    future_limit = today + timedelta(days=1)
    for column in ("更新日", "ステータス更新日"):
        invalid, future = [], []
        for index, row in enumerate(rows, start=2):
            value = (row.get(column) or "").strip()
            if not value:
                continue
            parsed = parse_date(value)
            if parsed is None:
                invalid.append((index, value))
            else:
                if column == "更新日":
                    newest_dates.append(parsed)
                if parsed > future_limit:
                    future.append((index, value))
        if invalid:
            errors.append(f"{column}の日付形式が不正な行が{len(invalid):,}件あります: "
                          + ", ".join(f"{line}行目={value!r}" for line, value in invalid[:5]))
        if future:
            errors.append(f"{column}が未来日の行が{len(future):,}件あります: "
                          + ", ".join(f"{line}行目={value}" for line, value in future[:5]))

    newest = max(newest_dates) if newest_dates else None
    if newest is None:
        errors.append("有効な更新日が1件もありません")
    elif max_age_business_days is not None:
        # 厚労省は開庁日にのみ行を更新するため、土日祝・年末年始を数えない。
        try:
            elapsed = business_days_between(newest, today)
        except ValueError as error:
            errors.append(f"更新日の鮮度を営業日で判定できません: {error}")
        else:
            if elapsed > max_age_business_days:
                errors.append(f"データが古すぎます: 最新更新日 {newest.isoformat()} "
                              f"（基準日 {today.isoformat()}、経過 {elapsed}営業日、"
                              f"許容 {max_age_business_days}営業日以内）")
    elif newest < today - timedelta(days=max_age_days):
        errors.append(f"データが古すぎます: 最新更新日 {newest.isoformat()} "
                      f"（基準日 {today.isoformat()}、許容 {max_age_days}日以内）")

    missing_sales_maker = sum(not (row.get("販売メーカー") or "").strip() for row in rows)
    missing_sales_maker_rate = (missing_sales_maker / len(rows) * 100) if rows else 0.0
    approved_missing = 0
    for row in rows:
        reviewed = (reviewed_missing_sales or {}).get((row.get('YJコード') or '').strip())
        if not reviewed:
            continue
        if row.get('商品名') != reviewed['name'] or row.get('製造メーカー') != reviewed['manufacturer']:
            errors.append(f"確認済み医療用ガスの識別情報が変わりました: {row.get('YJコード')}")
        elif 'verified_seller' in reviewed:
            if row.get('販売メーカー') != reviewed['verified_seller']:
                errors.append(f"医療用ガスの確認済み販売元が一致しません: {row.get('YJコード')}")
        elif reviewed.get('exclude_from_limit', True) and not (row.get('販売メーカー') or '').strip():
            approved_missing += 1
    guarded_missing = missing_sales_maker - approved_missing
    guarded_missing_rate = (guarded_missing / len(rows) * 100) if rows else 0.0
    if (max_missing_sales_maker_rate is not None
            and guarded_missing_rate > max_missing_sales_maker_rate):
        errors.append(
            f"販売メーカーの記載なし率が上限を超えています: "
            f"対象外を除き{guarded_missing:,}/{len(rows):,}件（{guarded_missing_rate:.2f}%、"
            f"上限 {max_missing_sales_maker_rate:.2f}%）")
    if (max_missing_sales_maker_rate is not None
            and missing_sales_maker_rate > MAX_OVERALL_MISSING_SELLER_RATE):
        errors.append(
            f"販売メーカー記載なしの全体率が上限を超えています: "
            f"{missing_sales_maker:,}/{len(rows):,}件（{missing_sales_maker_rate:.4f}%、"
            f"上限 {MAX_OVERALL_MISSING_SELLER_RATE:.2f}%）")
    missing_price = sum(not (row.get("薬価") or "").strip() for row in rows)
    missing_price_rate = (missing_price / len(rows) * 100) if rows else 0.0
    if max_missing_price_rate is not None and missing_price_rate > max_missing_price_rate:
        errors.append(
            f"薬価の記載なし率が上限を超えています: "
            f"{missing_price:,}/{len(rows):,}件（{missing_price_rate:.2f}%、"
            f"上限 {max_missing_price_rate:.2f}%）")

    summary = {
        "rows": len(rows),
        "newest": newest.isoformat() if newest else None,
        "statuses": dict(sorted(statuses.items())),
        "missing_sales_maker": missing_sales_maker,
        "missing_sales_maker_rate": missing_sales_maker_rate,
        "reviewed_missing_sales": approved_missing,
        "missing_price": missing_price,
        "missing_price_rate": missing_price_rate,
        "missing_shipment_volume": missing_volume,
        "missing_shipment_volume_rate": missing_volume_rate,
    }
    if previous_csv is not None:
        summary["missing_changes"] = missing_changes(rows, previous_csv, min_rows, max_rows)
    return errors, summary


def report_missing_fields(summary, seller_limit, price_limit):
    """実行概要と警告には集計値だけを載せ、品質検査の合否は変更しない。"""
    total = summary["rows"]
    if not total:
        return
    sellers = summary["missing_sales_maker"]
    guarded = sellers - summary["reviewed_missing_sales"]
    limits = [
        ("販売元全体", sellers, MAX_OVERALL_MISSING_SELLER_RATE),
        ("販売元（確認済み除外後）", guarded, seller_limit),
        ("薬価", summary["missing_price"], price_limit),
    ]
    lines = ["### 販売元・薬価の空欄チェック", "",
             f"全{total:,}品目を固定したとき、上限まで増やせる空欄数を示します。"
             f"残り{MISSING_HEADROOM_WARNING}件以下と既存値の消失は警告、上限超過は検査停止です。", ""]
    for label, missing, limit in limits:
        headroom = int(Decimal(str(limit)) * total / 100) - missing
        margin = f"残り{headroom:,}件" if headroom >= 0 else f"{-headroom:,}件超過"
        message = f"{label}　空欄{missing:,}件（{missing / total:.4%}、上限{limit:.2f}%）　{margin}"
        lines.append(f"- {message}")
        if 0 <= headroom <= MISSING_HEADROOM_WARNING:
            print(f"::warning::{message}（全{total:,}品目で計算）")

    changes = summary["missing_changes"]
    lines.extend(["", "今回の空欄の内訳（前回CSVと品目IDで照合、除外前）", ""])
    if changes is None:
        message = "前回または今回のCSVを照合できないため、空欄の内訳は不明です。"
        lines.append(message)
        print(f"::warning::{message}")
    else:
        for field, (new, lost, ongoing) in changes.items():
            message = f"{field}　新規品目の空欄{new:,}件、既存値の消失{lost:,}件、前回から継続{ongoing:,}件"
            lines.append(f"- {message}")
            if lost:
                print(f"::warning::{message}")

    report = "\n".join(lines) + "\n"
    print(report)
    if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
        try:
            with Path(destination).open("a", encoding="utf-8") as handle:
                handle.write(report)
        except OSError:
            print("::warning::空欄の集計を実行概要に書き込めませんでした。実行ログをご確認ください。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=Path("drugs_app_ready.csv"))
    parser.add_argument("--previous-csv", type=Path, help="前回の供給CSVと照合し、空欄の増減を実行概要に表示")
    parser.add_argument("--min-rows", type=int, default=10000)
    parser.add_argument("--max-rows", type=int, default=30000)
    parser.add_argument("--max-age-days", type=int, default=10)
    parser.add_argument("--max-missing-sales-maker-rate", type=float, default=4.0,
                        help="確認済み除外後の販売メーカー欄の記載なし率の上限（既定4.0%%）")
    parser.add_argument("--max-missing-price-rate", type=float, default=6.0,
                        help="薬価欄の記載なし率の上限（既定6.0%%）")
    args = parser.parse_args(argv)
    try:
        reviewed_file = Path(__file__).resolve().parent.parent / 'verified_missing_gas_sellers.json'
        reviewed = json.loads(reviewed_file.read_text(encoding='utf-8'))['products']
        if not isinstance(reviewed, dict) or len(reviewed) != 160:
            raise ValueError('確認済み販売元未記載の対象数が不正です')
        if any(not isinstance(v, dict) or not isinstance(v.get('exclude_from_limit', True), bool)
               for v in reviewed.values()):
            raise ValueError('確認済み販売元未記載の設定が不正です')
        if sum(v.get('exclude_from_limit', True) for v in reviewed.values()) != 103:
            raise ValueError('販売元未記載率の除外対象数が不正です')
        confirmed = [v for v in reviewed.values() if 'verified_seller' in v]
        if len(confirmed) != 33 or any(
                v.get('exclude_from_limit', True) or not v['verified_seller']
                or not v.get('seller_source', '').startswith('https://')
                or not v.get('seller_verified_on') for v in confirmed):
            raise ValueError('医療用ガスの販売元確認記録が不正です')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'確認済み販売元未記載データを検証できません: {error}', file=sys.stderr)
        return 1
    errors, summary = validate_csv(
        args.csv, min_rows=args.min_rows, max_rows=args.max_rows, max_age_days=args.max_age_days,
        max_missing_sales_maker_rate=args.max_missing_sales_maker_rate,
        max_missing_price_rate=args.max_missing_price_rate, reviewed_missing_sales=reviewed,
        previous_csv=args.previous_csv)
    print(f"品目数: {summary.get('rows', 0):,}件")
    if summary.get("newest"):
        print(f"最新更新日: {summary['newest']}")
    if summary.get("statuses"):
        print("供給状況: " + ", ".join(
            f"{name}={count:,}" for name, count in summary["statuses"].items()))
    if "missing_sales_maker" in summary:
        print(f"参考: 販売メーカー記載なし={summary['missing_sales_maker']:,}件"
              f"（{summary['missing_sales_maker_rate']:.2f}%）、"
              f"薬価記載なし={summary['missing_price']:,}件"
              f"（{summary['missing_price_rate']:.2f}%）")
        print(f"うち品質基準上の確認済み除外: {summary['reviewed_missing_sales']:,}件")
        if args.previous_csv is not None:
            report_missing_fields(summary, args.max_missing_sales_maker_rate, args.max_missing_price_rate)
    if summary.get("missing_shipment_volume"):
        print(f"参考: 出荷量状況の原典記載なし={summary['missing_shipment_volume']:,}件"
              f"（{summary['missing_shipment_volume_rate']:.3f}%）。通常出荷の意味ではありません")
    if errors:
        for error in errors:
            print(f"::error::{error}")
        print(f"供給CSV品質検査: {len(errors)}件のエラー", file=sys.stderr)
        return 1
    print("供給CSV品質検査: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
