#!/usr/bin/env node
// From drugs-data, serve this checkout locally and reuse Web's Playwright / axe-core.
// NODE_PATH=../web/node_modules node scripts/test_otc_browser.cjs http://127.0.0.1:8785/otc/
// Optional OTC_SCREEN_DIR is outside both repositories. The tests never follow outbound links.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const {createHash} = require('node:crypto');
const path = require('node:path');
const { chromium, webkit } = require('playwright');
const url = new URL(process.argv[2]);
assert.match(url.href, /^http:\/\/127\.0\.0\.1:\d+\/otc\/$/, 'Local preview only');
const destination = process.env.OTC_SCREEN_DIR;
if (destination) fs.mkdirSync(destination, { recursive: true });

const root = path.resolve(__dirname, '..');
const data = JSON.parse(fs.readFileSync(path.join(root, 'otc/list.json'), 'utf8'));
// Join independently of the client, with the standard CSV reader (quoted newlines included).
const csv = JSON.parse(execFileSync('python3', ['-B', '-c', `
import csv,json
with open('drugs_app_ready.csv', encoding='utf-8-sig', newline='') as source:
    print(json.dumps([[r['YJコード'], r['供給状況'], r['代替候補'].split('出荷量状況:')[-1].strip()] for r in csv.DictReader(source)], ensure_ascii=False))
`], { cwd: root, encoding: 'utf8', maxBuffer: 4 * 1024 * 1024 }));
const listed = new Set(data.rows.map(row => row[1]));
const supply = new Map(csv);
const volume = new Map(csv.map(([key,status,detail]) => [key, status==="①通常出荷" ? ({"B．出荷量減少":"出荷量減少", "C．出荷停止":"出荷量:停止"}[detail] || "") : ""]));
const matching = [...listed].filter(key => supply.has(key)).length;
const missing = listed.size - matching;
assert.equal(data.rows.length, listed.size);
assert.equal(listed.size, 1042);
assert.equal(new Set(data.rows.map(row => row[0])).size, 705);
assert.equal(supply.size, csv.length);
const unmatched = data.rows.find(row => !supply.has(row[1]) && !row[5].includes('統一名'))[1];
const loxo = '1149019F1560', allegra = '4490023F1024';
const common = data.rows.find(r => !supply.has(r[1]) && r[0] === r[1] &&
  data.rows.some(other => other[0] === r[0] && supply.has(other[1])))[1];
const byName = prefix => data.rows.filter(row => row[2].normalize('NFKC').startsWith(prefix)).map(row => row[1]);
const byCode = code => data.rows.filter(row => row[0] === code).map(row => row[1]);
const cases = [
  ['ロキソニン ６０ｍｇ', [loxo]], ['あれぐら 60mg', [allegra]],
  ['ヒルドイド', byName('ヒルドイド')], ['マグミット 330mg', ['2344009F2031']],
  ['カルボシステイン 500mg', data.rows.filter(r => r[3].normalize('NFKC') === 'L-カルボシステイン' &&
    r[4].normalize('NFKC') === '500mg1錠').map(r => r[1])],
  ['カルボシステイン錠500mg', byName('カルボシステイン錠500mg')],
  ['カルボシステイン　５００ｍｇ 沢井製薬', ['2233002F2103']],
  ['リンデロン-V軟膏', ['2646701M2156']], ['リンデロンＶ軟膏', ['2646701M2156']],
  ['フェキソフェナジン塩酸塩 サノフィ 60mg', [allegra]],
  ['２２３３００２ｆ２１０３', ['2233002F2103']], ['2233002F2014', byCode('2233002F2014')],
  ['4987081105427', [loxo]], [unmatched, [unmatched]]
];
const external = 'https://www.mhlw.go.jp/';
const cards = '#results .item[data-yj]';
const clean = text => text.normalize('NFKC').replace(/[\s,]/g, '');
async function snapshot(page, label) {
  const { width } = page.viewportSize();
  await page.evaluate(() => document.fonts.ready);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(overflow <= 1, width + 'px ' + label + ': horizontal overflow ' + overflow);
  if (destination) await page.screenshot({ path: path.join(destination, label + '-' + width + '.png') });
}

async function accessibility(page, context) {
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  const errors = await page.evaluate(async () => {
    const result = await axe.run(document, { runOnly: {
      type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
    } });
    return result.violations.map(rule => [rule.id, rule.nodes.slice(0, 3).map(n => [n.target, n.failureSummary])]);
  });
  assert.deepEqual(errors, [], context);
}

