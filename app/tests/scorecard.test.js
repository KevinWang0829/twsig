import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as scorecard from "../web/js/model/scorecard.js";
import * as candidates from "../web/js/model/candidates.js";
import { T } from "../web/js/text.js";

const { build, endpoints, cut, TOP, gapOf, account } = scorecard;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
const vmOf = (name) => {
  const f = fixture(name);
  return build(f, ctxOf(f));
};
const copy = (name) => structuredClone(fixture(name));
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined|Infinity/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) scan(v, `${where}.${k}`);
  } else {
    assert.ok(typeof value === "boolean" || value === null, `${where} is ${value}`);
  }
}

function keys(value, out = new Set()) {
  if (Array.isArray(value)) value.forEach((v) => keys(v, out));
  else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) {
      out.add(k);
      keys(v, out);
    }
  }
  return out;
}

function strings(value, out = []) {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => strings(v, out));
  else if (value !== null && typeof value === "object") Object.values(value).forEach((v) => strings(v, out));
  return out;
}

const saleRow = (r) => [r.code, r.name, r.day, r.close, r.shares, r.fills, r.result, r.stock, r.core, r.higher, r.late];
const buyRow = (r) => [r.code, r.name, r.day, r.source, r.result, r.fill, r.vsOpen, r.stock, r.core, r.beat, r.late];

test("the page reads the scorecard, the view (provisional or not), the anchor, and the day for its stock links", () => {
  assert.deepEqual(endpoints, ["/api/scorecard", "/api/view", "/api/anchor", "/api/day"]);
});

test("week: the account against 0050, with the flows listed", () => {
  const vm = vmOf("week");
  assert.equal(vm.none, "");
  const a = vm.account;
  // the engine's two amounts for the last day, side by side; the one thing made from them is their gap (ruling 16
  // of the design's section 二十一, which amends R24)
  assert.deepEqual([a.day, a.from, a.value, a.benchmark], ["1/1", "自 2007/12/24 起", "1,285,239", "1,291,599"]);
  assert.deepEqual(a.gap, { amount: "−6,360", pct: "−0.49%", side: "behind" });
  assert.equal(a.asOf, "計算至 1/1 的更新");
  assert.equal(a.provisional, "");
  assert.deepEqual(Object.keys(a).sort(), ["asOf", "benchmark", "chart", "day", "flows", "from", "gap", "provisional", "value"]);
  const f = fixture("week")["/api/scorecard"].account;
  assert.deepEqual(a.chart.marks, []);
  assert.deepEqual(a.chart.points, f.dates.map((date, i) => ({ date, price: f.value[i], line: f.benchmark[i] })));
  assert.deepEqual(a.flows, [{ day: "2007/12/27", kind: "存入", code: "", amount: "50,000" }]);
});

test("the flows: a deposit, a withdrawal and a holding recorded after the first day, each by its kind", () => {
  const f = copy("week");
  f["/api/scorecard"].account.flows = [
    { date: "2007-12-27", amount: 50000, kind: "cash", code: null },
    { date: "2007-12-28", amount: -20000, kind: "cash", code: null },
    { date: "2007-12-31", amount: 300000.4, kind: "open", code: "2330" },
  ];
  assert.deepEqual(build(f, ctxOf(f)).account.flows, [
    { day: "2007/12/27", kind: "存入", code: "", amount: "50,000" },
    { day: "2007/12/28", kind: "提領", code: "", amount: "−20,000" },
    { day: "2007/12/31", kind: "事後補記的持股", code: "2330", amount: "300,000" },
  ]);
});

test("an account without days: both amounts are a dash and there is no chart", () => {
  const f = copy("week");
  f["/api/scorecard"].account = { dates: [], value: [], benchmark: [], flows: [] };
  const a = build(f, ctxOf(f)).account;
  assert.deepEqual([a.day, a.from, a.value, a.benchmark, a.chart, a.flows], ["", "", "—", "—", null, []]);
  // nothing to compare: no gap
  assert.equal(a.gap, null);
  assert.equal(a.asOf, "計算至 1/1 的更新");
});

