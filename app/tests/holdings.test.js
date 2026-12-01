import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as holdings from "../web/js/model/holdings.js";
import { T } from "../web/js/text.js";

const { build, detail, endpoints, takeoverDay } = holdings;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const vmOf = (name, code = null) => {
  const f = fixture(name);
  return build(f, { today: f.today, code });
};
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

// The engine's own rows and what was read are carried as received; everything else the model made is checked.
const RAW = new Set(["data", "event", "lot", "source"]);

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
    assert.ok(typeof value === "boolean" || value === null, `${where} is ${value}`);
  }
}

const row = (vm, code) => vm.stocks.find((s) => s.code === code);

test("the page reads the day, the book, the ledger, the rules and the scorecard", () => {
  assert.deepEqual(endpoints, ["/api/day", "/api/book", "/api/events", "/api/rules", "/api/scorecard"]);
});

test("week: one row per stock, lots of one code added up", () => {
  const f = fixture("week");
  const vm = vmOf("week");
  assert.deepEqual(vm.stocks.map((s) => s.code), ["1103", "1104", "2403"]);
  for (const s of vm.stocks) {
    const lots = f["/api/book"].lots.filter((l) => l.code === s.code);
    assert.deepEqual(s.lots, lots.map((l) => l.lot));
    assert.equal(s.shares, lots.reduce((n, l) => n + l.shares, 0).toLocaleString("en-US"));
  }
  assert.equal(row(vm, "2403").shares, "1,065");
});

test("week: a row shows the engine's figures, formatted", () => {
  const r = row(vmOf("week"), "1103");
  assert.equal(r.name, "嘉泥");
  assert.equal(r.named, true);
  assert.equal(r.close, "86");
  assert.equal(r.closeDay, "");
  assert.equal(r.line, "83.05");
  assert.equal(r.distance, "+3.6%");
  assert.equal(r.since, "+8.9%");
  assert.equal(r.core, "+5.9%");
  assert.equal(r.rank, "—");
  assert.equal(r.breach, "—");
  assert.equal(r.breachedToday, false);
  assert.equal(r.untested, false);
  assert.equal(r.managed, false);
});

test("the stock that broke its line today is marked for the sell colour", () => {
  const week = vmOf("week");
  assert.deepEqual(week.stocks.filter((s) => s.breachedToday).map((s) => s.code), ["1104"]);
  assert.equal(row(week, "1104").breach, "1/1");
  assert.equal(row(week, "1104").distance, "−1.4%");
  // 2403 broke its line on the day it was bought: a date, not the list day
  assert.equal(row(week, "2403").breach, "2007/12/26");
  assert.equal(row(week, "2403").breachedToday, false);
  const first = vmOf("first");
  assert.deepEqual(first.stocks.filter((s) => s.breachedToday).map((s) => s.code), ["2304"]);
  assert.deepEqual(first.stocks.map((s) => s.breach), ["3/11", "3/11", "5/6", "5/13", "2007/6/19", "2007/10/9"]);
});

test("a self-managed stock says so and offers the way back", () => {
  const vm = vmOf("week");
  const r = row(vm, "2403");
  assert.equal(r.managed, true);
  assert.equal(r.untested, true);
  assert.equal(row(vm, "1103").managed, false);
  assert.equal(row(vm, "1104").managed, false);
});

test("0050 has its own line: shares, close and the return since it was bought", () => {
  const vm = vmOf("week");
  assert.equal(vm.core.code, "0050");
  assert.equal(vm.core.name, "元大台灣50");
  assert.equal(vm.core.shares, "3,000");
  assert.equal(vm.core.close, "63");
  assert.equal(vm.core.since, "+0.5%");
  assert.ok(!vm.stocks.some((s) => s.code === "0050"));
  assert.equal(vmOf("first").core, null);
});

test("sold: sessions left in the 120-session window and the level from the rule file", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.sold, [
    { code: "1102", name: "亞泥", named: true, sellDate: "2007/12/28", metOn: "2007/12/31", left: "118", level: "參考" },
    { code: "2401", name: "凌陽", named: true, sellDate: "2007/12/26", metOn: "—", left: "116", level: "參考" },
  ]);
  assert.deepEqual(vmOf("quiet").sold, []);
});

