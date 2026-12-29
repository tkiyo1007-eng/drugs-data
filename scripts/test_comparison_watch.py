"""規格比較からの監視登録・エラー復旧・別タブとの同期。"""

import shutil
import subprocess
import unittest

from comparison_watch import WATCH_HINT, WATCH_SCRIPT, comparison_controls, watch_control
from generate_curated_pages import invega_page, product_page, product_rows_html, strength_hub_page


class ComparisonWatchTest(unittest.TestCase):
    def test_ambiguous_names_duplicate_or_malformed_yj_cannot_be_registered(self):
        drug = {"YJコード": "1234567F1001", "商品名": "テスト錠５ｍｇ", "販売メーカー": "会社A"}
        second = dict(drug, YJコード="1234567F1002", 商品名="テスト錠5mg")
        self.assertFalse(comparison_controls([drug, second]))
        self.assertFalse(comparison_controls([drug], [drug, dict(drug, 商品名="他の製品")]))
        self.assertFalse(comparison_controls([dict(drug, YJコード="1234567-F1001")]))
        controls = comparison_controls([drug, dict(second, 販売メーカー="会社B")])
        self.assertIn("テスト錠5mg（会社A）", controls["1234567F1001"])
        self.assertIn("テスト錠5mg（会社B）", controls["1234567F1002"])
        self.assertNotIn("data-watch-key", product_rows_html([drug], set(), {}))

    def test_watch_only_in_public_item_comparisons_with_verified_names(self):
        rows = [{"YJコード": "1179053G1023", "商品名": "インヴェガ錠３ｍｇ", "一般名": "パリペリドン",
                 "製造メーカー": "ヤンセンファーマ", "供給状況": "①通常出荷"}]
        page = invega_page(rows, set(), "", None, {})
        self.assertEqual(page.count('data-watch-key="'), 1)
        self.assertIn('data-watch-name="インヴェガ錠3mg"', page.split("<h2>厚労省の品目別供給区分")[1])
        for bad in (rows * 2, [dict(rows[0], 商品名="インヴェガ錠6mg")]):
            self.assertNotIn("watchScope", invega_page(bad, set(), "", None, {}))
        rows = [{"YJコード": "2359102B1024", "商品名": "モビコール配合内用剤LD"},
                {"YJコード": "2359102B2020", "商品名": "モビコール配合内用剤HD"}]
        hub = strength_hub_page("movicol", rows, set(), "", package_keys={"2359102B1024"})
        rows = [{"YJコード": "1172014F1027", "商品名": "ヒルナミン錠5mg"},
                {"YJコード": "1172014F2023", "商品名": "ヒルナミン錠25mg"}]
        product = {"slug": "hilnamin", "label": "ヒルナミン", "query": "ヒルナミン"}
        general = product_page(product, rows, set(), {})[0]
        for page in (hub, general):
            self.assertEqual(page.count('id="watchScope"'), 1)
            self.assertEqual(page.count('data-watch-key="'), 2)
            self.assertIn('const storageKey = "favDrugKeysV2"', page)

    def test_control_has_an_unambiguous_key_and_an_escaped_name(self):
        html = watch_control("1234567F1001", 'テスト錠5mg「A&B」"><script>')
        self.assertIn('data-watch-key="1234567F1001"', html)
        self.assertIn('data-watch-name="テスト錠5mg「A&amp;B」&quot;&gt;&lt;script&gt;"', html)
        self.assertIn('href="../#watchDashboard"', html)
        self.assertIn('aria-describedby="watchScope"', html)
        self.assertIn('<span data-watch-target hidden>監視対象　テスト錠5mg「A&amp;B」&quot;&gt;&lt;script&gt;</span>', html)
        self.assertIn('id="watchScope"', WATCH_HINT)
        for cue in ("供給の回復", "新たな制限", "次回はこのブラウザの「監視」", "品目全体の供給区分",
                    "包装別の変更は対象外", "入荷通知は届きません"):
            self.assertIn(cue, WATCH_HINT)
        self.assertIn('aria-label="テスト錠5mg「A&amp;B」&quot;&gt;&lt;script&gt;の監視リストへ"', html)
        self.assertIn('role="status"', html)
        self.assertIn('type="button"', html)
        self.assertNotIn(' id=', html)
        for key in ("", "name:テスト", "x123456789abc", '1234567"1001'):
            self.assertEqual(watch_control(key, "テスト錠5mg"), "")
        self.assertEqual(watch_control("1234567F1001", " "), "")

    @unittest.skipUnless(shutil.which("node"), "Node.jsがありません")
    def test_state_is_shared_without_touching_watch_read_receipts(self):
        runner = r"""
const assert = require("node:assert/strict");
const storageKey = "favDrugKeysV2";
const old = ["name:旧品目", "1234567F1003"], first = "1234567F1001", second = "1234567F1002";
let raw = JSON.stringify([...old,second]), locked = false, full = false, writes = 0;
const events = [], handlers = {};
const localStorage = {
  getItem(k){assert.equal(k,storageKey); if(locked) throw Error(); return raw;},
  setItem(k,v){assert.equal(k,storageKey); if(full) throw Error(); writes++; raw=v;}
};
function makeRow(key, name){
  const button = {
    dataset:{watchKey:key, watchName:name},
    addEventListener(type,fn){this[type]=()=>fn({currentTarget:this});},
    setAttribute(k,v){this[k]=v;}, removeAttribute(k){delete this[k];}
  };
  const link = {}, status = {}, target = {};
  return {hidden:true, button, link, status, target, querySelector(s){
    return {"[data-watch-key]":button,"[data-watch-link]":link,"[role=status]":status,"[data-watch-target]":target}[s];
  }};
}
const a = makeRow(first,"テスト錠5mg"), b = makeRow(second,"テスト錠10mg");
const document = {querySelectorAll(s){assert.equal(s,"[data-comparison-watch]");return [a,b];}};
require("node:vm").runInNewContext(require("node:fs").readFileSync(0,"utf8"), {
  document, localStorage, window:{dsnTrack:(...args)=>events.push(args)},
  addEventListener:(name, fn)=>handlers[name]=fn
});
function state(row, pressed){
  assert.equal(row.hidden,false);
  assert.equal(row.button["aria-pressed"],pressed === null ? undefined : String(pressed));
  assert.equal(row.link.hidden,!pressed);
  assert.equal(row.target.hidden,!pressed || !!row.status.textContent);
  assert(row.button["aria-label"].includes(row.button.dataset.watchName));
  assert(row.button["aria-label"].includes(row.button.textContent));
}
state(a,false); state(b,true); assert.equal(writes,0);
assert.equal(b.target.hidden,false);
a.button.click(); state(a,true); state(b,true);
assert.deepEqual(JSON.parse(raw),[...old,second,first]);
assert.match(a.status.textContent,/追加しました/); assert.equal(b.status.textContent,"");
assert.match(a.status.textContent,/テスト錠5mgを監視に追加しました/);
assert.equal(a.target.hidden,true); assert.equal(b.target.hidden,false);
full=true; b.button.click(); state(b,true); assert.match(b.status.textContent,/保存できません/);
full=false; b.button.click(); state(b,false); state(a,true);
assert.match(b.status.textContent,/テスト錠10mgの監視を解除しました/);
assert.deepEqual(JSON.parse(raw),[...old,first]);
// storage が届くより先に別タブで同じ規格が登録された。解除しない。
raw=JSON.stringify([...old,first,second]); b.button.click(); state(b,true);
assert.match(b.status.textContent,/別の画面/); assert.equal(writes,2);
raw=null; handlers.storage({key:"unrelated"}); state(b,true);
handlers.storage({key:null}); state(a,false); state(b,false);
raw=JSON.stringify([...old,first]); handlers.pageshow({persisted:true}); state(a,true);
assert.equal(a.target.hidden,false); assert.equal(a.status.textContent,"");
locked=true; a.button.click(); state(a,null); state(b,null);
assert.match(a.status.textContent,/読み込めません/); locked=false;
for(const malformed of ["","{","null","{}",'[1]','["valid"," "]']){
  raw=malformed; handlers.storage({key:storageKey}); b.button.click(); state(b,null);
  assert.equal(raw,malformed);
}
raw=null; b.button.click(); state(b,false); assert.equal(writes,2); assert.equal(raw,null);
raw=JSON.stringify(old); b.button.click(); state(b,true);
assert.deepEqual(JSON.parse(raw),[...old,second]);
assert.deepEqual(events,[["item-watchlist-add"],["item-watchlist-add"]]);
"""
        js = WATCH_SCRIPT.strip().removeprefix("<script>").removesuffix("</script>")
        run = subprocess.run([shutil.which("node"), "-e", runner], input=js, text=True,
                             capture_output=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stderr)
