import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as ideas from "../web/js/model/ideas.js";
import { T } from "../web/js/text.js";

const { build, endpoints, registerForm, buyForm, endForm, belowLine } = ideas;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const vmOf = (f) => build(f, { today: f.today });
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();
const I = T.ideas;

// What was read and the book's own idea rows are carried as received; everything else the model made is checked.
const RAW = new Set(["data", "idea"]);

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

const row = (vm, code) => vm.open.find((r) => r.code === code);
const ctxOf = (f) => ({ today: f.today });

test("the page reads the book, the day, the view, the ledger and the scorecard", () => {
  assert.deepEqual(endpoints, ["/api/book", "/api/day", "/api/view", "/api/events", "/api/scorecard"]);
});

test("no model text is NaN or null, in every scenario", () => {
  for (const name of SCENARIOS) {
    const f = fixture(name);
    const vm = vmOf(f);
    if (vm === null) continue;
    scan(vm, name);
    for (const r of vm.open) {
      scan(buyForm(f, ctxOf(f), r).facts, `${name}.buy.${r.code}`);
      scan(endForm(f, ctxOf(f), r).facts, `${name}.end.${r.code}`);
    }
    scan(registerForm(f, ctxOf(f)).initial, `${name}.register`);
  }
});

test("without a readable book there is no page", () => {
  const f = fixture("week");
  f["/api/book"] = null;
  assert.equal(vmOf(f), null);
});

test("week: the live ideas in the book's order with the state's figures", () => {
  const vm = vmOf(fixture("week"));
  assert.deepEqual(vm.open.map((r) => [r.id, r.code]), [["i1", "2403"], ["i2", "1109"]]);
  const i2 = row(vm, "1109");
  assert.equal(i2.name, "信大");
  assert.equal(i2.named, true);
  assert.equal(i2.date, "2007/12/25");
  assert.equal(i2.source, "新聞");
  assert.equal(i2.reason, "新產能開出");
  assert.equal(i2.wrongIf, "毛利率下滑");
  assert.deepEqual(i2.since, { stock: "+5.1%", core: "+0.4%" });
  assert.equal(i2.rank, "—");
  // the two ideas move differently over the same period
  assert.deepEqual(row(vm, "2403").since, { stock: "−0.1%", core: "+0.4%" });
});

test("week: state words — bought, untested, crowded", () => {
  const vm = vmOf(fixture("week"));
  const i1 = row(vm, "2403");
  assert.equal(i1.bought, true);
  assert.equal(i1.held, true);
  assert.deepEqual(i1.marks, [I.state.bought, I.state.untested]);
  const i2 = row(vm, "1109");
  assert.equal(i2.bought, false);
  assert.equal(i2.crowd, true);
  assert.equal(i2.notices, false);
  assert.deepEqual(i2.marks, [I.state.crowd]);
});

test("week: 1109 can be bought from; 2403 is held so it cannot", () => {
  const vm = vmOf(fixture("week"));
  assert.equal(row(vm, "1109").canBuy, true);
  assert.equal(row(vm, "1109").cannotBuyWhy, "");
  assert.equal(row(vm, "2403").canBuy, false);
  assert.equal(row(vm, "2403").cannotBuyWhy, I.why.held);
});

test("full: with no free place the idea cannot be bought and says why", () => {
  const vm = vmOf(fixture("full"));
  const r = row(vm, "2303");
  assert.equal(r.canBuy, false);
  assert.equal(r.cannotBuyWhy, I.why.noPlace);
  assert.equal(r.rank, "62.5");
  assert.deepEqual(r.since, { stock: "−0.2%", core: "+0.5%" });
});

test("full: an idea of a code no database has shows its code alone and dashes", () => {
  const r = row(vmOf(fixture("full")), "2330");
  assert.equal(r.name, "2330");
  assert.equal(r.named, false);
  assert.deepEqual(r.since, { stock: "—", core: "—" });
  assert.equal(r.rank, "—");
  assert.deepEqual(r.marks, []);
  assert.equal(r.canBuy, false);
});

