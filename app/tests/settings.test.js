import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as settings from "../web/js/model/settings.js";
import { T } from "../web/js/text.js";
import { pct } from "../web/js/format.js";

const { build, endpoints, shareRows, trendRows, feeForm, shareForm, trendForm, rate } = settings;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const copy = (name) => structuredClone(fixture(name));
const vmOf = (f) => build(f, { today: f.today });
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();
const S = T.settings;

function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined|Infinity/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) if (k !== "data") scan(v, `${where}.${k}`);
  } else {
    assert.ok(typeof value === "boolean" || value === null, `${where} is ${value}`);
  }
}

function strings(value, out = []) {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => strings(v, out));
  else if (value !== null && typeof value === "object") Object.entries(value).forEach(([k, v]) => k !== "data" && strings(v, out));
  return out;
}

const entry = (rules, share, trend) => [...rules.combos, ...rules.explored].find((e) => e.share === share && e.trend === trend);

test("the page reads the rules, the book, the last run's status and the ledger (for the safe send of a change)", () => {
  assert.deepEqual(endpoints, ["/api/rules", "/api/book", "/api/status", "/api/events"]);
});

test("six share options, the explored three labelled, numbers from the rules data", () => {
  for (const trend of [false, true]) {
    const f = copy("week");
    f["/api/book"].settings.trend_rule = trend;
    const vm = vmOf(f);
    const rules = f["/api/rules"];
    assert.equal(vm.shares.under, S.under(trend ? S.trendWord.on : S.trendWord.off));
    assert.deepEqual(vm.shares.rows.map((r) => r.share), ["0%", "20%", "40%", "60%", "80%", "100%"]);
    assert.deepEqual(vm.shares.rows.map((r) => r.value), [0, 0.2, 0.4, 0.6, 0.8, 1]);
    for (const r of vm.shares.rows) {
      const e = entry(rules, r.value, trend);
      assert.equal(r.cagr, pct(e.cagr, 1), `${r.share} ${trend}`);
      assert.equal(r.mdd, pct(e.mdd, 1), `${r.share} ${trend}`);
      assert.equal(r.explored, e.kind === "explored");
      assert.deepEqual(r.marks.includes(S.explored), e.kind === "explored");
    }
    assert.deepEqual(vm.shares.rows.map((r) => r.explored), [false, false, false, true, true, true]);
    // a registered combination has no range
    assert.deepEqual(vm.shares.rows.slice(0, 3).map((r) => [r.cagrRange, r.mddRange]), [["", ""], ["", ""], ["", ""]]);
    assert.deepEqual(vm.shares.core, { share: "0050", cagr: pct(rules.core.cagr, 1), mdd: pct(rules.core.mdd, 1) });
  }
  // the literal figures of the week fixture, trend off
  const r60 = vmOf(fixture("week")).shares.rows[3];
  assert.deepEqual([r60.cagr, r60.cagrRange, r60.mdd, r60.mddRange], ["17.0%", "15.0% 到\u00a019.2%", "−55.7%", "−55.9% 到\u00a0−54.2%"]);
});

test("mdd_low is the deeper end of the range", () => {
  const f = copy("week");
  const e = f["/api/rules"].explored.find((x) => x.share === 0.8 && x.trend === false);
  e.mdd_low = -0.61;
  e.mdd_high = -0.42;
  e.cagr_low = 0.11;
  e.cagr_high = 0.29;
  const r = vmOf(f).shares.rows.find((x) => x.value === 0.8);
  assert.equal(r.mddRange, "−61.0% 到\u00a0−42.0%");
  assert.equal(r.cagrRange, "11.0% 到\u00a029.0%");
  // a range never sets a minus, a dash and a minus side by side
  assert.doesNotMatch(r.mddRange, /–/);
  // the heads say which end is which: the deeper drawdown first, as the range is written
  assert.match(S.head.mddRange, /較深.*較淺/);
  assert.match(S.head.cagrRange, /較低.*較高/);
});

