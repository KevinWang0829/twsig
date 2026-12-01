import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as today from "../web/js/model/today.js";
import * as scorecard from "../web/js/model/scorecard.js";

const { build, endpoints, marketChart } = today;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
const vmOf = (name) => {
  const f = fixture(name);
  return build(f, ctxOf(f));
};
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

// The engine's own rows are carried for Task 6 as they came; everything else the model made is checked.
// (the account's chart is the scorecard's series as read: a day without a value is null there)
const RAW = new Set(["item", "candidate", "action", "data", "chart"]);

// Every string the model made; none may read NaN, null or undefined, and no value is null, undefined or NaN.
function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined|Infinity/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) if (!RAW.has(k)) scan(v, `${where}.${k}`);
  } else {
    assert.ok(typeof value === "boolean", `${where} is ${value}`);
  }
}

// A copy of a fixture whose parts may be changed in the test (the fixture file itself is never touched).
const copy = (name) => structuredClone(fixture(name));
const texts = (vm) => vm.alerts.map((a) => a.text);
// an allocation row's words (its key and its shares for the bars are tested apart)
const words = (r) => ({ label: r.label, now: r.now, after: r.after, extra: r.extra });

test("the page reads the view, the day, the corporate actions, the book, the events and the scorecard", () => {
  assert.deepEqual(endpoints, ["/api/view", "/api/day", "/api/actions", "/api/book", "/api/events", "/api/scorecard"]);
});

test("first: six sells in code order then the core buy, with the cost line", () => {
  const vm = vmOf("first");
  assert.deepEqual(vm.rows.map((r) => r.verb), ["賣出", "賣出", "賣出", "賣出", "賣出", "賣出", "買進"]);
  assert.deepEqual(vm.rows.map((r) => r.side), ["sell", "sell", "sell", "sell", "sell", "sell", "buy"]);
  assert.deepEqual(vm.rows.map((r) => r.code), ["2301", "2302", "2303", "2304", "2401", "2403", "0050"]);
  // the cost alone: the share of sales the stock went higher after is on the Help page
  assert.equal(vm.note, "這張清單預估成本 4,209 元。");
  assert.equal(vm.empty, false);
});

test("first: each row shows the list's shares, amount and reason as given", () => {
  const vm = vmOf("first");
  const [first] = vm.rows;
  assert.equal(first.id, "sell:2301");
  assert.equal(first.name, "光寶科");
  assert.equal(first.named, true);
  assert.equal(first.shares, "1,000");
  assert.equal(first.amount, "47,645");
  // the breach day is not the list day: it is named (D1); 「3/11 跌破」 never breaks inside (a no-break space and a
  // word joiner; a day with its year may break after the year, N4)
  assert.equal(first.reason, "跌破季線・3/11\u00a0跌\u2060破");
  assert.equal(vm.rows.find((r) => r.code === "2304").reason, "跌破季線");
  assert.equal(first.state, "open");
  assert.equal(first.canSkip, true);
  assert.equal(first.canManage, true);
  assert.deepEqual(first.item, fixture("first")["/api/view"].items[0]);
  const untested = vm.rows.find((r) => r.code === "2403");
  assert.equal(untested.reason, "跌破季線・2007/\u200b10/9\u00a0跌\u2060破・未測");
  const core = vm.rows.at(-1);
  assert.equal(core.id, "core");
  assert.equal(core.shares, "32,926");
  assert.equal(core.amount, "2,230,737");
  assert.equal(core.reason, "賣出的錢和現金放回 0050");
  assert.equal(core.canSkip, false);
  assert.equal(core.canManage, false);
});

test("the note is the cost sentence alone, whatever the share of shaken-out sales", () => {
  const f = copy("first");
  f["/api/view"].shaken_out_share = [0.4, 0.42];
  assert.equal(build(f, ctxOf(f)).note, "這張清單預估成本 4,209 元。");
  f["/api/view"].est_cost = 1234567;
  assert.equal(build(f, ctxOf(f)).note, "這張清單預估成本 1,234,567 元。");
  delete f["/api/view"].shaken_out_share;
  assert.match(build(f, ctxOf(f)).note, /^這張清單預估成本/);
  const shock = vmOf("shock");
  assert.equal(shock.rows.length, 1);
  assert.equal(shock.note, "這張清單預估成本 426 元。");
});