test("the stock cap comes before the free places, both read from the list", () => {
  const f = fixture("week");
  f["/api/day"].plan.slots.cap_reached = true;
  f["/api/view"].slots.free = 0;
  assert.equal(row(vmOf(f), "1109").cannotBuyWhy, I.why.cap);
});

test("ending an idea with a waiting pick says the pick stays", () => {
  const f = fixture("acted");
  const r = row(vmOf(f), "2330");
  assert.deepEqual(endForm(f, ctxOf(f), r).facts, [["", T.ideaEndConfirm], ["", I.endKeepsPick("5/13")]]);
});

test("no list yet: nothing can be bought, the book's ideas are still listed", () => {
  const f = fixture("week");
  f["/api/view"] = null;
  f["/api/day"] = null;
  const vm = vmOf(f);
  assert.equal(vm.hasDay, false);
  const r = row(vm, "1109");
  assert.equal(r.canBuy, false);
  assert.equal(r.cannotBuyWhy, I.why.noList);
  assert.deepEqual(r.since, { stock: "—", core: "—" });
  assert.equal(r.rank, "—");
  // bought still comes from the scorecard
  assert.equal(row(vm, "2403").bought, true);
});

test("bought falls back to the ledger when the scorecard has no word on it", () => {
  const f = fixture("week");
  f["/api/scorecard"] = null;
  const vm = vmOf(f);
  assert.equal(row(vm, "2403").bought, true);
  assert.equal(row(vm, "1109").bought, false);
  assert.deepEqual(vm.ended, []);
});

test("acted: the idea ticked after the list is waiting and not offered again", () => {
  const vm = vmOf(fixture("acted"));
  const r = row(vm, "2330");
  assert.equal(r.waiting, true);
  assert.ok(r.marks.includes(I.state.waiting));
  assert.equal(r.canBuy, false);
  assert.equal(r.cannotBuyWhy, I.why.waiting);
  assert.equal(r.noPrice, true);
});

test("an expired pick of the book does not make an idea waiting", () => {
  // full after the 1101 sale (one place free) with an idea of 1102, whose buy-back pick of 2007-12-25 has expired
  const f = fixture("full");
  f["/api/view"].slots.free = 1;
  f["/api/book"].ideas.push({ id: "idea-2008-01-02-1102", code: "1102", date: "2008-01-02", source: "x", reason: "", wrong_if: "" });
  assert.ok(f["/api/book"].picks.some((p) => p.code === "1102" && p.plan_date !== f["/api/view"].plan_date));
  const r = row(vmOf(f), "1102");
  assert.equal(r.waiting, false);
  assert.equal(r.canBuy, true);
});

test("waiting is what the list counts: this list's pick, a buy row, a no-price issue, a picked candidate", () => {
  const base = () => {
    const f = fixture("week");
    f["/api/view"].slots.free = 1;
    return f;
  };
  const f1 = base();
  f1["/api/book"].picks.push({ code: "1109", plan_date: "2008-01-01", kind: "idea", amount: 1, by: "user", idea: "i2", date: "2008-01-02" });
  assert.equal(row(vmOf(f1), "1109").waiting, true);
  const f2 = base();
  f2["/api/view"].items.push({ id: "buy:1109", action: "buy", code: "1109" });
  assert.equal(row(vmOf(f2), "1109").waiting, true);
  const f3 = base();
  f3["/api/view"].issues.push({ code: "1109", status: "no_price" });
  assert.equal(row(vmOf(f3), "1109").waiting, true);
  const f4 = base();
  f4["/api/view"].candidates.push({ code: "1109", kind: "entry", picked: true, can_pick: false });
  assert.equal(row(vmOf(f4), "1109").waiting, true);
  assert.equal(row(vmOf(base()), "1109").waiting, false);
});

