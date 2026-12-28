"""Run the same JAN component as the search cards and item details, using Node's standard library."""
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("node"), "Node.js is required to run package-jans.js")
class PackageJanPreviewTests(unittest.TestCase):
    def test_search_preview_and_item_details(self):
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('package-jans.js', 'utf8');
const manifest = JSON.parse(fs.readFileSync('barcode-index/manifest.json', 'utf8'));
const records = Object.assign({}, ...Object.values(manifest.items).map(name =>
  JSON.parse(fs.readFileSync('barcode-index/' + name, 'utf8'))));

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.open = false; }
  setAttribute(name, value) { this.attrs[name] = value; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  addEventListener(name, callback) { this[name] = callback; }
  dispatchEvent(event) { this.event = event.type; }
  append(...children) {
    this.children.push(...children.flatMap(child => child.tag === 'fragment' ? child.children : [child]));
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
}

function descendants(node, tag, skipClosed = false) {
  if (skipClosed && node.tag === 'details' && !node.open) return [];
  return node.children.flatMap(child => (child.tag === tag ? [child] : []).concat(descendants(child, tag, skipClosed)));
}

function components(fetchJSON, pageDate) {
  const constructors = {};
  vm.runInNewContext(source, {
    URL, HTMLElement: Node, CustomEvent: class { constructor(type){this.type=type;} },
    document: {
      currentScript: {src: 'https://example.test/package-jans.js'},
      querySelector(selector) {
        assert.equal(selector, '.dataset-context .mhlw-excel-date');
        return pageDate ? {textContent:pageDate} : null;
      },
      createElement: tag => new Node(tag), createDocumentFragment: () => new Node('fragment')
    },
    customElements: {define(name, ctor) { constructors[name] = ctor; }},
    fetch: async url => ({ok: true, json: () => fetchJSON(url.pathname)})
  });
  return constructors;
}

async function render(yj, packages, view = 'list', pageDate, fields = {}) {
  const record = records[yj];
  const boxes = packages.map(jan => {
    const box = record.boxes.find(box => box.jan === jan);
    assert.ok(box, 'Missing JAN fixture ' + jan);
    return box;
  });
  const PackageJans = components(path => path.endsWith('/manifest.json')
    ? manifest : {[yj]: {...record, boxes}}, pageDate)['dsn-package-jans'];
  const component = new PackageJans();
  component.isConnected = true;
  component.dataset = {yj, ...record, ...fields};
  if (view === 'detail') component.setAttribute('data-detail', '');
  if (view === 'quick-copy') component.setAttribute('data-quick-copy', '');
  if (view === 'picker') component.setAttribute('data-switch-pack', '');
  await component.connectedCallback();
  return component;
}

const codes = (node, visibleOnly = false) => descendants(node, 'code', visibleOnly).map(n => n.textContent);
async function preview(yj, packages, first) {
  const component = await render(yj, packages);
  assert.deepEqual(codes(component, true), [first], yj);
  assert.deepEqual(codes(component).sort(), [...packages].sort(), yj);
  const groups = descendants(component, 'details');
  assert.equal(groups.length, packages.length > 1 ? 1 : 0, yj);
  if (groups.length) {
    assert.equal(groups[0].children[0].tag, 'summary');
    assert.ok(groups[0].children[0].textContent.includes(String(packages.length - 1)));
    assert.deepEqual(codes(groups[0]), packages.filter(jan => jan !== first));
    groups[0].open = true;
    assert.deepEqual(codes(component, true).sort(), [...packages].sort());
  }
}

async function checkFeaturedNotice() {
  const yj = '1179053G2020';
  const record = records[yj];
  const small = '4987672105768', large = '4987672105775';
  const pack = {label:'PTP100錠', seller:record.seller, date:'2026-12', sourceIssuer: '発行元',
    url:'https://example.test/maker-notice', status:'', plans:[], note:'', summary:'対象包装の出荷量見込み'};
  const guide = {schema:1, sourceDate:'2026-12-11', items:{
    [yj]: {name:record.name, maker:record.maker, seller:record.seller, spec:record.spec,
      slug:'invega', packages:[pack], jans:{[small]:0}}
  }};
  async function read(jan, fields = {}, load = () => guide) {
    const Notice = components(load)['dsn-box-notice'];
    const box = new Notice();
    box.isConnected = true;
    box.dataset = {...record, yj, jan, sourceDate:guide.sourceDate, ...fields};
    box.setAttribute('data-expanded', '');
    await box.connectedCallback();
    return box;
  }
  pack.boxLabel = 'PTP100錠';
  assert.equal(descendants(await read(small, {pack:'PTP1000錠'}), 'a').length, 0);
  assert.equal(descendants(await read(small), 'a').length, 0);
  assert.equal(descendants(await read(small, {pack:'PTP100錠'}), 'a').length, 1);
  delete pack.boxLabel;
  const result = await read(small);
  const [only] = descendants(result, 'a');
  assert.equal(only.href, pack.url);
  assert.equal(only.textContent, '発行元の案内原文');
  assert.ok(only.attrs['aria-label'].includes(record.name + ' PTP100錠'));
  assert.match(only.attrs['aria-label'], /2026年12月（新しいタブで開く）/);
  assert.equal(only.target, '_blank');
  assert.equal(only.rel, 'noopener');
  assert.match(descendants(result, 'strong')[0].textContent, /案内の対象/);
  assert.match(descendants(result, 'small')[0].textContent, /2026年12月/);
  assert.ok(descendants(result, 'span').some(node => node.textContent === pack.summary));
  assert.equal(descendants(await read(large), 'span').length, 0);
  // Keep a dated item observation distinct from the older packaging notice and its date.
  pack.itemContext = {issuer:'厚労省', date:'2026-12-21', finding:'供給停止・在庫消尽済み',
    url:'https://example.test/supply',link:'供給状況報告（随時更新）'};
  const dated = await read(small);
  assert.match(dated.children[0].textContent, /現在の出荷状況は未確認/);
  const details = descendants(dated, 'div')[0].children;
  assert.match(details[0].textContent, /品目全体（厚労省・2026年12月21日版）/);
  assert.equal(details[1].textContent, pack.itemContext.finding);
  assert.match(details[3].textContent, /過去の案内（2026年12月）/);
  assert.deepEqual(descendants(dated, 'a').map(a=>a.href),[pack.itemContext.url,pack.url]);
  assert.equal(descendants(await read(large), 'a').length, 0);
  pack.itemContext.url = 'javascript:void(0)';
  assert.deepEqual(descendants(await read(small), 'a').map(a=>a.href),[pack.url]);
  delete pack.itemContext;
  // Keep the reviewed source's query and fragment intact.
  pack.url = 'https://example.test/download?rev=2#section';
  assert.equal(descendants(await read(small), 'a')[0].href, pack.url);
  pack.url = 'https://example.test/current';
  pack.sourceKind = 'rolling-list';
  pack.previous = {date:'2026-11-25',url:'https://example.test/earlier.pdf',sourceIssuer:'発行元'};
  assert.equal(descendants(await read(small), 'a').length, 1, 'no confirmed change');
  pack.change = '限定出荷 → 出荷停止';
  const both = descendants(await read(small), 'a');
  assert.deepEqual(both.map(link => link.href), [pack.url, pack.previous.url]);
  assert.deepEqual(both.map(link => link.textContent), ['発行元の供給一覧（随時更新）', '前回の原文（2026年11月25日）']);
  assert.equal(descendants(await read(large), 'a').length, 0);
  pack.previous.url = pack.url;
  const shared = await read(small);
  assert.equal(descendants(shared, 'a').length, 1);
  assert.ok(descendants(shared, 'small').some(node => node.textContent.includes('同じURLで更新')));
  pack.previous.url = 'http://example.test/earlier.pdf';
  assert.equal(descendants(await read(small), 'a').length, 1);
  pack.url = 'javascript:void(0)';
  assert.equal(descendants(await read(small), 'a').length, 0);
  // The same YJ, a different sales route, or a stale guide cannot establish coverage.
  assert.match((await read(large)).textContent, /未確認/);
  assert.match((await read(small, {seller:'別の販売元'})).textContent, /未確認/);
  assert.match((await read(small, {sourceDate:'2026-12-12'})).textContent, /基準日が一致せず/);
  const unverified = await read(small, {sourceDate:''}, () => assert.fail('Guide requested before source date verification'));
  assert.match(unverified.textContent, /基準日を確認できず/);
  assert.equal(descendants(unverified, 'a').length, 0);
  const offline = await read(small, {}, () => { throw Error('offline'); });
  assert.match(offline.textContent, /読み込めず/);
  assert.equal(descendants(offline, 'button')[0].textContent, '案内を再取得');
  const list = await render(yj, [small, large], 'detail', '  ' + guide.sourceDate + '  ');
  const notices = descendants(list, 'dsn-box-notice');
  assert.deepEqual(notices.map(n => n.dataset.jan), [small, large]);
  assert.ok(notices.every(n => n.dataset.sourceDate === guide.sourceDate));
  // Live search must not substitute any date rendered elsewhere on the page.
  const live = await render(yj, [small], 'detail', guide.sourceDate, {sourceDate:''});
  assert.equal(descendants(live, 'dsn-box-notice')[0].dataset.sourceDate, '');
  assert.deepEqual(codes(live, true), [small]);
}

async function checkArchivedNotice() {
  const yj = '4490004F2028';
  const record = records[yj];
  const Notice = components(() => { throw Error('historical notice does not use live guide'); })['dsn-box-notice'];
  async function read(fields) {
    const el = new Notice();
    el.dataset = {...record, yj, ...fields};
    el.isConnected = true;
    await el.connectedCallback();
    return descendants(el, 'a');
  }
  for (const box of record.boxes) {
    const fields = {jan:box.jan, pack:box.package};
    const links = await read(fields);
    const target = ['4987028234692','4987028234739'].includes(box.jan);
    assert.equal(links.length, target ? 1 : 0, box.package);
    if (!target) continue;
    assert.match(links[0].href, /products\/azeptin\.html#azeptin-1mg-history$/);
    assert(links[0].attrs['aria-label'].includes(box.package));
    for (const mismatch of [{pack:'PTP500錠'}, {yj:'4490004F1021'}, {name:'アゼプチン錠0.5mg'},
          {maker:'別企業'}, {seller:'別企業'}, {spec:'0.5mg1錠'}, {jan:'4987028234708'}]) {
      assert.equal((await read({...fields,...mismatch})).length, 0);
    }
  }
  for (const view of ['list','detail']) {
    const boxes = record.boxes.map(b => b.jan);
    const host = await render(yj, boxes, view);
    assert.deepEqual(codes(host).sort(), [...boxes].sort());
    assert.deepEqual(descendants(host, 'dsn-box-notice').map(n => n.dataset.pack),
      record.boxes.map(box => box.package));
  }
}

async function checkEnemaTransfer() {
  const yj = '2399715X1023', jan = '4987060005816', pack = '1g 100mL×7';
  const Notice = components(() => assert.fail('transfer is not live supply'))['dsn-box-notice'];
  async function links(overrides = {}, control) {
    const el = new Notice();
    el.dataset = {...records[yj], yj, jan, pack, ...overrides};
    if (control) el.parentElement = {querySelector: () => ({dataset:control})};
    el.isConnected = true;
    await el.connectedCallback();
    return descendants(el, 'a');
  }
  for (const view of ['list','detail']) {
    const host = await render(yj, [jan], view);
    assert.deepEqual(codes(host), [jan]);
    const [notice] = descendants(host, 'dsn-box-notice');
    const [link,original] = await links(notice.dataset);
    assert.equal(original.href, 'https://www.kyorin-medicalbridge.jp/product/information/files/202508pentasa_eneindicate.pdf');
    assert.equal(original.attrs['data-dsn-event'],'official-source-open');
    assert.match(link.href, /products\/pentasa\.html#pentasa-enema-transfer$/);
    assert(link.attrs['aria-label'].includes(pack));
    assert.equal(descendants(await render('4490004F1021', ['4987028234616','4987028234630'], view),
      'dsn-box-notice').length, 0);
  }
  const direct = await links({pack:undefined}, {jan,pack});
  assert.equal(direct.length, 2);
  assert.match(direct[0].href, /products\/pentasa\.html#pentasa-enema-transfer$/);
  assert.match(direct[1].href, /202508pentasa_eneindicate\.pdf$/);
  assert.equal((await links({pack:undefined}, {jan:'4987248414515',pack})).length, 0);
  for (const bad of [{jan:'4987248414515'}, {yj:'2399715J1020'}, {name:'ペンタサ坐剤1g'},
                     {pack:'1g 100mL×1'}, {pack:undefined}, {seller:'別企業'}, {maker:'杏林製薬'}, {spec:'1g1錠'}]) {
    assert.equal((await links(bad)).length, 0);
  }
}

async function checkPublicBoxes() {
  const yj = '3999018F2141', jan = '4987080231011';
  const identity = {name:'試験錠<5mg>', maker:'A', seller:'', spec:'5mg1錠'};
  const box = {jan, package:'PTP20錠\n(10錠×2)', source:'https://kyokyu-navi.jp/',
    version:'配信形式1（索引検査日）', checked:'2026-12-28'};
  const record = {...identity, boxes:[box]};
  async function probe(entry, versions = [1], missing = false) {
    const calls = [];
    const PackageJans = components(path => {
      calls.push(path);
      if (path.endsWith('/manifest.json')) return {...manifest, schema:versions.shift()};
      if (missing && calls.length === 2) throw Object.assign(new Error(), {status:404});
      return {[yj]:entry};
    })['dsn-package-jans'];
    const host = new PackageJans();
    host.dataset = {yj, ...identity};
    host.isConnected = true;
    host.setAttribute('data-switch-pack', '');
    await host.connectedCallback();
    if (host.selectedPackage) {
      assert.deepEqual({...host.selectedPackage.record}, {yj, ...identity, package:box.package});
      for (const value of [box.source, box.version, box.checked]) assert(!JSON.stringify(host).includes(value));
    }
    return {values:codes(host), calls:calls.length};
  }
  assert.deepEqual(await probe(record), {values:[jan], calls:2});
  assert.deepEqual(await probe(record, [2,1]), {values:[jan], calls:3});
  assert.deepEqual(await probe(record, [2,2]), {values:[], calls:2});
  assert.deepEqual(await probe(record, [1,1], true), {values:[jan], calls:4});
  assert.deepEqual(await probe(record, [3]), {values:[], calls:1});
  for (const malformed of [
    {...record, extra:'private'}, {...record, name:'別の製品'}, {...record, seller:'別の販売元'},
    ...[{extra:'private'}, {source:'https://example.invalid/'}, {version:'private'}, {checked:'2026-02-30'},
        {checked:'2026-12-28T10:15:00'}, {jan:Number(jan)}, {jan:'4987080231012'}, {package:'  '},
        {package:'https://example.invalid/'}].map(diff => ({...record,boxes:[{...box,...diff}]}))
  ]) {
    assert.deepEqual((await probe(malformed)).values, []);
  }
}

async function check() {
  await checkPublicBoxes();
  await checkArchivedNotice();
  await checkEnemaTransfer();
  await checkFeaturedNotice();
  // アレンドロン酸錠35mg「サワイ」: reverse source order to separate quantity from JAN order.
  const box20 = '4987080231011', box40 = '4987080231028', box50 = '4987080231035';
  const boxes = [box50, box40, box20];
  const quick = await render('3999018F2141', boxes, 'quick-copy');
  assert.deepEqual(codes(quick, true), [box20]);
  assert.equal(descendants(quick, 'button', true)[0].attrs['aria-label'], records['3999018F2141'].name + ' PTP20錠のJANをコピー');
  const picker = await render('3999018F2141', boxes, 'picker');
  const [select] = descendants(picker, 'select');
  assert.deepEqual(codes(picker), [box20]);
  assert.equal(picker.event, 'dsn-package-change');
  assert.equal(picker.selectedPackage.record.package, 'PTP20錠');
  assert.deepEqual(descendants(select, 'option').map(el => el.value), boxes);
  select.value = box50;
  select.change();
  assert.equal(picker.selectedPackage.record.package, 'PTP50錠');
  assert.equal(picker.selectedPackage.value, box50);
  assert.deepEqual(codes(picker), [box50]);
  assert.equal(descendants(picker, 'button')[0].attrs['aria-label'], records['3999018F2141'].name + ' PTP50錠のJANをコピー');
  assert.deepEqual(codes(await render('3999018F2141', [box20,box20], 'picker')), []);
  assert.equal(descendants(await render('3999018F2141', [box20], 'picker'), 'select').length, 0);
  assert.equal(descendants(quick, 'details').length, 0);
  await preview('3999018F2141', boxes, box20);
  const detail = await render('3999018F2141', boxes, 'detail');
  assert.equal(descendants(detail, 'details').length, 0);
  assert.deepEqual(codes(detail, true), boxes);
  await preview('3999018F2141', [box50], box50);

  // 1mL × 50管 and × 10管; 500g, 100g and 5g × 10本; 5L and 500mL.
  await preview('4419401A3055', ['4987431290032', '4987431290063'], '4987431290063');
  await preview('2646726N1090', ['4582795821504', '4582795821405', '4582795821207'], '4582795821207');
  await preview('2615701Q2372', ['4987286217031', '4987286217024'], '4987286217024');

  // Select by total mass: 50g × 10 is smaller than 25g × 30.
  await preview('2649735Q1020', ['4987081105526', '4987081105557'], '4987081105557');
  // 1L, 16L, 5L, 500mL(減容). The container annotation does not change its volume.
  await preview('2615703X1272', ['4987211130503', '4987211130572', '4987211130589', '4987211130619'],
    '4987211130619');

  // The same 100 tablets in different presentations keep their input order.
  await preview('8119001F1032', ['4987081514052', '4987081514014'], '4987081514052');
  // Grams and sachets cannot be ranked from these labels alone.
  await preview('5200041D1028', ['4987138812810', '4987138812834'], '4987138812810');
}

check().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True,
                                text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