test("acted: stocks sold after the list are listed as sold with no figures yet", () => {
  const vm = vmOf("acted");
  assert.deepEqual(vm.sold.map((s) => [s.code, s.sellDate, s.metOn, s.left, s.level]),
    [["2301", "5/14", "—", "—", "參考"], ["2304", "5/14", "—", "—", "參考"]]);
  assert.deepEqual(vm.stocks.map((s) => s.code), ["2302", "2303", "2401", "2403"]);
});

test("acted: a lot entered again keeps its stock's close and line, its own figures are not known", () => {
  const r = row(vmOf("acted"), "2303");
  assert.deepEqual(r.lots, ["open-3b"]);
  assert.equal(r.close, "47.64");
  assert.equal(r.line, "47.89");
  assert.equal(r.since, "—");
  assert.equal(r.core, "—");
  assert.equal(r.breach, "—");
});

test("behind: the lagging stock shows the day its data end", () => {
  const vm = vmOf("behind");
  const r = row(vm, "6490");
  assert.equal(r.closeDay, "10/23");
  assert.equal(r.close, "140");
  assert.equal(r.line, "152.04");
  assert.equal(r.since, "—");
  assert.equal(r.untested, false);
  assert.equal(row(vm, "1103").closeDay, "");
});

test("full: an OTC holding is a row like any other", () => {
  const r = row(vmOf("full"), "6488");
  assert.equal(r.name, "環球晶");
  assert.equal(r.close, "430");
  assert.equal(r.line, "415.25");
});

test("other assets are the book's: a value the book does not have is a dash; cash is the book's", () => {
  const vm = vmOf("first");
  assert.deepEqual(vm.others, [{ key: "00679B", name: "元大美債20年", shares: "2,000", value: "—" }]);
  assert.equal(vm.cash, "2,000,000");
  // the book edited after the list was made: the list's figure is never shown
  const f = structuredClone(fixture("acted"));
  f["/api/book"].others = [{ key: "00679B", name: "元大美債20年", shares: 4000, value: null }];
  assert.deepEqual(build(f, { today: f.today, code: null }).others, [{ key: "00679B", name: "元大美債20年", shares: "4,000", value: "—" }]);
  f["/api/book"].others = [{ key: "X1", name: "", shares: null, value: 12345 }];
  assert.deepEqual(build(f, { today: f.today, code: null }).others, [{ key: "X1", name: "X1", shares: "—", value: "12,345" }]);
});

test("no stock held: one line; no list: the book with a dash for every market figure", () => {
  for (const name of ["setup", "nodata"]) {
    const vm = vmOf(name);
    assert.deepEqual(vm.stocks, [], name);
    assert.equal(vm.noStocks, "沒有持有個股", name);
    assert.equal(vm.core, null, name);
    assert.equal(vm.hasDay, false, name);
    assert.equal(vm.cash, "0", name);
  }
  assert.equal(vmOf("week").noStocks, "");
});

test("no list: the book's lots are rows with a dash for every market figure", () => {
  const f = structuredClone(fixture("week"));
  f["/api/day"] = null;
  const vm = build(f, { today: f.today, code: null });
  assert.equal(vm.hasDay, false);
  assert.deepEqual(vm.stocks.map((s) => [s.code, s.name, s.shares, s.close, s.line, s.since, s.breach]), [
    ["1103", "1103", "100", "—", "—", "—", "—"],
    ["1104", "1104", "100", "—", "—", "—", "—"],
    ["2403", "2403", "1,065", "—", "—", "—", "—"],
  ]);
  assert.equal(row(vm, "2403").managed, true);
  assert.equal(vm.core.shares, "3,000");
  assert.equal(vm.core.close, "—");
  assert.deepEqual(vm.sold.map((s) => [s.code, s.sellDate, s.left]), [["1102", "2007/12/28", "—"], ["2401", "2007/12/26", "—"]]);
});

test("the detail route: a held, a sold and the core code open a detail; any other code does not", () => {
  assert.equal(vmOf("week").detail, null);
  const held = vmOf("week", "1103").detail;
  assert.equal(held.kind, "stock");
  assert.equal(held.code, "1103");
  assert.equal(held.name, "嘉泥");
  assert.equal(vmOf("week", "1102").detail.kind, "sold");
  assert.equal(vmOf("week", "0050").detail.kind, "core");
  for (const code of ["9999", "2301", "", "__proto__"]) assert.equal(vmOf("week", code).detail, null, code);
  assert.equal(vmOf("week", "9999").asked, "9999");
  assert.equal(vmOf("week").asked, null);
});

