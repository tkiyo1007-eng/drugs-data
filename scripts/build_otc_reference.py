"""厚生労働省の承認済み別添1からOTC類似薬の参照用データを作る。供給CSVとは独立。"""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin
from urllib.request import build_opener, HTTPRedirectHandler

from openpyxl import load_workbook

OUTPUT = Path(__file__).resolve().parents[1] / "otc" / "list.json"
INDEX = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html"
BASE = "https://www.mhlw.go.jp/content/"
SOURCE = BASE + "001754379.xlsx"
ANNEX2 = BASE + "001786651.xlsx"
CORRECTION = BASE + "001786648.pdf"
PUBLISHED = "2026-09-30"
VERIFIED = "2026-12-25"
SOURCE_HASH = "f1592c1f1c9b5a1390528607dd25e7aa9a299aec513eec200002c3a295ab699e"
ANNEX2_HASH = "4a135c2e6c7dd5401ee5519556d78cbd33dbd4e01edb3495799487b5e3e6ab57"
ROWS_HASH = "c0be58b5e5430604e6c5756cb6db8638d03891335d1ed45eb06f33863da92bbb"
COLUMNS = [
    "薬価基準収載\n医薬品コード", "YJコード", "品名", "成分名", "規格", "メーカー名",
    "薬価", "対象医薬品の価格の４分の１", "保険外併用療養費の算出に用いる価格",
]
META = dict(schema=1, published=PUBLISHED, verified=VERIFIED, source=SOURCE,
            sha256=SOURCE_HASH, columns=COLUMNS, rowsSha256=ROWS_HASH)
JST = timezone(timedelta(hours=9))
CODE = re.compile("[0-9]{7}[A-Z][0-9]{4}")
ROW_COUNT = 1042
PRICE_CODE_COUNT = 705


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def price(value):
    """Excelの2進浮動小数の誤差のみを取り除き、原表にない丸め・金額の再計算はしない。"""
    if type(value) not in (int, float):
        raise ValueError("価格の型が不正")
    amount = Decimal(str(value))
    if not amount.is_finite() or amount <= 0:
        raise ValueError("価格が不正")
    clean = amount.quantize(Decimal("0.01"))
    if abs(amount - clean) > Decimal("1e-10") or not clean:
        raise ValueError("価格の精度が変更されています")
    return format(clean.normalize(), "f")