test("the share in force is marked and has no change action; a share the data has no entry for is its own row", () => {
  const vm = vmOf(fixture("week"));
  assert.deepEqual(vm.shares.rows.map((r) => r.current), [false, true, false, false, false, false]);
  assert.deepEqual(vm.shares.rows[1].marks, [S.current]);
  const f = copy("week");
  f["/api/book"].settings.stock_share = 0.3;
  const rows = vmOf(f).shares.rows;
  assert.deepEqual(rows.map((r) => r.share), ["0%", "20%", "30%", "40%", "60%", "80%", "100%"]);
  const odd = rows[2];
  assert.deepEqual([odd.cagr, odd.mdd, odd.cagrRange, odd.mddRange, odd.current, odd.explored], ["—", "—", "", "", true, false]);
  assert.deepEqual(odd.marks, [S.current]);
  // an explored share in force carries both marks
  f["/api/book"].settings.stock_share = 0.6;
  assert.deepEqual(vmOf(f).shares.rows.find((r) => r.value === 0.6).marks, [S.explored, S.current]);
});

test("the trend rule: on and off with their figures and the one in force marked (its level and trade are on the Help page)", () => {
  for (const on of [false, true]) {
    const f = copy("week");
    f["/api/book"].settings.trend_rule = on;
    const vm = vmOf(f);
    const t = f["/api/rules"].trend;
    assert.deepEqual(vm.trend.rows.map((r) => [r.on, r.label, r.cagr, r.mdd, r.switches, r.current]), [
      [true, S.trendWord.on, pct(t.on.cagr, 1), pct(t.on.mdd, 1), "24", on],
      [false, S.trendWord.off, pct(t.off.cagr, 1), pct(t.off.mdd, 1), "0", !on],
    ]);
    assert.equal(vm.trend.level, "參考");
    assert.deepEqual(Object.keys(vm.trend), ["rows", "level"]);
  }
  assert.deepEqual(trendRows(null, false).map((r) => [r.cagr, r.mdd, r.switches]), [["—", "—", "—"], ["—", "—", "—"]]);
});

test("the main combination lists its two thresholds as reached or not, and nothing else", () => {
  const f = fixture("week");
  const vm = vmOf(f);
  const combos = f["/api/rules"].combos;
  assert.equal(vm.combos.rows.length, 6);
  vm.combos.rows.forEach((r, i) => {
    const c = combos[i];
    assert.deepEqual([r.share, r.trend, r.cagr, r.mdd, r.ddRatio, r.beats],
      [pct(c.share), c.trend ? S.trendWord.on : S.trendWord.off, pct(c.cagr, 1), pct(c.mdd, 1), pct(c.dd_ratio, 1), c.beats ? "是" : "否"]);
  });
  assert.deepEqual(vm.combos.rows.map((r) => r.main), [false, false, false, true, false, false]);
  assert.deepEqual(vm.combos.rows[3].marks, [S.main]);
  assert.deepEqual(vm.combos.core, { share: "0050", cagr: "13.3%", mdd: "−55.8%" });
  assert.deepEqual(vm.combos.thresholds, [S.threshold(S.thresholdName.return, S.reached.yes), S.threshold(S.thresholdName.drawdown, S.reached.no)]);
  // the two thresholds follow the data; a missing one is a dash
  const g = copy("week");
  g["/api/rules"].main.return_ok = false;
  g["/api/rules"].main.drawdown_ok = null;
  assert.deepEqual(vmOf(g).combos.thresholds, [S.threshold(S.thresholdName.return, S.reached.no), S.threshold(S.thresholdName.drawdown, "—")]);
});

test("main.passed is never shown: the view model does not change with it", () => {
  const a = copy("week");
  const b = copy("week");
  a["/api/rules"].main.passed = true;
  b["/api/rules"].main.passed = false;
  delete a["/api/rules"].main.passed;
  const shown = (vm) => ({ ...vm, data: null });
  assert.deepEqual(shown(vmOf(a)), shown(vmOf(b)));
  const c = copy("week");
  c["/api/rules"].main.passed = true;
  assert.deepEqual(shown(vmOf(c)), shown(vmOf(b)));
  // 通過 appears only as a rule's evidence level, the rule file's own word
  const vm = vmOf(b);
  for (const s of strings(vm)) assert.doesNotMatch(s, /未通過|沒有通過/u, s);
});