test("detail: a lot with its own figures, and the stock's ledger lines with what can be voided", () => {
  const d = vmOf("week", "1103").detail;
  assert.deepEqual(d.lots.map((l) => [l.lot, l.buyDate, l.shares, l.cost, l.since, l.core, l.onPrice, l.breach, l.atEntry, l.opening, l.seq]),
    [["open-2", "2007/9/25", "100", "70", "+8.9%", "+5.9%", "+22.9%", "—", "否", true, 3]]);
  assert.deepEqual(vmOf("week", "2403").detail.lots.map((l) => [l.breach, l.atEntry]), [["2007/12/26", "是"]]);
  assert.deepEqual(d.lines.map((l) => [l.seq, l.date, l.kind, l.shares, l.price, l.voided, l.canVoid]),
    [[3, "2007/12/24", "接手時", "100", "70", false, true]]);
  const acted = vmOf("acted", "2303").detail;
  assert.deepEqual(acted.lines.map((l) => [l.seq, l.voided, l.canVoid]), [[4, true, false], [13, false, true]]);
  const sold = vmOf("week", "1102").detail;
  assert.deepEqual(sold.lots, []);
  assert.deepEqual(sold.lines.map((l) => [l.seq, l.kind, l.price]), [[6, "接手時", "90"], [17, "賣出", "136"], [18, "勾選", "—"]]);
});

test("chart: the series as points and the ledger's buys and sells as marks", () => {
  const f = fixture("week");
  const one = detail("1102", f.series["1102"], f);
  assert.equal(one.chart.points.length, 250);
  assert.deepEqual(one.chart.points[0], { date: "2007-01-17", price: f.series["1102"].price[0], line: null });
  assert.deepEqual(one.chart.marks, [{ date: "2007-05-22", side: "buy" }, { date: "2007-12-28", side: "sell" }]);
  // a voided line leaves no mark; an open without a buy date is marked on its own date
  const acted = fixture("acted");
  assert.deepEqual(detail("2303", acted.series["2303"], acted).chart.marks, [{ date: "2008-02-27", side: "buy" }]);
  assert.deepEqual(detail("2304", acted.series["2304"], acted).chart.marks,
    [{ date: "2008-05-13", side: "buy" }, { date: "2008-05-14", side: "sell" }]);
  assert.deepEqual(detail("1103", null, f).chart.points, []);
});

test("detail facts: a notice, the sell line and the crowd warning with their figures; no caveat (on the Help page)", () => {
  const f = fixture("week");
  const facts = detail("1103", f.series["1103"], f).facts;
  assert.deepEqual(facts.map((x) => x.title), ["賣出線", "營收", "注意股與處置股", "擁擠警示"]);
  const [exit, revenue, notices, crowd] = facts;
  assert.deepEqual(exit.rows, [["賣出線", "83.05"], ["離賣出線", "+3.6%"], ["等級", "通過"]]);
  for (const x of facts) assert.deepEqual(Object.keys(x), ["title", "rows"]);
  // a month, not the raw "2007-11" (D8); no today given: the month alone, as md() does
  assert.deepEqual(revenue.rows, [["月份", "11 月"], ["營收百分位", "—"], ["創 12 個月新高", "—"], ["等級", "通過"]]);
  assert.deepEqual(notices.rows, [["處置股", "12/31–1/11・第一次處置"]]);
  assert.deepEqual(crowd.rows, [["事件日", "—"], ["擁擠分數", "—"], ["最擁擠的三分之一", "否"], ["等級", "參考"]]);
});

test("detail facts: an OTC stock's crowd warning and 0050 carry no caveat", () => {
  const full = fixture("full");
  const crowd = detail("6488", full.series["6488"], full).facts.find((x) => x.title === "擁擠警示");
  assert.deepEqual(Object.keys(crowd), ["title", "rows"]);
  const week = fixture("week");
  const core = detail("0050", week.series["0050"], week).facts;
  assert.deepEqual(core.map((x) => x.title), ["營收", "注意股與處置股"]);
  assert.deepEqual(core[1].rows, [["注意股與處置股", "沒有"]]);
  const coreVm = vmOf("week", "0050").detail;
  assert.equal(coreVm.caveats, undefined);
});