test("week: untested stocks, pending buys and as-of sales say so in the reason", () => {
  const week = vmOf("week");
  assert.deepEqual(week.rows.map((r) => r.id), ["sell:1104", "buy:1102", "core"]);
  assert.equal(week.rows[0].reason, "跌破季線");
  assert.equal(week.rows[1].reason, "買回・還有 4 天");
  assert.equal(week.rows[1].verb, "買進");
  assert.equal(week.rows[1].canSkip, false);
  assert.equal(week.rows[1].canManage, false);
  assert.equal(vmOf("first").rows.find((r) => r.code === "2403").reason, "跌破季線・2007/\u200b10/9\u00a0跌\u2060破・未測");
  const behind = vmOf("behind").rows.find((r) => r.code === "6490");
  assert.equal(behind.reason, "跌破季線・10/16\u00a0跌\u2060破・10/23 的收盤");
});

test("reasons: every kind the list can give, the idea's source, and an unknown reason as written", () => {
  const f = copy("week");
  const item = f["/api/view"].items[1];
  const reasonOf = (changes) => {
    Object.assign(item, changes);
    return build(f, ctxOf(f)).rows[1].reason;
  };
  assert.equal(reasonOf({ reason: "entry", sessions_left: null, tested: true }), "新候選");
  assert.equal(reasonOf({ reason: "entry", tested: false }), "新候選・未測");
  assert.equal(reasonOf({ reason: "idea", tested: null, source: "朋友" }), "點子・朋友");
  assert.equal(reasonOf({ reason: "idea", source: null }), "點子");
  assert.equal(reasonOf({ reason: "idea", source: "朋友", sessions_left: 2 }), "點子・朋友・還有 2 天");
  assert.equal(reasonOf({ reason: "fund", source: null, sessions_left: null }), "補買進的差額");
  assert.equal(reasonOf({ reason: "trend" }), "趨勢規則空手");
  assert.equal(reasonOf({ reason: "something" }), "something");
});

test("behind: the stale sale names the day of its price", () => {
  const vm = vmOf("behind");
  assert.deepEqual(vm.rows.map((r) => r.reason), ["跌破季線・10/16\u00a0跌\u2060破・10/23 的收盤", "賣出的錢和現金放回 0050"]);
  assert.equal(vm.rows[0].shares, "100");
  assert.equal(vm.rows[0].amount, "14,000");
});

test("quiet: no rows and the one line", () => {
  const vm = vmOf("quiet");
  assert.deepEqual(vm.rows, []);
  assert.equal(vm.empty, true);
  assert.equal(vm.note, "");
  // a fact of the list, not of today (R11, D3)
  assert.equal(vm.nothing, "這張清單沒有要做的事");
});

test("done and skipped rows stay on the page after the open ones", () => {
  const vm = vmOf("acted");
  assert.deepEqual(vm.rows.map((r) => r.id),
    ["sell:2303", "sell:2401", "sell:2403", "core", "sell:2301", "sell:2304", "sell:2302"]);
  assert.deepEqual(vm.rows.map((r) => r.state), ["open", "open", "open", "open", "done", "done", "skipped"]);
  const done = vm.rows[4];
  assert.equal(done.name, "光寶科");
  assert.equal(done.verb, "賣出");
  assert.equal(done.shares, "1,000");
  assert.equal(done.amount, "47,645");
  assert.equal(done.reason, "已記錄");
  assert.equal(done.canSkip, false);
  assert.equal(done.canManage, false);
  assert.equal(done.item, null);
  const skipped = vm.rows[6];
  assert.equal(skipped.name, "麗正");
  assert.equal(skipped.shares, "500");
  assert.equal(skipped.amount, "23,822");
  assert.equal(skipped.reason, "這次略過");
  assert.equal(vm.empty, false);
});

test("a done buy shows its code and name and a dash for numbers the list cannot give", () => {
  const f = copy("week");
  f["/api/view"].done = ["buy:1102"];
  f["/api/view"].items = f["/api/view"].items.filter((i) => i.id !== "buy:1102");
  const row = build(f, ctxOf(f)).rows.find((r) => r.id === "buy:1102");
  assert.equal(row.verb, "買進");
  assert.equal(row.name, "亞泥");
  assert.equal(row.shares, "—");
  assert.equal(row.amount, "—");
  assert.equal(row.reason, "已記錄");
  assert.equal(row.state, "done");
});

test("a name of \"\" or null shows the code", () => {
  for (const name of ["", null]) {
    const f = copy("first");
    f["/api/view"].items[0].name = name;
    const row = build(f, ctxOf(f)).rows[0];
    assert.equal(row.name, "2301");
    assert.equal(row.named, false);
    assert.equal(row.code, "2301");
  }
  const f = copy("week");
  f["/api/view"].candidates[0].name = null;
  const cand = build(f, ctxOf(f)).slots.candidates[0];
  assert.equal(cand.name, "2301");
  assert.equal(cand.named, false);
});