test("no screen text names the two sentences or a verdict on the whole method", () => {
  const all = JSON.stringify(T);
  for (const bad of ["回測未通過", "不是投資建議", "未通過", "沒有通過"]) assert.ok(!all.includes(bad), bad);
});

test("the rules' levels, their caveats and the differences from the back-test are not on the page (they are on the Help page)", () => {
  const vm = vmOf(fixture("week"));
  assert.equal(vm.levels, undefined);
  assert.equal(vm.differences, undefined);
  assert.deepEqual(Object.keys(vm).sort(),
    ["combos", "data", "fees", "minOrder", "rulesMissing", "shares", "trend", "update", "version"]);
});

test("the rule file's version and its decision day", () => {
  assert.deepEqual(vmOf(fixture("week")).version, [[S.versionLabel, "2026-11-28-eaf4e83f"], [S.decidedOn, "2026/11/28"]]);
});

test("the fees and the minimum order: the book's values, the rate as a percentage with up to four decimals", () => {
  const vm = vmOf(fixture("week"));
  assert.deepEqual(vm.fees.map((x) => [x.key, x.label, x.value]), [
    ["fee_rate", S.fee.fee_rate, "0.1425%"],
    ["fee_discount", S.fee.fee_discount, "1"],
    ["fee_min", S.fee.fee_min, "20 元"],
    ["tax_stock", S.fee.tax_stock, "0.3%"],
    ["tax_etf", S.fee.tax_etf, "0.1%"],
  ]);
  assert.deepEqual([vm.minOrder.key, vm.minOrder.label, vm.minOrder.value], ["min_order", S.fee.min_order, "1,000 元"]);
  assert.equal(rate(0.001425), "0.1425%");
  assert.equal(rate(0.003), "0.3%");
  assert.equal(rate(0), "0%");
  assert.equal(rate(0.1), "10%");
  assert.equal(rate(0.00085), "0.085%");
  assert.equal(rate(null), "—");
});

test("changing a fee builds one settings event with only that key", () => {
  const f = fixture("week");
  const ctx = { today: f.today };
  const form = feeForm("fee_rate", f, ctx);
  assert.deepEqual(form.initial, { value: "0.1425" });
  assert.deepEqual(form.build({ value: "0.1" }).events, [{ type: "settings", date: "2008-01-02", fee_rate: 0.001 }]);
  assert.deepEqual(form.build({ value: "０．０８５５" }).events, [{ type: "settings", date: "2008-01-02", fee_rate: 0.000855 }]);
  assert.deepEqual(form.build({ value: "" }).errors, { value: T.check.required });
  assert.deepEqual(form.build({ value: "-1" }).errors, { value: T.check.negative });
  assert.deepEqual(feeForm("tax_stock", f, ctx).build({ value: "0.15" }).events, [{ type: "settings", date: "2008-01-02", tax_stock: 0.0015 }]);
  assert.deepEqual(feeForm("tax_etf", f, ctx).build({ value: "0" }).events, [{ type: "settings", date: "2008-01-02", tax_etf: 0 }]);
  assert.deepEqual(feeForm("fee_discount", f, ctx).build({ value: "0.6" }).events, [{ type: "settings", date: "2008-01-02", fee_discount: 0.6 }]);
  assert.deepEqual(feeForm("fee_min", f, ctx).build({ value: "1" }).events, [{ type: "settings", date: "2008-01-02", fee_min: 1 }]);
  assert.deepEqual(feeForm("min_order", f, ctx).build({ value: "2,000" }).events, [{ type: "settings", date: "2008-01-02", min_order: 2000 }]);
  assert.equal(feeForm("min_order", f, ctx).initial.value, "1000");
});

