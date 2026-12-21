"""規格比較からの監視登録・エラー復旧・別タブとの同期。"""

import shutil
import subprocess
import unittest

from comparison_watch import WATCH_SCRIPT, watch_control


class ComparisonWatchTest(unittest.TestCase):
    def test_control_has_an_unambiguous_key_and_an_escaped_name(self):
        html = watch_control("1234567F1001", 'テスト錠5mg「A&B」"><script>')
        self.assertIn('data-watch-key="1234567F1001"', html)
        self.assertIn('data-watch-name="テスト錠5mg「A&amp;B」&quot;&gt;&lt;script&gt;"', html)
        self.assertIn('href="../#watchDashboard"', html)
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
  const link = {}, status = {};
  return {hidden:true, button, link, status, querySelector(s){
    return {"[data-watch-key]":button,"[data-watch-link]":link,"[role=status]":status}[s];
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
  assert(row.button["aria-label"].includes(row.button.dataset.watchName));
  assert(row.button["aria-label"].includes(row.button.textContent));
}
state(a,false); state(b,true); assert.equal(writes,0);
a.button.click(); state(a,true); state(b,true);
assert.deepEqual(JSON.parse(raw),[...old,second,first]);
assert.match(a.status.textContent,/追加しました/); assert.equal(b.status.textContent,"");
full=true; b.button.click(); state(b,true); assert.match(b.status.textContent,/保存できません/);
full=false; b.button.click(); state(b,false); state(a,true);
assert.deepEqual(JSON.parse(raw),[...old,first]);
// storage が届くより先に別タブで同じ規格が登録された。解除しない。
raw=JSON.stringify([...old,first,second]); b.button.click(); state(b,true);
assert.match(b.status.textContent,/別の画面/); assert.equal(writes,2);
raw=null; handlers.storage({key:"unrelated"}); state(b,true);
handlers.storage({key:null}); state(a,false); state(b,false);
raw=JSON.stringify([...old,first]); handlers.pageshow({persisted:true}); state(a,true);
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
