"""品目上部と従来の監視欄が同じ品目キー・登録状態を扱うことを確認する。"""
import re
import shutil
import subprocess
import unittest

from generate_item_pages import map_status, page_html


def detail(label):
    key = "1234567F1234"
    row = {"商品名": "テスト錠10mg", "製造メーカー": "テスト製薬", "供給状況": label, "YJコード": key}
    return page_html(row, key, map_status(label), "2026-12-19", [], {key})


class ItemWatchEntryTest(unittest.TestCase):
    def test_both_layouts_link_directly_to_the_watch_dashboard(self):
        for label in ("①通常出荷", "②限定出荷（自社の事情）", "⑤供給停止"):
            with self.subTest(label=label):
                page = detail(label)
                for id_ in ("watchQuick", "watchQuickLink", "watchQuickStatus", "watchStatus", "watchButton"):
                    self.assertEqual(page.count(f'id="{id_}"'), 1)
                self.assertLess(page.index('id="watchQuick"'), page.index('class="item-freshness"'))
                self.assertEqual(page.count('href="../#watchDashboard"'), 2)
                self.assertNotIn('#f=fav', page)

    @unittest.skipUnless(shutil.which("node"), "Node.jsがありません")
    def test_watch_actions_share_state_and_preserve_existing_records(self):
        js = re.search(r'const watchButton = .*?(?=const itemSearchForm = )', detail("①通常出荷"), re.S)[0]
        runner = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const code = require("node:fs").readFileSync(0,"utf8");
const fav = "favDrugKeysV2", yj = "1234567F1234";
const saved = ["name:旧品目","1234567F1235"];
let raw = JSON.stringify(saved), unreadable = false, full = false, writes = 0;
const nodes = {}, events = [], handlers = {};
const document = {getElementById(id){
  return nodes[id] = {
    parentElement:{}, classList:{toggle(){}},
    addEventListener(name,fn){this[name] = () => fn({currentTarget:this});},
    setAttribute(name,value){this[name]=value;}, removeAttribute(name){delete this[name];}
  };
}};
const localStorage = {
  getItem(key){assert.equal(key,fav); if(unreadable) throw Error(); return raw;},
  setItem(key,value){assert.equal(key,fav); if(full) throw Error(); raw=value; writes++;}
};
vm.runInNewContext(code, {document, localStorage, window:{dsnTrack:name=>events.push(name)},
  addEventListener:(name,fn)=>handlers[name]=fn});
function state(pressed){
  for(const button of [nodes.watchQuick, nodes.watchButton]){
    assert.equal(button["aria-pressed"], pressed===null ? undefined : String(pressed));
  }
  assert.equal(nodes.watchQuickLink.hidden, !pressed);
}
state(false);
nodes.watchQuick.click(); state(true);
assert.deepEqual(JSON.parse(raw), [...saved,yj]);
assert.deepEqual(events, ["item-watchlist-add"]);
full=true;
nodes.watchButton.click(); state(true);
assert.match(nodes.watchStatus.textContent, /保存できません/);
full=false;
nodes.watchButton.click(); state(false);
assert.deepEqual(JSON.parse(raw), saved);
// 別タブで追加済み。storageの到着前に同じ品目を押しても解除しない。
raw=JSON.stringify([...saved,yj]);
nodes.watchQuick.click(); state(true);
raw=null;
handlers.storage({key:null}); state(false);
raw=JSON.stringify(saved);
handlers.pageshow({persisted:true}); state(false);
unreadable=true;
nodes.watchQuick.click(); state(null);
assert.match(nodes.watchQuickStatus.textContent, /読み込めません/);
unreadable=false;
for(const value of ["", "{", "null", "{}", '[null]', '["valid",""]']){
  raw=value;
  handlers.storage({key:fav}); nodes.watchButton.click(); state(null);
  assert.equal(raw,value);
}
assert.equal(writes,2);
assert.equal(events.length,1);
raw=null;
nodes.watchQuick.click(); state(false);
assert.equal(raw,null);
nodes.watchButton.click(); state(true);
assert.deepEqual(JSON.parse(raw),[yj]);
assert.equal(events.length,2);
"""
        run = subprocess.run([shutil.which("node"), "-e", runner], input=js, text=True,
                             capture_output=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stderr)