test("first: one account day is two amounts and no chart (a single point draws no line)", () => {
  const a = vmOf("first").account;
  assert.deepEqual([a.day, a.from], ["5/13", "自 5/13 起"]);
  assert.notEqual(a.value, "—");
  assert.equal(a.chart, null);
});

test("provisional data is marked only when the scorecard's day is the newest list's and it is provisional", () => {
  assert.equal(vmOf("trouble").account.provisional, "暫定資料，12/6");
  assert.equal(vmOf("first").account.provisional, "暫定資料，5/13");
  for (const name of ["week", "full", "acted", "changed", "quiet"]) assert.equal(vmOf(name).account.provisional, "", name);
  // a newer list than the scorecard's: the scorecard's own day, nothing about provisional
  const f = copy("trouble");
  f["/api/day"].latest.date = "2007-12-07";
  assert.equal(build(f, ctxOf(f)).account.provisional, "");
  assert.equal(build(f, ctxOf(f)).account.asOf, "計算至 12/6 的更新");
  // the newest list comes from GET /api/day; without it, from the view's own list
  const g = copy("trouble");
  g["/api/day"] = null;
  assert.equal(build(g, ctxOf(g)).account.provisional, "");
  g["/api/view"].kind = "provisional";
  g["/api/view"].plan_date = "2007-12-06";
  assert.equal(build(g, ctxOf(g)).account.provisional, "暫定資料，12/6");
});

test("the vm holds no difference and no share but the account's gap: the engine's amounts and counts as given", () => {
  for (const name of SCENARIOS) {
    const vm = vmOf(name);
    // the account's gap to 0050 is the one figure the model makes (R24 as amended); everything else is as given
    const rest = vm.none ? vm : { ...vm, account: { ...vm.account, gap: null } };
    for (const k of keys(rest)) assert.doesNotMatch(k, /^(diff|difference|delta|ahead|ratio|share|pct|percent|rate)$|Share$|Ratio$|Diff$/, `${name}: ${k}`);
    if (vm.none) continue;
    for (const s of strings([vm.account.value, vm.account.benchmark, vm.sources])) assert.doesNotMatch(s, /%/, name);
    if (vm.account.gap) assert.deepEqual(Object.keys(vm.account.gap), ["amount", "pct", "side"], name);
  }
});

test("the gap to 0050: the difference of the two figures, signed, over the benchmark, and which side it is on", () => {
  assert.deepEqual(gapOf(2185042.08, 2196085.18), { amount: "−11,043", pct: "−0.50%", side: "behind" });
  assert.deepEqual(gapOf(1050000, 1000000), { amount: "+50,000", pct: "+5.00%", side: "ahead" });
  // even: the amount rounds to 0 元 (no sign, and the pages give it no colour)
  assert.deepEqual(gapOf(1000000, 1000000), { amount: "0", pct: "0.00%", side: "even" });
  assert.deepEqual(gapOf(1000000.4, 1000000), { amount: "0", pct: "0.00%", side: "even" });
  assert.deepEqual(gapOf(999999.6, 1000000), { amount: "0", pct: "0.00%", side: "even" });
  // a small gap keeps its side though its share rounds to nothing
  assert.deepEqual(gapOf(209466, 209460), { amount: "+6", pct: "0.00%", side: "ahead" });
  // a figure that is not known: no gap, never one made from 0
  for (const [v, b] of [[null, 1000], [1000, null], [undefined, undefined], [NaN, 1000], [1000, "1000"]]) assert.equal(gapOf(v, b), null);
  // a benchmark that is not above 0 has no share to give
  assert.deepEqual(gapOf(1000, 0), { amount: "+1,000", pct: "—", side: "ahead" });
});

