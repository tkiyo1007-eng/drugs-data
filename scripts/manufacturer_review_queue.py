"""Actions の実行概要専用。URL・見出し・原文は保存せず、確認待ちの検知単位を引き継ぐ。"""
import datetime as dt
import os
import re
from typing import NamedTuple
import unicodedata

from fetch_manufacturer_bulletins import JST, SHA, digest

ID = re.compile(r"[0-9a-f]{24}")
RUN = re.compile(r"[1-9][0-9]{0,19}")
LIMIT = 40
# 表示順だけに使用。種別や日付は毎回、今回の読取結果から組み立てる。
REVIEW_ORDER = {"stopped": "停止", "limited": "調整", "supply": "供給関連",
                "resumed": "再開", "package_discontinued": "包装中止",
                "discontinued": "販売中止", "handling_discontinued": "取扱中止"}


class ReviewDocument(NamedTuple):
    rank: int
    age: int
    url: str
    kind: str
    date: str
    fallback: str = "保存案内から原文を確認（直リンクなし）"


def review_kind(code, title):
    """管理者の確認順に限り、意味の明確な見出しだけを補正する。"""
    if not isinstance(title, str) or code not in (None, "other", "supply", "limited", "stopped"):
        return code
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", title))
    if re.search(r"他社|他製品|延期|未定|見送り|取消|撤回|中止|変更|継続|再開|再度|ではありません", text):
        return code
    # 「解除の見通し」「停止の可能性」などを除き、単独の案内であると読める末尾に限定。
    end = r"(?:(?:の|に関する)(?:お知らせ|ご案内|お願い|お詫び)|について)?(?:PDF)?[。)】]?$"
    if re.search(r"(?:限定出荷|出荷調整|出荷制限|出荷量制限|(?:出荷|供給)(?:一時)?停止)の?解除" + end, text):
        if len(re.findall(r"限定出荷|出荷調整|出荷制限|出荷量制限|停止", text)) == 1:
            return "resumed"
    if code not in ("limited", "stopped") and "解除" not in text:
        if re.search(r"(?:出荷|供給)の?一時停止" + end, text):
            return "stopped"
        if re.search(r"(?:出荷量制限|出荷制限)" + end, text):
            return "limited"
    return code


def valid_refs(key, row, refs):
    """前回の検知単位と完全に一致するハッシュ対だけを再照合に使う。"""
    return (isinstance(refs, list) and len(refs) == row["count"]
            and all(isinstance(pair, list) and len(pair) == 2
                    and all(isinstance(s, str) and SHA.fullmatch(s) for s in pair) for pair in refs)
            and len({pair[0] for pair in refs}) == len(refs)
            and digest([row, sorted(refs)])[:24] == key)