async function inBrowser(browser, width, run, { mode = 'light', clock, intercept } = {}) {
  const mobile = width < 768;
  const ctx = await browser.newContext({
    viewport: { width, height: width === 320 ? 568 : mobile ? 844 : 900 },
    isMobile: mobile, hasTouch: mobile, locale: 'ja-JP', timezoneId: 'Asia/Tokyo',
    colorScheme: mode, reducedMotion: 'reduce', serviceWorkers: 'block'
  });
  const failures = [];
  try {
    await ctx.route('**/*', async route => {
      const req = route.request(), target = new URL(req.url());
      if (target.origin !== url.origin || req.method() !== 'GET') {
        failures.push([req.method(), target.origin]);
        return route.abort();
      }
      if (intercept && await intercept(route, target.pathname)) return;
      return route.continue();
    });
    await ctx.routeWebSocket(/.*/, socket => { failures.push('socket'); socket.close(); });
    const page = await ctx.newPage();
    page.on('pageerror', err => failures.push(err.message));
    page.setDefaultTimeout(9000);
    if (clock) await page.clock.setFixedTime(new Date(clock));
    await run(page, selector => mobile ? page.tap(selector) : page.click(selector));
    assert.deepEqual(failures, []);
  } finally { await ctx.close(); }
}

async function waitForResults(page, query, expected) {
  await page.waitForFunction(({ selector, ids }) => {
    const actual = [...document.querySelectorAll(selector)].map(el => el.dataset.yj).sort();
    return JSON.stringify(actual) === JSON.stringify(ids);
  }, { selector: cards, ids: [...expected].sort() }).catch(async err => {
    const got = await page.locator(cards).evaluateAll(nodes => nodes.slice(0, 14).map(n => n.dataset.yj));
    throw new Error(query + ': expected ' + expected + ', got ' + got, { cause: err });
  });
}

async function entireList(page) {
  // Only one desktop pass expands all batches. Compare every official field, including
  // the price used for billing (some Excel cells are not exactly three times the quarter).
  const rows = await page.evaluate(({ cards, total }) => {
    const more = document.querySelector('#more'), results = document.querySelector('#results');
    while (!more.hidden && results.children.length < total) {
      const count = results.children.length;
      more.click();
      if (results.children.length <= count) throw new Error('No additional rows');
    }
    return [...document.querySelectorAll(cards)].map(card => {
      const value = selector => card.querySelector(selector).textContent.normalize('NFKC').trim();
      return {
        key: card.dataset.yj, name: value('h3'), maker: value('.maker'), ingredient: value('.ingredient'),
        codes: [...card.querySelectorAll('.codes bdi')].map(n => n.textContent),
        prices: [...card.querySelectorAll('dd')].map(n => Number(n.textContent.replace('円', ''))),
        availability: value('.availability'),
        volume: card.querySelector('.volume') ? value('.volume') : '',
        url: card.querySelector('.availability a')?.getAttribute('href') ?? null
      };
    });
  }, { cards, total: listed.size });
  assert.equal(rows.length, listed.size);
  assert.deepEqual(new Set(rows.map(r => r.key)), listed);
  const original = new Map(data.rows.map(r => [r[1], r]));
  for (const row of rows) {
    const [code, yj, name, ingredient, unit, maker, ...prices] = original.get(row.key);
    assert.equal(row.name, name.normalize('NFKC').trim(), yj);
    assert.deepEqual(row.codes, [yj, code], yj);
    assert.ok(row.maker.includes(unit.normalize('NFKC').trim()), yj);
    assert.ok(row.maker.includes(maker.normalize('NFKC').trim()), yj);
    assert.ok(row.ingredient.includes(ingredient.normalize('NFKC').trim()), yj);
    assert.deepEqual(row.prices, prices.map(Number), yj);
    if (supply.has(yj)) {
      assert.ok(row.availability.includes(supply.get(yj).replace(/^[①-⑤]/, '').normalize('NFKC')), yj);
      assert.equal(row.url, '../#q=' + yj, yj);
      assert.equal(row.volume, volume.get(yj), yj);
    } else {
      assert.equal(row.availability, '供給データとの照合なし', yj);
      assert.equal(row.url, null);
    }
  }
  console.log('All', rows.length, 'rendered rows verified: identifiers, labels, prices, supply and links');
}