test("the discount must be above 0 and at most 1; its label keeps the hint", () => {
  const f = fixture("week");
  const form = feeForm("fee_discount", f, { today: f.today });
  assert.deepEqual(form.build({ value: "6" }).errors, { value: T.check.discount });
  assert.deepEqual(form.build({ value: "0" }).errors, { value: T.check.discount });
  assert.deepEqual(form.build({ value: "1.01" }).errors, { value: T.check.discount });
  assert.equal(form.build({ value: "1" }).events.length, 0);  // unchanged
  assert.equal(form.fields[0].label, "折數（0.6 是六折）");
});

test("a rate is typed and shown with every decimal it needs, never rounded in the prefill", () => {
  const f = copy("week");
  f["/api/book"].settings.fee_rate = 0.00001425;
  f["/api/book"].settings.tax_stock = 0.0000123456;
  const ctx = { today: f.today };
  assert.equal(rate(0.00001425), "0.001425%");
  assert.equal(rate(0.0000123456), "0.001235%");     // beyond six decimals of a percent: six
  const form = feeForm("fee_rate", f, ctx);
  assert.deepEqual(form.initial, { value: "0.001425" });
  // opened and sent unchanged: nothing is sent
  assert.deepEqual(form.build({ value: "0.001425" }).events, []);
  assert.deepEqual(form.build({ value: " 0.001425 " }).events, []);
  // a prefill that had to stop at six decimals, sent unchanged, sends nothing either
  assert.deepEqual(feeForm("tax_stock", f, ctx).build({ value: "0.001235" }).events, []);
  assert.equal(vmOf(f).fees[0].value, "0.001425%");
});

test("a fee is recorded in two steps: the change as data, then 確定修改", () => {
  const f = fixture("week");
  const form = feeForm("fee_rate", f, { today: f.today });
  const typed = { value: "0.0855" };
  // the first press shows before and after and records nothing
  const first = form.step(typed, null);
  assert.deepEqual(first, { kind: "review", line: S.feeChange(S.fee.fee_rate, "0.1425%", "0.0855%"), key: "0.0855", submit: S.confirmEdit });
  // the second press with the same text records
  assert.deepEqual(form.step(typed, first.key), { kind: "send", events: [{ type: "settings", date: "2008-01-02", fee_rate: 0.000855 }] });
  // a change of the field after the review goes back to step one
  assert.equal(form.step({ value: "0.08" }, first.key).kind, "review");
  // a mistaken unit is seen in the line: 0.001425 typed into a percent field
  assert.equal(form.step({ value: "0.001425" }, null).line, S.feeChange(S.fee.fee_rate, "0.1425%", "0.001425%"));
  // a marked field and an unchanged one
  assert.deepEqual(form.step({ value: "x" }, null), { kind: "errors", errors: { value: T.check.required } });
  assert.deepEqual(form.step({ value: "0.1425" }, null), { kind: "close" });
  const money_ = feeForm("min_order", f, { today: f.today });
  assert.equal(money_.step({ value: "2000" }, null).line, S.feeChange(S.fee.min_order, "1,000 元", "2,000 元"));
  assert.equal(feeForm("fee_discount", f, { today: f.today }).step({ value: "0.6" }, null).line, S.feeChange(S.fee.fee_discount, "1", "0.6"));
});

test("changing the share or the trend rule: one settings event with only that key, after the confirmation", () => {
  const f = fixture("week");
  const ctx = { today: f.today };
  const share = shareForm(0.4, ctx);
  assert.deepEqual(share.facts, [["", T.settingsConfirm]]);
  assert.deepEqual(share.fields, []);
  assert.equal(share.title, S.shareTitle("40%"));
  assert.deepEqual(share.build({}).events, [{ type: "settings", date: "2008-01-02", stock_share: 0.4 }]);
  const trend = trendForm(true, ctx);
  assert.equal(trend.title, S.trendTitle(S.trendWord.on));
  assert.deepEqual(trend.build({}).events, [{ type: "settings", date: "2008-01-02", trend_rule: true }]);
  assert.deepEqual(trendForm(false, ctx).build({}).events, [{ type: "settings", date: "2008-01-02", trend_rule: false }]);
});