test("first: the allocation now and after, the cap, and the other assets left alone", () => {
  const vm = vmOf("first");
  assert.deepEqual(vm.allocation.map(words), [
    { label: "個股", now: "10%", after: "0%", extra: "上限 20%" },
    { label: "0050", now: "0%", after: "97%", extra: "" },
    { label: "現金", now: "87%", after: "0%", extra: "" },
    { label: "其他", now: "3%", after: "3%", extra: "元大美債20年，清單不動它" },
  ]);
});

test("the allocation's bars: the engine's own fractions, by key; a share not given or not positive is 0", () => {
  const f = copy("first");
  const alloc = f["/api/view"].allocation;
  const vm = build(f, ctxOf(f));
  assert.deepEqual(vm.allocation.map((r) => r.key), ["stocks", "core", "cash", "other"]);
  for (const r of vm.allocation) {
    assert.equal(r.nowShare, alloc.now[r.key] > 0 ? alloc.now[r.key] : 0);
    assert.equal(r.afterShare, alloc.after[r.key] > 0 ? alloc.after[r.key] : 0);
  }
  alloc.now.cash = null;
  alloc.after.core = -0.1;
  delete alloc.now.other;
  const odd = build(f, ctxOf(f)).allocation;
  assert.deepEqual([odd[2].nowShare, odd[1].afterShare, odd[3].nowShare], [0, 0, 0]);
});

test("the account is the scorecard's own: its two amounts and its chart; none without a scorecard, no chart on one day", () => {
  const f = copy("week");
  const sc = scorecard.build(f, ctxOf(f)).account;
  const a = build(f, ctxOf(f)).account;
  assert.equal(a.shown, true);
  assert.deepEqual([a.value, a.benchmark], [sc.value, sc.benchmark]);
  assert.equal(a.hasChart, true);
  assert.deepEqual(a.chart, sc.chart);
  for (const key of ["dates", "value", "benchmark"]) f["/api/scorecard"].account[key] = f["/api/scorecard"].account[key].slice(0, 1);
  const one = build(f, ctxOf(f)).account;
  assert.equal(one.shown, true);
  assert.equal(one.hasChart, false);
  assert.deepEqual(one.chart.points, []);
  f["/api/scorecard"] = null;
  assert.deepEqual(build(f, ctxOf(f)).account, { shown: false, value: "", benchmark: "", hasChart: false, chart: { points: [], marks: [], axis: { first: "", last: "" } } });
});

test("the market's chart: the index and its line as read, days in the pages' form; nothing read is no points", () => {
  const f = fixture("week");
  const m = f["/api/market"];
  const c = marketChart(m, f.today);
  assert.equal(c.points.length, m.dates.length);
  assert.deepEqual(c.points[c.points.length - 1], { date: m.dates[m.dates.length - 1], price: m.price[m.price.length - 1], line: m.line[m.line.length - 1] });
  assert.deepEqual(c.marks, []);
  assert.ok(c.axis.first !== "" && c.axis.last !== "" && !/^\d{4}-/.test(c.axis.last));
  assert.deepEqual(marketChart({ dates: ["2008-01-02"], price: ["x"], line: [null] }, "2008-01-02").points, [{ date: "2008-01-02", price: null, line: null }]);
  for (const none of [null, undefined, "x", {}, { dates: "x" }]) {
    assert.deepEqual(marketChart(none, f.today), { points: [], marks: [], axis: { first: "", last: "" } });
  }
});

test("week: with no other asset the other row is still there, at 0% and with nothing beside it", () => {
  const other = vmOf("week").allocation[3];
  assert.deepEqual(words(other), { label: "其他", now: "0%", after: "0%", extra: "" });
});

test("other assets are named by their name, else their key", () => {
  const f = copy("first");
  f["/api/day"].plan.others = [{ key: "00679B", name: "", value: 1 }, { key: "X1", name: "黃金", value: 2 }];
  assert.equal(build(f, ctxOf(f)).allocation[3].extra, "00679B、黃金，清單不動它");
});

