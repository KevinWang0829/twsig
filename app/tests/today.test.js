import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as today from "../web/js/model/today.js";
import * as scorecard from "../web/js/model/scorecard.js";
import * as fills from "../web/js/model/fills.js";
import { linker } from "../web/js/model/links.js";

const { build, endpoints, marketChart, fillLabel, selectionOf, inspect } = today;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
const vmOf = (name) => {
  const f = fixture(name);
  return build(f, ctxOf(f));
};
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

// The engine's own rows are carried for the page's buttons as they came; everything else the model made is checked.
// (the account's chart is the scorecard's series as read: a day without a value is null there)
const RAW = new Set(["item", "candidate", "action", "data", "chart"]);
// What the model says with null: no summary under an empty list, no bar when no part is above 0, no gap without both
// figures (and, in the inspector's view: no detail view, nothing to record, no candidate, no stock facts).
const MAY_BE_NULL = new Set(["summary", "mix", "gap", "href", "record", "stock"]);

// Every string the model made; none may read NaN, null or undefined, and no value is null, undefined or NaN.
function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined|Infinity/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) if (!RAW.has(k) && !(v === null && MAY_BE_NULL.has(k))) scan(v, `${where}.${k}`);
  } else {
    assert.ok(typeof value === "boolean", `${where} is ${value}`);
  }
}

// A copy of a fixture whose parts may be changed in the test (the fixture file itself is never touched).
const copy = (name) => structuredClone(fixture(name));
const texts = (vm) => vm.alerts.map((a) => a.text);
// a bar's parts as words: [label, share as text]
const words = (mix) => mix.parts.map((p) => [p.label, p.pct]);

test("the page reads the view, the day, the corporate actions, the book, the events and the scorecard", () => {
  assert.deepEqual(endpoints, ["/api/view", "/api/day", "/api/actions", "/api/book", "/api/events", "/api/scorecard"]);
});

test("first: six sells in code order then the core buy, with the cost under them", () => {
  const vm = vmOf("first");
  assert.deepEqual(vm.rows.map((r) => r.verb), ["賣出", "賣出", "賣出", "賣出", "賣出", "賣出", "買進"]);
  assert.deepEqual(vm.rows.map((r) => r.side), ["sell", "sell", "sell", "sell", "sell", "sell", "buy"]);
  assert.deepEqual(vm.rows.map((r) => r.code), ["2301", "2302", "2303", "2304", "2401", "2403", "0050"]);
  // the cost alone: the share of sales the stock went higher after is on the Help page
  assert.equal(vm.summary.cost, "4,209 元");
  assert.equal(vm.empty, false);
  assert.deepEqual(vm.rows.map((r) => r.key), ["list:sell:2301", "list:sell:2302", "list:sell:2303", "list:sell:2304", "list:sell:2401", "list:sell:2403", "list:core"]);
});

test("first: each row shows the list's shares, amount and reason as given", () => {
  const vm = vmOf("first");
  const [first] = vm.rows;
  assert.equal(first.id, "sell:2301");
  assert.equal(first.name, "光寶科");
  assert.equal(first.named, true);
  assert.equal(first.shares, "1,000");
  assert.equal(first.amount, "47,645");
  // the breach day is not the list day: it is named (D1), the day alone after 「跌破季線」; a day with its year may
  // break after the year (a zero-width space, N4)
  assert.equal(first.reason, "跌破季線・自\u00a03/11");
  assert.equal(vm.rows.find((r) => r.code === "2304").reason, "跌破季線");
  assert.equal(first.state, "open");
  assert.equal(first.canSkip, true);
  assert.equal(first.canManage, true);
  assert.deepEqual(first.item, fixture("first")["/api/view"].items[0]);
  const untested = vm.rows.find((r) => r.code === "2403");
  assert.equal(untested.reason, "跌破季線・自\u00a02007/\u200b10/9・未測");
  const core = vm.rows.at(-1);
  assert.equal(core.id, "core");
  assert.equal(core.shares, "32,926");
  assert.equal(core.amount, "2,230,737");
  assert.equal(core.reason, "賣出款與現金轉入 0050");
  assert.equal(core.canSkip, false);
  assert.equal(core.canManage, false);
});