test("the last update: when, each market's result, how far each market's data reaches", () => {
  assert.deepEqual(vmOf(fixture("week")).update, [
    [S.ranAt, "1/2 07:30"],
    [S.marketUpdate("上市"), S.result.ok], [S.marketUpdate("上櫃"), S.result.ok],
    [S.through("上市"), "1/1"], [S.through("上櫃"), "1/1"],
  ]);
  assert.deepEqual(vmOf(fixture("trouble")).update, [
    [S.ranAt, "12/6 21:30"],
    [S.marketUpdate("上市"), S.result.failed], [S.marketUpdate("上櫃"), S.result.ok],
    [S.through("上市"), "12/6"], [S.through("上櫃"), "12/6"],
  ]);
  assert.deepEqual(vmOf(fixture("nodownload")).update, [
    [S.ranAt, "12/24 20:00"],
    [S.marketUpdate("上市"), S.result.failed], [S.marketUpdate("上櫃"), S.result.failed],
    [S.through("上市"), "—"], [S.through("上櫃"), "—"],
  ]);
  // a run without an update, and no run at all
  const f = copy("week");
  f["/api/status"].update = null;
  assert.deepEqual(vmOf(f).update.slice(1, 3), [[S.marketUpdate("上市"), "—"], [S.marketUpdate("上櫃"), "—"]]);
  assert.ok(vmOf(fixture("nodata")).update.every(([, v]) => v === "—"));
});

test("no rules data: dashes for the figures, the fees still shown", () => {
  const f = copy("week");
  f["/api/rules"] = null;
  f.problems["/api/rules"] = ["rules/rules.json: missing key"];
  const vm = vmOf(f);
  assert.equal(vm.rulesMissing, true);
  assert.deepEqual(vm.shares.rows.map((r) => [r.share, r.cagr, r.mdd, r.explored]), [
    ["0%", "—", "—", false], ["20%", "—", "—", false], ["40%", "—", "—", false],
    ["60%", "—", "—", false], ["80%", "—", "—", false], ["100%", "—", "—", false],
  ]);
  assert.deepEqual(vm.shares.core, { share: "0050", cagr: "—", mdd: "—" });
  assert.deepEqual(vm.combos.rows, []);
  assert.deepEqual(vm.combos.thresholds, []);
  assert.deepEqual(vm.version, [[S.versionLabel, "—"], [S.decidedOn, "—"]]);
  assert.equal(vm.trend.level, "—");
  assert.equal(vm.fees[0].value, "0.1425%");
});

test("no book: the fees are dashes and nothing is marked in force", () => {
  const f = copy("week");
  f["/api/book"] = null;
  const vm = vmOf(f);
  assert.ok(vm.fees.every((x) => x.value === "—"));
  assert.ok(vm.shares.rows.every((r) => !r.current));
  assert.ok(vm.trend.rows.every((r) => !r.current));
});

test("shareRows is the one source of the share options (the setup page uses it too)", () => {
  const rules = fixture("week")["/api/rules"];
  const off = shareRows(rules, false, null);
  const on = shareRows(rules, true, null);
  assert.equal(off.rows[1].cagr, pct(entry(rules, 0.2, false).cagr, 1));
  assert.equal(on.rows[1].cagr, pct(entry(rules, 0.2, true).cagr, 1));
  assert.ok(off.rows.every((r) => !r.current));
});

for (const name of SCENARIOS) {
  test(`${name}: no model text is NaN or null`, () => {
    scan(vmOf(fixture(name)));
  });
}

test("the view model has no schedule rows: they come only from a schedule reply (model/schedule.js), none for null", async () => {
  const { rows } = await import("../web/js/model/schedule.js");
  assert.equal(rows(null), null);
  for (const name of SCENARIOS) {
    const vm = vmOf(copy(name));
    assert.equal(vm.schedule, undefined, name);
    const texts = strings(vm);
    for (const word of [T.schedule.auto, T.schedule.evening, T.schedule.morning]) assert.ok(!texts.includes(word), `${name} ${word}`);
    assert.deepEqual(vm.update.map(([label]) => label).length, 5, name);
  }
});