test("week: a candidate that can still be picked, and draw offered only when candidates exceed the places", () => {
  const vm = vmOf("week");
  assert.equal(vm.slots.free, "現在 1 個");
  assert.equal(vm.slots.amount, "約 51,410 元");
  assert.equal(vm.slots.count, "2 檔");
  assert.equal(vm.slots.entryLeft, 1);
  assert.equal(vm.slots.rebuyLeft, 0);
  assert.deepEqual(vm.slots.canDraw, { entry: true, rebuy: false });
  assert.deepEqual(vm.slots.candidates.map((c) => [c.code, c.name, c.kind, c.kindLabel, c.close, c.rank, c.level, c.state]), [
    ["2301", "光寶科", "entry", "新候選", "49.02", "87.5", "回測替代品", "可勾選"],
    ["2302", "麗正", "entry", "新候選", "49.02", "75", "回測替代品", "可勾選"],
  ]);
  assert.deepEqual(vm.slots.candidates.map((c) => [c.picked, c.canPick, c.auto]), [[false, true, false], [false, true, false]]);
  assert.deepEqual(vm.slots.candidates[0].candidate, fixture("week")["/api/view"].candidates[0]);
});

test("draw is not offered when the candidates that can be picked fit the places", () => {
  const f = copy("week");
  f["/api/view"].candidates[1].can_pick = false;
  assert.deepEqual(build(f, ctxOf(f)).slots.canDraw, { entry: false, rebuy: false });
});

test("full: no place, none can be picked, a rebuy without a revenue rank", () => {
  const vm = vmOf("full");
  assert.equal(vm.slots.free, "現在 0 個");
  assert.equal(vm.slots.count, "3 檔");
  assert.deepEqual(vm.slots.canDraw, { entry: false, rebuy: false });
  assert.deepEqual(vm.slots.candidates.map((c) => [c.code, c.kindLabel, c.rank, c.level, c.state]), [
    ["1102", "買回", "—", "參考", ""],
    ["2301", "新候選", "87.5", "回測替代品", ""],
    ["2302", "新候選", "75", "回測替代品", ""],
  ]);
});

test("changed: an automatically ticked candidate is shown as ticked", () => {
  const [cand] = vmOf("changed").slots.candidates;
  assert.equal(cand.code, "2305");
  assert.equal(cand.state, "已勾選");
  assert.equal(cand.picked, true);
  assert.equal(cand.auto, true);
  assert.equal(cand.canPick, false);
});

test("an untested candidate says so beside its kind (ruling R23: never in a cell that can drop)", () => {
  const f = copy("week");
  f["/api/view"].candidates[0].tested = false;
  const c = build(f, ctxOf(f)).slots.candidates[0];
  assert.equal(c.kindLabel, "新候選・未測");
  assert.equal(c.level, "回測替代品");
});

test("first: the market strip and no alert line", () => {
  const vm = vmOf("first");
  const m = fixture("first")["/api/day"].state.market;
  assert.match(vm.market.index, /^\d{1,3}(,\d{3})*\.\d{2}$/);
  assert.equal(Number(vm.market.index.replace(/,/g, "")), Math.round(m.index_close * 100) / 100);
  assert.equal(vm.market.trend, "關");
  assert.deepEqual(vm.alerts, []);
});

test("shock: the strip and the alert alone (the history figures are on the Help page)", () => {
  const vm = vmOf("shock");
  assert.deepEqual(vm.market, { index: "117.23", dd20: "−8.7%", line: "之上", lastAlert: "12/21", trend: "關" });
  assert.deepEqual(vm.alerts, [{ text: "12/21 發出急跌通知", lead: true }]);
  const f = copy("shock");
  f["/api/day"].state.market.shock.above200 = false;
  assert.equal(build(f, ctxOf(f)).market.line, "之下");
});

test("alert: the rebound day and its limit-up names (the caveat figures are on the Help page)", () => {
  const vm = vmOf("alert");
  assert.deepEqual(vm.market, { index: "120.16", dd20: "−6.4%", line: "之上", lastAlert: "12/21", trend: "關" });
  assert.deepEqual(vm.alerts.map((a) => a.lead), [true, false]);
  assert.deepEqual(texts(vm), ["12/28 是起漲日", "收漲停：南亞科 2408"]);
});

test("the notice lines name the list's market day, never 今天", () => {
  const f = copy("shock");
  f["/api/day"].state.market.date = "2007-12-20";
  assert.equal(texts(build(f, ctxOf(f)))[0], "12/20 發出急跌通知");
  for (const name of ["shock", "alert"]) for (const t of texts(vmOf(name))) assert.doesNotMatch(t, /今天/);
});

test("an action that is neither buy nor sell has a dash for its verb and no colour", () => {
  const f = copy("first");
  f["/api/view"].items[0].action = "hold";
  const row = build(f, ctxOf(f)).rows[0];
  assert.equal(row.verb, "—");
  assert.equal(row.side, "none");
  assert.equal(row.canSkip, false);
  assert.equal(row.canManage, false);
});