async function mainJourney(page, use) {
  const text = async selector => clean(await page.locator(selector).innerText());
  const input = page.locator('#q'), results = page.locator(cards);
  const response = await page.goto(url.href);
  assert.equal(response.status(), 200);
  await results.first().waitFor();
  await page.waitForFunction(n => document.querySelector('#supplyCount').innerText.replace(/,/g, '').includes(n), String(matching));
  assert.ok((await text('#count')).includes(String(listed.size)));
  assert.ok((await text('#supplyCount')).includes(String(missing)));
  const initial = await results.count();
  assert.ok(initial > 0 && initial < listed.size);
  await snapshot(page, 'top');
  const hrefs = await page.locator('a[href]').evaluateAll(as => as.map(a => a.href));
  for (const name of ['content/001754379.xlsx','content/001786651.xlsx','iryouhoken_otc/',
    'stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html']) assert.ok(hrefs.includes(external + name), name);
  assert.ok(!hrefs.some(ref => ref.includes('001754384')));
  assert.equal(await page.locator('#conditions li').count(), 9);
  assert.equal(await page.locator('#source').getAttribute('href'), data.source);
  assert.ok(hrefs.includes(external + 'content/001754397.xlsx'));
  assert.ok(hrefs.includes(external + 'content/001786648.pdf#page=5'));
  assert.ok((await page.locator('#record').textContent()).includes(data.sha256));
  const conditions = await page.locator('#conditions').textContent();
  assert.doesNotMatch(conditions, /花粉症|4770002|J301/);
  if (page.viewportSize().width >= 768) await accessibility(page, 'OTC intake');
  await use('#conditions summary');
  assert.ok(await page.locator('#conditions li').last().isVisible());
  await snapshot(page, 'conditions');
  await use('#conditions summary');
  await use('#more');
  assert.ok(await results.count() > initial);
  if (page.viewportSize().width >= 768) await entireList(page);
  for (const [query, ids] of cases) {
    assert.ok(ids.length > 0);
    await input.fill(query);
    await waitForResults(page, query, ids);
    if (ids[0] === unmatched) {
      const contents = await results.first().innerText();
      assert.match(contents, /供給データとの照合なし/);
      assert.doesNotMatch(contents, /通常出荷|限定出荷|供給停止/);
      await snapshot(page, 'unmatched');
    }
    if (query.includes('ヒルドイド')) await snapshot(page, 'multiple');
    if (query.includes('沢井製薬')) {
      const availability = await text(cards + ' .availability');
      if (volume.get(ids[0])) assert.ok(availability.includes(volume.get(ids[0])));
      await snapshot(page, 'volume');
      await use('.return');
      assert.equal(await input.inputValue(), query);
      assert.equal(new URL(page.url()).hash, '');
      await waitForResults(page, 'retain query', ids);
    }
  }
  await input.fill('リンデロン-VG軟膏');
  await waitForResults(page, 'not listed', []);
  const none = await text('#notice');
  assert.match(none, /該当|見つか|一致|ありません/);
  assert.doesNotMatch(none, /対象外です|対象外と確定|負担はありませんと判定/);
  await snapshot(page, 'not-listed');
  for (const [invalid, warning] of [['4987081105428', /13桁/], ['(01)04987081105427', /GS1/]]) {
    await input.fill(invalid);
    await page.waitForFunction(pattern => new RegExp(pattern).test(document.querySelector('#notice').innerText), warning.source);
    assert.equal(await results.count(), 0);
    assert.equal(await text('#count'), '');
  }
  await use('#clear');
  assert.equal(await input.inputValue(), '');
  await results.first().waitFor();
  // A code shared with other products may still refer to exactly one YJ in a deep link.
  await page.goto(url.href + '#yj=' + common);
  await waitForResults(page, 'exact YJ with shared price code', [common]);
  assert.match(await results.first().innerText(), /供給データとの照合なし/);
  await page.goto(url.href + '#yj=' + allegra);
  await waitForResults(page, 'direct YJ', [allegra]);
  const card = results.first();
  const prices = card.locator('.prices');
  assert.equal(await prices.getAttribute('open'), null);
  await use('.prices summary');
  const priceText = clean(await prices.innerText());
  for (const price of ['20.9', '5.23', '15.67']) assert.ok(priceText.includes(price), priceText);
  assert.match(priceText, /1錠/);
  assert.match(priceText, /2026/);
  assert.match(priceText, /支払額|請求額/);
  const values = (await prices.locator('dd').allTextContents()).map(t => Number(clean(t).replace('円','')));
  assert.deepEqual(values, data.rows.find(row => row[1] === allegra).slice(6).map(Number));
  await prices.evaluate(el => el.scrollIntoView({block:'center'}));
  await snapshot(page, 'prices');
  await input.dispatchEvent('compositionstart');
  await input.fill('ロキソニン60mg');
  assert.deepEqual(await results.evaluateAll(nodes => nodes.map(n => n.dataset.yj)), [allegra]);
  await input.dispatchEvent('compositionend');
  await waitForResults(page, 'composition committed', [loxo]);
  console.log(page.viewportSize().width, 'OK', cases.length, 'queries, deep link, source links, prices');
}

