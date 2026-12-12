import re
import subprocess
import unittest
from pathlib import Path

from generate_curated_pages import watch_guide_page

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("CSVから追加・復元", "確認済みにする",
          "変更を共有", "文章をコピー", "監視リストをCSV保存", "ホーム画面に追加")


class WatchGuideTests(unittest.TestCase):
    def setUp(self):
        self.page = watch_guide_page()
        self.web = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_every_button_label_in_the_guide_exists_in_published_web(self):
        for label in LABELS:
            with self.subTest(label=label):
                self.assertIn(f"「{label}」", self.page)
                self.assertIn(f">{label}</button>", self.web)

    def test_guide_directs_readers_to_the_management_menu(self):
        self.assertIn("「リストを管理」の「CSVから追加・復元」", self.page)
        self.assertIn("「リストを管理」の「監視リストをCSV保存」", self.page)
        self.assertIn(">リストを管理</summary>", self.web)

    def test_import_limits_and_columns_match_web_implementation(self):
        self.assertIn("5MB", self.page)
        self.assertIn("10,000行", self.page)
        self.assertIn("UTF-8", self.page)
        self.assertIn("販売包装の13桁", self.page)
        self.assertIn("「薬価基準収載医薬品コード」だけでは品目を特定できません", self.page)
        self.assertIn("file.size > 5 * 1024 * 1024", self.web)
        self.assertIn("保留した行と理由を見る", self.page)
        self.assertIn(">保留した行と理由を見る</summary>", self.web)
        self.assertRegex(self.web, r"rows\.length > 10001")
        self.assertIn('["YJコード","商品名","メーカー","供給状況","更新日"]', self.web)

    def test_import_recognizes_documented_headers_and_separates_price_code(self):
        # Test the published parser, regardless of the order of its aliases.
        norm = re.search(r"function norm\(s\)\{.*?\n\}", self.web, re.S).group()
        fields = re.search(r"const watchIdentityColumns = .*?function watchIdentityFields\(headers\)\{.*?\n\}",
                           self.web, re.S).group()
        subprocess.run(["node", "-e", norm + "\n" + fields + r"""
const assert = require("node:assert/strict");
for (const [key, aliases] of Object.entries({
    yj:["yjコード","yjcode"], name:["商品名","品名","医薬品名","製品名"], jan:["JANコード","JAN"]
})) {
    for (const label of aliases) assert.deepEqual([...watchIdentityFields([label])], [[key,0]]);
}
const price = "薬価基準収載医薬品コード";
assert.throws(()=>watchIdentityFields([price]), /薬価コードだけ/);
assert.deepEqual([...watchIdentityFields(["YJコード",price,"包装","JANコード"])],
                 [["yj",0],["priceCode",1],["pack",2],["jan",3]]);
assert.throws(()=>watchIdentityFields(["商品名","品名"]), /複数/);
"""], check=True)

    def test_privacy_and_medical_safety_statements(self):
        self.assertIn("外部へ送信しません", self.page)
        self.assertIn("実在庫や入手可否を示すものではありません", self.page)
        self.assertIn('href="../#watchDashboard"', self.page)
        self.assertIn('id="watchDashboard"', self.web)


if __name__ == "__main__":
    unittest.main()