test("the account's gap is made from the last day's two figures; a day without one of them has none", () => {
  const f = copy("week");
  const acc = f["/api/scorecard"].account;
  const last = acc.dates.length - 1;
  assert.deepEqual(build(f, ctxOf(f)).account.gap, gapOf(acc.value[last], acc.benchmark[last]));
  acc.benchmark[last] = null;
  assert.equal(build(f, ctxOf(f)).account.gap, null);
  assert.equal(account(f, ctxOf(f)).gap, null);
  // one day of record: the two figures start equal
  assert.equal(vmOf("first").account.gap.side, "even");
});

test("a sale done one session late, a skipped one and a self-managed one read as such", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.sales.map(saleRow), [
    ["1104", "環泥", "1/1", "150", "100", ["—"], "未執行", "0.0%", "0.0%", "", ""],
    ["2403", "友尚", "2007/12/26", "46.3", "1,065", ["—"], "自行管理", "−0.1%", "+0.3%", "其後未走高", "清單為事後補寫"],
    ["2401", "凌陽", "2007/12/24", "46.33", "200", ["2007/12/26・200 股・46.2"], "已執行・延後 1 天・略過 1 次", "−0.2%", "+0.5%", "其後未走高", ""],
  ]);
  assert.equal(vm.heads.higher, "至 1/1 收盤");
  const acted = vmOf("acted");
  const byCode = Object.fromEntries(acted.sales.map((r) => [r.code, r]));
  assert.equal(byCode["2301"].result, "已執行");            // the next session: not late
  assert.deepEqual(byCode["2301"].fills, ["5/14・1,000 股・46"]);
  assert.equal(byCode["2302"].result, "未執行・略過 1 次");
  // several fills, one per line
  const f = copy("week");
  f["/api/scorecard"].items[0].fills = [{ date: "2007-12-26", price: 46.2, shares: 100 }, { date: "2007-12-27", price: 47, shares: 100 }];
  assert.deepEqual(build(f, ctxOf(f)).sales.find((r) => r.code === "2401").fills, ["2007/12/26・100 股・46.2", "2007/12/27・100 股・47"]);
  // higher true
  assert.equal(vmOf("full").sales.find((r) => r.code === "1101").higher, "其後走高");
});

test("week: the purchases with their source, who ticked them, the fill against the open and 0050", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.buys.map(buyRow), [
    ["2301", "光寶科", "1/1", "新候選", "等待中", "—", "—", "0.0%", "0.0%", "", ""],
    ["2302", "麗正", "1/1", "新候選", "等待中", "—", "—", "0.0%", "0.0%", "", ""],
    ["1102", "亞泥", "2007/12/31", "買回", "等待中・自動勾選", "—", "—", "+1.0%", "+0.1%", "優於", ""],
    ["2403", "友尚", "2007/12/25", "點子・朋友", "已買進", "2007/12/26・46.32", "0.0%", "−0.1%", "+0.3%", "未優於", ""],
  ]);
  // how the returns are counted is on the Help page
  assert.equal(vm.buysNote, undefined);
});

test("no_slot is worded as the rules giving no place, never as a missed buy", () => {
  const vm = vmOf("full");
  assert.deepEqual(vm.buys.map((r) => [r.code, r.day, r.source, r.result]), [
    ["1102", "1/1", "買回", "規則未給名額"],
    ["2301", "1/1", "新候選", "規則未給名額"],
    ["2302", "1/1", "新候選", "規則未給名額"],
    ["1102", "2007/12/25", "買回", "已過期・自動勾選"],
  ]);
  for (const r of vm.buys.slice(0, 3)) {
    for (const s of strings(r)) assert.doesNotMatch(s, /錯過|未買進|未勾選|過期|取消/);
  }
  // the other words of a purchase
  const f = copy("week");
  const b = f["/api/scorecard"].items[4];
  for (const [status, by, word] of [["unpicked", "user", "取消勾選"], ["not_picked", null, "未勾選"], ["expired", "draw", "已過期・抽籤"], ["bought", "user", "已買進"]]) {
    b.status = status;
    b.by = by;
    assert.equal(build(f, ctxOf(f)).buys.find((r) => r.code === "1102").result, word, status);
  }
});