test("detail facts: a sold stock shows its buy-back condition, not a sell line", () => {
  const f = fixture("week");
  const facts = detail("1102", f.series["1102"], f, f.today).facts;
  assert.deepEqual(facts.map((x) => x.title), ["買回", "營收", "注意股與處置股"]);
  assert.deepEqual(facts[0].rows, [["條件成立", "2007/12/31"], ["還剩交易日", "118"], ["窗口結束", "—"], ["等級", "參考"]]);
});

test("detail facts: without a list there is nothing to show", () => {
  const f = structuredClone(fixture("week"));
  f["/api/day"] = null;
  assert.deepEqual(detail("1103", null, f).facts, []);
});

test("a correction of the starting position uses the first value day, not today", () => {
  assert.equal(takeoverDay(fixture("week")), "2007-12-24");
  assert.equal(takeoverDay(fixture("full")), "2007-12-21");
  // without a scorecard: the earliest opening position or cash line that was not voided
  const f = structuredClone(fixture("acted"));
  f["/api/scorecard"] = null;
  assert.equal(takeoverDay(f), "2008-05-13");
  // the earliest live line that carries money: a buy counts, a voided open and an idea do not
  const w = structuredClone(fixture("week"));
  w["/api/scorecard"] = null;
  w["/api/events"] = w["/api/events"].filter((e) => [2, 8, 13, 16].includes(e.seq)).concat([{ type: "void", target: 2, seq: 30, date: "2008-01-02" }]);
  assert.equal(takeoverDay(w), "2007-12-26");
  assert.equal(takeoverDay(fixture("setup")), null);
  assert.equal(takeoverDay(fixture("nodata")), null);
  assert.equal(vmOf("week").takeover, "2007-12-24");
});

test("no model text is NaN or null", () => {
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const vm = build(f, { today: f.today, code: null });
    scan(vm, name);
    const codes = [...vm.stocks.map((s) => s.code), ...vm.sold.map((s) => s.code), ...(vm.core ? [vm.core.code] : [])];
    for (const code of codes) {
      scan(build(f, { today: f.today, code }).detail, `${name}:${code}`);
      const d = detail(code, f.series[code] || null, f);
      scan(d.facts, `${name}:${code}.facts`);
      for (const p of d.chart.points) {
        assert.ok(typeof p.date === "string");
        assert.ok(p.price === null || Number.isFinite(p.price));
        assert.ok(p.line === null || Number.isFinite(p.line));
      }
    }
  }
});

test("a name that is empty or missing shows the code alone", () => {
  const f = structuredClone(fixture("week"));
  for (const s of f["/api/day"].state.stocks) if (s.code === "1103") s.name = "";
  for (const s of f["/api/day"].state.stocks) if (s.code === "1104") s.name = null;
  const vm = build(f, { today: f.today, code: null });
  assert.deepEqual([row(vm, "1103").name, row(vm, "1103").named], ["1103", false]);
  assert.deepEqual([row(vm, "1104").name, row(vm, "1104").named], ["1104", false]);
});

test("no model text says today for the list day", () => {
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const text = JSON.stringify(build(f, { today: f.today, code: null }), (k, v) => (k === "data" ? undefined : v));
    assert.doesNotMatch(text, /今天/, name);
  }
});

// A copy of week's data with a second lot of 1103 (bought 12/27, under its line that day), each lot breaking its line
// on the given day.
function twoLots(firstBreach, secondBreach) {
  const f = structuredClone(fixture("week"));
  f["/api/book"].lots.push({ buy_date: "2007-12-27", code: "1103", cost: 80, lot: "b-2007-12-27-1103", shares: 200,
    source: { idea: null, kind: "manual", plan_date: null } });
  const stocks = f["/api/day"].state.stocks;
  const a = stocks.find((s) => s.input.id === "open-2");
  const b = structuredClone(a);
  b.input = { ...a.input, id: "b-2007-12-27-1103", buy_date: "2007-12-27", shares: 200, price: 80 };
  a.exit.breached_on = firstBreach;
  b.exit.breached_on = secondBreach;
  b.exit.breached_at_entry = true;
  stocks.push(b);
  return f;
}

