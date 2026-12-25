"""Actions の実行概要専用。URL・見出し・原文は保存せず、確認待ちの検知単位を引き継ぐ。"""
import datetime as dt
import os
import re

from fetch_manufacturer_bulletins import JST, digest

ID = re.compile(r"[0-9a-f]{24}")
RUN = re.compile(r"[1-9][0-9]{0,19}")
LIMIT = 40


class ReviewQueue:
    def __init__(self, history, makers, now, *, read_only=False):
        self.stamp = now.astimezone(JST).replace(microsecond=0).isoformat()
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
        for key, row in stored.items():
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
                self.pending[key] = row
        if len(self.pending) != len(stored):
            self.notes.append("**確認待ちの一部が不正です。過去の実行概要も確認してください。**")
        # Only previous detections can be acknowledged, never a fresh revision of the same URL.
        for key in sorted(requested & self.pending.keys()):
            row = self.pending.pop(key)
            self.notes.append(f"- 確認済み　{row['maker']}　{row['kind']} {row['count']}本　`{key}`")

    def add(self, maker, kind, fingerprints):
        if not fingerprints:
            return
        row = dict(maker=maker, kind=kind, at=self.stamp, count=len(fingerprints), run=self.run)
        key = digest([row, sorted(fingerprints)])[:24]
        self.pending[key] = row
        self.fresh.add(key)

    def finish(self, saved):
        saved.pop("_pending", None)
        if not self.pending:
            return self.notes
        saved["_pending"] = self.pending
        total = sum(row["count"] for row in self.pending.values())
        lines = [f"### 原文の確認待ち　延べ{total}本（{len(self.pending)}組）",
                 "検知日時は日本時間です。同じURLの再改訂も別に数えます。供給変更の確定件数ではありません。", ""]
        repo = os.getenv("GITHUB_REPOSITORY", "")
        ordered = sorted(self.pending.items(), key=lambda pair: (pair[0] not in self.fresh, pair[1]["at"],
                                                                 pair[1]["maker"], pair[0]))
        for key, row in ordered[:LIMIT]:
            ref = "今回" if key in self.fresh else "継続"
            if key not in self.fresh and row["run"] and re.fullmatch(r"[\w-]+/[\w.-]+", repo):
                ref += f"・[検知時の概要](https://github.com/{repo}/actions/runs/{row['run']})"
            at = row["at"][:16].replace("T", " ")
            lines.append(f"- {ref}　{at}　**{row['maker']}**　{row['kind']} {row['count']}本　`{key}`")
        if len(ordered) > LIMIT:
            lines.append(f"- ほか{len(ordered) - LIMIT}組を保持しています。継続分は古い順に表示します。")
        if self.read_only:
            lines += ["", "保存済みの確認待ちを表示しています。今回の確認操作は保留しました。", ""]
        else:
            lines += ["", "組内の全件を確認したら、対応する確認IDをリポジトリ変数 `MAKER_REVIEWED_IDS` に"
                      "空白または改行区切りで登録してください。次回の照合で確認済みにします。", ""]
        return lines + self.notes
