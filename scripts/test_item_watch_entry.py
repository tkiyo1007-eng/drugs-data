"""品目上部と従来の監視欄が同じ品目キー・登録状態を扱うことを確認する。"""
import re
import shutil
import subprocess
import unittest

from generate_item_pages import map_status, page_html
from comparison_watch import WATCH_SCOPE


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
                self.assertEqual(page.count('>監視リストへ</a>'), 2)
                self.assertIn('data-watch-name="テスト錠10mg"', page)
                self.assertIn('aria-describedby="watchScope"', page)
                scope = page.split('id="watchScope"', 1)[1].split('</small>', 1)[0]
                self.assertIn(WATCH_SCOPE, scope)
                self.assertIn(f'id="watchNote">{WATCH_SCOPE}</p>', page)
                for cue in ('供給の回復', '新たな制限', '品目全体', '供給区分の変更', '包装別の変更は対象外',
                            '入荷通知は届きません', '次回はこのブラウザの「監視」'):
                    self.assertIn(cue, scope)

    def test_watch_name_uses_the_same_escaped_strength_as_the_heading(self):
        key = "1234567F1234"
        row = {"商品名": 'テスト錠１０ｍｇ「A&B」"</script>', "供給状況": "①通常出荷", "YJコード": key}
        page = page_html(row, key, "ok", "2026-12-19", [], {key}, title_qualifier="製造元")
        self.assertIn('data-watch-name="テスト錠10mg「A&amp;B」&quot;&lt;/script&gt;(製造元)"', page)
        self.assertNotIn('テスト錠10mg「A&B」"</script>', page)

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
    parentElement:{}, classList:{toggle(){}}, dataset:{watchName:"テスト錠10mg"},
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
    assert.match(button["aria-label"], /テスト錠10mg/);
  }
  assert.equal(nodes.watchQuickLink.hidden, !pressed);
}
state(false);
nodes.watchQuick.click(); state(true);
assert.match(nodes.watchQuickStatus.textContent, /テスト錠10mg.*追加しました/);
assert.equal(nodes.watchQuickStatus["aria-live"],"polite");
assert.equal(nodes.watchStatus["aria-live"],"off");
handlers.pageshow({persisted:true}); state(true);
assert.equal(nodes.watchQuickStatus.textContent,"監視対象　テスト錠10mg");
assert.deepEqual(JSON.parse(raw), [...saved,yj]);
assert.deepEqual(events, ["item-watchlist-add"]);
full=true;
nodes.watchButton.click(); state(true);
assert.match(nodes.watchStatus.textContent, /保存できません/);
full=false;
nodes.watchButton.click(); state(false);
assert.match(nodes.watchStatus.textContent,/テスト錠10mg.*解除/);
assert.equal(nodes.watchQuickStatus.textContent,"");
assert.equal(nodes.watchStatus["aria-live"],"polite");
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
assert.match(nodes.watchStatus.textContent,/テスト錠10mg.*追加しました/);
assert.deepEqual(JSON.parse(raw),[yj]);
assert.equal(events.length,2);
"""
        run = subprocess.run([shutil.which("node"), "-e", runner], input=js, text=True,
                             capture_output=True, timeout=10)
        self.assertEqual(0, run.returncode, run.stderr)
