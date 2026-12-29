"""規格比較の行ごとに、品目ページと共通の監視リストを操作する。"""

import re
from collections import Counter
from html import escape
from unicodedata import normalize


WATCH_SCOPE = (
    '<strong>供給の回復や新たな制限を追う</strong>　'
    '次回はこのブラウザの「監視」で品目全体の供給区分の変更を確認できます。'
    '包装別の変更は対象外です。入荷通知は届きません。'
)
WATCH_HINT = f'<p class="sc-help" id="watchScope">{WATCH_SCOPE}</p>'


def watch_control(key: str, name: str) -> str:
    """正式なYJがない行には、品名やページ用のハッシュで登録させない。"""
    # generate_item_pages.FORMAL_YJ_RE と同じ規則。
    if not re.fullmatch(r"[0-9][0-9A-Z]{11}", key or "") or not (name or "").strip():
        return ""
    return (
        '<span data-comparison-watch hidden>'
        f'<button type="button" data-watch-key="{key}" data-watch-name="{escape(name)}" aria-describedby="watchScope">'
        '☆ 監視に追加</button>'
        f'<a data-watch-link href="../#watchDashboard" aria-label="{escape(name)}の監視リストへ" hidden>監視リストへ</a>'
        '<span role="status" aria-atomic="true"></span>'
        f'<span data-watch-target hidden>監視対象　{escape(name)}</span></span>'
    )


def comparison_controls(rows, catalogue=None):
    """汎用の比較表用。行の名前と元のYJを照合し、識別できないものは登録させない。"""
    keys = Counter(row.get("YJコード") for row in (catalogue if catalogue is not None else rows))
    names = [normalize("NFKC", row.get("商品名") or "").strip() for row in rows]
    counts = Counter(names)
    labels = []
    for row, name in zip(rows, names):
        if counts[name] > 1:
            maker = (row.get("販売メーカー") or row.get("製造メーカー") or "").strip()
            name = f"{name}（{maker}）" if name and maker else ""
        labels.append(name)
    distinct = Counter(labels)
    controls = {}
    for row, label in zip(rows, labels):
        key = row.get("YJコード")
        if keys[key] == 1 and distinct[label] == 1:
            control = watch_control(key, label)
            if control:
                controls[key] = control
    return controls


WATCH_STYLE = """
#watchScope{border-left:3px solid #4f80f4;padding:3px 10px;color:var(--ink);line-height:1.6;font-size:.875rem}
.product>[data-comparison-watch],.strength-card>[data-comparison-watch]{grid-column:1/-1}
.strength-card>[data-comparison-watch]{border-top:1px solid var(--line);padding:6px 12px}
.supply-table tr:has(+.watch-row) :is(th,td){border-bottom:0;padding-bottom:0}
.supply-table .watch-row td{padding-top:2px}
@media print{#watchScope,[data-comparison-watch],.watch-row{display:none}}
[data-comparison-watch][hidden],[data-comparison-watch] [hidden]{display:none}
[data-comparison-watch]{display:flex;align-items:center;gap:4px 8px;flex-wrap:wrap;min-width:0;line-height:1.45;font-size:.875rem;white-space:normal;overflow-wrap:anywhere;color:var(--winter-ink,var(--ink))}
[data-comparison-watch] :is(button,a){display:inline-flex;align-items:center;justify-content:center;min-height:44px;max-width:100%;font:inherit;font-weight:700;color:var(--winter-link,#214da7)}
[data-comparison-watch] button{cursor:pointer;border:1px solid var(--winter-search-edge,#7292d6);border-radius:999px;background:var(--tint,#edf3ff);padding:6px 8px}
[data-comparison-watch] button[aria-pressed=true]{color:#fff;border-color:#2454bd;background:#2454bd}
[data-comparison-watch] a[data-watch-link]{text-decoration:underline;text-underline-offset:3px}
[data-comparison-watch] :focus-visible{outline:3px solid var(--winter-link,#214da7);outline-offset:2px}
[data-comparison-watch] [role=status]:empty{position:absolute}
[data-comparison-watch] :is([role=status]:not(:empty),[data-watch-target]){flex-basis:100%;min-width:0;overflow-wrap:anywhere}
.sc-row [data-watch-key][aria-pressed=true]~:is([role=status]:not(:empty),[data-watch-target]){color:var(--blue);font-weight:600}
"""


WATCH_SCRIPT = """
<script>
(function(){
  const storageKey = "favDrugKeysV2";
  const controls = Array.from(document.querySelectorAll("[data-comparison-watch]"), root => ({
    root, button: root.querySelector("[data-watch-key]"),
    link: root.querySelector("[data-watch-link]"), status: root.querySelector("[role=status]"),
    target: root.querySelector("[data-watch-target]")
  }));
  if(!controls.length) return;

  function readKeys(){
    try{
      const raw = localStorage.getItem(storageKey);
      if(raw === null) return new Set();
      const saved = JSON.parse(raw);
      if(Array.isArray(saved) && saved.every(k => typeof k === "string" && k.trim())) return new Set(saved);
    }catch(error){ /* 取得できない時は空配列で上書きしない。 */ }
    return null;
  }

  let keys;
  function sync(next, source, message = ""){
    keys = next;
    for(const {root, button, link, status, target} of controls){
      const watching = keys !== null && keys.has(button.dataset.watchKey);
      if(keys === null) button.removeAttribute("aria-pressed");
      else button.setAttribute("aria-pressed", String(watching));
      button.textContent = keys === null ? "監視状態を再確認" : watching ? "★ 監視中（解除）" : "☆ 監視に追加";
      button.setAttribute("aria-label", button.textContent + "　" + button.dataset.watchName);
      link.hidden = !watching;
      root.hidden = false;
      status.textContent = keys === null ? "監視リストを読み込めません。ブラウザの保存設定をご確認ください。"
        : source === button ? message : "";
      // 操作した行だけ結果を読み上げ、他の登録規格は再訪時にも確認できるようにする。
      target.hidden = !watching || !!status.textContent;
    }
  }

  function toggle({currentTarget: button}){
    const key = button.dataset.watchKey;
    const current = readKeys();
    if(current === null || keys === null) return sync(current);
    // 画面と保存状態が違えば、意図と逆の操作をせず表示だけを更新する。
    if(current.has(key) !== keys.has(key)){
      return sync(current, button, "別の画面で監視状態が変更されました。");
    }
    const adding = !current.has(key);
    const next = new Set(current);
    if(adding) next.add(key);
    else next.delete(key);
    try{
      localStorage.setItem(storageKey, JSON.stringify([...next]));
    }catch(error){
      return sync(current, button, "保存できませんでした。ブラウザの設定や空き容量をご確認ください。");
    }
    const name = button.dataset.watchName;
    sync(next, button, adding ? name + "を監視に追加しました。" : name + "の監視を解除しました。");
    if(adding && window.dsnTrack) window.dsnTrack("item-watchlist-add");
  }

  for(const {button} of controls) button.addEventListener("click", toggle);
  sync(readKeys());
  addEventListener("storage", event => {
    if(event.key === storageKey || event.key === null) sync(readKeys());
  });
  addEventListener("pageshow", event => {
    if(event.persisted) sync(readKeys());
  });
})();
</script>
"""