async function edgeCases(browser) {
  for (const [clock, before] of [
    ['2027-02-28T23:59:59+09:00', true], ['2027-03-01T00:00:00+09:00', false]
  ]) {
    await inBrowser(browser, 390, async page => {
      await page.goto(url.href);
      await page.locator(cards).first().waitFor();
      const period = clean(await page.locator('#period').innerText());
      if (before) assert.match(period, /開始予定/);
      else {
        assert.doesNotMatch(period, /現在.*(?:ありません|かかりません)|開始前/);
        assert.match(period, /確認/);
      }
      if (!before) await snapshot(page, 'after-start');
    }, { clock });
  }

  // Never alter a source file to test failures. Each case gets a fresh context.
  const corrupt = structuredClone(data);
  corrupt.rows[0][6] = '12345.67';
  for (const [kind, response] of [
    ['changed headers', { json: { ...data, columns: [...data.columns].reverse() } }],
    ['missing', { status: 503 }], ['malformed', { body: '{', contentType: 'application/json' }],
    ['changed amount', { json: corrupt }], ['truncated', { json: { ...data, rows: data.rows.slice(1) } }]
  ]) {
    await inBrowser(browser, 390, async page => {
      await page.goto(url.href);
      await page.locator('#retry').waitFor();
      assert.match(await page.locator('#status, #notice').allInnerTexts().then(a => a.join(' ')),
        /取得でき|読み込め|確認でき|失敗|不正/);
      assert.equal(await page.locator(cards).count(), 0, kind);
      assert.doesNotMatch(await page.locator('#count').innerText(), /^0(?:件|品目)/);
      assert.ok(await page.locator('#source').isVisible());
      if (kind === 'changed amount') await snapshot(page, 'unavailable');
    }, { intercept: async (route, pathname) => {
      if (pathname !== '/otc/list.json') return false;
      await route.fulfill(response);
      return true;
    } });
  }

  await inBrowser(browser, 390, async page => {
    await page.goto(url.href + '#yj=' + loxo);
    await waitForResults(page, 'no supply CSV', [loxo]);
    await page.waitForFunction(() => /取得でき|読[みめ]|失敗|未確認|確認でき/.test(document.querySelector('#supplyCount').innerText));
    assert.doesNotMatch(await page.locator(cards).first().innerText(), /通常出荷|限定出荷|供給停止/);
    await snapshot(page, 'no-supply');
  }, { intercept: async (route, pathname) => {
    if (pathname !== '/drugs_app_ready.csv') return false;
    await route.fulfill({ status: 503 });
    return true;
  } });
  // Recompute the file fingerprint for a malformed test CSV. File integrity alone
  // must not turn a missing or duplicate source into a negative match.
  const raw = fs.readFileSync(path.join(root, 'drugs_app_ready.csv'), 'utf8');
  const first = csv[0][0], second = csv[1][0];
  for (const [label, body] of [
    ['duplicate key', raw.replace(first,second)],
    ['unknown status', raw.replace('①通常出荷','未定義')],
    ['truncated supply',raw.split('\n').slice(0,6).join('\n')]
  ]) {
    assert.notEqual(body, raw);
    await inBrowser(browser, 390, async page => {
      await page.goto(url.href+'#yj='+allegra);
      await waitForResults(page,label,[allegra]);
      await page.locator('#retry').waitFor();
      assert.match(await page.locator(cards+' .availability').innerText(), /確認できません/);
      assert.equal(await page.locator(cards+' .availability a').count(),0);
    }, {intercept: async (route, pathname) => {
      if (pathname === '/drugs_app_ready.csv') await route.fulfill({body});
      else if (pathname === '/public-data-manifest.json') {
        const manifest=await (await route.fetch()).json();
        manifest.files['drugs_app_ready.csv']={sha256:createHash('sha256').update(body).digest('hex'),bytes:Buffer.byteLength(body)};
        await route.fulfill({json:manifest});
      } else return false;
      return true;
    }});
  }
  console.log('OK: JST boundary, unavailable / modified list, unavailable / malformed supply CSV');
}

async function main() {
  console.log('Independent YJ overlap:', { listed: listed.size, supply: supply.size, matching, missing });
  for (const [engine, width] of [[chromium, 1366], [webkit, 390]]) {
    const browser = await engine.launch();
    try {
      await inBrowser(browser, width, mainJourney);
      if (engine === chromium) {
        await inBrowser(browser, 320, async (page, use) => {
          await page.goto(url.href);
          await page.locator(cards).first().waitFor();
          await snapshot(page, 'dark');
          await use('.prices summary >> nth=0');
          await snapshot(page, 'dark-prices');
          await accessibility(page, 'dark 320');
        }, { mode: 'dark' });
        await edgeCases(browser);
      }
    } finally { await browser.close(); }
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