test("two lots of one code: a lot that broke its line on the list day marks the row; else the earliest breach", () => {
  let f = twoLots("2007-12-31", "2008-01-01");
  let r = build(f, { today: f.today, code: null }).stocks.find((s) => s.code === "1103");
  assert.equal(r.shares, "300");
  assert.equal(r.breach, "1/1");
  assert.equal(r.breachedToday, true);
  f = twoLots("2007-12-31", "2007-12-28");
  r = build(f, { today: f.today, code: null }).stocks.find((s) => s.code === "1103");
  assert.equal(r.breach, "2007/12/28");
  assert.equal(r.breachedToday, false);
  f = twoLots(null, "2007-12-28");
  assert.equal(build(f, { today: f.today, code: null }).stocks.find((s) => s.code === "1103").breach, "2007/12/28");
});

test("two lots of one code: the detail lists each lot's breach and whether it was bought under its line", () => {
  const f = twoLots("2007-12-31", "2008-01-01");
  const d = build(f, { today: f.today, code: "1103" }).detail;
  assert.deepEqual(d.lots.map((l) => [l.lot, l.breach, l.atEntry]), [["open-2", "2007/12/31", "否"], ["b-2007-12-27-1103", "1/1", "是"]]);
  const exit = detail("1103", null, f).facts[0];
  assert.deepEqual(exit.rows.map(([k]) => k), ["賣出線", "離賣出線", "等級"]);
});

test("a later year's today: every day on the page carries its year (ruling R25)", () => {
  const f = fixture("acted");
  const later = build(f, { today: "2009-06-01", code: "2303" });
  assert.ok(later.stocks.every((s) => s.breach === "—" || /^\d{4}\//.test(s.breach)));
  assert.ok(later.detail.lots.every((l) => /^\d{4}\//.test(l.buyDate)));
  assert.ok(later.detail.lines.every((l) => /^\d{4}\//.test(l.date)));
  const same = build(f, { today: f.today, code: "2303" });
  assert.ok(same.detail.lines.some((l) => /^\d{1,2}\/\d{1,2}$/.test(l.date)));
});

test("the tables say whether any day in them carries a year (the day columns are then wide enough in every row)", () => {
  const week = fixture("week");
  assert.equal(build(week, { today: week.today, code: null }).years, true);           // breaches of 2007, today 2008
  const quiet = fixture("quiet");
  assert.equal(build(quiet, { today: quiet.today, code: null }).years, false);
  const acted = fixture("acted");
  assert.equal(build(acted, { today: acted.today, code: "2303" }).detail.years, false);  // every day in 2008
  assert.equal(build(acted, { today: acted.today, code: "2401" }).detail.years, true);   // a lot bought in 2007
  const later = build(quiet, { today: "2009-06-01", code: "0050" });
  // quiet's list shows no day at all (no breach, nothing sold); its 0050 lot's days now carry their year
  assert.deepEqual([later.years, later.detail.years], [false, true]);
});

test("the detail's revenue month is a month, never the engine's raw text (D8)", () => {
  const f = fixture("week");
  const code = f["/api/day"].state.stocks.find((s) => s.role === "holding" && s.revenue && s.revenue.month).code;
  const facts = detail(code, null, f, f.today).facts;
  const revenue = facts.find((x) => x.title === T.holdings.fact.revenue);
  const [, shown] = revenue.rows.find(([label]) => label === T.holdings.fact.month);
  assert.match(shown, /^\d{1,2} 月$|^\d{4} 年 \d{1,2} 月$/);
  assert.doesNotMatch(shown, /-/);
  // the same holding read a year later carries its year
  assert.match(detail(code, null, f, "2009-06-01").facts.find((x) => x.title === T.holdings.fact.revenue)
    .rows.find(([label]) => label === T.holdings.fact.month)[1], /^\d{4} 年 \d{1,2} 月$/);
});

test("the percentile column is called 營收百分位 on every page (ruling R32)", () => {
  const word = T.candidates.head.rank;
  assert.equal(word, "營收百分位");
  for (const w of [T.holdings.head.rank, T.ideas.head.rank, T.today.candidateHead.rank, T.holdings.fact.rank]) assert.equal(w, word);
});
