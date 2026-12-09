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

  // Quantities are per sales box. Compare like units only; the label shown to the
  // user (including distributors and subdivisions) always stays with its JAN.
  function packageQuantity(label) {
    let text = label.normalize('NFKC').toLowerCase().replace(/\s+/g, '')
      .replace(/(\d),(?=\d{3}(?:\D|$))/g, '$1').replace(/[x✕]/g, '×');
    text = text.replace(/^(?:ボトル|標準包装|小包装)\(([^()]+)\)$/, '$1')
      .replace(/^\d+(?:\.\d+)?×\d+(?:\.\d+)?cm(?=\d+枚)/, '')
      .replace(/^(?:ptp(?:包装)?|sp|バラ|ボトル|チューブ|アルミ袋|細粒|ブリスター)/, '')
      .replace(/(?:・[^・()\d]+販売分|\([^()+]*?(?:取扱分|販売分)\))$/, '')
      .replace(/(?:\((?:ptp|sp|バラ|(?:アルミ)?チューブ|ボトル|減容(?:ボトル)?|ガラス瓶|金属缶|ポリ容器|缶|細口開栓|広口開栓)\)|ptp|バラ)+$/, '');
    // e.g. "100錠(10錠×10)" already declares the total before the parentheses.
    text = text.replace(/\((?:ptp)?[\d.]+(?:錠|t|枚|g|包|カプセル|cap|丸)?(?:\/\d+袋|ptp)?(?:×[\d.]+(?:包|袋|連包|シート)?)+\)$/, '');
    const [amount, ...multipliers] = text.split('×');
    const match = /^(\d+(?:\.\d+)?)(錠|t|カプセル|cap|枚|丸|包|本|瓶|管|袋|缶|筒|個|キット|バイアル|アンプル|シリンジ|ブリスター|ml|l|kg|mg|g)$/.exec(amount);
    if (!match) return null;
    const units = {t:'錠', cap:'カプセル', l:'ml', kg:'g', mg:'g'};
    const unit = match[2];
    let quantity = Number(match[1]) * ({l:1000, kg:1000, mg:0.001}[unit] || 1);
    for (const multiplier of multipliers) {
      const count = /^(\d+)(?:包|本|瓶|管|袋|缶|筒|個|箱|アンプル|シリンジ|バイアル|シート)?$/.exec(multiplier);
      if (!count) return null;
      quantity *= Number(count[1]);
    }
    return Number.isFinite(quantity) && quantity > 0 ? {unit:units[unit] || unit, quantity} : null;
  }

  function selectPreviewBox(boxes) {
    const first = boxes[0];
    if (boxes.length < 2) return first;
    let smallest = first;
    let minimum = packageQuantity(first.package);
    if (!minimum) return first;
    for (const box of boxes.slice(1)) {
      const size = packageQuantity(box.package);
      if (!size || size.unit !== minimum.unit) return first;
      // Preserve source order for equivalent decimal quantities, e.g. 0.1g×3 and 0.3g.
      if (minimum.quantity - size.quantity > Number.EPSILON * minimum.quantity * 4) {
        smallest = box;
        minimum = size;
      }
    }
    return smallest;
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

  function packageLine(box) {
    const line = element('div');
    line.className = 'package-jan-line';
    line.append(element('span', box.package), copyRow(box.jan, box.package));
    return line;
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
        const content = document.createDocumentFragment();
        content.append(element('strong', '販売包装のJAN'));
        if (boxes.length > 1 && !this.hasAttribute('data-detail')) {
          const preview = selectPreviewBox(boxes);
          const more = element('details');
          more.className = 'package-jan-more';
          const count = '（' + (boxes.length - 1) + '件）';
          const summary = element('summary', '他の包装を見る' + count);
          more.append(summary);
          for (const box of boxes) {
            if (box !== preview) more.append(packageLine(box));
          }
          more.addEventListener('toggle', () => {
            summary.textContent = (more.open ? '他の包装を閉じる' : '他の包装を見る') + count;
          });
          content.append(packageLine(preview), more);
        } else {
          for (const box of boxes) content.append(packageLine(box));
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
