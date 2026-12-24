#!/usr/bin/env python3
"""検証済みPages artifactだけに添付する配信整合性表。元情報の鮮度証明ではない。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path

MANIFEST_NAME = "public-data-manifest.json"
GENERATED_NEWS = "official_news.json"
JSON_FILES: dict[str, type] = {
    "mhlw_source.json": dict,
    "specification_differences.json": dict,
    "maker_announcements.json": dict,
    "manufacturer_notices.json": dict,
    "manufacturer_bulletins.json": dict,
    "maker_announcement_events.json": dict,
    "announcement_packages.json": dict,
    "announcement_summaries.json": dict,
    "news.json": list,
    "industry_headlines.json": dict,
    "status_changes.json": list,
    "resolution_stats.json": dict,
    "maker_links.json": list,
    "manual_announcements.json": dict,
    "manual_announcement_groups.json": list,
    "product_lifecycle.json": dict,
    "featured_products.json": dict,
    "industry_topics.json": dict,
    "crisis_index.json": dict,
    "supply_discrepancies.json": dict,
    "maker_collection_health.json": dict,
    "items/keys.json": list,
}
PUBLIC_FILES = ("version.json", "drugs_app_ready.csv", *JSON_FILES)
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
HASH_RE = re.compile(r"[0-9a-f]{64}\Z")


def fingerprint(body: bytes) -> dict[str, str | int]:
    return {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}


class _SupplyScreen(HTMLParser):
    """ブラウザが読む包装案内を含むインラインスクリプトだけを抽出する。"""

    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        ids = [value for name, value in attrs if name == "id"]
        if "supplyScreen" not in ids:
            return
        if (tag != "script" or len(ids) != 1 or self.active or self.parts
                or any(name == "src" for name, _ in attrs)):
            raise ValueError("supplyScreen は1つのインラインスクリプトに指定してください")
        self.active = True

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.active and tag == "script":
            if not "".join(self.parts).strip():
                raise ValueError("supplyScreen の本文が空です")
            self.active = False


def screen_fingerprint(page: Path):
    # read_text はブラウザ同様に CRLF/CR を LF に変換する。本文の空白と実体参照は残す。
    html = page.read_text(encoding="utf-8-sig")
    if "supplyScreen" not in html:
        return None  # 旧画面
    parser = _SupplyScreen()
    parser.feed(html)
    parser.close()
    if parser.active or not parser.parts:
        raise ValueError("supplyScreen の開始・終了タグを確認してください")
    return fingerprint("".join(parser.parts).encode("utf-8"))


def build_manifest(root: Path, commit: str) -> dict:
    if not COMMIT_RE.fullmatch(commit):
        raise ValueError("公開対象commitは完全なSHAで指定してください")
    document = {
        "schema_version": 1,
        "source_commit": commit,
        "files": {name: fingerprint((root / name).read_bytes()) for name in PUBLIC_FILES},
    }
    # 公開時にのみ作る一覧。旧配信表と共通の必須ファイル集合は変えない。
    if (root / GENERATED_NEWS).is_file():
        document["generated"] = {GENERATED_NEWS: fingerprint((root / GENERATED_NEWS).read_bytes())}
    page = root / "index.html"
    if page.is_file():
        screen = screen_fingerprint(page)
        if screen:
            document["supply_screen"] = screen
    return document


def validate_manifest(document: object) -> list[str]:
    if not isinstance(document, dict):
        return ["配信整合性表のルートがオブジェクトではありません"]
    errors = []
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        errors.append("配信整合性表のschema_versionが不正です")
    if not isinstance(document.get("source_commit"), str) or not COMMIT_RE.fullmatch(document["source_commit"]):
        errors.append("配信整合性表のsource_commitが不正です")
    files = document.get("files")
    if not isinstance(files, dict) or set(files) != set(PUBLIC_FILES):
        return errors + ["配信整合性表の対象ファイルが一致しません"]
    generated = document.get("generated", {})
    if not isinstance(generated, dict) or ("generated" in document and set(generated) != {GENERATED_NEWS}):
        return errors + ["配信整合性表の生成ファイルが一致しません"]
    entries = {**files, **generated}
    if "supply_screen" in document:
        entries["supply_screen"] = document["supply_screen"]
    for name, entry in entries.items():
        if (not isinstance(entry, dict)
                or not isinstance(entry.get("sha256"), str)
                or not HASH_RE.fullmatch(entry["sha256"])
                or type(entry.get("bytes")) is not int or entry["bytes"] <= 0):
            errors.append(f"配信整合性表の値が不正です: {name}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path("."))
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    document = build_manifest(args.site, args.commit)
    errors = validate_manifest(document)
    if errors:
        raise ValueError("; ".join(errors))
    args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