test("the summary's cost is the list's estimate alone, whatever the share of shaken-out sales", () => {
  const f = copy("first");
  f["/api/view"].shaken_out_share = [0.4, 0.42];
  assert.equal(build(f, ctxOf(f)).summary.cost, "4,209 元");
  f["/api/view"].est_cost = 1234567;
  assert.equal(build(f, ctxOf(f)).summary.cost, "1,234,567 元");
  // an estimate the list does not give is a dash, never 0 元
  f["/api/view"].est_cost = null;
  assert.equal(build(f, ctxOf(f)).summary.cost, "—");
  const shock = vmOf("shock");
  assert.equal(shock.rows.length, 1);
  assert.equal(shock.summary.cost, "426 元");
});

test("week: untested stocks, pending buys and as-of sales say so in the reason", () => {
  const week = vmOf("week");
  assert.deepEqual(week.rows.map((r) => r.id), ["sell:1104", "buy:1102", "core"]);
  assert.equal(week.rows[0].reason, "跌破季線");
  assert.equal(week.rows[1].reason, "買回・剩餘 4 天");
  assert.equal(week.rows[1].verb, "買進");
  assert.equal(week.rows[1].canSkip, false);
  assert.equal(week.rows[1].canManage, false);
  assert.equal(vmOf("first").rows.find((r) => r.code === "2403").reason, "跌破季線・自\u00a02007/\u200b10/9・未測");
  const behind = vmOf("behind").rows.find((r) => r.code === "6490");
  assert.equal(behind.reason, "跌破季線・自\u00a010/16・依 10/23 收盤");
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
  assert.equal(reasonOf({ reason: "idea", source: "朋友", sessions_left: 2 }), "點子・朋友・剩餘 2 天");
  assert.equal(reasonOf({ reason: "fund", source: null, sessions_left: null }), "補足買進差額");
  assert.equal(reasonOf({ reason: "trend" }), "趨勢規則空手");
  assert.equal(reasonOf({ reason: "something" }), "something");
});

test("behind: the stale sale names the day of its price", () => {
  const vm = vmOf("behind");
  assert.deepEqual(vm.rows.map((r) => r.reason), ["跌破季線・自\u00a010/16・依 10/23 收盤", "賣出款與現金轉入 0050"]);
  assert.equal(vm.rows[0].shares, "100");
  assert.equal(vm.rows[0].amount, "14,000");
});