test("sources are counted in times, with idea sources named by their text", () => {
  assert.deepEqual(vmOf("week").sources, [{ name: "點子・朋友", bought: "1", boughtBeat: "0", notBought: "0", notBoughtBeat: "0" }]);
  assert.deepEqual(vmOf("full").sources, [{ name: "買回", bought: "0", boughtBeat: "0", notBought: "1", notBoughtBeat: "1" }]);
  assert.deepEqual(vmOf("acted").sources, []);
  const f = copy("week");
  f["/api/scorecard"].sources = [
    { source: "entry", bought: 2, bought_beat: 1, not_bought: 3, not_bought_beat: null },
    { source: "idea:", bought: 1, bought_beat: 0, not_bought: 0, not_bought_beat: 0 },
  ];
  assert.deepEqual(build(f, ctxOf(f)).sources, [
    { name: "新候選", bought: "2", boughtBeat: "1", notBought: "3", notBoughtBeat: "—" },
    { name: "點子", bought: "1", boughtBeat: "0", notBought: "0", notBoughtBeat: "0" },
  ]);
  assert.equal(vmOf("week").sourcesNote, undefined);
  for (const k of ["bought", "boughtBeat", "notBought", "notBoughtBeat"]) {
    assert.match(T.scorecard.head[k], /次/);
    assert.doesNotMatch(T.scorecard.head[k], /檔/);
  }
});

test("an item whose list day is in record.late is marked", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.sales.filter((r) => r.late).map((r) => r.code), ["2403"]);
  assert.deepEqual(vm.buys.filter((r) => r.late).map((r) => r.code), []);
  const f = copy("week");
  f["/api/scorecard"].record.late = ["2007-12-25", "2008-01-01"];
  const late = build(f, ctxOf(f));
  assert.deepEqual(late.buys.filter((r) => r.late).map((r) => [r.code, r.late]),
    [["2301", "清單為事後補寫"], ["2302", "清單為事後補寫"], ["2403", "清單為事後補寫"]]);
  assert.deepEqual(late.sales.filter((r) => r.late).map((r) => r.code), ["1104"]);
});

test("null since is a dash with no beat word, never 0 and never counted", () => {
  const acted = vmOf("acted");
  const b = acted.buys.find((r) => r.code === "2330");
  assert.deepEqual([b.name, b.named, b.stock, b.core, b.beat, b.source, b.result], ["2330", false, "—", "—", "", "點子・同事", "等待中"]);
  const f = copy("week");
  f["/api/scorecard"].items[0].since = null;
  f["/api/scorecard"].items[3].since = null;
  const vm = build(f, ctxOf(f));
  const s = vm.sales.find((r) => r.code === "2401");
  assert.deepEqual([s.stock, s.core, s.higher], ["—", "—", ""]);
  const p = vm.buys.find((r) => r.code === "2403");
  assert.deepEqual([p.stock, p.core, p.beat], ["—", "—", ""]);
  // the ideas: an ended idea and one with no data have no figures
  const ended = vmOf("week").ideas.notBought.find((r) => r.code === "2304");
  assert.deepEqual([ended.name, ended.named, ended.stock, ended.core, ended.ended], ["2304", false, "—", "—", "已結束"]);
  const nodata = vmOf("full").ideas.notBought.find((r) => r.code === "2330");
  assert.deepEqual([nodata.name, nodata.named, nodata.stock, nodata.core, nodata.ended], ["2330", false, "—", "—", ""]);
});

test("week: the ideas, bought and not bought apart", () => {
  const vm = vmOf("week");
  const row = (r) => [r.code, r.name, r.day, r.source, r.stock, r.core, r.ended];
  assert.deepEqual(vm.ideas.bought.map(row), [["2403", "友尚", "2007/12/25", "朋友", "−0.1%", "+0.4%", ""]]);
  assert.deepEqual(vm.ideas.notBought.map(row), [
    ["1109", "信大", "2007/12/25", "新聞", "+5.1%", "+0.4%", ""],
    ["2304", "2304", "2007/12/25", "電視", "—", "—", "已結束"],
  ]);
});

