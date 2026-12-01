"""厚労省の供給一覧リンクと公表基準日を、日次取得・監視で共通に判定する。"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit


MHLW_SUPPLY_PAGE = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html"
WORKBOOK_PATH = re.compile(r"/content/\d+/(?P<file>(?:\d{6}iyakuhinkyoukyu|\d{9})\.xlsx)")
CURRENT_LABEL = re.compile(
    r"医療用医薬品供給状況(?:報告)?\((?:令和(?P<era>元|[0-9]{1,2})年|(?P<year>[0-9]{4})年)"
    r"(?P<month>[0-9]{1,2})月(?P<day>[0-9]{1,2})日現在\)"
)
RELEASE_OUTLOOK_COLUMN = "16限定出荷の解除見込み/供給停止の解消見込み/販売中止品の在庫消尽時期"
OUTLOOK_TIMING = re.compile(
    r"\d{4}\s*年|\d{1,2}\s*月|\d{4}\s*[-/]\s*\d{1,2}|\d+\s*(?:か月|ヶ月|カ月|箇月|週間|日以内)"
)


def format_supply_row_date(value):
    """Normalize Excel date cells to the public CSV format."""
    if value is None or value == "":
        return ""
    if isinstance(value, dt.date):
        return value.strftime("%Y/%m/%d")
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value).strip()
        if re.fullmatch(r"[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日", normalized):
            try:
                return dt.datetime.strptime(normalized, "%Y年%m月%d日").strftime("%Y/%m/%d")
            except ValueError:
                return value  # Let the CSV quality check report the invalid date.
    try:
        serial = int(float(value))
        return (dt.date(1899, 12, 30) + dt.timedelta(days=serial)).strftime("%Y/%m/%d")
    except (TypeError, ValueError, OverflowError):
        return str(value)


def release_outlook_is_expected(value):
    return bool(re.fullmatch(r"ア\.\s*あり", unicodedata.normalize("NFKC", str(value or "")).strip()))


def supply_note_column(header):
    columns = [index for index, name in enumerate(header)
               if "".join(unicodedata.normalize("NFKC", str(name or "")).split()) == RELEASE_OUTLOOK_COLUMN]
    return columns[0] if len(columns) == 1 else None


def ptp_stop_note(value):
    """単一のPTP包装に限った出荷停止を明記する場合だけ、原文を採用する。"""
    if not isinstance(value, str):
        return ""
    compact = "".join(unicodedata.normalize("NFKC", value).split())
    return value.strip() if re.fullmatch(r"[1-9][0-9]*錠\(PTP\)包装のみ出荷停止[。]?", compact) else ""


def extract_package_supply_notes(header, rows):
    column = supply_note_column(header)
    if column is None:
        return {}
    notes = {}
    counts = Counter(str(row[4]).strip() for row in rows if len(row) > 4)
    for row in rows:
        if len(row) <= max(column, 11) or str(row[11]).strip() != "①通常出荷":
            continue
        key = str(row[4]).strip()
        note = ptp_stop_note(row[column])
        if note and counts[key] == 1 and re.fullmatch(r"[0-9A-Z]{12}", key):
            notes[key] = note
    return notes


def extract_release_outlooks(header, rows):
    """限定出荷の解除・供給停止の解消時期が明記された行をYJコードで保持する。"""
    column = supply_note_column(header)
    if column is None:
        return {}
    identified_rows = [(str(row[4]).strip(), row) for row in rows if len(row) > 4]
    counts = Counter(key for key, _ in identified_rows)
    outlooks = {}
    for key, row in identified_rows:
        if (len(row) <= max(column, 14) or not re.fullmatch(r"[0-9A-Z]{12}", key) or counts[key] != 1
                or not str(row[11]).strip().startswith(("②", "③", "④", "⑤"))
                or not release_outlook_is_expected(row[14])):
            continue
        # ⑯には薬価削除予定品の在庫消尽時期も入るため、⑰で識別する。
        if len(row) > 16 and unicodedata.normalize("NFKC", str(row[16])).strip().startswith("D."):
            continue
        value = row[column]
        if isinstance(value, dt.date):
            outlooks[key] = f"{value.year}年{value.month}月{value.day}日"
        elif isinstance(value, str):
            normalized = unicodedata.normalize("NFKC", value)
            if OUTLOOK_TIMING.search(normalized) and not re.match(r"\s*(?:未定|不明)", normalized):
                outlooks[key] = value.strip()
    return outlooks


def decode_supply_page(body: bytes) -> str:
    """UTF-8を明示する厚労省原ページを、推定や破損文字の置換なしで読む。"""
    if not isinstance(body, bytes) or not body:
        raise ValueError("厚労省ページの本文バイトを確認できません")
    try:
        return body.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as error:
        raise ValueError("厚労省ページのUTF-8本文を解読できません") from error


def workbook_url(href: str) -> str:
    """公式content配下の既知のExcel名だけ許可し、URL補正で不正経路を隠さない。"""
    if not isinstance(href, str) or not href or re.search(r"\s|[\\\x00-\x1f\x7f]", href):
        raise ValueError("Excelリンクに空白・制御文字または不正な区切りがあります")
    raw = urlsplit(href)
    if "%" in raw.path or any(part in {".", ".."} for part in unquote(raw.path).split("/")):
        raise ValueError("Excelリンクにエンコードまたは相対移動があります")
    parsed = urlsplit(urljoin(MHLW_SUPPLY_PAGE, href))
    try:
        valid = (parsed.scheme == "https" and parsed.hostname in {"www.mhlw.go.jp", "mhlw.go.jp"}
                 and not parsed.username and not parsed.password and parsed.port in {None, 443}
                 and not parsed.query and not parsed.fragment and WORKBOOK_PATH.fullmatch(parsed.path))
    except ValueError as error:
        raise ValueError("Excelリンクのポートが不正です") from error
    if not valid:
        raise ValueError("Excelリンクが公式の既知のcontent URLではありません")
    return parsed.geturl()


class SupplyLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.href: str | None = None
        self.label: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            if self.href is not None:
                raise ValueError("Excelリンクを含むa要素が入れ子です")
            hrefs = [value for key, value in attrs if key == "href"]
            if len(hrefs) > 1:
                raise ValueError("a要素のリンク先が複数あります")
            self.href = hrefs[0] if hrefs else None
            self.label = []

    def handle_data(self, data):
        if self.href is not None:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.href is not None:
            self.links.append((self.href, "".join(self.label)))
            self.href = None
            self.label = []


def supply_source_from_page(page: str, today: dt.date) -> dict[str, str]:
    """数値名はリンク本文の日付を必須にする。旧日付名との不一致・複数URLは拒否。"""
    if not isinstance(page, str) or type(today) is not dt.date:
        raise ValueError("厚労省ページまたは確認日が不正です")
    parser = SupplyLinks()
    parser.feed(page)
    if parser.href is not None and ".xlsx" in parser.href.lower():
        raise ValueError("Excelリンクが閉じられていません")
    records: dict[str, dict[str, str]] = {}
    for href, label in parser.links:
        if ".xlsx" not in href.lower():
            continue
        url = workbook_url(href)
        filename = urlsplit(url).path.rsplit("/", 1)[-1]
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", label))
        match = CURRENT_LABEL.fullmatch(compact)
        label_date = None
        if match:
            era = match["era"]
            year = 2018 + (1 if era == "元" else int(era)) if era else int(match["year"])
            try:
                label_date = dt.date(year, int(match["month"]), int(match["day"]))
            except ValueError as error:
                raise ValueError("供給一覧のリンク本文の日付が実在しません") from error
            if era and label_date < dt.date(2019, 5, 1):
                raise ValueError("供給一覧の令和日付が不正です")
        elif any(token in compact for token in ("年", "月", "日現在")):
            raise ValueError("供給一覧のリンク本文の日付形式を確認できません")
        stamp = re.fullmatch(r"(\d{2})(\d{2})(\d{2})iyakuhinkyoukyu\.xlsx", filename)
        file_date = None
        if stamp:
            try:
                file_date = dt.date(2000 + int(stamp[1]), int(stamp[2]), int(stamp[3]))
            except ValueError as error:
                raise ValueError("供給一覧の旧ファイル名の日付が実在しません") from error
        if label_date and file_date and label_date != file_date:
            raise ValueError("供給一覧のリンク本文と旧ファイル名の日付が一致しません")
        date = label_date or file_date
        if date is None or date > today:
            raise ValueError("供給一覧の公表基準日が不明または未来です")
        record = {"file": filename, "url": url, "excel_date": date.isoformat()}
        if url in records and records[url] != record:
            raise ValueError("同じ供給一覧URLの日付が複数あります")
        records[url] = record
    if len(records) != 1:
        raise ValueError("供給一覧Excelが一意に見つかりません")
    return next(iter(records.values()))