test("quiet: no rows, the one line, and nothing under it", () => {
  const vm = vmOf("quiet");
  assert.deepEqual(vm.rows, []);
  assert.equal(vm.empty, true);
  assert.equal(vm.nothing, "今日無操作");
  // no count beside the heading, no button, no summary
  assert.deepEqual([vm.count, vm.fill, vm.summary], ["", "", null]);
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
  assert.equal(skipped.reason, "本次略過");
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

test("the heading's count is of the rows still open; done and skipped rows are not counted", () => {
  assert.equal(vmOf("first").count, "7 筆");
  assert.equal(vmOf("full").count, "3 筆");
  const acted = vmOf("acted");
  assert.equal(acted.rows.length, 7);
  assert.equal(acted.count, "4 筆");
  // every open row recorded or skipped: the rows stay, nothing is left to do
  const f = copy("acted");
  f["/api/view"].items = [];
  const done = build(f, ctxOf(f));
  assert.deepEqual([done.empty, done.count, done.fill], [false, "0 筆", ""]);
  assert.equal(vmOf("week").actionsCount, "1 筆");
});

test("the record button: 記錄全部成交 for two or more rows, 記錄成交 for one, none when nothing can be recorded", () => {
  assert.deepEqual([0, 1, 2, 7].map(fillLabel), ["", "記錄成交", "記錄全部成交", "記錄全部成交"]);
  assert.equal(vmOf("first").fill, "記錄全部成交");
  assert.equal(vmOf("shock").fill, "記錄成交");
  assert.equal(vmOf("quiet").fill, "");
  // which rows can be recorded is model/fills.js's own answer: every open buy or sell, never a done or skipped row
  for (const name of ["first", "week", "acted", "full", "behind"]) {
    const f = fixture(name);
    const vm = build(f, ctxOf(f));
    assert.deepEqual(vm.rows.filter((r) => r.canFill).map((r) => r.id), fills.rows(f, ctxOf(f)).map((r) => r.id), name);
    for (const r of vm.rows) if (r.state !== "open") assert.equal(r.canFill, false, `${name} ${r.id}`);
  }
  // a row that is neither a buy nor a sale cannot be recorded, and does not count for the label
  const f = copy("shock");
  f["/api/view"].items[0].action = "hold";
  assert.deepEqual([build(f, ctxOf(f)).rows[0].canFill, build(f, ctxOf(f)).fill], [false, ""]);
});

test("first: the make-up now and after the list: 個股, 0050, 現金, and 其他 because it is above 0", () => {
  const vm = vmOf("first");
  assert.deepEqual(words(vm.account.mix), [["個股", "10%"], ["0050", "0%"], ["現金", "87%"], ["其他", "3%"]]);
  assert.deepEqual(words(vm.summary.mix), [["個股", "0%"], ["0050", "97%"], ["現金", "0%"], ["其他", "3%"]]);
  // the same parts in words, for the bar's label
  assert.equal(vm.account.mix.said, "個股 10%、0050 0%、現金 87%、其他 3%");
  assert.equal(vm.summary.mix.said, "個股 0%、0050 97%、現金 0%、其他 3%");
});

test("the make-up's parts: the engine's own fractions, by key; a share not given or not positive is 0", () => {
  const f = copy("first");
  const alloc = f["/api/view"].allocation;
  const vm = build(f, ctxOf(f));
  assert.deepEqual(vm.account.mix.parts.map((p) => p.key), ["stocks", "core", "cash", "other"]);
  for (const p of vm.account.mix.parts) assert.equal(p.share, alloc.now[p.key] > 0 ? alloc.now[p.key] : 0);
  for (const p of vm.summary.mix.parts) assert.equal(p.share, alloc.after[p.key] > 0 ? alloc.after[p.key] : 0);
  alloc.now.cash = null;
  alloc.after.core = -0.1;
  delete alloc.now.other;
  const odd = build(f, ctxOf(f));
  // a part not given is a dash and takes no room; 其他 is left out unless it is above 0
  assert.deepEqual(odd.account.mix.parts.map((p) => [p.key, p.share, p.pct]), [["stocks", alloc.now.stocks, "10%"], ["core", 0, "0%"], ["cash", 0, "—"]]);
  assert.equal(odd.summary.mix.parts[1].share, 0);
});

test("week: with no other asset there is no 其他 part; nothing above 0 is no bar at all", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.account.mix.parts.map((p) => p.label), ["個股", "0050", "現金"]);
  assert.deepEqual(vm.summary.mix.parts.map((p) => p.label), ["個股", "0050", "現金"]);
  const f = copy("week");
  f["/api/view"].allocation = { now: { stocks: 0, core: 0, cash: 0, other: 0 }, after: null };
  const none = build(f, ctxOf(f));
  assert.deepEqual([none.account.mix, none.summary.mix], [null, null]);
  delete f["/api/view"].allocation;
  assert.equal(build(f, ctxOf(f)).account.mix, null);
});

