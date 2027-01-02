"""包装の要確認リストだけを生成する。公開用CSV・JSONへの書込みは行わない。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
import re
import socket
import time
from collections import Counter, defaultdict
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import openpyxl

from check_supply_source_identity import require_unique_codes
from jst_time import jst_today
from maker_identity import maker_is_listed_in_row, norm
from mhlw_supply_source import (MHLW_SUPPLY_PAGE, decode_supply_page, supply_note_column,
                                supply_source_from_page)


ROOT = Path(__file__).resolve().parents[1]
REQUEST_TIMEOUT = 35
RETRY_DELAY = 15
# 10分のジョブのうち、環境準備・照合・結果保存に余裕を残す。
SCAN_SECONDS = 8 * 60
KENEI_INDEX = "https://www.kenei-pharm.com/medical/"
KENEI_PRODUCT = KENEI_INDEX + "products/2581/"
PDFS = {
    "日本ジェネリック": "https://medical.nihon-generic.co.jp/uploadfiles/news/JG_product_list.pdf",
    "LTLファーマ": "https://www.ltl-pharma.com/wp-content/uploads/resource/distribution_info/distribution_info.pdf",
    "大正製薬": "https://data-medical.taisho.co.jp/wp-content/uploads/2025/02/202501px.pdf",
}
STATUS = {"normal": "通常出荷", "limited": "限定出荷", "stopped": "供給停止",
          "unconfirmed": "未確認"}
PACK = re.compile(r"包装|PTP|バラ|瓶|シリンジ|分包|[0-9]\s*(?:錠|包|管|本|枚|袋|缶|個|mL|g×)", re.I)
ALERT = re.compile(r"出荷|限定|供給|調整|中止|消尽|欠品|再開|再販|解除|停止|終了|制限|休止|在庫")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url):
    request = Request(url, headers={"User-Agent": "DrugSupplyNavi-package-review/1.0"})
    limit = 24 * 1024 * 1024
    with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        length = response.headers.get("Content-Length")
        expected = int(length) if length and length.isdigit() else None
        if expected is not None and expected > limit:
            raise ValueError("原文がサイズ上限超過")
        data = response.read(limit + 1)
    if expected is not None and len(data) < expected:
        raise IncompleteRead(data, expected - len(data))
    if not 0 < len(data) <= limit:
        raise ValueError("原文が空またはサイズ上限超過")
    return data


def retry_reason(error):
    # HTTPError は URLError の一種。アクセス制限や取得間隔の指定を優先する。
    if isinstance(error, HTTPError):
        if error.code in (408, 500, 502, 503, 504) and not (error.headers or {}).get("Retry-After"):
            return f"HTTP {error.code}"
        return None
    if isinstance(error, URLError):
        error = error.reason
    if isinstance(error, (TimeoutError, socket.timeout)):
        return "タイムアウト"
    if isinstance(error, (ConnectionError, IncompleteRead)):
        return "通信の中断"
    if isinstance(error, socket.gaierror) and error.errno == socket.EAI_AGAIN:
        return "一時的な名前解決エラー"
    return None


class Downloads:
    """資料ごとに最大1回。再試行の履歴は差分の比較対象から分離する。"""

    def __init__(self, report):
        self.retries = report["retries"] = {}
        self.deadline = time.monotonic() + SCAN_SECONDS
        # 厚労省の掲載ページと原表、健栄の一覧・コード表・PDF、固定URLの各PDF。
        self.remaining = 2 + 3 + len(PDFS)

    def get(self, source, url, label=None):
        self.remaining -= 1
        if time.monotonic() >= self.deadline:
            raise TimeoutError("確認時間の上限に達したため未取得")
        try:
            return fetch(url)
        except (OSError, IncompleteRead) as error:
            reason = retry_reason(error)
            if not reason:
                raise
            if isinstance(error, HTTPError) and error.fp is not None:
                error.close()
            # ほかの資料の初回確認を、同じ資料の再試行より優先する。
            needed = RETRY_DELAY + (1 + self.remaining) * REQUEST_TIMEOUT
            allowed = time.monotonic() + needed <= self.deadline
            self.retries[label or source] = {"source": source, "reason": reason, "attempted": allowed}
            if not allowed:
                raise
        time.sleep(RETRY_DELAY)
        return fetch(url)


def source_rows(rows):
    for _ in range(6):
        header = next(rows, ())
        column = supply_note_column(header)
        if column is not None:
            break
    else:
        raise ValueError("厚労省原表の包装情報を確認する列を特定できません")
    if not all(key in str(header[i]) for i, key in [(4, "YJ"), (5, "品名"), (6, "製造販売"), (11, "出荷対応")]):
        raise ValueError("厚労省原表の見出しが変わりました")
    data = [r for r in rows if r and r[4]]
    require_unique_codes(data)
    normal = {}
    for r in data:
        if str(r[11]).strip() != "①通常出荷":
            continue
        yj, name, maker = (str(v or "").strip() for v in r[4:7])
        if not name or not maker:
            raise ValueError(f"{yj} 品目の照合情報がありません")
        normal[yj] = (name, maker, str(r[column] or "").strip())
    return normal, len(data)


def read_sheet(data):
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        normal, count = source_rows(book.active.values)
    finally:
        book.close()
    if count < 10000 or not normal:
        raise ValueError("厚労省原表の件数を確認できません")
    return normal, count


def sheet_candidates(normal, url):
    rows = {}
    for yj, (name, maker, note) in normal.items():
        value = norm(note)
        if PACK.search(value) or ALERT.search(value):
            rows[yj] = {"label": f"{name}（{maker}） {yj}", "detail": note, "url": url,
                        "attention": bool(PACK.search(value))}
    return rows


def notice_candidates(notices, normal, products):
    if not notices:
        raise ValueError("メーカー案内が空です")
    rows = {}
    for n in notices:
        for target in n["targets"]:
            yj = target.get("yj_code")
            if yj not in normal:
                continue
            name, maker, _ = normal[yj]
            row = products.get(yj, {})
            matched = (norm(name) == norm(target.get("product_name")) == norm(row.get("商品名"))
                       and norm(maker) == norm(row.get("製造メーカー"))
                       and maker_is_listed_in_row(target.get("maker"), row))
            for box in target.get("packages", []):
                supply = box.get("supply") or {}
                pack = box.get("package") or "包装名未確認"
                code = box.get("unified_product_code") or box.get("gs1_sales") or pack
                key = f"{n['id']}/{yj}/{code}"
                if key in rows:
                    raise ValueError(f"包装識別子が重複 {key}")
                status = STATUS.get(supply.get("status"), "記載なし・要確認")
                identity = {k: v for k, v in target.items() if k != "packages"}
                raw = json.dumps([box, n.get("sha256"), identity, n.get("event_type"), n.get("reason")], sort_keys=True, ensure_ascii=False)
                rows[key] = {
                    "label": f"{name} {yj} {pack}（{n.get('source_issuer') or n['maker']}）",
                    "detail": " ".join(filter(None, [n["announced_at"], status, supply.get("status_text"),
                                                      supply.get("note"), n["title"]])),
                    "url": n["url"], "fingerprint": digest(raw.encode()),
                    "match": "品名・会社一致" if matched else "品名・会社の照合保留",
                    "attention": supply.get("status") in {"limited", "stopped"},
                }
    if not rows:
        raise ValueError("既存の包装別案内を照合できません")
    return rows


def index_candidates(events, bulletins, normal):
    """品名キーの旧案内と新着見出しも監視する。包装やYJの自動確定には使わない。"""
    by_name = defaultdict(list)
    for yj, (name, maker, _) in normal.items():
        by_name[norm(name)].append((yj, maker))
    grouped = defaultdict(set)
    for name, entries in events.items():
        matches = by_name.get(norm(name))
        if not matches:
            continue
        label = matches[0][0] if len(matches) == 1 else "同名品あり"
        for entry in entries:
            # 同じPDFに複数の見出しがある。最終取得日の変化と並び順は無視する。
            key = (name, label, entry["maker"], entry["url"])
            grouped[key].add((entry.get("announced_at") or "日付未確認", entry["title"]))
    results = {}
    for (name, label, maker, url), records in grouped.items():
        key = digest(json.dumps([name, maker, url]).encode())
        detail = " ／ ".join(f"{date} {title}" for date, title in sorted(records))
        results[key] = {"label": f"{name}（{maker}） {label}", "detail": detail, "url": url,
                        "match": "品名のみ一致・要確認", "attention": bool(PACK.search(norm(detail)))}
    for entry in bulletins["items"]:
        title = norm(entry["title"])
        if PACK.search(title) and ALERT.search(title):
            results["headline/" + entry["id"]] = {
                "label": entry["maker"], "url": entry["url"], "match": "見出しのみ・品目未照合",
                "detail": f"{entry.get('posted_at') or '日付未確認'} {title}",
                "attention": True, "fingerprint": entry.get("listing_fingerprint"),
            }
    if not grouped or not bulletins["items"]:
        raise ValueError("メーカー案内の見出しを確認できません")
    return results


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


def kenei_link(page):
    for url, title in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        link = urljoin(KENEI_INDEX, url)
        if "出荷状況一覧表" in plain(title) and re.fullmatch(
                r"https://www\.kenei-pharm\.com/cms/wp-content/uploads/[a-zA-Z0-9_./-]+\.pdf", link):
            return link
    raise ValueError("健栄製薬の出荷状況一覧表のリンクが取得できません")


def kenei_codes(page):
    tables = [plain(t) for t in re.findall(r"<table\b[^>]*>(.*?)</table>", page, re.S | re.I)
              if "販売包装単位" in t and "商品コード" in t]
    if len(tables) != 1 or "重質酸化マグネシウム" not in page:
        raise ValueError("健栄製薬の製品コード表を特定できません")
    return {"url": KENEI_PRODUCT, "hash": digest(tables[0].encode()),
            "detail": f"重質酸化マグネシウムの製品コード表・販売中止の記載 {tables[0].count('販売中止')}件"}


def pdf_record(url, data):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise ValueError("原文がPDF形式ではありません")
    pages = [" ".join(norm(p.extract_text()).split()) for p in PdfReader(io.BytesIO(data)).pages]
    if not pages or not any(pages):
        raise ValueError("PDFの文字を確認できません")
    return {"url": url, "hash": digest(data), "pages": [digest(p.encode()) for p in pages],
            "detail": f"全{len(pages)}ページ"}


def scan():
    report = {"schema": 1, "checked": jst_today().isoformat(), "errors": {},
              "documents": {}, "notes": {}, "notices": {}, "index": {}}
    errors = report["errors"]
    downloads = Downloads(report)
    try:
        page = downloads.get("厚労省原表", MHLW_SUPPLY_PAGE, "厚労省 掲載ページ")
        meta = supply_source_from_page(decode_supply_page(page), jst_today())
        data = downloads.get("厚労省原表", meta["url"])
        normal, count = read_sheet(data)
        source = json.loads((ROOT / "mhlw_source.json").read_text(encoding="utf-8"))
        report.update(date=meta["excel_date"], sha256=digest(data), total=count, normal=len(normal),
                      imported=source["sha256"] == digest(data) and source["excel_date"] == meta["excel_date"])
        report["notes"] = sheet_candidates(normal, meta["url"])
    except Exception as e:
        errors["厚労省原表"] = str(e)
    else:
        try:
            with (ROOT / "drugs_app_ready.csv").open(encoding="utf-8-sig", newline="") as f:
                products = {r["YJコード"]: r for r in csv.DictReader(f)}
            notices = json.loads((ROOT / "manufacturer_notices.json").read_text(encoding="utf-8"))["notices"]
            report["notices"] = notice_candidates(notices, normal, products)
        except Exception as e:
            errors["メーカー案内"] = str(e)
        try:
            events = json.loads((ROOT / "maker_announcement_events.json").read_text(encoding="utf-8"))
            bulletins = json.loads((ROOT / "manufacturer_bulletins.json").read_text(encoding="utf-8"))
            report["index"] = index_candidates(events, bulletins, normal)
            report["partial"] = [s["maker"] for s in bulletins["sources"] if s.get("status") != "ok"]
        except Exception as e:
            errors["見出し"] = str(e)
    docs = report["documents"]
    pdfs = dict(PDFS)
    try:
        page = downloads.get("健栄製薬", KENEI_INDEX, "健栄製薬 一覧ページ")
        pdfs["健栄製薬"] = kenei_link(page.decode("utf-8"))
    except Exception as e:
        errors["健栄製薬"] = str(e)
    try:
        page = downloads.get("健栄製薬 製品コード表", KENEI_PRODUCT)
        docs["健栄製薬 製品コード表"] = kenei_codes(page.decode("utf-8"))
    except Exception as e:
        errors["健栄製薬 製品コード表"] = str(e)
    for issuer, url in pdfs.items():
        try:
            docs[issuer] = pdf_record(url, downloads.get(issuer, url, f"{issuer} PDF"))
        except Exception as e:
            errors[issuer] = str(e)
    return report


SECTIONS = {"notes": "厚労省原表の自由記載", "notices": "メーカー案内の包装別記録",
            "documents": "メーカー原文", "index": "品名で照合した既存案内・未照合の新着見出し"}


def unavailable(report, section):
    if section == "documents":
        return False
    errors = report["errors"]
    return "厚労省原表" in errors or {"notices": "メーカー案内", "index": "見出し"}.get(section) in errors


def differences(before, after, section):
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if section == "notes" and old and new:
            # 日付でExcelのURLは変わる。記載が同じなら変更件数には入れない。
            if old["detail"] == new["detail"] and old["label"] == new["label"]:
                continue
        if old == new:
            continue
        kind = "対象外・記載消失" if not new else "追加" if not old else "変更"
        change = {"key": key, "kind": kind, "before": old, "after": new}
        if section == "documents" and old and new:
            a, b = old.get("pages", []), new.get("pages", [])
            change["changed_pages"] = [i + 1 for i in range(max(len(a), len(b))) if a[i:i+1] != b[i:i+1]]
        yield change


def compare(report, previous):
    if previous is None:
        return None
    if previous["schema"] != report["schema"] or previous["errors"]:
        raise ValueError("前回の記録が不完全か、形式が異なります")
    if report.get("date", previous["date"]) < previous["date"]:
        report["errors"]["厚労省原表"] = "前回より古い原表。比較を保留しました"
    changes = {}
    for section in SECTIONS:
        if unavailable(report, section):
            continue
        old = previous[section]
        if section == "documents":
            old = {k: v for k, v in old.items() if k not in report["errors"]}
        changes[section] = list(differences(old, report[section], section))
    return changes


def safe(text):
    value = " ".join(str(text).split())
    return html.escape(value[:200] + ("…" if len(value) > 200 else "")).replace("|", "｜").translate(
        str.maketrans({"[": "［", "]": "］", "@": "＠", "`": "｀", "*": "＊", "\\": "＼"}))


def link(entry):
    url = entry["url"]
    if re.fullmatch(r"https://[^\s<>\[\]()]+", url):
        return f"[原文]({url})"
    return safe(url)


def describe(entry):
    if not entry:
        return "対象外"
    fields = [entry.get("match"), entry["detail"]]
    if "hash" in entry:
        fields.append(entry["hash"][:12])
    return safe(" ".join(filter(None, fields)))


def summary(report, changes, previous):
    out = ["## 包装別の供給情報　掲載前の確認", "",
           "品目全体が通常出荷のものを抽出。過去の案内や予定を含みます。記載の消失は解除を意味しません。",
           "原文の日付、品名、規格、販売経路、包装、後続の案内を確認してから掲載してください。自動掲載はしません。", ""]
    if report["errors"]:
        out += ["**取得・照合に失敗した資料があります。該当箇所は比較を保留し、前回の成功記録を残します。**",
                *[f"- {safe(k)}　{safe(v)}" for k, v in report["errors"].items()], ""]
    if report.get("retries"):
        out += ["### 通信エラー後の確認", ""]
        for label, retry in report["retries"].items():
            if not retry["attempted"]:
                status = "残り時間が少ないため再試行を見送り、未確認"
            elif retry["source"] in report["errors"]:
                status = "再試行後も資料の確認が未完了"
            else:
                status = "再試行で取得・確認済み"
            out.append(f"- {safe(label)}　{safe(retry['reason'])} → {status}")
        out.append("")
    if "date" in report:
        out.append(f"厚労省原表 {report['date']}　全{report['total']:,}品目のうち通常出荷 {report['normal']:,}品目")
        if not report["imported"]:
            out.append("**取込済みの原表と異なります。公開版との照合が必要です。**")
    if previous:
        out += [f"\n前回成功時の原表 {previous['date']}（確認日 {previous['checked']}）"]
    else:
        out += ["\n初回の記録です。比較元がないため新たな変更とは数えません。"]
    out += ["", "全件と比較前後の詳細は実行結果の package-review に保存しています。"]
    for section, title in SECTIONS.items():
        if unavailable(report, section):
            continue
        items = report[section]
        out += ["", f"### {title}（取得 {len(items):,}件）"]
        if section == "index" and report.get("partial"):
            out.append("既存の新着収集で取得不完全な配信元（保存済み見出しのみ）　" + safe("、".join(report["partial"])))
        if section != "documents":
            prefix = "包装を示す語を含む" if section in {"notes", "index"} else "資料で限定出荷・供給停止の記載がある"
            out.append(f"{prefix}記録 {sum(v['attention'] for v in items.values())}件。現時点の制限件数ではありません。")
        if changes is None:
            show = [(key, value) for key, value in items.items() if value.get("attention", True)]
            for k, v in show[:15]:
                out.append(f"- {safe(v.get('label', k))}　{describe(v)}　{link(v)}")
            if len(show) > 15:
                out.append(f"ほか{len(show) - 15}件")
            continue
        found = changes[section]
        counts = Counter(row["kind"] for row in found)
        out.append("　".join(f"{k} {counts[k]}件" for k in ("追加", "変更", "対象外・記載消失")))
        for row in sorted(found, key=lambda x: not (x["after"] or x["before"]).get("attention"))[:30]:
            old, new = row["before"], row["after"]
            item = new or old
            desc = f"{describe(old)} → {describe(new)}"
            if old and new and describe(old) == describe(new):
                desc = "対象・資料・補足の変更　" + describe(item)
            if row.get("changed_pages"):
                desc += "　抽出テキストの変更ページ " + ", ".join(map(str, row["changed_pages"][:32]))
            out.append(f"- {row['kind']}　{safe(item.get('label', row['key']))}　{desc}　{link(item)}")
        if len(found) > 30:
            out.append(f"ほか{len(found) - 30}件")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    previous = json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None
    report = scan()
    changes = compare(report, previous)
    text = summary(report, changes, previous)
    args.out.mkdir(parents=True, exist_ok=True)
    for filename, data in [("snapshot.json", report), ("changes.json", changes)]:
        (args.out / filename).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out / "review.md").write_text(text, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    if report["errors"]:
        raise SystemExit("::error::包装別情報の監視に未取得・未確認の資料があります。実行概要をご確認ください")
    if changes and any(changes.values()):
        print("::warning::包装別情報の確認候補が変わりました。原文と後続の案内をご確認ください")
    if not report["imported"]:
        print("::warning::厚労省の原表と取込済みデータが異なります")


if __name__ == "__main__":
    main()