class ReviewQueue:
    def __init__(self, history, makers, now, *, read_only=False):
        self.stamp = now.astimezone(JST).replace(microsecond=0).isoformat()
        self.now = now
        self.run = os.getenv("GITHUB_RUN_ID", "")
        if not RUN.fullmatch(self.run):
            self.run = ""
        self.pending = {}
        self.fresh = set()
        self.notes = []
        self.read_only = read_only
        stored = history.get("_pending", {})
        if not isinstance(stored, dict):
            stored = {}
            self.notes.append("**確認待ちの記録を読めません。過去の実行概要を確認してください。**")
        requested = set() if read_only else set(os.getenv("MAKER_REVIEWED_IDS", "").split())
        if not all(ID.fullmatch(key) for key in requested):
            self.notes.append("**確認IDの形式に誤りがあります。今回の確認操作はすべて保留しました。**")
            requested.clear()
        for key, raw in stored.items():
            if not isinstance(raw, dict):
                continue
            row = dict(raw)
            refs = row.pop("refs", None)
            try:
                when = dt.datetime.fromisoformat(row["at"])
                valid = (ID.fullmatch(key) and set(row) == {"maker", "kind", "at", "count", "run"}
                         and row["maker"] in makers and row["kind"] in ("新規", "改訂候補")
                         and row["at"] == when.astimezone(JST).replace(microsecond=0).isoformat()
                         and when <= now and type(row["count"]) is int and row["count"] > 0
                         and (row["run"] == "" or RUN.fullmatch(row["run"])))
            except (TypeError, KeyError, ValueError, OverflowError):
                valid = False
            if valid:
                if refs is not None:
                    if valid_refs(key, row, refs):
                        row["refs"] = refs
                    else:
                        self.notes.append("**再照合記録が不正です。検知時の概要で原文をご確認ください。**")
                self.pending[key] = row
        if len(self.pending) != len(stored):
            self.notes.append("**確認待ちの一部が不正です。過去の実行概要も確認してください。**")
        # Only previous detections can be acknowledged, never a fresh revision of the same URL.
        for key in sorted(requested & self.pending.keys()):
            row = self.pending.pop(key)
            self.notes.append(f"- 確認済み　{row['maker']}　{row['kind']} {row['count']}本　`{key}`")

    def add(self, maker, kind, fingerprints, *, recheck=False):
        if not fingerprints:
            return
        row = dict(maker=maker, kind=kind, at=self.stamp, count=len(fingerprints), run=self.run)
        key = digest([row, sorted(fingerprints)])[:24]
        if recheck:
            row["refs"] = [list(pair) for pair in sorted(fingerprints)]
        self.pending[key] = row
        self.fresh.add(key)

    def finish(self, saved, *, documents=None, preview=False):
        saved.pop("_pending", None)
        if not self.pending:
            return self.notes
        saved["_pending"] = self.pending
        total = sum(row["count"] for row in self.pending.values())
        heading = "取込直後の原文確認候補" if preview else "原文の確認待ち"
        lines = [f"### {heading}　延べ{total}本（{len(self.pending)}組）",
                 "検知日時は日本時間です。同じURLの再改訂も別に数えます。供給変更の確定件数ではありません。", ""]
        repo = os.getenv("GITHUB_REPOSITORY", "")
        linked = {}
        documents = documents or {}
        for key, row in self.pending.items():
            # 原文URLや文書名をキャッシュせず、再取得・再照合できた同一掲載記録だけを使用。
            linked[key] = sorted(doc for ref in row.get("refs", [])
                                 if (doc := documents.get((row["maker"], *ref))))

        def priority(pair):
            key, row = pair
            rank = linked[key][0].rank if linked[key] else 2
            return min(rank, 2), row["at"], key not in self.fresh, row["maker"], key

        # 新規検知が溜まった継続分に埋もれると「検知時の概要」にも原文が残らない。
        # 今回分の枠を確保してから、表示する組を停止・調整の順に並べる。
        visible = sorted(self.pending.items(), key=lambda p: (p[0] not in self.fresh, priority(p)))[:LIMIT]
        if any(linked.values()):
            lines += ["停止・調整の候補を優先し、同じ優先度では検知が古い順です。分類は原文確認前の目安です。", ""]
        for key, row in sorted(visible, key=priority):
            ref = "今回" if key in self.fresh else "継続"
            if key not in self.fresh and row["run"] and re.fullmatch(r"[\w-]+/[\w.-]+", repo):
                ref += f"・[検知時の概要](https://github.com/{repo}/actions/runs/{row['run']})"
            at = row["at"][:16].replace("T", " ")
            minutes = int((self.now - dt.datetime.fromisoformat(row["at"])).total_seconds() // 60)
            elapsed = f"{minutes // 60}時間{minutes % 60}分" if minutes >= 60 else f"{minutes}分"
            state = "" if preview else f"　検知から{elapsed}　`{key}`"
            docs = linked[key]
            urgent = "**優先**　" if docs and docs[0].rank < 2 else ""
            lines.append(f"- {urgent}{ref}　{at}　**{row['maker']}**　{row['kind']} {row['count']}本{state}")
            link_count = 0
            for doc in docs[:10]:
                label = doc.fallback
                if doc.url:
                    link_count += 1
                    label = f"{row['kind']}の公式資料　[原文{link_count}]({doc.url})"
                lines.append(f"  - {label}　{doc.kind}候補　参考日 {doc.date or '不明'}")
            if len(docs) > 10:
                lines.append(f"  - ほか{len(docs)-10}本。保存案内もご確認ください。")
            if "refs" in row and len(docs) < row["count"]:
                lines.append(f"  - {row['count']-len(docs)}本は原文リンクを照合できません。検知時の記録をご確認ください。")
        if len(self.pending) > LIMIT:
            lines.append(f"- ほか{len(self.pending) - LIMIT}組は省略しています。")
        if preview:
            return lines + self.notes + [""]
        if self.read_only:
            lines += ["", "保存済みの確認待ちを表示しています。今回の確認操作は保留しました。", ""]
        else:
            lines += ["", "組内の全件を確認したら、対応する確認IDをリポジトリ変数 `MAKER_REVIEWED_IDS` に"
                      "空白または改行区切りで登録してください。次回の照合で確認済みにします。", ""]
        return lines + self.notes