test("the account is the scorecard's own: its value, its gap to 0050 and its chart; none without a scorecard, no chart on one day", () => {
  const f = copy("week");
  const sc = scorecard.build(f, ctxOf(f)).account;
  const a = build(f, ctxOf(f)).account;
  assert.equal(a.shown, true);
  assert.equal(a.value, sc.value);
  assert.deepEqual(a.gap, sc.gap);
  assert.deepEqual(a.gap, { amount: "−6,360", pct: "−0.49%", side: "behind" });
  assert.equal(a.hasChart, true);
  assert.deepEqual(a.chart, sc.chart);
  for (const key of ["dates", "value", "benchmark"]) f["/api/scorecard"].account[key] = f["/api/scorecard"].account[key].slice(0, 1);
  const one = build(f, ctxOf(f)).account;
  assert.equal(one.shown, true);
  assert.equal(one.hasChart, false);
  assert.deepEqual(one.chart.points, []);
  // a benchmark that is not known: the value stands without a gap
  f["/api/scorecard"].account.benchmark = [null];
  assert.equal(build(f, ctxOf(f)).account.gap, null);
  // no scorecard at all: the band is the make-up alone
  f["/api/scorecard"] = null;
  const none = build(f, ctxOf(f)).account;
  assert.deepEqual({ ...none, mix: null }, { shown: false, value: "", gap: null, hasChart: false, chart: { points: [], marks: [], axis: { first: "", last: "" } }, mix: null });
  assert.deepEqual(words(none.mix), [["個股", "6%"], ["0050", "15%"], ["現金", "80%"]]);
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

test("week: a candidate that can still be picked, and draw offered only when candidates exceed the places", () => {
  const vm = vmOf("week");
  // beside the heading: the places left and the amount for each (the count of qualifying stocks is not shown)
  assert.equal(vm.places, "空位 1・每檔 51,410 元");
  assert.equal(vm.slots.free, "現在 1 個");
  assert.equal(vm.slots.amount, "約 51,410 元");
  assert.equal("count" in vm.slots, false);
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
  assert.equal(vm.places, "空位 0・每檔 87,402 元");
  assert.equal(vm.slots.candidates.length, 3);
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
  assert.equal(vm.market.trend, "未啟用");
  assert.deepEqual(vm.alerts, []);
});

test("shock: the strip and the alert alone (the history figures are on the Help page)", () => {
  const vm = vmOf("shock");
  assert.deepEqual(vm.market, { index: "117.23", dd20: "−8.7%", line: "高於", lastAlert: "12/21", trend: "未啟用" });
  assert.deepEqual(vm.alerts, [{ text: "12/21 發出急跌通知", lead: true }]);
  const f = copy("shock");
  f["/api/day"].state.market.shock.above200 = false;
  assert.equal(build(f, ctxOf(f)).market.line, "低於");
});

test("alert: the rebound day and its limit-up names (the caveat figures are on the Help page)", () => {
  const vm = vmOf("alert");
  assert.deepEqual(vm.market, { index: "120.16", dd20: "−6.4%", line: "高於", lastAlert: "12/21", trend: "未啟用" });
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
  assert.equal(build(f, ctxOf(f)).market.trend, "啟用・持有");
  f["/api/view"].core_out = true;
  assert.equal(build(f, ctxOf(f)).market.trend, "啟用・空手");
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
    assert.equal(vm.rows[0].reason, "跌破季線・自\u00a010/16");
    assert.deepEqual(vm.market, { index: "—", dd20: "—", line: "—", lastAlert: "—", trend: "—" });
    assert.deepEqual(vm.alerts, []);
    assert.equal(vm.account.mix.parts[0].pct, "8%");
    assert.equal(vm.places, "空位 3・每檔 15,639 元");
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
  assert.match(sell.reason, /依 2007\/10\/23 收盤/);
  const alert = fixture("alert");
  const vm = build(alert, { today: "2009-06-01" });
  assert.equal(vm.alerts[0].text, "2007/12/28 是起漲日");
  assert.equal(vm.market.lastAlert, "2007/12/21");
  assert.equal(build(alert, { today: alert.today }).market.lastAlert, "12/21");
});

// ---- the inspector (the column at the right of a wide window)

const viewOf = (f, key) => inspect(build(f, ctxOf(f)), key, ctxOf(f));

test("a selection survives a re-read while its row is still on the page, and is dropped when it is not", () => {
  const vm = vmOf("full");
  for (const key of ["list:sell:1101", "list:core", "cand:1102", "cand:2301"]) assert.equal(selectionOf(vm, key), key);
  for (const gone of ["list:sell:9999", "cand:9999", "sell:1101", "1101", "", null, undefined, 7]) assert.equal(selectionOf(vm, gone), null);
  assert.equal(selectionOf(null, "list:core"), null);
  // a recorded sale stays on the page as a done row under the same key; a skipped one too
  const acted = vmOf("acted");
  assert.equal(selectionOf(acted, "list:sell:2301"), "list:sell:2301");
  assert.equal(selectionOf(acted, "list:sell:2302"), "list:sell:2302");
  // the list of another day no longer has the row
  assert.equal(selectionOf(vmOf("quiet"), "list:sell:1101"), null);
});

test("nothing selected: the inspector shows the market, its figures and its alert lines", () => {
  const f = fixture("shock");
  const vm = build(f, ctxOf(f));
  for (const key of [null, undefined, "list:nothing"]) {
    const v = inspect(vm, key, ctxOf(f));
    assert.deepEqual(Object.keys(v), ["kind", "market", "alerts"]);
    assert.equal(v.kind, "market");
    assert.deepEqual(v.market, vm.market);
    assert.deepEqual(v.alerts, [{ text: "12/21 發出急跌通知", lead: true }]);
  }
});

test("a sale selected: the stock, the form of that one trade, and a holding's five facts", () => {
  const f = fixture("full");
  const v = viewOf(f, "list:sell:1101");
  assert.deepEqual([v.kind, v.key, v.name, v.named, v.code, v.href], ["list", "list:sell:1101", "台泥", true, "1101", "#/holdings/1101"]);
  assert.equal(v.href, linker(f)("1101"));
  assert.equal(v.candidate, null);
  // the form is model/fills.js's own row of that trade (the same fields the dialog shows for it)
  assert.deepEqual(v.record.row, fills.rows(f, ctxOf(f), "sell:1101")[0]);
  assert.deepEqual(Object.keys(v.record.row.fields), ["date", "shares", "price", "fee", "tax"]);
  assert.deepEqual([v.record.verb, v.record.side, v.record.shares, v.record.amount], ["賣出", "sell", "100 股", "估 19,750 元"]);
  const s = f["/api/day"].state.stocks.find((x) => x.code === "1101");
  assert.deepEqual(v.stock, {
    close: "197.5",
    closeLabel: "1/1 收盤",
    held: true,
    facts: [["賣出線", "159.37"], ["距賣出線", "+23.9%"], ["跌破日", "2007/10/16"], ["買進以來", "+36.2%"], ["同期 0050", "+9.6%"]],
  });
  assert.equal(s.exit.breached_on, "2007-10-16");
});

test("in the evening a held stock's close is the newest prices' day, not the list's", () => {
  const f = structuredClone(fixture("full"));
  f["/api/day"].state.date = "2008-01-02";
  f["/api/day"].latest = { date: "2008-01-02", kind: "provisional" };
  const v = viewOf(f, "list:sell:1101");
  assert.equal(v.stock.closeLabel, "1/2 收盤");
  // a candidate is the list's own: its close is the list day's
  assert.equal(viewOf(f, "cand:1102").stock.closeLabel, "1/1 收盤");
});

test("the 0050 row selected: its form (a buy has no tax) and the one fact 0050 has", () => {
  const v = viewOf(fixture("full"), "list:core");
  assert.deepEqual([v.kind, v.name, v.code, v.href], ["list", "元大台灣50", "0050", "#/holdings/0050"]);
  assert.deepEqual(Object.keys(v.record.row.fields), ["date", "shares", "price", "fee"]);
  assert.deepEqual([v.record.verb, v.record.side, v.record.shares, v.record.amount], ["買進", "buy", "31,584 股", "估 1,989,792 元"]);
  assert.deepEqual(v.stock, { close: "63", closeLabel: "1/1 收盤", held: false, facts: [["買進以來", "+0.6%"]] });
});

test("a candidate selected: its own row (the page's tick), no form, and a candidate's facts", () => {
  const f = fixture("week");
  const vm = build(f, ctxOf(f));
  const v = inspect(vm, "cand:2301", ctxOf(f));
  assert.deepEqual([v.kind, v.key, v.name, v.code, v.href, v.record], ["candidate", "cand:2301", "光寶科", "2301", "#/candidates/2301", null]);
  assert.equal(v.candidate, vm.slots.candidates[0]);
  assert.equal(v.candidate.tick, "pick");
  assert.deepEqual(v.stock, { close: "49.02", closeLabel: "1/1 收盤", held: false, facts: [["營收百分位", "87.5"], ["距季線", "+5.0%"], ["等級", "回測替代品"]] });
  // a 買回 candidate is a stock sold before: its detail view is the Holdings page's, its facts a candidate's
  const rebuy = viewOf(fixture("full"), "cand:1102");
  assert.deepEqual([rebuy.href, rebuy.candidate.tick], ["#/holdings/1102", ""]);
  assert.deepEqual(rebuy.stock.facts, [["營收百分位", "—"], ["距季線", "—"], ["等級", "參考"]]);
});

test("a done or skipped row selected: the stock and its facts, nothing to record", () => {
  const f = fixture("acted");
  const done = viewOf(f, "list:sell:2301");
  assert.deepEqual([done.kind, done.name, done.code, done.record, done.candidate], ["list", "光寶科", "2301", null, null]);
  // sold out by the recorded sale: the sell day and the buy-back window, from the Holdings page's own row
  assert.equal(done.href, "#/holdings/2301");
  assert.deepEqual(done.stock.facts.map(([label]) => label), ["賣出日", "買回成立", "剩餘天數"]);
  assert.equal(done.stock.facts[0][1], "5/14");
  assert.equal(done.stock.held, false);
  // skipped: still held, so a holding's facts, and still no form
  const skipped = viewOf(f, "list:sell:2302");
  assert.equal(skipped.record, null);
  assert.equal(skipped.stock.held, true);
  assert.deepEqual(skipped.stock.facts.map(([label]) => label), ["賣出線", "距賣出線", "跌破日", "買進以來", "同期 0050"]);
});

test("a buy of a stock sold before, of a ranking stock, and of a pick in no list (the form alone)", () => {
  const f = copy("week");
  const sold = viewOf(f, "list:buy:1102");
  assert.deepEqual(Object.keys(sold.record.row.fields), ["date", "shares", "price", "fee"]);
  assert.equal(sold.href, "#/holdings/1102");
  assert.deepEqual(sold.stock.facts.map(([label]) => label), ["賣出日", "買回成立", "剩餘天數"]);
  // a stock only in the day's revenue ranking: its rank and its distance to the 60-day line
  const item = f["/api/view"].items.find((i) => i.id === "buy:1102");
  const ranked = f["/api/day"].ranking.find((r) => r.code === "2305");
  item.code = "2305";
  item.name = "";
  const r = viewOf(f, "list:buy:1102");
  assert.equal(r.href, "#/candidates/2305");
  assert.equal(r.name, ranked.name);
  assert.deepEqual(r.stock.facts.map(([label]) => label), ["營收百分位", "距季線"]);
  assert.equal(r.stock.held, false);
  // a pick that is in no list has no detail view and no series: the form alone
  item.code = "9999";
  const none = viewOf(f, "list:buy:1102");
  assert.deepEqual([none.href, none.stock, none.named, none.name], [null, null, false, "9999"]);
  assert.equal(none.record.row.id, "buy:1102");
});

test("a holding whose price is from an older day: the close names that day", () => {
  const f = fixture("behind");
  const v = viewOf(f, "list:sell:6490");
  assert.equal(v.stock.closeLabel, "10/23 收盤");
  assert.equal(viewOf(f, "list:core").stock.closeLabel, "10/29 收盤");
});

test("no text of the inspector's view is NaN or null, in any scenario and for any row", () => {
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const vm = build(f, ctxOf(f));
    if (vm === null) continue;
    const keys = [null, ...vm.rows.map((r) => r.key), ...vm.slots.candidates.map((c) => `cand:${c.code}`)];
    for (const key of keys) {
      const { record, ...rest } = inspect(vm, key, ctxOf(f));
      scan(rest, `${name} ${key}`);
      if (record) scan({ verb: record.verb, shares: record.shares, amount: record.amount, fields: record.row.fields }, `${name} ${key} record`);
    }
  }
});

test("without the book the inspector still names the stock; a candidate keeps its facts", () => {
  const f = copy("week");
  f["/api/book"] = null;
  const v = viewOf(f, "cand:2301");
  assert.deepEqual(v.stock.facts.map(([label]) => label), ["營收百分位", "距季線", "等級"]);
  const sale = viewOf(f, "list:sell:1104");
  // no book: nothing says it is held, so it has no detail view to draw from
  assert.deepEqual([sale.href, sale.stock], [null, null]);
  assert.equal(sale.record.row.id, "sell:1104");
});

// ---- the page's words (formal register; every one of them lives in text.js)

test("the page's words are the formal ones, and the colloquial ones they replaced are gone", async () => {
  const { T } = await import("../web/js/text.js");
  const W = T.today;
  assert.equal(T.planSub("1/1", "正式"), "依 1/1 收盤計算・正式");
  assert.deepEqual(W.section, { list: "今日操作", slots: "候選", market: "大盤", actions: "待確認" });
  assert.deepEqual(W.head, { shares: "股數", amount: "金額（估）", reason: "原因" });
  assert.deepEqual([W.reason.proceeds, W.reason.fund], ["賣出款與現金轉入 0050", "補足買進差額"]);
  assert.deepEqual(W.summary, { after: "執行後配置", cost: "預估交易成本" });
  assert.deepEqual([T.nothingToday, W.skipped, T.act.skip, T.act.manage], ["今日無操作", "本次略過", "本次略過", "自行管理"]);
  assert.deepEqual(W.marketHead, { index: "加權報酬指數", dd20: "距 20 日高點", line: "200 日線", lastAlert: "最近一次急跌通知", trend: "趨勢規則" });
  assert.deepEqual([W.lineAbove, W.lineBelow, W.trendOff, W.trendOn("持有")], ["高於", "低於", "未啟用", "啟用・持有"]);
  assert.deepEqual(W.fact, { exitDistance: "距賣出線", lineDistance: "距季線" });
  assert.deepEqual([W.full, W.allCandidates, T.fill.openAll, T.fill.open], ["完整資料", "全部候選", "記錄全部成交", "記錄成交"]);
  assert.deepEqual([W.accountValue, T.scorecard.gap], ["帳戶總值", "相較全數持有 0050"]);
  assert.equal(W.places(0, "87,402"), "空位 0・每檔 87,402 元");
  // nothing the page's model says uses the words that were replaced
  const said = [];
  const collect = (v) => {
    if (typeof v === "string") said.push(v);
    else if (Array.isArray(v)) v.forEach(collect);
    else if (v !== null && typeof v === "object") for (const [k, x] of Object.entries(v)) if (!RAW.has(k)) collect(x);
  };
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const vm = build(f, ctxOf(f));
    if (vm === null) continue;
    collect(vm);
    for (const key of [null, ...vm.rows.map((r) => r.key), ...vm.slots.candidates.map((c) => `cand:${c.code}`)]) {
      const { record, ...rest } = inspect(vm, key, ctxOf(f));
      collect(rest);
    }
  }
  assert.ok(said.length > 100);
  for (const text of said) assert.doesNotMatch(text, /做完|這次|自己管|放回|算的|上次急跌|之上|之下|離 20|離賣出線|約（元）|清單不動它|^開・|^關$/, text);
});
