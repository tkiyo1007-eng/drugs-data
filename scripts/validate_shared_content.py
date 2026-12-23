#!/usr/bin/env python3
"""Web・iOSで共有する手動設定JSONを検証する。"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlparse


def norm(value: object) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).lower().strip()


def read_json(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def valid_https(value: object) -> bool:
    parsed = urlparse(str(value or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


def valid_date(value: object, dotted: bool = False) -> bool:
    try:
        dt.datetime.strptime(str(value), "%Y.%m.%d" if dotted else "%Y-%m-%d")
        return True
    except (TypeError, ValueError):
        return False


SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_SLUGS = {"index", "about", "privacy"}
# 公式配布先がHTTPのみの原文は、掲載記事と照合済みのPDFを個別に指定する。
TOPIC_PUBLISHER_HTTP_URLS = {
    "mae-tsuruhara-supply-records-20261118": {
        "http://www.tsuruhara-seiyaku.co.jp/medical/member/stable_supply/pdf/202610youshiki3.pdf",
        "http://www.tsuruhara-seiyaku.co.jp/medical/member/stable_supply/pdf/202610youshiki4.pdf",
    },
    "rakool-packaged-supply-20261118": {
        "http://www.rakool.co.jp/upload/1794528979append.pdf",
        "http://www.rakool.co.jp/upload/1791523455append.pdf",
    },
}


def valid_topic_publisher_http_source(slug: str, source: object) -> bool:
    return (
        isinstance(source, dict)
        and isinstance(source.get("name"), str)
        and bool(source["name"].strip())
        and isinstance(source.get("url"), str)
        and source["url"] in TOPIC_PUBLISHER_HTTP_URLS.get(slug, ())
    )



def valid_topic_sections(sections: object) -> bool:
    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def paragraphs(value):
        return isinstance(value, list) and all(text(item) for item in value)

    if not isinstance(sections, list) or not sections:
        return False
    for section in sections:
        if not isinstance(section, dict) or not text(section.get("heading")):
            return False
        if not paragraphs(section.get("paragraphs", [])) or not paragraphs(section.get("after", [])):
            return False
        table = section.get("table")
        if table is not None:
            if not isinstance(table, dict) or not text(table.get("caption")):
                return False
            headers, rows = table.get("headers"), table.get("rows")
            if not paragraphs(headers) or not 2 <= len(headers) <= 4:
                return False
            if (not isinstance(rows, list) or not rows
                    or any(not paragraphs(row) or len(row) != len(headers) for row in rows)):
                return False
        if not section.get("paragraphs") and not table and not section.get("after"):
            return False
    return True


def valid_slug(value: object) -> bool:
    slug = str(value or "")
    return bool(SLUG_RE.fullmatch(slug)) and slug not in RESERVED_SLUGS


def valid_topic_price_list(products: object) -> bool:
    def has_text(record: object, *fields: str) -> bool:
        return isinstance(record, dict) and all(
            isinstance(record.get(field), str) and record[field].strip() for field in fields
        )

    if not isinstance(products, list) or not products:
        return False
    names = set()
    for product in products:
        if not has_text(product, "label", "ingredient", "indication"):
            return False
        rows = product.get("items")
        if not isinstance(rows, list) or not rows:
            return False
        for row in rows:
            if not has_text(row, "name", "unit", "price"):
                return False
            if (not re.fullmatch(r"(?:[1-9]\d{0,2}(?:,\d{3})*|0)(?:\.\d{2})?", row["price"])
                    or row["price"] in {"0", "0.00"} or row["name"] in names):
                return False
            names.add(row["name"])
    return True


def valid_topic_new_listings(rows: object) -> bool:
    if not isinstance(rows, list) or not rows:
        return False
    codes = set()
    for row in rows:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(field), str) and row[field].strip()
            for field in ("code", "ingredient", "name", "category", "unit", "maker", "price", "classification")
        ):
            return False
        if (not re.fullmatch(r"\d{7}[A-Z]\d{4}", row["code"]) or row["code"] in codes
                or not re.fullmatch(r"(?:[1-9]\d{0,2}(?:,\d{3})*|0)\.\d{2}", row["price"])
                or row["price"] == "0.00"
                or row["category"] not in {"内用薬", "注射薬", "外用薬", "歯科用薬剤"}
                or row["classification"] not in {"generic", "generic-star", "originator", "unspecified"}):
            return False
        codes.add(row["code"])
    return True


def validate(base: Path) -> list[str]:
    errors: list[str] = []
    with (base / "drugs_app_ready.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    search_haystacks = [
        norm(" ".join((row.get("商品名", ""), row.get("一般名", ""),
                       row.get("製造メーカー", ""), row.get("販売メーカー", ""),
                       row.get("YJコード", ""))))
        for row in rows
    ]

    links = read_json(base / "maker_links.json")
    if not isinstance(links, list) or not links:
        errors.append("maker_links.json: 1件以上の配列にしてください")
    else:
        seen_names: set[str] = set()
        for index, item in enumerate(links):
            prefix = f"maker_links.json[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{prefix}: オブジェクトにしてください")
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                errors.append(f"{prefix}.name: 必須です")
            elif name in seen_names:
                errors.append(f"{prefix}.name: 重複しています")
            seen_names.add(name)
            if not valid_https(item.get("url")):
                errors.append(f"{prefix}.url: HTTPS URLを指定してください")

    featured = read_json(base / "featured_products.json")
    if not isinstance(featured, dict) or featured.get("schema_version") != 1:
        errors.append("featured_products.json: schema_version は1にしてください")
    else:
        if not valid_date(featured.get("updated_at")):
            errors.append("featured_products.json.updated_at: YYYY-MM-DDで指定してください")
        products = featured.get("products")
        if not isinstance(products, list) or not products:
            errors.append("featured_products.json.products: 1件以上の配列にしてください")
        else:
            seen_labels: set[str] = set()
            seen_slugs: set[str] = set()
            for index, item in enumerate(products):
                prefix = f"featured_products.json.products[{index}]"
                if not isinstance(item, dict):
                    errors.append(f"{prefix}: オブジェクトにしてください")
                    continue
                label = str(item.get("label") or "").strip()
                slug = str(item.get("slug") or "").strip()
                query = norm(item.get("query"))
                if not label or not query or not slug:
                    errors.append(f"{prefix}: slug、label、queryは必須です")
                    continue
                if not valid_slug(slug):
                    errors.append(f"{prefix}.slug: 小文字英数字とハイフンで指定してください")
                elif slug in seen_slugs:
                    errors.append(f"{prefix}.slug: 重複しています")
                seen_slugs.add(slug)
                if label in seen_labels:
                    errors.append(f"{prefix}.label: 重複しています")
                seen_labels.add(label)
                terms = query.split()
                if not any(all(term in haystack for term in terms) for haystack in search_haystacks):
                    errors.append(f"{prefix}.query: CSVの品目に一致しません（{item.get('query')}）")

    topics = read_json(base / "industry_topics.json")
    if not isinstance(topics, dict) or topics.get("schema_version") != 1:
        errors.append("industry_topics.json: schema_version は1にしてください")
    else:
        if not valid_date(topics.get("updated_at")):
            errors.append("industry_topics.json.updated_at: YYYY-MM-DDで指定してください")
        items = topics.get("topics")
        if not isinstance(items, list) or not items:
            errors.append("industry_topics.json.topics: 1件以上の配列にしてください")
        else:
            seen_titles: set[str] = set()
            seen_slugs: set[str] = set()
            for index, item in enumerate(items):
                prefix = f"industry_topics.json.topics[{index}]"
                if not isinstance(item, dict):
                    errors.append(f"{prefix}: オブジェクトにしてください")
                    continue
                for field in ("slug", "date", "tag", "title", "lede"):
                    if not str(item.get(field) or "").strip():
                        errors.append(f"{prefix}.{field}: 必須です")
                slug = str(item.get("slug") or "").strip()
                if not valid_slug(slug):
                    errors.append(f"{prefix}.slug: 小文字英数字とハイフンで指定してください")
                elif slug in seen_slugs:
                    errors.append(f"{prefix}.slug: 重複しています")
                seen_slugs.add(slug)
                if not valid_date(item.get("date"), dotted=True):
                    errors.append(f"{prefix}.date: YYYY.MM.DDで指定してください")
                if "updated_at" in item and not valid_date(item["updated_at"]):
                    errors.append(f"{prefix}.updated_at: YYYY-MM-DDで指定してください")
                # Web版の検索欄の上に「注目の供給情報」として出す期限（日本時間の暦日で当日まで）
                if "pinned_until" in item and (
                        not valid_date(item.get("pinned_until"))
                        or (valid_date(item.get("date"), dotted=True)
                            and str(item["pinned_until"]) < str(item["date"]).replace(".", "-"))):
                    errors.append(f"{prefix}.pinned_until: 記事日付以降のYYYY-MM-DDで指定してください")
                if item.get("tone", "info") not in {"info", "warn", "alert"}:
                    errors.append(f"{prefix}.tone: info/warn/alertのいずれかにしてください")
                title = str(item.get("title") or "").strip()
                if title in seen_titles:
                    errors.append(f"{prefix}.title: 重複しています")
                seen_titles.add(title)
                source = item.get("source")
                if not isinstance(source, dict) or not str(source.get("name") or "").strip():
                    errors.append(f"{prefix}.source.name: 必須です")
                elif not valid_https(source.get("url")):
                    errors.append(f"{prefix}.source.url: HTTPS URLを指定してください")
                if "price_list" in item and not valid_topic_price_list(item["price_list"]):
                    errors.append(f"{prefix}.price_list: 製品・規格単位・薬価の一覧が不正です")
                if "new_listings" in item and not valid_topic_new_listings(item["new_listings"]):
                    errors.append(f"{prefix}.new_listings: 収載品目のコード・区分・薬価が不正です")
                if "sections" in item and not valid_topic_sections(item["sections"]):
                    errors.append(f"{prefix}.sections: 見出し・本文・表の形式が不正です")
                notes = item.get("notes", [])
                if not isinstance(notes, list) or any(not isinstance(note, str) or not note.strip() for note in notes):
                    errors.append(f"{prefix}.notes: 空でない文字列の配列にしてください")
                sources = item.get("sources", [])
                if not isinstance(sources, list):
                    errors.append(f"{prefix}.sources: 出典の配列にしてください")
                else:
                    for source_index, extra in enumerate(sources):
                        if (not isinstance(extra, dict) or not str(extra.get("name") or "").strip()
                                or not valid_https(extra.get("url"))):
                            errors.append(f"{prefix}.sources[{source_index}]: 出典名とHTTPS URLを指定してください")
                publisher_sources = item.get("publisher_http_sources", [])
                if not isinstance(publisher_sources, list):
                    errors.append(f"{prefix}.publisher_http_sources: 出典の配列にしてください")
                else:
                    for source_index, extra in enumerate(publisher_sources):
                        if not valid_topic_publisher_http_source(slug, extra):
                            errors.append(f"{prefix}.publisher_http_sources[{source_index}]: 出典名と記事で許可したPDF URLを指定してください")
                query = norm(item.get("query"))
                raw_queries = item.get("queries")
                queries: list[tuple[str, object]] = []
                if query:
                    queries.append(("query", item.get("query")))
                if raw_queries is not None:
                    if not isinstance(raw_queries, list) or not raw_queries or len(raw_queries) > 20:
                        errors.append(f"{prefix}.queries: 1～20件の配列にしてください")
                    else:
                        queries.extend((f"queries[{query_index}]", value)
                                       for query_index, value in enumerate(raw_queries))
                raw_targets = item.get("target_queries")
                if raw_targets is not None:
                    if not isinstance(raw_targets, list) or not raw_targets or len(raw_targets) > 20:
                        errors.append(f"{prefix}.target_queries: 1～20件の配列にしてください")
                    else:
                        queries.extend((f"target_queries[{query_index}]", value)
                                       for query_index, value in enumerate(raw_targets))
                label = item.get("related_label")
                if label is not None and (not isinstance(label, str) or not label.strip() or len(label) > 20):
                    errors.append(f"{prefix}.related_label: 20文字以内の文字列にしてください")
                for field, value in queries:
                    normalized = norm(value)
                    if not normalized:
                        errors.append(f"{prefix}.{field}: 空の検索語は指定できません")
                        continue
                    terms = normalized.split()
                    if not any(all(term in haystack for term in terms) for haystack in search_haystacks):
                        errors.append(f"{prefix}.{field}: CSVの品目に一致しません（{value}）")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=Path("."))
    args = parser.parse_args()
    errors = validate(args.base)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("OK: Web・iOS共通設定を検証しました")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