test("a list whose plan cannot be read: nothing is offered", () => {
  const f = fixture("week");
  f["/api/day"] = null;
  const r = row(vmOf(f), "1109");
  assert.equal(r.canBuy, false);
  assert.equal(r.cannotBuyWhy, I.why.noPlan);
});

test("an idea the list has no price for is offered, and the confirmation says when the buy appears", () => {
  const f = fixture("week");
  delete f["/api/day"].plan.closes["1109"];
  const r = row(vmOf(f), "1109");
  assert.equal(r.noPrice, true);
  assert.equal(r.canBuy, true);
  assert.deepEqual(buyForm(f, ctxOf(f), r).facts.map(([, v]) => v).slice(0, 1), [T.ideaNoPrice]);
});

test("the buy confirmation: the per-stock amount and the pick it sends (whether it is in the back-test is on the Help page)", () => {
  const f = fixture("week");
  const r = row(vmOf(f), "1109");
  const form = buyForm(f, ctxOf(f), r);
  assert.equal(form.title, I.buyTitle("信大 1109"));
  assert.equal(form.submit, I.act.buy);
  assert.deepEqual(form.facts, [[I.amountLabel, I.amount("51,410")]]);
  const built = form.build(form.initial);
  assert.deepEqual(built.events, [{
    type: "pick", date: "2008-01-02", code: "1109", plan_date: "2008-01-01", kind: "idea",
    amount: f["/api/view"].slots.amount, by: "user", idea: "i2",
  }]);
});

test("below the line: the ranking's line distance, else the series' last point on the list day", () => {
  const planDate = "2008-01-01";
  const rank = (d) => [{ code: "2303", line_distance: d }];
  const series = (date, price, line) => ({ code: "2303", dates: ["2007-12-31", date], price: [1, price], line: [1, line] });
  // (1) the ranking settles it
  assert.equal(belowLine({ code: "2303", ranking: rank(-0.0088), series: null, planDate }), true);
  assert.equal(belowLine({ code: "2303", ranking: rank(0.02), series: series(planDate, 40, 50), planDate }), false);
  // (2) not in the ranking: the series' last point, only when it is the list day's and both figures are there
  assert.equal(belowLine({ code: "2303", ranking: [], series: series(planDate, 46.2, 46.6), planDate }), true);
  assert.equal(belowLine({ code: "2303", ranking: [], series: series(planDate, 47, 46.6), planDate }), false);
  assert.equal(belowLine({ code: "2303", ranking: [], series: series("2007-12-31", 46.2, 46.6), planDate }), false);
  assert.equal(belowLine({ code: "2303", ranking: [], series: series(planDate, 46.2, null), planDate }), false);
  assert.equal(belowLine({ code: "2303", ranking: [], series: null, planDate }), false);
  assert.equal(belowLine({ code: "2303", ranking: null, series: null, planDate: null }), false);
});

test("full: 2303 is below its line by the ranking, on its row and in its confirmation", () => {
  const f = fixture("full");
  const r = row(vmOf(f), "2303");
  assert.equal(r.belowLine, true);
  assert.equal(r.lineSettled, true);
  assert.ok(r.marks.includes(I.state.belowLine));
  assert.deepEqual(buyForm(f, ctxOf(f), r).facts.map(([, v]) => v).slice(0, 1), [T.ideaBelowLine]);
});

test("week: 1109 is not in the ranking; its confirmation reads the series fetched when it opens", () => {
  const f = fixture("week");
  const r = row(vmOf(f), "1109");
  assert.equal(r.belowLine, false);
  assert.equal(r.lineSettled, false);
  // the fixture's own series of 1109 ends on the list day above its line: the amount alone
  assert.deepEqual(buyForm(f, ctxOf(f), r, f.series["1109"]).facts.map(([, v]) => v), [I.amount("51,410")]);
  const below = structuredClone(f.series["1109"]);
  below.line[below.line.length - 1] = below.price[below.price.length - 1] + 1;
  assert.deepEqual(buyForm(f, ctxOf(f), r, below).facts.map(([, v]) => v).slice(0, 1), [T.ideaBelowLine]);
});