def validate(doc):
    if (not isinstance(doc, dict) or set(doc) != set(META) | {"retrieved", "rows"}
            or type(doc["schema"]) is not int or any(doc[k] != v for k, v in META.items())):
        raise ValueError("承認済みの原典・見出し・版・ハッシュと不一致")
    ts = doc["retrieved"]
    if not isinstance(ts, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00", ts):
        raise ValueError("原典取得時刻は日本時間で記録してください")
    if ts[:10] < VERIFIED or datetime.fromisoformat(ts) > datetime.now(JST) + timedelta(minutes=5):
        raise ValueError("原典取得時刻の前後関係が不正")
    rows = doc["rows"]
    if not isinstance(rows, list) or len(rows) != ROW_COUNT:
        raise ValueError("対象医薬品の件数が不一致")
    yj, codes = set(), set()
    for i, row in enumerate(rows, 2):
        if (not isinstance(row, list) or len(row) != len(COLUMNS) or any(
                not isinstance(v, str) or not v.strip() or v != v.strip() for v in row)):
            raise ValueError(f"{i}行目の列・値に欠損または型不一致")
        if not all(CODE.fullmatch(v) for v in row[:2]):
            raise ValueError(f"{i}行目のコードが不正")
        if row[1] in yj:
            raise ValueError(f"{i}行目のYJコードが重複")
        yj.add(row[1])
        codes.add(row[0])  # 統一名収載等で薬価コードは複数のYJに対応する
        if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", v) for v in row[6:]):
            raise ValueError(f"{i}行目の価格の書式が不正")
        full, quarter, covered = map(Decimal, row[6:])
        # 規格単位が1以外の場合は小数第2位で四捨五入する例がある。原表値を補正しない。
        if (min(full, quarter, covered) <= 0 or full != quarter + covered or
                quarter not in {(full / 4).quantize(unit, ROUND_HALF_UP)
                                for unit in (Decimal(".01"), Decimal(".1"))}):
            raise ValueError(f"{i}行目の価格の整合性エラー")
    if len(codes) != PRICE_CODE_COUNT or len(yj) != ROW_COUNT:
        raise ValueError("薬価コードまたはYJコードの一意件数が不一致")
    if sha256(compact(rows)).hexdigest() != ROWS_HASH:
        raise ValueError("確認済みの9列の内容と不一致")


def extract_rows(sheet):
    records = sheet.values
    header = next(records, ())
    if list(header[:9]) != COLUMNS or any(v is not None for v in header[9:]):
        raise ValueError("別添1の見出しが不一致")
    rows = []
    for i, record in enumerate(records, 2):
        # J・K列には書式のみが設定されている。値が追加された場合は改めて確認する。
        if any(v is not None for v in record[9:]):
            raise ValueError(f"別添1の{i}行目に未確認の列")
        rows.append(list(record[:6]) + [price(v) for v in record[6:9]])
    return rows


def check_correction(sheet):
    it = sheet.values
    if tuple(next(it, ())[:4]) != ("対象成分", "特別の料金の対象外となる傷病名の例", "請求コード", "ICD10"):
        raise ValueError("別添2の傷病名リストの見出しが不一致")
    count = 0
    for row in it:
        if not any(row):
            continue
        ingredient, condition, code, icd = row[:4]
        if ingredient == "フェキソフェナジン塩酸塩" and (
                condition == "花粉症" or (str(code) == "4770002" and icd == "J301")):
            raise ValueError("別添2に12月25日訂正で削除された花粉症の行があります")
        count += 1
    if count != 4984:
        raise ValueError("別添2の傷病名例の件数が不一致")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.urls.append(urljoin(INDEX, dict(attrs).get("href") or ""))


def check_index(html):
    links = Links()
    links.feed(html)
    links.close()
    section = html.partition("対象医薬品リスト等</h2>")[2].partition("<h2")[0]
    listing = Links()
    listing.feed(section)
    listing.close()
    xlsx = [url for url in listing.urls if url.lower().endswith(".xlsx")]
    if (CORRECTION not in links.urls or "令和８年12月25日訂正" not in section or
            xlsx != [SOURCE, ANNEX2, BASE + "001754397.xlsx"] or
            "更新日：2026年12月25日" not in html):
        raise ValueError("厚労省の掲載日・原典リンクに変化。最新版と訂正内容を確認してください")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url):
    with build_opener(NoRedirect()).open(url, timeout=25) as response:
        if response.status != 200 or response.url != url:
            raise ValueError("厚労省の取得先・応答が不正")
        content = response.read(2_000_001)
        if not 0 < len(content) <= 2_000_000:
            raise ValueError("厚労省の応答サイズが不正")
        return content


def read_sheet(source, digest, sheets, reader):
    if sha256(source).hexdigest() != digest:
        raise ValueError("厚労省のExcelの内容が変更されました。原典の再確認が必要です")
    wb = load_workbook(BytesIO(source), read_only=True, data_only=False)
    try:
        if wb.sheetnames != sheets:
            raise ValueError("Excelのシートが変更されています")
        return reader(wb[sheets[-1]])
    finally:
        wb.close()


def upstream():
    check_index(fetch(INDEX).decode("utf-8"))
    read_sheet(fetch(ANNEX2), ANNEX2_HASH, ["効能・効果リスト", "傷病名リスト"], check_correction)
    excel = fetch(SOURCE)
    stamp = datetime.now(JST).isoformat(timespec="seconds")
    rows = read_sheet(excel, SOURCE_HASH, ["対象医薬品リスト"], extract_rows)
    doc = dict(META, retrieved=stamp, rows=rows)
    validate(doc)
    return doc


def save(doc, output):
    validate(doc)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=output.parent, prefix=".otc-", delete=False) as f:
            temp = Path(f.name)
            f.write(compact(doc) + b"\n")
            f.flush()
            os.fsync(f.fileno())
        validate(json.loads(temp.read_bytes()))
        temp.chmod(0o644)
        os.replace(temp, output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="手元のJSONだけを検証")
    mode.add_argument("--check-upstream", action="store_true", help="厚労省の現行版と照合。上書きなし")
    mode.add_argument("--build", action="store_true", help="承認済みの原典だけから再生成")
    args = parser.parse_args(argv)
    try:
        if args.build:
            save(upstream(), OUTPUT)
        else:
            validate(json.loads(OUTPUT.read_bytes()))
            if args.check_upstream:
                upstream()  # 両方が同じ照合済みのハッシュに一致しているかを確認
    except Exception as exc:
        print(f"OTC類似薬の確認に失敗。既存データは保持しました。{exc}", file=sys.stderr)
        return 1
    print(f"OTC類似薬 確認済み　YJ {ROW_COUNT}件・薬価コード {PRICE_CODE_COUNT}種類")
    return 0


if __name__ == "__main__":
    sys.exit(main())