test("a name of \"\" or null shows the code alone", () => {
  const f = copy("week");
  f["/api/scorecard"].items[0].name = "";
  f["/api/scorecard"].items[3].name = null;
  const vm = build(f, ctxOf(f));
  const s = vm.sales.find((r) => r.code === "2401");
  assert.deepEqual([s.name, s.named], ["2401", false]);
  const b = vm.buys.find((r) => r.code === "2403");
  assert.deepEqual([b.name, b.named], ["2403", false]);
  assert.deepEqual([vm.buys[0].name, vm.buys[0].named], ["光寶科", true]);
});

test("the record: counts as data, the late and missing days, a restarted record", () => {
  assert.deepEqual(vmOf("week").record, { problems: [], counts: "7 天・11 行", lines: ["延後寫入的日期 2007/12/26"] });
  assert.deepEqual(vmOf("full").record, { problems: [], counts: "8 天・9 行", lines: [] });
  assert.deepEqual(vmOf("behind").record, { problems: [], counts: "2 天・2 行", lines: ["補寫 2 天"] });
  const f = copy("week");
  Object.assign(f["/api/scorecard"].record, { backfilled: 1, late: ["2007-12-26", "2007-12-27"], missing: ["2007-12-28"], restarted: true });
  assert.deepEqual(build(f, ctxOf(f)).record.lines,
    ["補寫 1 天", "延後寫入的日期 2007/12/26、2007/12/27", "缺漏的交易日 2007/12/28", "曾接續的紀錄"]);
});

test("trouble: the record's problems are listed as written", () => {
  const vm = vmOf("trouble");
  assert.deepEqual(vm.record, {
    problems: ["the log has 1 lines, fewer than the 2 recorded on 2007-12-06T07:30+08:00"],
    counts: "— 天・— 行",
    lines: [],
  });
});

test("no scorecard yet: one line", () => {
  for (const name of ["setup", "nodata", "nodownload"]) assert.deepEqual(vmOf(name), { none: T.noScorecard }, name);
  assert.equal(T.noScorecard, "尚無成績單");
});

test("first, changed and quiet: no items, no sources, no ideas", () => {
  for (const name of ["first", "quiet"]) {
    const vm = vmOf(name);
    assert.deepEqual([vm.sales, vm.buys, vm.sources, vm.ideas], [[], [], [], { bought: [], notBought: [] }], name);
  }
  const changed = vmOf("changed");
  assert.deepEqual(changed.buys.map(buyRow), [["2305", "全友", "11/20", "新候選", "等待中・自動勾選", "—", "—", "0.0%", "0.0%", "", ""]]);
  assert.equal(changed.account.provisional, "");
});