test("ending an idea: a confirmation, then idea_end with its id", () => {
  const f = fixture("week");
  const r = row(vmOf(f), "1109");
  const form = endForm(f, ctxOf(f), r);
  assert.equal(form.title, I.endTitle("信大 1109"));
  assert.deepEqual(form.facts, [["", T.ideaEndConfirm]]);
  assert.deepEqual(form.build(form.initial).events, [{ type: "idea_end", date: "2008-01-02", id: "i2" }]);
});

test("week: the ended idea is listed from the scorecard, with no return", () => {
  const vm = vmOf(fixture("week"));
  assert.deepEqual(vm.ended, [{
    // the name from the day, as the Candidates page shows it (D12)
    id: "i3", code: "2304", name: "台光", named: true, date: "2007/12/25", source: "電視", bought: I.boughtWord.no,
    since: { stock: "—", core: "—" },
  }]);
  assert.equal(vm.empty, false);
});

test("first and quiet: no idea at all", () => {
  for (const name of ["first", "quiet"]) {
    const vm = vmOf(fixture(name));
    assert.deepEqual(vm.open, [], name);
    assert.deepEqual(vm.ended, [], name);
    assert.equal(vm.empty, true, name);
  }
});

// ---- registering

const filled = (form, values) => form.build({ ...form.initial, ...values });

test("the registration form: five fields, the date prefilled with the server's today", () => {
  const f = fixture("week");
  const form = registerForm(f, ctxOf(f));
  assert.equal(form.title, I.register);
  assert.deepEqual(form.fields.map((x) => x.name), ["code", "date", "source", "reason", "wrongIf"]);
  // the user's own sentences are written in two-row text areas
  assert.deepEqual(form.fields.map((x) => x.kind), ["text", "text", "text", "area", "area"]);
  assert.deepEqual(form.initial, { code: "", date: "2008-01-02", source: "", reason: "", wrongIf: "" });
  assert.equal(registerForm(f, ctxOf(f), "2301").initial.code, "2301");
});

test("opened with no context, 來源 and 理由 start empty", () => {
  const f = fixture("week");
  for (const start of [undefined, "", "2301", { code: "2301" }, null]) {
    const { initial } = registerForm(f, ctxOf(f), start);
    assert.deepEqual([initial.source, initial.reason], ["", ""], String(start));
  }
});

test("opened from a row that knows why: 來源 and 理由 filled in, both editable, the record as before", () => {
  const f = fixture("week");
  const form = registerForm(f, ctxOf(f), { code: "2301", source: "新候選", reason: "股價創 120 日新高" });
  assert.deepEqual(form.initial, { code: "2301", date: "2008-01-02", source: "新候選", reason: "股價創 120 日新高", wrongIf: "" });
  assert.deepEqual(form.fields.filter((x) => ["source", "reason"].includes(x.name)).map((x) => x.kind), ["text", "area"]);
  assert.deepEqual(form.build(form.initial).events, [{
    type: "idea", date: "2008-01-02", id: "idea-2008-01-02-2301", code: "2301", source: "新候選", reason: "股價創 120 日新高",
    wrong_if: "",
  }]);
  const edited = filled(form, { source: "朋友", reason: "" });
  assert.deepEqual([edited.events[0].source, edited.events[0].reason], ["朋友", ""]);
  assert.deepEqual(filled(form, { source: " " }), { errors: { source: I.check.source } });
});

