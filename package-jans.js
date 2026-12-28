// A product name only selects the guide. Supply information requires a matching
// catalogue identity; package applicability additionally requires an exact JAN.
(() => {
  'use strict';
  const url = new URL('featured-package-guide.json', document.currentScript.src);
  const normalize = text => String(text ?? '').normalize('NFKC').trim();
  const families = [
    [/^バソメット錠(?:0[.]25|0[.]5|1|2)mg$/, 'vasomet'],
    [/^アンテベート(?:軟膏|クリーム|ローション)0[.]05%$/, 'antebate'],
    [/^エリスロシン(?:錠(?:100|200)mg|W顆粒20%|ドライシロップ(?:10|W20)%|点滴静注用500mg)$/, 'erythrocin'],
    [/^エタネルセプトBS皮下注(?:(?:10|50)mgシリンジ1[.]0|25mgシリンジ0[.]5|50mgペン1[.]0)mL「日医工」$/, 'etanercept-nichiiko'],
    [/^ラグノスNF経口ゼリー分包12g$/, 'lagnos-nf'],
    [/^インヴェガ錠/, 'invega'],
    [/^アゼプチン錠1mg$/, 'azeptin'],
    [/^ペンタサ(?:注腸1g|坐剤1g|顆粒94%|錠(?:250|500)mg)$/, 'pentasa'],
    [/^ルジオミール錠(?:10|25)mg$/, 'ludiomil'],
    [/^レボトミン(?:散(?:10|50)%|顆粒10%|錠(?:5|25|50)mg)$/, 'levotomin'],
    [/^ボンゾール錠(?:100|200)mg$/, 'bonzol'],
    [/^コンサータ錠(?:18|27|36)mg$/, 'concerta-tablets'],
    [/^モニラック・シロップ65%$/, 'monilac'],
    [/^カンデサルタン(?:OD)?錠(?:2|4|8|12)mg「トーワ」$/, 'candesartan-towa'],
    [/^ロスバスタチン(?:OD)?錠(?:2[.]5|5)mg「サワイ」$/, 'rosuvastatin-sawai'],
    [/^モビコール配合内用剤/, 'movicol'],
    [/^ユベラ軟膏$/, 'juvela-ointment'],
    [/^ヒルナミン(?:散|細粒|錠)/, 'hilnamin'],
    [/^テラムロ配合錠/, 'teramuro'],
    [/^ケナコルト-A.*水懸注/, 'kenacort-a-injection'],
  ];
  function slugFor(name) {
    const normalized = normalize(name);
    return families.find(([pattern]) => pattern.test(normalized))?.[1] || '';
  }
  let request;
  let loadedAt = 0;
  function load() {
    if (!request || (loadedAt && Date.now() - loadedAt >= 5 * 60 * 1000)) {
      loadedAt = 0;
      request = fetch(url, {cache: 'no-cache'}).then(async response => {
        if (!response.ok) throw new Error('包装の案内を取得できません');
        const guide = await response.json();
        if (guide?.schema !== 1 || !/^\d{4}-\d{2}-\d{2}$/.test(guide.sourceDate)
            || !guide.items || typeof guide.items !== 'object' || Array.isArray(guide.items)) {
          throw new Error('包装の案内の形式を確認できません');
        }
        loadedAt = Date.now();
        return guide;
      }).catch(error => {
        request = null;
        throw error;
      });
    }
    return request;
  }
  function item(guide, yj, identity) {
    const entry = guide?.items?.[yj];
    if (!entry || !identity || !entry.name || !entry.maker || !entry.spec
        || !entry.slug || entry.slug !== slugFor(identity.name)
        || !['name','maker','seller','spec'].every(key => normalize(identity[key]) === normalize(entry[key]))
        || !Array.isArray(entry.packages) || !entry.jans || typeof entry.jans !== 'object') return null;
    return entry;
  }
  function sourceLabel(pack) {
    const issuer = pack.sourceIssuer;
    if (pack.sourceKind === 'package-reference') return '包装の記録と参照資料';
    if (pack.sourceKind === 'archived-insert') return '旧添付文書（転載）';
    if (pack.sourceKind === 'rolling-list') return (issuer || 'メーカー') + 'の供給一覧（随時更新）';
    return issuer ? issuer + 'の案内原文' : '案内原文';
  }
  function sourceHref(pack) {
    if (!pack || typeof pack.url !== 'string' || !/^https:\/\//.test(pack.url)) return '';
    try {
      const url = new URL(pack.url);
      if (url.username || url.password) return '';
      return pack.url;
    } catch {
      return '';
    }
  }
  globalThis.featuredPackageGuide = Object.freeze({load, item, slugFor, sourceLabel, sourceHref});
})();

// Packaging data is optional. The main search and YJ detail work independently.
(() => {
  'use strict';
  const root = new URL('barcode-index/', document.currentScript.src);
  const pending = new Map();
  function load(filename, reload = false) {
    if (!pending.has(filename)) {
      const response = fetch(new URL(filename, root), {cache: reload ? 'reload' : 'no-cache'}).then(r => {
        if (!r.ok) throw Object.assign(new Error('JAN index unavailable'), {status:r.status});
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
    return typeof code === 'string' && /^(?:45|49)[0-9]{11}$/.test(code)
      && [...code].reduce((sum, c, i) => sum + Number(c) * (i % 2 ? 3 : 1), 0) % 10 === 0;
  }

  let lastCopyStatus;
  let copySequence = 0;

  function copyRow(jan, pack, name) {
    const row = element('span');
    row.className = 'package-jan-controls';
    const number = element('code', jan);
    const button = element('button', 'コピー');
    button.type = 'button';
    button.setAttribute('aria-label', (name ? name + ' ' : '') + pack + 'のJANをコピー');
    const feedback = element('small');
    feedback.setAttribute('role', 'status');
    button.addEventListener('click', async () => {
      // A delayed rejection must never copy a previous JAN over a newer selection.
      const sequence = ++copySequence;
      const current = () => sequence === copySequence && button.isConnected;
      if (lastCopyStatus) lastCopyStatus.textContent = '';
      lastCopyStatus = feedback;
      try {
        await navigator.clipboard.writeText(jan);
        if (current()) feedback.textContent = 'コピーしました';
      } catch {
        if (!current()) return;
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
      if (validJan(jan) && pack) this.replaceChildren(copyRow(jan, pack, this.dataset.name));
    }
  }

  function noticeDateLabel(value) {
    const parts = /^(\d{4})-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?$/.exec(value);
    if (!parts) return '';
    return parts[1] + '年' + Number(parts[2]) + '月' + (parts[3] ? Number(parts[3]) + '日' : '');
  }

  function noticeLink(url, label, context) {
    const link = element('a', label);
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.setAttribute('aria-label', label + '、' + context + '（新しいタブで開く）');
    link.setAttribute('data-dsn-event', 'official-source-open');
    return link;
  }

  // These dated documents do not establish current package availability.
  const packageHistory = new Map([
    ['azeptin', {
      yj: '4490004F2028', name: 'アゼプチン錠1mg', spec: '1mg1錠', maker: 'エーザイ', seller: 'エーザイ',
      packs: new Map([['4987028234692', 'PTP280錠'], ['4987028234739', 'バラ500錠']]),
      section: 'azeptin-1mg-history', title: '販売中止の案内（2021年2月9日掲載）',
      note: 'この包装の販売終了日は未確認です。'
    }],
    ['pentasa', {
      yj: '2399715X1023', name: 'ペンタサ注腸1g', spec: '1g1個', maker: 'フェリング・ファーマ', seller: '杏林製薬',
      packs: new Map([['4987060005816', '1g 100mL×7']]),
      source: 'https://www.kyorin-medicalbridge.jp/product/information/files/202508pentasa_eneindicate.pdf',
      section: 'pentasa-enema-transfer', title: '製造販売元の変更（2025年7月1日）',
      note: '製造販売元は杏林製薬からフェリング・ファーマに変わりました。販売元は引き続き杏林製薬です。この包装の出荷状況は未確認です。'
    }]
  ]);
  function renderPackageHistory(host, fields, slug) {
    host.replaceChildren();
    const history = packageHistory.get(slug);
    const pack = history.packs.get(fields.jan);
    // Direct JAN results carry the matched presentation on the adjacent copy control.
    const control = host.parentElement?.querySelector('dsn-copy-jan');
    const label = fields.pack ?? (control?.dataset.jan === fields.jan ? control.dataset.pack : '');
    const normal = value => (value || '').normalize('NFKC').trim();
    if (!pack || label !== pack || fields.yj !== history.yj
        || ['name', 'spec', 'maker', 'seller'].some(key => normal(fields[key]) !== history[key])) return;
    const link = element('a');
    link.append(element('b', history.title));
    link.href = new URL('../products/' + slug + '.html#' + history.section, root).href;
    link.target = '_blank';
    link.rel = 'noopener';
    link.setAttribute('aria-label', history.name + ' ' + pack + 'の' + history.title + '（新しいタブで開く）');
    const body = element('div');
    body.className = 'box-notice-body';
    body.append(link, element('span', history.note));
    if (history.source) {
      const original = element('a');
      original.href = history.source;
      original.target = '_blank';
      original.rel = 'noopener';
      original.setAttribute('data-dsn-event', 'official-source-open');
      original.append(element('b', '杏林製薬の原文（表示変更・2025年8月）'));
      body.append(original);
    }
    host.append(body);
  }

  // The guide ties an independently verified sales JAN to a specific notice.
  // A quantity, the item's MHLW status or another JAN never establishes coverage.
  class BoxNotice extends HTMLElement {
    async connectedCallback() {
      const fields = this.dataset;
      const guide = globalThis.featuredPackageGuide;
      const slug = guide?.slugFor(fields.name);
      if (!slug || !validJan(fields.jan)) return;
      if (packageHistory.has(slug) && (slug !== 'pentasa' || fields.name.normalize('NFKC').trim() === 'ペンタサ注腸1g')) {
        return renderPackageHistory(this, fields, slug);
      }
      const request = Symbol();
      this.request = request;
      if (!/^\d{4}-\d{2}-\d{2}$/.test(fields.sourceDate || '')) {
        this.textContent = '厚労省データの基準日を確認できず、この包装が案内の対象かは未確認です。';
        return;
      }
      this.textContent = 'メーカー案内を確認中…';
      try {
        const data = await guide.load();
        if (!this.isConnected || this.request !== request) return;
        if (fields.sourceDate !== data.sourceDate) {
          this.textContent = 'データの基準日が一致せず、対象包装は未確認です。';
          return;
        }
        const item = guide.item(data, fields.yj, fields);
        // 比較欄の見出し直下に全包装共通の「未確認」がある場合だけ、同じ注記の繰り返しを省く。
        // 取得失敗、基準日の不一致、既存の案内が1件でもある場合は省略しない。
        if (fields.compactUnavailable !== undefined && item && !item.packages.length) {
          this.replaceChildren();
          return;
        }
        const index = item?.jans?.[fields.jan];
        const pack = Number.isInteger(index) ? item.packages[index] : null;
        const dateLabel = noticeDateLabel(pack?.date);
        const href = guide.sourceHref(pack);
        const control = this.parentElement?.querySelector('dsn-copy-jan');
        const boxLabel = fields.pack ?? (control?.dataset.jan === fields.jan ? control.dataset.pack : '');
        if (!pack?.label || !dateLabel || !href || (pack.boxLabel && boxLabel !== pack.boxLabel)) {
          this.textContent = 'この包装を対象とするメーカー案内は未確認です。';
          return;
        }
        const body = element('div');
        body.className = 'box-notice-body';
        const context = item.name + ' ' + pack.label;
        const scope = pack.itemContext;
        const scopeDate = noticeDateLabel(scope?.date);
        const scopeHref = guide.sourceHref(scope);
        // 品目全体の補足を包装別の出荷実績や、この包装のメーカー発表日として扱わない。
        const reviewed = scopeDate && scopeHref && scope.issuer && scope.finding && scope.link;
        if (reviewed) {
          const title = '品目全体（' + scope.issuer + '・' + scopeDate + '版）';
          body.append(element('span', title), element('b', scope.finding),
            noticeLink(scopeHref, scope.link, item.name + '、' + title),
            element('b', 'この包装の過去の案内（' + dateLabel + '）'));
        }
        if (pack.displayLabel) body.append(element('b', pack.displayLabel));
        if (pack.change) body.append(element('span', '前の案内からの変更　' + pack.change));
        if (pack.seller) body.append(element('span', '対象の販売元　' + pack.seller));
        if (pack.status) {
          const status = reviewed ? pack.status.replace('（' + dateLabel + 'の案内）', '') : pack.status;
          body.append(element('span', '案内時の出荷対応　' + status));
        }
        for (const plan of pack.plans || []) {
          if (plan.label && plan.timing) body.append(element('span', plan.label + '　' + plan.timing));
        }
        if (pack.summary) body.append(element('span', pack.summary));
        const note = (reviewed && scope.historyNote) || pack.note;
        if (note) body.append(element('span', note));
        const previous = pack.change && pack.previous;
        const prevDate = previous && noticeDateLabel(previous.date);
        const previousHref = guide.sourceHref(previous);
        const source = noticeLink(href, guide.sourceLabel(pack), context + '、資料日 ' + dateLabel);
        if (prevDate && previous.date < pack.date && previousHref) {
          const links = element('div');
          links.className = 'box-notice-originals';
          links.append(source);
          if (previous.url !== pack.url) {
            const previousLabel = previous.sourceKind === 'rolling-list'
              ? '前回の参照先　' + guide.sourceLabel(previous)
              : '前回の原文（' + prevDate + '）';
            const previousContext = previous.sourceKind === 'rolling-list' ? '資料日 ' + prevDate : guide.sourceLabel(previous);
            links.append(noticeLink(previousHref, previousLabel, context + '、' + previousContext));
          } else {
            links.append(element('small', '前回の資料日　' + prevDate + '（同じURLで更新）'));
          }
          body.append(links);
        } else {
          body.append(source);
        }
        const label = reviewed ? 'この包装の現在の出荷状況は未確認' : pack.referenceOnly
          ? (this.hasAttribute('data-expanded') ? '包装の補足' : '包装の補足・出荷状況は未確認')
          : 'この包装はメーカー案内の対象';
        if (this.hasAttribute('data-expanded')) {
          this.replaceChildren(element('strong', label), ...(reviewed ? [] : [element('small', '資料日　' + dateLabel)]), body);
        } else {
          const disclosure = element('details');
          disclosure.append(element('summary', reviewed ? label : label + '（' + dateLabel + '）'), body);
          this.replaceChildren(disclosure);
        }
      } catch {
        if (!this.isConnected || this.request !== request) return;
        this.textContent = 'メーカー案内を読み込めず、対象包装は未確認です。';
        if (this.hasAttribute('data-expanded')) {
          const retry = element('button', '案内を再取得');
          retry.type = 'button';
          retry.addEventListener('click', () => this.connectedCallback());
          this.append(retry);
        }
      }
    }
  }

  function packageLine(box, record, fields) {
    const line = element('div');
    line.className = 'package-jan-line';
    line.append(element('span', box.package), copyRow(box.jan, box.package, record.name));
    if (globalThis.featuredPackageGuide?.slugFor(record.name)) {
      const notice = element('dsn-box-notice');
      if (fields.compactUnavailable !== undefined) notice.dataset.compactUnavailable = '';
      Object.assign(notice.dataset, {
        yj: fields.yj, name: record.name, maker: record.maker, seller: record.seller, spec: record.spec,
        // Static item pages carry the generation-time MHLW source date in their dataset note.
        // An explicitly empty date from the live search means its snapshot could not be verified.
        jan: box.jan, pack: box.package, sourceDate: fields.sourceDate ?? document.querySelector('.dataset-context .mhlw-excel-date')?.textContent.trim() ?? ''
      });
      line.append(notice);
    }
    return line;
  }

  // Choices come from the validated YJ shard. A JAN changes the code and
  // its evidence together; labels and pack counts never identify a notice.
  function quickPicker(host, record) {
    const boxes = record.boxes;
    const initial = boxes.find(box => box.jan === host.preferredJan) || selectPreviewBox(boxes);
    const pack = element('strong');
    pack.className = 'jan-pack-name';
    const line = element('div');
    line.className = 'jan-pack-line';
    line.append(pack);
    const control = element('div');
    control.className = 'jan-copy-line';
    function selectBox(box) {
      const {name, maker, seller, spec} = record;
      const {yj} = host.dataset;
      pack.textContent = box.package;
      control.replaceChildren(element('strong', 'JAN'), copyRow(box.jan, box.package, name));
      host.selectedPackage = {value:box.jan, record:{yj, name, maker, seller, spec, package:box.package}};
      host.dispatchEvent(new CustomEvent('dsn-package-change', {bubbles:true}));
    }
    if (boxes.length > 1) {
      const picker = element('label');
      picker.className = 'jan-picker';
      const label = element('span', '他の包装');
      label.setAttribute('aria-hidden', 'true');
      const select = element('select');
      select.setAttribute('aria-label', record.name + 'の他の包装を選ぶ');
      for (const box of boxes) {
        const option = element('option', box.package);
        option.value = box.jan;
        option.selected = box === initial;
        select.append(option);
      }
      select.addEventListener('change', () => {
        const box = boxes.find(b => b.jan === select.value);
        if (box) selectBox(box);
      });
      picker.append(label, select);
      line.append(picker);
    }
    host.replaceChildren(line, control);
    selectBox(initial);
  }

  // A cached manifest can outlive its shards. Refresh it once across concurrent rows.
  async function itemRecord(yj, key, reload = false) {
    const request = load('manifest.json', reload);
    const manifest = await request;
    if (manifest.schema === 1 && manifest.items && typeof manifest.items === 'object'
        && !Array.isArray(manifest.items)) {
      if (!Object.hasOwn(manifest.items, key)) return;
      const file = manifest.items[key];
      if (typeof file !== 'string' || !/^yj-[0-9]{2}-[a-f0-9]{64}\.json$/.test(file)
          || !file.startsWith('yj-' + key + '-')) throw new Error('Invalid item index');
      try {
        const items = await load(file);
        if (!Object.hasOwn(items, yj)) return;
        const record = items[yj];
        // A stale schema-1 shard can use the same keys with an older payload.
        if (Array.isArray(record?.boxes) && record.boxes.every(publicBox)) {
          return {...record, boxes:record.boxes.map(box => ({jan:box.jan, package:box.package}))};
        }
      } catch (error) {
        if (error.status !== 404 && error.status !== 410) throw error;
      }
    } else if (manifest.schema !== 2) {
      throw new Error('Invalid JAN manifest');
    }
    if (pending.get('manifest.json') === request) pending.delete('manifest.json');
    if (reload) throw new Error('JAN index unavailable');
    return itemRecord(yj, key, true);
  }

  // The schema-1 envelope is for reader compatibility. Only the two box fields
  // required by the picker, copy control and notice matcher are passed on.
  function publicBox(box) {
    if (!box || typeof box !== 'object' || Object.keys(box).length !== 5
        || box.source !== 'https://kyokyu-navi.jp/' || box.version !== '配信形式1（索引検査日）'
        || typeof box.checked !== 'string' || !/^(?!0000)\d{4}-\d{2}-\d{2}$/.test(box.checked)) return false;
    const stamp = Date.parse(box.checked);
    return Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0, 10) === box.checked;
  }

  function isPublicItem(record, fields) {
    const keys = ['name','maker','seller','spec'];
    if (!record || typeof record !== 'object' || Array.isArray(record)
        || Object.keys(record).length !== keys.length + 1
        || !keys.every(k => typeof record[k] === 'string' && !/:\/\//.test(record[k])
          && (k === 'seller' || record[k].trim())
          && record[k] === (fields[k] || '').normalize('NFKC').trim())) return false;
    const boxes = record.boxes;
    return Array.isArray(boxes) && boxes.length > 0 && boxes.every(b =>
      b && typeof b === 'object' && Object.keys(b).length === 2 && validJan(b.jan)
      && typeof b.package === 'string' && b.package.trim() && !/:\/\//.test(b.package))
      && new Set(boxes.map(b => b.jan)).size === boxes.length;
  }

  class PackageJans extends HTMLElement {
    async connectedCallback() {
      const fields = this.dataset;
      const yj = fields.yj;
      const request = Symbol();
      this.request = request;
      if (!/^(?:[A-Z0-9]{12}|X[0-9]{5})$/.test(yj)) return;
      try {
        let bucket = 0;
        for (const ch of yj) bucket = (bucket * 31 + ch.charCodeAt(0)) % 32;
        const key = String(bucket).padStart(2, '0');
        const record = await itemRecord(yj, key);
        if (!this.isConnected || this.request !== request || !isPublicItem(record, fields)) return;
        const boxes = record.boxes;
        if (this.hasAttribute('data-switch-pack')) {
          quickPicker(this, record);
          return;
        }
        if (this.hasAttribute('data-quick-copy')) {
          const box = selectPreviewBox(boxes);
          this.replaceChildren(element('strong', 'JAN'), element('span', box.package), copyRow(box.jan, box.package, record.name));
          return;
        }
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
            if (box !== preview) more.append(packageLine(box, record, fields));
          }
          more.addEventListener('toggle', () => {
            summary.textContent = (more.open ? '他の包装を閉じる' : '他の包装を見る') + count;
          });
          content.append(packageLine(preview, record, fields), more);
        } else {
          for (const box of boxes) content.append(packageLine(box, record, fields));
        }
        this.replaceChildren(content);
      } catch {
        if (!this.isConnected || this.request !== request
            || !(this.hasAttribute('data-detail') || this.hasAttribute('data-quick-copy'))) return;
        const retry = element('button', 'JANを再取得');
        retry.type = 'button';
        retry.setAttribute('data-jan-retry', '');
        retry.addEventListener('click', () => {
          pending.delete('manifest.json');
          const row = this.closest('.featured-result-row');
          const targets = row ? row.querySelectorAll('dsn-package-jans') : [this];
          for (const target of targets) {
            if (target.dataset.yj !== yj || !target.querySelector('[data-jan-retry]')) continue;
            target.replaceChildren();
            target.connectedCallback();
          }
        });
        this.replaceChildren(document.createTextNode('包装別JANを読み込めませんでした。'), retry);
      }
    }
  }
  customElements.define('dsn-box-notice', BoxNotice);
  customElements.define('dsn-copy-jan', CopyJan);
  customElements.define('dsn-package-jans', PackageJans);
})();
