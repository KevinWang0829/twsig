// Every page model on every fixture, read in a later year than the fixture's own (ctx.today = 2009-06-01): no string a
// page shows may read NaN, null, undefined or [object Object], carry a bare ISO date, or give a month/day without the
// year it belongs to (ruling R25). Internal fields that a page never shows are named in INTERNAL.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as today from "../web/js/model/today.js";
import * as holdings from "../web/js/model/holdings.js";
import * as candidates from "../web/js/model/candidates.js";
import * as ideas from "../web/js/model/ideas.js";
import * as scorecard from "../web/js/model/scorecard.js";
import * as settings from "../web/js/model/settings.js";
import * as setup from "../web/js/model/setup.js";
import * as header from "../web/js/model/header.js";
import { axisLabels } from "../web/js/ui/chart.js";

const LATER = "2009-06-01";
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();
const MODELS = { today, holdings, candidates, ideas, scorecard, settings, setup, header };

// Keys whose values are not shown as text: the engine's own rows carried as read (data, item, candidate, action,
// event, lot, idea), the list days a page sends back to the server or compares (takeover, waitingSince,
// listedOn, planDate, listDay), a chart's points and marks (its axis labels are checked below), the engine's problem
// lines, which are shown as written unless the app has its own words for them (English, with their own timestamps),
// and the header's stamp (the run the lines belong to, never shown).
const INTERNAL = new Set(["data", "item", "candidate", "action", "event", "lot", "idea",
  "takeover", "waitingSince", "listedOn", "planDate", "listDay", "points", "marks", "problems", "stamp"]);
// Fields skipped only where they are the engine's row: a lot's `source` is the book's lot as read (the `source` of an
// idea or a purchase is a word the page shows, and is checked).
const INTERNAL_AT = [/\.lots\[\d+\]\.source$/];
// Shown strings that carry an ISO-looking text on purpose: the rule file's version id, and the back-test's start day
// as the state document words it (a fixed definition in text.js; it carries its year).
const ALLOWED = [/^\d{4}-\d{2}-\d{2}-[0-9a-f]{8}$/, /2007-01-02 起全期/];

const BAD = /NaN|null|undefined|\[object Object\]|Infinity/;
const ISO = /\d{4}-\d{2}-\d{2}/;
// a month/day with no year before it (2008/5/13 is fine; 5/13 is not, in 2009)
const MONTH_DAY = /(?<![\d/])\d{1,2}\/\d{1,2}(?![\d/])/;

function scan(value, where, found) {
  if (typeof value === "string") {
    // a zero-width space is a break chance, not a character the reader sees ("2008/\u200b5/13" reads 2008/5/13)
    const rest = ALLOWED.reduce((t, re) => t.replace(re, ""), value.replace(/\u200b/g, ""));
    for (const [name, re] of [["bad word", BAD], ["ISO date", ISO], ["month/day without year", MONTH_DAY]]) {
      if (re.test(name === "bad word" ? value : rest)) found.push(`${where}: ${name}: ${JSON.stringify(value)}`);
    }
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`, found));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) {
      const at = `${where}.${k}`;
      if (!INTERNAL.has(k) && !INTERNAL_AT.some((re) => re.test(at))) scan(v, at, found);
    }
  }
}

function vms(name) {
  const f = fixture(name);
  const out = [];
  for (const [page, m] of Object.entries(MODELS)) out.push([page, m.build(f, { today: LATER, code: null, trend: "" })]);
  const book = f["/api/book"];
  const lots = book && Array.isArray(book.lots) ? book.lots.map((x) => x.code) : [];
  const codes = [...new Set([...lots, ...Object.keys(f.series || {})])].sort();
  for (const code of codes) {
    out.push([`holdings(${code})`, holdings.build(f, { today: LATER, code })]);
    out.push([`detail(${code})`, holdings.detail(code, (f.series || {})[code] || null, f, LATER)]);
  }
  return out;
}

for (const name of SCENARIOS) {
  test(`${name}: read in ${LATER}, every shown string is whole and carries its year`, () => {
    const found = [];
    for (const [page, vm] of vms(name)) scan(vm, `${name}/${page}`, found);
    assert.deepEqual(found, []);
  });
}

// The charts' x-axis labels (the first and the last day under the axis) are text a page shows: what draw() writes
// there is axisLabels(chartVm).
function charts(value, where, out) {
  if (Array.isArray(value)) value.forEach((v, i) => charts(v, `${where}[${i}]`, out));
  else if (value !== null && typeof value === "object") {
    if (Array.isArray(value.points) && value.points.length) {
      const labels = axisLabels(value);
      out.push([`${where}.first`, labels.first], [`${where}.last`, labels.last]);
    }
    for (const [k, v] of Object.entries(value)) if (k !== "data") charts(v, `${where}.${k}`, out);
  }
}

test("the charts' axis dates carry their year in the pages' own form (ruling R25)", () => {
  const found = [];
  let seen = 0;
  for (const name of SCENARIOS) {
    for (const [page, vm] of vms(name)) {
      const labels = [];
      charts(vm, `${name}/${page}`, labels);
      seen += labels.length;
      for (const [where, label] of labels) {
        if (typeof label !== "string" || label === "") found.push(`${where}: no label`);
        scan(label, where, found);
      }
    }
  }
  assert.ok(seen > 0, "some chart was drawn");
  assert.deepEqual(found, []);
});
