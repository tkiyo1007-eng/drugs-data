// Packaging data is optional. The main search and YJ detail work independently.
(() => {
  'use strict';
  const root = new URL('barcode-index/', document.currentScript.src);
  const pending = new Map();
  function load(filename) {
    if (!pending.has(filename)) {
      const response = fetch(new URL(filename, root), {cache: 'no-cache'}).then(r => {
        if (!r.ok) throw new Error('JAN index unavailable');
        return r.json();
      }).catch(error => {
        pending.delete(filename);
        throw error;
      });
      pending.set(filename, response);
    }
    return pending.get(filename);
  }

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  }

  function validJan(code) {
    return /^(?:45|49)[0-9]{11}$/.test(code)
      && [...code].reduce((sum, c, i) => sum + Number(c) * (i % 2 ? 3 : 1), 0) % 10 === 0;
  }

  let lastCopyStatus;

  function copyRow(jan, pack) {
    const row = element('span');
    row.className = 'package-jan-controls';
    const number = element('code', jan);
    const button = element('button', 'コピー');
    button.type = 'button';
    button.setAttribute('aria-label', pack + 'のJANをコピー');
    const feedback = element('small');
    feedback.setAttribute('role', 'status');
    button.addEventListener('click', async () => {
      if (lastCopyStatus) lastCopyStatus.textContent = '';
      lastCopyStatus = feedback;
      try {
        await navigator.clipboard.writeText(jan);
        feedback.textContent = 'コピーしました';
      } catch {
        const selection = window.getSelection();
        if (selection) {
          const range = document.createRange();
          range.selectNodeContents(number);
          selection.removeAllRanges();
          selection.addRange(range);
          try {
            if (document.execCommand('copy')) {
              feedback.textContent = 'コピーしました';
              return;
            }
          } catch { /* The selected digits can still be copied manually. */ }
        }
        feedback.textContent = '番号を選んでコピーしてください';
      }
    });
    row.append(number, button, feedback);
    return row;
  }

  class CopyJan extends HTMLElement {
    connectedCallback() {
      const {jan, pack} = this.dataset;
      if (validJan(jan) && pack) this.replaceChildren(copyRow(jan, pack));
    }
  }

  class PackageJans extends HTMLElement {
    async connectedCallback() {
      const fields = this.dataset;
      const yj = fields.yj;
      if (!/^(?:[A-Z0-9]{12}|X[0-9]{5})$/.test(yj)) return;
      try {
        let bucket = 0;
        for (const ch of yj) bucket = (bucket * 31 + ch.charCodeAt(0)) % 32;
        const key = String(bucket).padStart(2, '0');
        const manifest = await load('manifest.json');
        if (manifest.schema !== 1 || !manifest.items) return;
        const file = manifest.items[key];
        if (!file) return;
        if (!/^yj-[0-9]{2}-[a-f0-9]{64}\.json$/.test(file) || !file.startsWith('yj-' + key + '-')) {
          throw new Error('Invalid item index');
        }
        const record = (await load(file))[yj];
        if (!record || !this.isConnected || !['name','maker','seller','spec'].every(k =>
          (k === 'seller' || record[k]) && record[k] === (fields[k] || '').normalize('NFKC').trim())) return;
        const boxes = record.boxes;
        if (!Array.isArray(boxes) || !boxes.length || !boxes.every(b =>
          validJan(b.jan) && b.package && b.checked && b.version &&
          (/^https:\/\//.test(b.source) || (b.source === '' && b.version.startsWith('医薬品商品マスター（'))))) return;
        const heading = element('strong', '販売包装のJAN');
        const content = document.createDocumentFragment();
        content.append(heading);
        for (const box of boxes) {
          const line = element('div');
          line.className = 'package-jan-line';
          line.append(element('span', box.package), copyRow(box.jan, box.package));
          content.append(line);
        }
        const sources = new Set();
        for (const box of boxes) {
          if (!box.source) continue;
          const title = box.version.includes('マスター') ? '包装資料' : box.version;
          const key = JSON.stringify([box.source, title, box.checked]);
          if (sources.has(key)) continue;
          sources.add(key);
          const note = element('small');
          const label = element('a', title);
          label.href = box.source;
          note.append('出典　', label, '　確認 ' + box.checked);
          content.append(note);
        }
        this.replaceChildren(content);
      } catch {
        if (!this.isConnected || !this.hasAttribute('data-detail')) return;
        const retry = element('button', 'JANを再取得');
        retry.type = 'button';
        retry.addEventListener('click', () => {
          pending.delete('manifest.json');
          this.replaceChildren();
          this.connectedCallback();
        });
        this.replaceChildren(document.createTextNode('包装別JANを読み込めませんでした。'), retry);
      }
    }
  }
  customElements.define('dsn-copy-jan', CopyJan);
  customElements.define('dsn-package-jans', PackageJans);
})();