test("newest first by list day, ties by code; the newest 50 of a long list, all on request", () => {
  const f = copy("week");
  const items = f["/api/scorecard"].items;
  const sale = items[0];
  const buy = items[4];
  const made = [];
  // the engine's order: sales then purchases, each oldest first by day, then code
  for (let i = 0; i < 60; i++) {
    const day = `2007-${String(10 + Math.floor(i / 30)).padStart(2, "0")}-${String(1 + (i % 30) / 2 | 0).padStart(2, "0")}`;
    made.push({ ...sale, code: String(3000 + (i % 2 ? 1 : 2)) + String(i), listed_on: day });
  }
  for (let i = 0; i < 70; i++) {
    const day = `2007-${String(10 + Math.floor(i / 35)).padStart(2, "0")}-${String(1 + Math.floor((i % 35) / 2)).padStart(2, "0")}`;
    made.push({ ...buy, code: String(4000 + (i % 2 ? 1 : 2)) + String(i), plan_date: day });
  }
  f["/api/scorecard"].items = made;
  const vm = build(f, ctxOf(f));
  const order = (rows, dayOf) => rows.every((r, i) => i === 0 || dayOf(rows[i - 1]) > dayOf(r)
    || (dayOf(rows[i - 1]) === dayOf(r) && rows[i - 1].code < r.code));
  assert.equal(vm.sales.length, 60);
  assert.equal(vm.buys.length, 70);
  assert.ok(order(vm.sales, (r) => r.listedOn));
  assert.ok(order(vm.buys, (r) => r.planDate));
  assert.equal(vm.sales[0].listedOn, "2007-11-15");
  assert.equal(TOP, 50);
  const shown = cut(vm.sales, false);
  assert.deepEqual(shown.rows, vm.sales.slice(0, 50));
  assert.equal(shown.toggle, "顯示全部（60 筆）");
  assert.deepEqual(cut(vm.sales, true), { rows: vm.sales, toggle: "僅顯示最新 50 筆" });
  assert.deepEqual(cut(vm.sales.slice(0, 50), false), { rows: vm.sales.slice(0, 50), toggle: "" });
  // the ranking keeps its own words through the shared cut
  const ranks = Array.from({ length: 51 }, (_, i) => ({ code: String(i) }));
  assert.equal(candidates.cut(ranks, false).toggle, "顯示全部（51 檔）");
  assert.equal(candidates.cut(ranks, true).toggle, "僅顯示前 50 名");
});

test("no model text is NaN or null", () => {
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const vm = build(f, ctxOf(f));
    // the chart's points are the engine's numbers for the drawing: finite numbers or null, never shown as text
    const { account, ...rest } = vm;
    if (account) {
      const { chart, ...shown } = account;
      scan(shown, `${name}.account`);
      if (chart) for (const p of chart.points) for (const v of [p.price, p.line]) assert.ok(v === null || Number.isFinite(v), name);
    }
    scan(rest, name);
  }
});

test("scorecard.js imports without a DOM", () => {
  assert.equal(typeof globalThis.document, "undefined");
});

test("R25: the scorecard's days carry their year unless it is today's", () => {
  const f = copy("week");
  const later = build(f, { today: "2009-06-01" });
  assert.deepEqual([later.account.day, later.account.from, later.account.asOf], ["2008/1/1", "自 2007/12/24 起", "計算至 2008/1/1 的更新"]);
  assert.equal(later.account.flows[0].day, "2007/12/27");
  assert.equal(later.heads.higher, "至 2008/1/1 收盤");
  assert.deepEqual(later.sales.map((r) => r.day), ["2008/1/1", "2007/12/26", "2007/12/24"]);
  assert.deepEqual(later.sales.find((r) => r.code === "2401").fills, ["2007/12/26・200 股・46.2"]);
  assert.deepEqual(later.buys.map((r) => r.day), ["2008/1/1", "2008/1/1", "2007/12/31", "2007/12/25"]);
  assert.equal(later.buys.find((r) => r.code === "2403").fill, "2007/12/26・46.32");
  assert.deepEqual(later.ideas.notBought.map((r) => r.day), ["2007/12/25", "2007/12/25"]);
  assert.deepEqual(later.record.lines, ["延後寫入的日期 2007/12/26"]);
  const t = copy("trouble");
  assert.equal(build(t, { today: "2009-06-01" }).account.provisional, "暫定資料，2007/12/6");
  // the fixture's own today (2008-01-02): this year's days are month/day, last year's carry the year
  const vm = vmOf("week");
  assert.deepEqual([vm.account.day, vm.account.from], ["1/1", "自 2007/12/24 起"]);
});

