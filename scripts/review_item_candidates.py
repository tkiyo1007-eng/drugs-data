"""Daily editorial review only. Never change the public page selection or the supply data."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
import os
from pathlib import Path
import re
from urllib.parse import quote, urlparse

import generate_item_pages as pages
from validate_manufacturer_notices import is_official_maker_source

DAYS = 7
GATE = "自動掲載しません。原文で製品・規格、対象包装、時期を確認してから掲載を判断してください。"
URL_RE = re.compile(re.escape(pages.SITE_ROOT) + r"items/([0-9][A-Z0-9]{11})\.html")


@dataclass(frozen=True)
class Search:
    periods: str
    # Each pair is (previous, current). No user identifiers, queries or other dimensions.
    metrics: dict[str, list[tuple[str, int, int]]]


def search_export(path: Path, start: date, end: date, *, current_first=False) -> Search:
    if end < start:
        raise ValueError("Search Consoleの期間が逆です")
    length = end - start + timedelta(days=1)
    periods = f"{start - length}〜{start - timedelta(days=1)} → {start}〜{end}"

    def field(s):
        s = re.sub(r"\s+", "", s.lower())
        if s in {"上位のページ", "ページ", "toppages", "page", "url"}:
            return "url"
        match = re.fullmatch(r"(過去|前の|直近|last|previous)(\d+)(?:日間?の?|days?)(表示回数|クリック数|impressions|clicks|ctr|平均掲載順位|掲載順位|position)", s)
        if match:
            period, days, name = match.groups()
            if int(days) != length.days:
                raise ValueError("Search Consoleの見出しと指定期間が異なります")
            return ("previous_" if period in ("前の", "previous") else "") + {
                "表示回数": "impressions", "クリック数": "clicks",
                "平均掲載順位": "position", "掲載順位": "position"}.get(name, name)
        return s

    def number(cell):
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", cell):
            raise ValueError("Search Consoleの件数は整数を指定してください")
        return int(cell.replace(",", ""))

    metrics = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        fields = [field(s) for s in header]
        if current_first:
            # Some Japanese comparison exports label BOTH columns 過去 N 日間.
            duplicate_header = ["上位のページ"] + [
                f"過去{length.days}日間{metric}" for metric in ("クリック数", "表示回数", "CTR", "掲載順位")
                for _ in range(2)]
            if [re.sub(r"\s+", "", s) for s in header] != duplicate_header:
                raise ValueError("今期先頭の指定は日本語の比較見出しが重複する場合に限ります")
            for idx in range(2, len(fields), 2):
                fields[idx] = "previous_" + fields[idx]
        schema = {"url", "impressions", "previous_impressions"}
        allowed = schema | {"clicks", "previous_clicks", "ctr", "previous_ctr", "position", "previous_position"}
        if (len(fields) != len(set(fields)) or not schema <= set(fields) <= allowed
                or ("clicks" in fields) != ("previous_clicks" in fields)):
            raise ValueError("Search Consoleはページ別・同じ日数の比較CSVだけを使用できます")
        for values in reader:
            if not values:
                continue
            if len(values) != len(fields):
                raise ValueError("Search Consoleの列数を確認してください")
            record = dict(zip(fields, values))
            url = URL_RE.fullmatch(record["url"])
            if not url:
                continue
            yj = url.group(1)
            if yj in metrics:
                raise ValueError("同じ品目ページが複数行あります。ページ単位で集計してください")
            metrics[yj] = [(label, number(record["previous_" + key]), number(record[key]))
                           for label, key in (("表示", "impressions"), ("クリック", "clicks")) if key in record]
    if not metrics:
        raise ValueError("Search Consoleに正式な品目ページの行がありません")
    return Search(periods, metrics)


@dataclass(frozen=True)
class Source:
    day: str
    label: str
    title: str
    url: str


@dataclass(frozen=True)
class Candidate:
    yj: str
    name: str
    current: str
    page: str
    sources: list[Source]

    @property
    def has_notice(self):
        return any(s.label != "検知" for s in self.sources)


@dataclass(frozen=True)
class Report:
    start: str
    end: str
    excel: str
    workbook: str
    rows: list[Candidate]
    withheld: int


def notice_scope(target):
    if target["scope"] == "product":
        return "品目全体"
    labels = []
    for package in target.get("packages", []):
        if isinstance(package, str):
            labels.append(package)
            continue
        status = package.get("supply", {}).get("status_text")
        labels.append(package["package"] + (f"（{status}）" if status else ""))
    route = target.get("seller") if target["scope"].startswith("seller_route") else ""
    return (f"販売経路 {route}　" if route else "") + ("記載包装 " + "・".join(labels) if labels else "")


def collect(site: Path) -> Report:
    version = pages.load_required_json(site / "version.json", "版情報")
    end = pages.version_date(version)
    excel = pages.mhlw_excel_date(version, end)
    source = pages.load_required_json(site / "mhlw_source.json", "厚労省原表")
    workbook = pages.item_workbook_url(excel, source)
    if not excel or not workbook:
        raise ValueError("原表基準日と確認先を照合できません")
    start = (date.fromisoformat(end) - timedelta(days=DAYS - 1)).isoformat()
    rows = pages.load_csv(site / "drugs_app_ready.csv")
    counts = Counter(pages.item_key(r) for r in rows)
    by_key = {r["YJコード"]: r for r in rows if pages.FORMAL_YJ_RE.fullmatch(r["YJコード"])
              and counts[r["YJコード"]] == 1 and r.get("供給状況") in pages.STRENGTH_STATUS}
    if not by_key or not (site / "items").is_dir():
        raise ValueError("品目データまたは品目ページを確認できません")
    evidence = defaultdict(list)
    changes = pages.load_status_changes(site / "status_changes.json")
    latest = pages.latest_changes_by_key(changes, by_key)
    for key, (day, before, after) in pages.verified_transitions(rows, latest, end).items():
        if start <= day <= end:
            evidence[key].append(Source(day, "検知", f"品目全体　{before} → {after}", workbook))

    for name in ("manufacturer_notices.json", "manufacturer_bulletins.json"):
        if not (site / name).is_file():
            raise ValueError("メーカー案内または再確認記録を取得できません")
    notices = pages.load_manufacturer_notices(site / "manufacturer_notices.json")
    bulletins = pages.load_manufacturer_bulletins(site / "manufacturer_bulletins.json")
    withheld = 0
    for n in notices:
        day = n.get("listed_at") or n["announced_at"]
        # A month, verification date or edit date is not the date of publication.
        if len(day) != 10 or not start <= day <= end:
            continue
        url = urlparse(n["url"])
        if (not is_official_maker_source(n["maker"], url) or url.port not in (None, 443)
                or any(item.get("url") == n["url"] and item.get("review_status") == "needs_review"
                       for item in bulletins["items"])
                or re.search(r"[\s\\<>\x00-\x1f]", n["url"]) or n["verified_at"][:10] > end
                or n["announced_at"] > end
                or pages.manufacturer_notice_changed(n, bulletins)
                or pages.manufacturer_notice_needs_review(n, bulletins)
                or any(check.get("url") == n["url"] and
                       (check.get("status") != "ok" or check.get("sha256") != n["sha256"])
                       for check in bulletins.get("document_checks", []))):
            withheld += 1
            continue
        label = "掲載" if n.get("listed_at") else "発表"
        for key, total in Counter(t["yj_code"] for t in n["targets"]).items():
            if total != 1 or key not in by_key:
                continue
            matches = pages.matching_manufacturer_notices(by_key[key], (n,))
            if not matches:
                continue
            t = matches[0]["target"]
            if t.get("archived_from_csv_at"):
                continue
            # The title can mention multiple strengths or different actions within one product.
            evidence[key].append(Source(day, label, f'{n["maker"]}「{n["title"]}」　{notice_scope(t)}', n["url"]))

    candidates = []
    for key, sources in evidence.items():
        row = by_key[key]
        page = pages.SITE_ROOT + "items/" + key + ".html" if (site / "items" / (key + ".html")).is_file() else ""
        candidates.append(Candidate(key, row["商品名"], row["供給状況"], page,
                                    sorted(set(sources), key=lambda s: (s.day, s.title), reverse=True)))
    candidates.sort(key=lambda c: (bool(c.page), -int(c.sources[0].day.replace("-", "")), c.yj))
    return Report(start, end, excel, workbook, candidates, withheld)


def groups(report):
    for existing, heading in ((False, "ページ未作成"), (True, "既存ページの補足候補")):
        yield heading, [c for c in report.rows if bool(c.page) == existing]


def markdown(report: Report) -> str:
    # Prevent publication data from creating Markdown links, images or HTML in the workflow summary.
    def safe(text):
        return re.sub(r"[^\w 　]", lambda m: f"&#{ord(m[0])};", " ".join(text.split()))

    lines = ["## 品目ページの確認候補", "", GATE, "",
             f"{report.start}〜{report.end}（取込日まで）｜[厚労省原表 {report.excel}]({report.workbook})",
             "", "検知日はサイトで確認した日です。メーカーの掲載日や発表日は実施日とは限りません。",
             f"対象期間の原典の再確認等で保留した案内は{report.withheld}件です。既存ページには掲載済みの内容も含まれます。検索実績はローカル照合のみです。"]
    for heading, candidates in groups(report):
        lines.extend(["", f"### {heading}　{len(candidates)}品目", ""])
        # 同じ候補が続く日も末尾を見落とさないよう、長い一覧は途中から折りたたむ。
        # 公開資料のURL・タイトルが重なる場合にも実行概要全体を大きくし過ぎない。
        remaining_bytes = 380_000
        expanded = False
        for i, c in enumerate(candidates):
            title = safe(c.name)
            link = f"[{title}]({c.page})" if c.page else title
            entry = [f"- {link}　{c.yj}　品目全体 {safe(c.current)}"]
            for s in c.sources:
                url = quote(s.url, safe=":/?=&%._-#")
                entry.append(f"  - {s.day} {s.label}　[{safe(s.title)}]({url})")
            remaining_bytes -= sum(len(line.encode("utf-8")) + 1 for line in entry)
            if remaining_bytes < 0:
                lines.extend(["", f"実行概要の容量を考慮し、{len(candidates)-i}品目を省略しました。"
                              "全件は同じ版で `python3 scripts/review_item_candidates.py --html ../candidates.html` を実行してください。"])
                break
            if i == 20:
                expanded = True
                lines.extend(["", "<details><summary>続きを見る（21件目以降）</summary>", ""])
            lines.extend(entry)
        if expanded:
            lines.extend(["", "</details>", ""])
    return "\n".join(lines) + "\n"


def search_leaders(report: Report, search: Search) -> str:
    increases = []
    for row in report.rows:
        for metric, prev, curr in search.metrics.get(row.yj, []):
            if metric == "表示" and curr > prev:
                increases.append((curr - prev, row, prev, curr))
    if not increases:
        return ""
    leaders = sorted(increases, key=lambda hit: (-hit[0], hit[1].yj))[:3]
    links = "".join(f'<li><a href="#item-{row.yj}">{escape(row.name)}</a> '
                    f'<span>{prev:,} → {curr:,}（+{gain:,}）</span></li>'
                    for gain, row, prev, curr in leaders)
    return (f'<details open class="leaders"><summary>Google表示の増加 上位{len(leaders)}品目</summary>'
            f'<ol>{links}</ol></details>')


def html_report(report: Report, search: Search | None = None) -> str:
    def link(url, title):
        return f'<a href="{escape(url)}" rel="noreferrer">{escape(title)}</a>'

    def row(c):
        title = link(c.page, c.name) if c.page else escape(c.name)
        info = "".join(f'<li><time>{s.day}</time> {s.label}　{link(s.url, s.title)}</li>' for s in c.sources)
        metrics = ""
        if search:
            values = [f"{label}　{prev:,} → {curr:,}（{curr - prev:+,}）" for label, prev, curr
                      in search.metrics.get(c.yj, [])]
            metrics = '<td class="stats">' + ("<br>".join(values) if values else "集計行なし") + "</td>"
        kind = "with-notice" if c.has_notice else "changes-only"
        return (f'<tr class="{kind}" id="item-{c.yj}" tabindex="-1"><th scope="row">{title}<small>YJ　{c.yj}<br>品目全体　{escape(c.current)}</small></th>'
                f'<td><ul>{info}</ul></td>{metrics}</tr>')

    sections = []
    notice_count = sum(c.has_notice for c in report.rows)
    status = "Google検索の実績は未照合です。供給の変化だけで検索需要は判断できません。"
    if search:
        n = sum(c.yj in search.metrics for c in report.rows)
        status = f"Google検索　{escape(search.periods)}（前期 → 今期）。{n}品目を照合しました。集計行なしは0件を意味しません。"
    for heading, candidates in groups(report):
        filtered = sum(c.has_notice for c in candidates)
        section = (f'<h2>{heading}<span class="all">全{len(candidates)}品目</span>'
                   f'<span class="filtered">{filtered}品目</span></h2>')
        if candidates:
            metrics = "<th>Google検索（前期 → 今期）</th>" if search else ""
            section += ('<table><thead><tr><th>販売名・品目区分</th><th>確認先と対象範囲</th>' + metrics +
                        '</tr></thead><tbody>' + "".join(map(row, candidates)) + '</tbody></table>')
        sections.append(section)
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>品目ページの確認候補｜医薬品供給ナビ</title>
<style>
body{{margin:0;background:#f3f7ff;color:#172e53;font:16px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}}
main{{max-width:1160px;margin:auto;padding:16px 4vw}}header{{border-top:4px solid #2f63e8}}
h1{{font-size:1.55rem;margin:8px 0}}h2{{font-size:1.16rem;margin:16px 0 8px}}h2 span{{margin-left:1em;color:#2058bf}}
p{{margin:8px 0}}strong{{display:block;background:#e2edff;padding:12px;border-left:4px solid #2f63e8}}
summary,label{{cursor:pointer;font-weight:bold;color:#144eac;line-height:2.4}}
header a{{display:inline-block}}input{{width:1.1rem;height:1.1rem;vertical-align:middle;accent-color:#2f63e8}}
#notices:checked~table .changes-only,.filtered,#notices:checked~h2 .all{{display:none}}
#notices:checked~h2 .filtered{{display:inline}}
#notices:checked~.leaders{{display:none}}
.leaders{{background:white;border:1px solid #c5d3e6;padding:4px 12px;margin-top:6px}}
.leaders ol{{padding-left:1.5em;margin:0 0 8px}}
.leaders li{{overflow-wrap:anywhere}}.leaders span{{display:inline-block;color:#263c61}}
tr:target{{background:#e9f2ff;outline:3px solid #2f63e8;scroll-margin-top:1em}}
a{{color:#144eac;text-underline-offset:.2em}}a:focus-visible{{outline:3px solid #0043a9}}
table{{border-collapse:collapse;width:100%;text-align:left;background:white}}
th,td{{vertical-align:top;padding:14px;border-bottom:1px solid #c5d3e6;overflow-wrap:anywhere}}
thead{{background:#dceaff}}th:first-child{{width:32%}}small{{display:block;color:#485e7c;font-size:.9rem;font-weight:400;margin-top:4px}}
ul{{list-style:none;margin:0;padding:0}}li+li{{margin-top:10px}}.stats{{width:26%}}
@media(max-width:800px){{thead{{position:absolute;clip-path:inset(50%);height:1px;width:1px;overflow:hidden}}
table,tbody,tr,th,td{{display:block}}th:first-child,.stats{{width:auto}}th,td{{border:0;padding:8px 13px}}
tr{{border-top:2px solid #c5d3e6;padding:8px 0}}.stats:before{{content:'Google検索（前期 → 今期）';display:block;font-weight:600}}}}
</style></head><body><main><header><p>医薬品供給ナビ　管理者用</p><h1>品目ページの確認候補</h1>
<p>{report.start}〜{report.end}（取込日まで）　{link(report.workbook, '厚労省原表 ' + report.excel + ' 基準')}</p>
<strong>{GATE}</strong>
<p>検知・掲載・発表の日付は実施日とは限りません。</p>
<details><summary>抽出条件と検索実績の見方</summary>
<p>各品目の最新の区分変更と、掲載日か発表日が分かるメーカー案内を新しい順に並べました。
検知日はサイトで変化を確認した日です。既存ページに掲載済みの内容も含みます。</p>
<p>期間内に原典の再確認などで保留した案内は{report.withheld}件です。</p>
</details><p>{status}</p></header>
<input id="notices" type="checkbox"> <label for="notices">メーカー原文ありに絞る（{notice_count}品目）</label>
{search_leaders(report, search) if search else ""}
{"".join(sections)}</main></body></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=Path("."))
    parser.add_argument("--html", type=Path)
    parser.add_argument("--gsc", type=Path)
    parser.add_argument("--gsc-current-first", action="store_true",
                        help="日本語の比較見出しが重複し、各指標で左が今期と確認済みの場合のみ")
    parser.add_argument("--gsc-start", type=date.fromisoformat)
    parser.add_argument("--gsc-end", type=date.fromisoformat)
    parser.add_argument("--summary", action="store_true", help="GitHub Actionsの実行概要に追加")
    args = parser.parse_args()
    if any(p and p.resolve().is_relative_to(args.site.resolve()) for p in (args.html, args.gsc)):
        parser.error("CSVとHTMLは公開用ディレクトリの外を指定してください")
    if args.html and (args.html.suffix.lower() != ".html" or args.html.is_symlink()):
        parser.error("HTMLの保存先には .html を指定してください")
    search = None
    if args.gsc or args.gsc_start or args.gsc_end or args.gsc_current_first:
        if (args.summary or not all((args.html, args.gsc, args.gsc_start, args.gsc_end))
                or args.gsc.suffix.lower() != ".csv"):
            parser.error("Google検索の比較はローカル専用です。--html --gsc --gsc-start --gsc-end を指定してください")
        search = search_export(args.gsc, args.gsc_start, args.gsc_end, current_first=args.gsc_current_first)
    report = collect(args.site)
    if args.html:
        args.html.write_text(html_report(report, search), encoding="utf-8")
    if args.summary:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as f:
            f.write(markdown(report))
        print(f"品目ページの確認候補　{report.start}〜{report.end}　原表基準日 {report.excel}")
        for heading, items in groups(report):
            print(heading, len(items), "品目")
        print("メーカー原文あり", sum(c.has_notice for c in report.rows), "品目")
    elif not args.html:
        print(markdown(report))
    else:
        for heading, items in groups(report):
            print(heading, len(items), "品目")


if __name__ == "__main__":
    main()
