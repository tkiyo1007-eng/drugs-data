// Serve this checkout locally. Reuse Playwright and axe-core from the Web test environment:
// NODE_PATH=../web/node_modules node scripts/test_product_contrast.cjs http://127.0.0.1:8968/ chromium
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, webkit } = require('playwright');

const base = new URL(process.argv[2]);
assert(['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname), 'Use a local preview');
const engine = process.argv[3] || 'chromium';
const files = fs.readdirSync(path.join(__dirname, '..', 'products')).filter(name => name.endsWith('.html'));
assert(files.includes('invega.html'), 'Expected generated product pages');

async function checkPage(page, file, appearance) {
  const url = new URL(`products/${file}?season=winter`, base);
  const response = await page.goto(url.href);
  assert(response.ok(), `${file} returned ${response.status()}`);
  await page.waitForFunction(mode => {
    const root = document.documentElement;
    return root.dataset.winterAppearance === mode &&
      getComputedStyle(root).getPropertyValue('--winter-ink').trim() !== '';
  }, appearance);
  // Include links to each distributor that are initially collapsed.
  await page.locator('details').evaluateAll(elements => {
    for (const details of elements) details.open = true;
  });
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  return page.evaluate(async () => {
    const result = await axe.run(document, { runOnly: ['color-contrast'] });
    return result.violations.flatMap(rule => rule.nodes.map(node => node.target.join(' ')));
  });
}

async function main() {
  const browser = await ({ chromium, webkit })[engine].launch();
  const failures = [];
  try {
    for (const width of [390, 1440]) {
      const page = await browser.newPage({
        viewport: { width, height: 900 }, reducedMotion: 'reduce', serviceWorkers: 'block'
      });
      await page.route('**/*', route => new URL(route.request().url()).origin === base.origin
        ? route.continue() : route.abort());
      for (const colorScheme of ['dark', 'light']) {
        await page.emulateMedia({ colorScheme });
        for (const file of files) {
          const targets = await checkPage(page, file, colorScheme);
          if (targets.length) failures.push({ file, width, colorScheme, targets });
        }
        console.log(engine, width, colorScheme, files.length, 'pages checked');
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
  assert.deepEqual(failures, []);
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
