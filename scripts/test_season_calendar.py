"""Run date-boundary checks against the same seasonal entry point as the published pages."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SeasonCalendarTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required to run seasons.js")
    def test_seasons_follow_jst_midnight_and_query_overrides(self):
        script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");

function page(time, search = "", pathname = "/") {
  let now = Date.parse(time), timer, delay;
  const classes = new Set(), events = {};
  const on = (name, handler) => { events[name] = handler; };
  const document = {
    currentScript: {src: "https://example.test/seasons.js"},
    documentElement: {
      dataset: {},
      classList: {toggle(name, enabled) { if (enabled) classes.add(name); else classes.delete(name); }}
    },
    head: {append() {}},
    createElement: () => ({setAttribute() {}, addEventListener() {}}),
    addEventListener: on,
    hidden: false
  };
  vm.runInNewContext(source, {
    document, window: {addEventListener: on}, URL, URLSearchParams,
    location: {search, pathname, hostname: "example.test"},
    Date: class extends Date {static now() { return now; }},
    setTimeout(callback, ms) { timer = callback; delay = ms; return 1; }, clearTimeout() {}
  });
  return {
    active: () => [...classes],
    mascot: () => document.documentElement.dataset.konpasu,
    midnight() { now += delay; timer(); },
    revisit(time, event) { now = Date.parse(time); events[event](); }
  };
}

for (const [when, search, active] of [
  ["2026-09-30T14:59:59Z", "", []],
  ["2026-09-30T15:00:00Z", "", ["season-halloween"]],
  ["2026-10-31T15:00:00Z", "", ["season-autumn"]],
  ["2026-11-30T15:00:00Z", "", ["season-winter"]],
  ["2027-01-15T00:00:00Z", "", ["season-winter"]],
  ["2026-09-25T00:00:00Z", "?season=halloween", ["season-halloween"]],
  ["2026-12-01T00:00:00Z", "?season=off", []],
  ["2026-10-15T00:00:00Z", "?q=%E8%96%AC", ["season-halloween"]]
]) assert.deepEqual(page(when, search).active(), active, when + search);
const open = page("2026-10-31T14:59:59Z");
open.midnight();
assert.deepEqual(open.active(), ["season-autumn"]);
open.revisit("2026-10-31T14:59:59Z", "pageshow");
assert.deepEqual(open.active(), ["season-halloween"]);
open.revisit("2026-12-01T00:00:01Z", "visibilitychange");
assert.deepEqual(open.active(), ["season-winter"]);

const before = "2026-12-31T14:59:59Z", after = "2026-12-31T15:00:00Z";
const home = page("2026-12-27T14:59:59Z");
assert.equal(home.mascot(), undefined);
home.midnight();
assert.equal(home.mascot(), "bow");
home.revisit(before, "pageshow");
assert.equal(home.mascot(), "bow");
home.midnight();
assert.equal(home.mascot(), "guide");
assert.equal(page(after, "", "/index.html").mascot(), "guide");
for (const event of ["visibilitychange", "pageshow", "online"]) {
  const suspended = page(before);
  suspended.revisit(after, event);
  assert.equal(suspended.mascot(), "guide");
}
assert.equal(page(before, "?season=off").mascot(), undefined);
assert.equal(page(before, "?season=autumn").mascot(), undefined);
assert.equal(page(before, "", "/about.html").mascot(), undefined);
assert.equal(page("2027-12-30T09:00:00Z").mascot(), "guide");
"""
        subprocess.run(["node", "-e", script, str(ROOT / "seasons.js")], check=True)