test("the index close has exactly two decimals", () => {
  const f = copy("week");
  f["/api/day"].state.market.index_close = 124.9;
  assert.equal(build(f, ctxOf(f)).market.index, "124.90");
  f["/api/day"].state.market.index_close = 90902.68;
  assert.equal(build(f, ctxOf(f)).market.index, "90,902.68");
});

test("a limit-up stock with no name is listed by its code", () => {
  const f = copy("alert");
  f["/api/day"].state.market.rebound.limit_up = [{ code: "2408", name: "", market: "twse" }, { code: "6488", name: null, market: "tpex" }];
  assert.equal(texts(build(f, ctxOf(f)))[1], "收漲停：2408、6488");
});

test("the trend rule, when on, says whether the core is out this time", () => {
  const f = copy("first");
  f["/api/day"].plan.settings.trend_rule = true;
  assert.equal(build(f, ctxOf(f)).market.trend, "開・持有");
  f["/api/view"].core_out = true;
  assert.equal(build(f, ctxOf(f)).market.trend, "開・空手");
});

test("week: the corporate action waiting to be confirmed", () => {
  const vm = vmOf("week");
  assert.equal(vm.actions.length, 1);
  const [a] = vm.actions;
  assert.equal(a.code, "1103");
  assert.equal(a.name, "嘉泥");
  assert.equal(a.named, true);
  assert.equal(a.kind, "exr");
  assert.equal(a.label, "除權息");
  assert.equal(a.date, "2007/12/27");
  assert.deepEqual(a.action, fixture("week")["/api/actions"][0]);
  assert.deepEqual(vmOf("first").actions, []);
});

test("corporate action kinds are named; an unknown kind is shown as written", () => {
  const f = copy("week");
  const labelOf = (kind) => {
    f["/api/actions"][0].kind = kind;
    return build(f, ctxOf(f)).actions[0].label;
  };
  assert.equal(labelOf("exr"), "除權息");
  assert.equal(labelOf("red"), "減資");
  assert.equal(labelOf("par"), "面額變更");
  assert.equal(labelOf("zzz"), "zzz");
});

test("no list: the page has nothing to draw", () => {
  assert.equal(vmOf("setup"), null);
  assert.equal(vmOf("nodata"), null);
});

test("a missing day still draws the list; what needed the day is a dash", () => {
  for (const missing of [null, undefined]) {
    const f = copy("behind");
    f["/api/day"] = missing;
    const vm = build(f, ctxOf(f));
    assert.deepEqual(vm.rows.map((r) => r.id), ["sell:6490", "core"]);
    // the breach day comes from the view itself; the stale close's day needed the day's plan
    assert.equal(vm.rows[0].reason, "跌破季線・10/16\u00a0跌\u2060破");
    assert.deepEqual(vm.market, { index: "—", dd20: "—", line: "—", lastAlert: "—", trend: "—" });
    assert.deepEqual(vm.alerts, []);
    assert.equal(vm.allocation[0].extra, "上限 —");
    assert.equal(vm.allocation[0].now, "8%");
    scan(vm);
  }
  const acted = copy("acted");
  acted["/api/day"] = null;
  const done = build(acted, ctxOf(acted)).rows.find((r) => r.id === "sell:2301");
  assert.deepEqual([done.name, done.shares, done.amount, done.reason], ["2301", "—", "—", "已記錄"]);
});

test("the alert lines never need the rules", () => {
  const shock = copy("shock");
  shock["/api/rules"] = null;
  assert.deepEqual(texts(build(shock, ctxOf(shock))), ["12/21 發出急跌通知"]);
  const alert = copy("alert");
  delete alert["/api/rules"];
  assert.deepEqual(texts(build(alert, ctxOf(alert))), ["12/28 是起漲日", "收漲停：南亞科 2408"]);
});

test("missing actions are an empty list", () => {
  const f = copy("week");
  f["/api/actions"] = null;
  assert.deepEqual(build(f, ctxOf(f)).actions, []);
});

test("no model text is NaN or null", () => {
  for (const name of SCENARIOS) {
    const vm = vmOf(name);
    if (vm !== null) scan(vm, name);
  }
});

test("a later year's today: the list's dates carry their year (ruling R25)", () => {
  const behind = fixture("behind");
  const sell = build(behind, { today: "2009-06-01" }).rows.find((r) => r.code === "6490");
  assert.match(sell.reason, /2007\/10\/23 的收盤/);
  const alert = fixture("alert");
  const vm = build(alert, { today: "2009-06-01" });
  assert.equal(vm.alerts[0].text, "2007/12/28 是起漲日");
  assert.equal(vm.market.lastAlert, "2007/12/21");
  assert.equal(build(alert, { today: alert.today }).market.lastAlert, "12/21");
});
