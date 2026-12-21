"""規格比較の行ごとに、品目ページと共通の監視リストを操作する。"""

import re
from html import escape


def watch_control(key: str, name: str) -> str:
    """正式なYJがない行には、品名やページ用のハッシュで登録させない。"""
    # generate_item_pages.FORMAL_YJ_RE と同じ規則。
    if not re.fullmatch(r"[0-9][0-9A-Z]{11}", key or "") or not (name or "").strip():
        return ""
    return (
        '<span data-comparison-watch hidden>'
        f'<button type="button" data-watch-key="{key}" data-watch-name="{escape(name)}">'
        '☆ 監視に追加</button>'
        '<a data-watch-link href="../#watchDashboard" aria-label="監視リストへ" hidden>リストへ</a>'
        '<span role="status" aria-atomic="true"></span></span>'
    )


WATCH_STYLE = """
[data-comparison-watch][hidden],[data-comparison-watch] [hidden]{display:none}
[data-comparison-watch]{display:flex;align-items:center;gap:4px 8px;flex-wrap:wrap;min-width:0;line-height:1.45;font-size:.875rem;white-space:normal;overflow-wrap:anywhere;color:var(--winter-ink,var(--ink))}
[data-comparison-watch] :is(button,a){display:inline-flex;align-items:center;justify-content:center;min-height:44px;max-width:100%;font:inherit;font-weight:700;color:var(--winter-link,#214da7)}
[data-comparison-watch] button{cursor:pointer;border:1px solid var(--winter-search-edge,#7292d6);border-radius:999px;background:var(--winter-frost,#f2f7ff);padding:6px 8px}
[data-comparison-watch] button[aria-pressed=true]{color:#fff;border-color:#2454bd;background:#2454bd}
[data-comparison-watch] a[data-watch-link]{text-decoration:underline;text-underline-offset:3px}
[data-comparison-watch] :focus-visible{outline:3px solid var(--winter-link,#214da7);outline-offset:2px}
[data-comparison-watch] [role=status]:empty{position:absolute}
[data-comparison-watch] [role=status]:not(:empty){flex-basis:100%}
"""


WATCH_SCRIPT = """
<script>
(function(){
  const storageKey = "favDrugKeysV2";
  const controls = Array.from(document.querySelectorAll("[data-comparison-watch]"), root => ({
    root, button: root.querySelector("[data-watch-key]"),
    link: root.querySelector("[data-watch-link]"), status: root.querySelector("[role=status]")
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
    for(const {root, button, link, status} of controls){
      const watching = keys !== null && keys.has(button.dataset.watchKey);
      if(keys === null) button.removeAttribute("aria-pressed");
      else button.setAttribute("aria-pressed", String(watching));
      button.textContent = keys === null ? "監視状態を再確認" : watching ? "★ 監視中（解除）" : "☆ 監視に追加";
      button.setAttribute("aria-label", button.textContent + "　" + button.dataset.watchName);
      link.hidden = !watching;
      root.hidden = false;
      status.textContent = keys === null ? "監視リストを読み込めません。ブラウザの保存設定をご確認ください。"
        : source === button ? message : "";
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
    sync(next, button, adding ? "監視に追加しました。" : "監視を解除しました。");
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