test("R26: a period of no length shows the engine's 0.0% and no verdict word", () => {
  // changed: the waiting purchase is listed on the scorecard's own day
  const changed = vmOf("changed").buys[0];
  assert.deepEqual([changed.stock, changed.core, changed.beat], ["0.0%", "0.0%", ""]);
  // full: the three no_slot rows are on 1/1, the scorecard's day; the expired one (12/25) keeps its word
  const full = vmOf("full");
  assert.deepEqual(full.buys.map((r) => [r.code, r.day, r.beat]),
    [["1102", "1/1", ""], ["2301", "1/1", ""], ["2302", "1/1", ""], ["1102", "2007/12/25", "優於"]]);
  // acted: every sale was listed on 5/13, the scorecard's day
  assert.ok(vmOf("acted").sales.every((r) => r.higher === ""));
  // week: 1104 listed on the day has none; 2401 and 2403 (listed days before) keep theirs
  const week = vmOf("week");
  assert.deepEqual(week.sales.map((r) => [r.code, r.higher]), [["1104", ""], ["2403", "其後未走高"], ["2401", "其後未走高"]]);
  // a bought purchase counts from its fill's day, not its list day
  const f = copy("week");
  f["/api/scorecard"].items[3].fill.date = "2008-01-01";
  assert.equal(build(f, ctxOf(f)).buys.find((r) => r.code === "2403").beat, "");
  // one session old: the word stays
  assert.equal(week.buys.find((r) => r.code === "1102").beat, "優於");
});

test("a bought purchase keeps its fill's day in the result cell for narrow windows", () => {
  const week = vmOf("week");
  assert.equal(week.buys.find((r) => r.code === "2403").fillDay, "2007/12/26");
  assert.ok(week.buys.filter((r) => r.code !== "2403").every((r) => r.fillDay === ""));
});

test("a partly filled sale lists its fills, keeps its status word, and puts 延後 n 天 by the first fill", () => {
  const f = copy("week");
  const s = f["/api/scorecard"].items[1];   // 2403, self
  s.fills = [{ date: "2007-12-28", price: 47, shares: 500 }, { date: "2007-12-31", price: 48, shares: 100 }];
  s.sessions_late = 1;
  let r = build(f, ctxOf(f)).sales.find((x) => x.code === "2403");
  assert.equal(r.result, "自行管理");
  assert.deepEqual(r.fills, ["2007/12/28（延後 1 天）・500 股・47", "2007/12/31・100 股・48"]);
  // the trace kept in the result cell once the fill column drops: the fills' shares as given, never summed (R24)
  assert.equal(r.soldShares, "已賣出 500+100 股");
  s.status = "open";
  s.sessions_late = 0;
  r = build(f, ctxOf(f)).sales.find((x) => x.code === "2403");
  assert.equal(r.result, "未執行");
  assert.deepEqual(r.fills, ["2007/12/28・500 股・47", "2007/12/31・100 股・48"]);
  assert.equal(r.soldShares, "已賣出 500+100 股");
  s.fills = [{ date: "2007-12-28", price: 47, shares: 1065.5 }];
  assert.equal(build(f, ctxOf(f)).sales.find((x) => x.code === "2403").soldShares, "已賣出 1,065.5 股");
  // done keeps 延後 n 天 with the result words and the fill plain
  const done = vmOf("week").sales.find((x) => x.code === "2401");
  assert.deepEqual([done.result, done.fills, done.soldShares], ["已執行・延後 1 天・略過 1 次", ["2007/12/26・200 股・46.2"], ""]);
  // a sale with no fill has no trace
  assert.ok(vmOf("week").sales.filter((x) => x.code !== "2401").every((x) => x.soldShares === ""));
});

test("the sales' return heads say they start at the list day's close", () => {
  assert.equal(T.scorecard.sinceList, "自清單日收盤起");
  assert.equal(vmOf("week").heads.higher, "至 1/1 收盤");
});

test("each table says whether any of its days carries a year (so every row's day column is the same width)", () => {
  assert.deepEqual(vmOf("week").years, { flows: true, sales: true, buys: true, ideas: true });
  assert.deepEqual(vmOf("acted").years, { flows: false, sales: false, buys: false, ideas: false });
  const f = copy("acted");
  assert.deepEqual(build(f, { today: "2009-06-01" }).years, { flows: false, sales: true, buys: true, ideas: true });
});
