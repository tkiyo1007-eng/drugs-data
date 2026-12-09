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
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.open = false; }
  setAttribute(name, value) { this.attrs[name] = value; }
  hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
  addEventListener() {}
  append(...children) {
    this.children.push(...children.flatMap(child => child.tag === 'fragment' ? child.children : [child]));
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
}

function descendants(node, tag, skipClosed = false) {
  if (skipClosed && node.tag === 'details' && !node.open) return [];
  return node.children.flatMap(child => (child.tag === tag ? [child] : []).concat(descendants(child, tag, skipClosed)));
}

async function render(yj, packages, detail = false) {
  const record = records[yj];
  const boxes = packages.map(jan => {
    const box = record.boxes.find(box => box.jan === jan);
    assert.ok(box, 'Missing JAN fixture ' + jan);
    return box;
  });
  let PackageJans;
  vm.runInNewContext(source, {
    URL, HTMLElement: Node,
    document: {
      currentScript: {src: 'https://example.test/package-jans.js'},
      createElement: tag => new Node(tag), createDocumentFragment: () => new Node('fragment')
    },
    customElements: {define(name, ctor) { if (name === 'dsn-package-jans') PackageJans = ctor; }},
    fetch: async url => ({ok: true, json: async () =>
      url.pathname.endsWith('/manifest.json') ? manifest : {[yj]: {...record, boxes}}})
  });
  const component = new PackageJans();
  component.isConnected = true;
  component.dataset = {yj, ...record};
  if (detail) component.setAttribute('data-detail', '');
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

async function check() {
  // アレンドロン酸錠35mg「サワイ」: reverse source order to separate quantity from JAN order.
  const box20 = '4987080231011', box40 = '4987080231028', box50 = '4987080231035';
  const boxes = [box50, box40, box20];
  await preview('3999018F2141', boxes, box20);
  const detail = await render('3999018F2141', boxes, true);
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