test("registering builds the idea event as the server takes it", () => {
  const f = fixture("week");
  const built = filled(registerForm(f, ctxOf(f)), { code: "2330", source: " 朋友 ", reason: "營收連續創高", wrongIf: "跌破季線" });
  assert.deepEqual(built.events, [{
    type: "idea", date: "2008-01-02", id: "idea-2008-01-02-2330", code: "2330", source: "朋友", reason: "營收連續創高",
    wrong_if: "跌破季線",
  }]);
  const earlier = filled(registerForm(f, ctxOf(f)), { code: "2330", date: "2007-12-30", source: "自己" });
  assert.deepEqual(earlier.events, [{
    type: "idea", date: "2007-12-30", id: "idea-2007-12-30-2330", code: "2330", source: "自己", reason: "", wrong_if: "",
  }]);
});

test("a code typed full-width is the stock's own code", () => {
  const f = fixture("quiet");
  const built = filled(registerForm(f, ctxOf(f)), { code: "１１０９", source: "新聞" });
  assert.equal(built.events[0].code, "1109");
});

test("a mistake marks its field and nothing is built", () => {
  const f = fixture("week");
  const form = registerForm(f, ctxOf(f));
  assert.deepEqual(filled(form, { code: "台積電", source: "x" }), { errors: { code: T.check.codeForm } });
  assert.deepEqual(filled(form, { code: "", source: "x" }), { errors: { code: T.check.code } });
  assert.deepEqual(filled(form, { code: "2330", date: "2008-01-03", source: "x" }), { errors: { date: T.check.future } });
  assert.deepEqual(filled(form, { code: "2330", date: "2008-02-30", source: "x" }), { errors: { date: T.check.date } });
  assert.deepEqual(filled(form, { code: "2330", source: "  " }), { errors: { source: I.check.source } });
  const long = "長".repeat(501);
  assert.deepEqual(filled(form, { code: "2330", source: "x", reason: long, wrongIf: long }),
    { errors: { reason: I.check.tooLong(500), wrongIf: I.check.tooLong(500) } });
  assert.ok(filled(form, { code: "2330", source: "x", reason: "長".repeat(500) }).events);
});

test("a code that already has a live idea is refused, naming that idea's date", () => {
  const f = fixture("week");
  const form = registerForm(f, ctxOf(f));
  assert.deepEqual(filled(form, { code: "1109", source: "x" }), { errors: { code: I.check.duplicate("2007-12-25") } });
  // an ended idea's code may be registered again
  assert.ok(filled(form, { code: "2304", source: "x" }).events);
});

test("a later year's today: an idea's day carries its year (ruling R25)", () => {
  const f = fixture("week");
  const vm = build(f, { today: "2009-06-01" });
  assert.deepEqual(vm.open.map((r) => r.date), ["2007/12/25", "2007/12/25"]);
  assert.deepEqual(vm.ended.map((r) => r.date), ["2007/12/25"]);
  const acted = fixture("acted");
  assert.deepEqual(build(acted, { today: acted.today }).open.map((r) => r.date), ["5/14"]);
});

test("the idea lists say whether any day in them carries a year", () => {
  const f = fixture("week");
  assert.equal(build(f, { today: f.today }).years, true);
  const acted = fixture("acted");
  assert.equal(build(acted, { today: acted.today }).years, false);
});

test("an idea with a waiting pick can be unticked on the pick's own list day (ruling R33)", () => {
  // acted: idea i1 (2330) picked for the list of 2008-05-13, the list has no price for it
  const acted = fixture("acted");
  const r = vmOf(acted).open.find((x) => x.code === "2330");
  assert.equal(r.waiting, true);
  assert.equal(r.canUnpick, true);
  assert.deepEqual(ideas.unpickEvent(r, { today: acted.today }),
    { type: "unpick", date: "2008-05-14", code: "2330", plan_date: "2008-05-13" });
  // week: idea i2 (1109) not picked: nothing to untick
  const week = fixture("week");
  const i2 = vmOf(week).open.find((x) => x.code === "1109");
  assert.equal(i2.canUnpick, false);
});
