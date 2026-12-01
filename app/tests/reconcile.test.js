import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as R from "../web/js/model/reconcile.js";
import { T } from "../web/js/text.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const week = fixture("week");
const ctx = { today: week.today };          // 2008-01-02; the takeover day of week is 2007-12-24

// The examples of docs/本機介面.md section 7 (their keys and the kind of each value).
const EXAMPLE = {
  cash: { type: "cash", date: "2026-11-28", amount: 10000.0, note: "存入" },
  set_cash: { type: "set_cash", date: "2026-11-28", cash: 80000.0, note: "對帳" },
  other: { type: "other", date: "2026-11-28", key: "00646", name: "元大S&P500", shares: null, value: 15500 },
  buy: { type: "buy", date: "2026-11-28", lot: "b-2026-11-28-1802", code: "1802", shares: 200, price: 30.0, fee: 20, source: { kind: "manual", plan_date: null, idea: null } },
  sell: { type: "sell", date: "2026-11-28", code: "2327", shares: 160, price: 344.0, fee: 78, tax: 165, plan_date: null },
  set_shares: { type: "set_shares", date: "2026-11-28", lot: "L2", shares: 131, note: "除權後的股數" },
  void: { type: "void", date: "2026-11-28", target: 3 },
  open: { type: "open", date: "2026-10-01", lot: "open-L2b", code: "2313", shares: 130, cost: 180.0, buy_date: "2026-09-02" },
};

function sameShape(event) {
  const example = EXAMPLE[event.type];
  assert.deepEqual(Object.keys(event).sort(), Object.keys(example).sort(), event.type);
}

const built = (form, changes) => form.build({ ...form.initial, ...changes });

test("set cash: the book's cash is shown and the broker's figure is sent", () => {
  const form = R.setCash(week, ctx);
  assert.deepEqual(form.facts, [[T.reconcile.setCash.book, "1,023,385"]]);
  const { events } = built(form, { cash: "1,000,000" });
  assert.deepEqual(events, [{ type: "set_cash", date: "2008-01-02", cash: 1000000, note: "對帳" }]);
  events.forEach(sameShape);
  assert.deepEqual(built(form, { cash: "" }).errors, { cash: "請輸入數字" });
  assert.deepEqual(built(form, { cash: "−5" }).errors, { cash: "不可為負數" });
  assert.deepEqual(built(form, { cash: "0" }).events[0].cash, 0);
});

test("deposit and withdrawal: a withdrawal is negative and larger than the cash is left to the server", () => {
  const form = R.cash(week, ctx);
  const deposit = built(form, { amount: "10000", direction: "in", note: "" }).events;
  assert.deepEqual(deposit, [{ type: "cash", date: "2008-01-02", amount: 10000, note: "存入" }]);
  deposit.forEach(sameShape);
  const out = built(form, { amount: "99,999,999", direction: "out", note: "換車" }).events;
  assert.deepEqual(out, [{ type: "cash", date: "2008-01-02", amount: -99999999, note: "換車" }]);
  assert.deepEqual(built(form, { amount: "0", direction: "in" }).errors, { amount: "須大於 0" });
});

test("other assets: add one, change a value, remove one", () => {
  const add = built(R.other(week, ctx), { key: "00646", name: "元大S&P500", shares: "", value: "15500" }).events;
  assert.deepEqual(add, [{ type: "other", date: "2008-01-02", key: "00646", name: "元大S&P500", shares: null, value: 15500 }]);
  add.forEach(sameShape);
  assert.deepEqual(built(R.other(week, ctx), {}).events, []);
  assert.deepEqual(built(R.other(week, ctx), { key: "00646", name: "x" }).errors, { value: "請輸入股數或金額" });
  assert.deepEqual(built(R.other(week, ctx), { name: "x", value: "1" }).errors, { key: "請輸入代號" });

  const first = fixture("first");
  const form = R.other(first, { today: first.today });
  assert.equal(form.initial["shares:00679B"], "2000");
  assert.equal(form.initial["value:00679B"], "");
  assert.deepEqual(form.build(form.initial).events, []);
  assert.deepEqual(built(form, { "shares:00679B": "", "value:00679B": "70000" }).events,
    [{ type: "other", date: "2008-05-13", key: "00679B", name: "元大美債20年", shares: null, value: 70000 }]);
  assert.deepEqual(built(form, { "remove:00679B": true }).events,
    [{ type: "other", date: "2008-05-13", key: "00679B", name: "元大美債20年", shares: null, value: null }]);
  assert.deepEqual(built(form, { "shares:00679B": "" }).errors, { "value:00679B": "請輸入股數或金額" });
});

test("a trade of my own: a buy, and a sale of a stock the book holds", () => {
  const form = R.trade(week, ctx);
  const buy = built(form, { side: "buy", code: "1103", date: "2008-01-02", shares: "100", price: "86", fee: "20" }).events;
  assert.deepEqual(buy, [{ type: "buy", date: "2008-01-02", lot: "b-2008-01-02-1103", code: "1103", shares: 100, price: 86, fee: 20,
    source: { kind: "manual", plan_date: null, idea: null } }]);
  buy.forEach(sameShape);
  const full = built(form, { side: "buy", code: "１１０３", date: "2008-01-02", shares: "100", price: "86", fee: "20" }).events[0];
  assert.deepEqual([full.code, full.lot], ["1103", "b-2008-01-02-1103"]);
  const sell = built(form, { side: "sell", code: " １１０４ ", date: "2007-12-31", shares: "100", price: "150", fee: "21", tax: "45" }).events;
  assert.deepEqual(sell, [{ type: "sell", date: "2007-12-31", code: "1104", shares: 100, price: 150, fee: 21, tax: 45, plan_date: null }]);
  sell.forEach(sameShape);
  assert.ok(form.fieldsFor({ ...form.initial, side: "sell" }).some((f) => f.name === "tax"));
  assert.ok(!form.fieldsFor({ ...form.initial, side: "buy" }).some((f) => f.name === "tax"));
});

test("a trade of my own: a sale of a code the book does not hold is refused; no date after today", () => {
  const form = R.trade(week, ctx);
  const base = { side: "sell", code: "2330", date: "2008-01-02", shares: "1", price: "1", fee: "0", tax: "0" };
  assert.deepEqual(form.build({ ...form.initial, ...base }).errors, { code: "帳上無此股票" });
  assert.deepEqual(form.build({ ...form.initial, ...base, code: "1102" }).errors, { code: "帳上無此股票" });
  assert.deepEqual(form.build({ ...form.initial, ...base, code: "1103", date: "2008-01-03" }).errors, { date: "不可晚於今日" });
  assert.deepEqual(form.build({ ...form.initial, ...base, code: "" }).errors, { code: "請輸入代號" });
  assert.deepEqual(form.build({ ...form.initial, ...base, code: "11 03" }).errors, { code: "代號僅限英文字母與數字" });
  assert.deepEqual(form.build({ ...form.initial, ...base, side: "buy", code: "台積電" }).errors, { code: "代號僅限英文字母與數字" });
  // an early date is allowed (no lower bound)
  assert.equal(form.build({ ...form.initial, ...base, code: "1103", date: "1999-01-04" }).events[0].date, "1999-01-04");
  // a missing fee is never taken as 0
  assert.deepEqual(form.build({ ...form.initial, ...base, code: "1103", fee: "" }).errors, { fee: "請輸入數字" });
});

test("a corrected share count of one lot is dated today", () => {
  const lot = week["/api/book"].lots.find((l) => l.lot === "open-2");
  const form = R.setShares(week, ctx, lot);
  assert.deepEqual(form.facts, [["", "2007/9/25 買進・帳上 100 股"]]);
  const events = built(form, { shares: "120", note: "" }).events;
  assert.deepEqual(events, [{ type: "set_shares", date: "2008-01-02", lot: "open-2", shares: 120, note: "對帳" }]);
  events.forEach(sameShape);
  assert.equal(built(form, { shares: "0" }).events[0].shares, 0);
  assert.deepEqual(built(form, { shares: "1.5" }).errors, { shares: "須為整數" });
});

test("voiding a line: confirmed first, then one void of its seq", () => {
  const form = R.voidLine(week, ctx, 3);
  assert.deepEqual(form.fields, []);
  assert.deepEqual(form.facts, [["", "2007/12/24・接手時・100 股・70"], ["", T.reconcile.void.confirm]]);
  const { events } = form.build(form.initial);
  assert.deepEqual(events, [{ type: "void", date: "2008-01-02", target: 3 }]);
  events.forEach(sameShape);
});

const two0 = () => ({ type: "other" });

test("after a send: close when all was recorded; else the lines, and what was typed is kept only after a refusal", () => {
  const events = [{ type: "cash" }];
  assert.deepEqual(R.outcome(events, { accepted: events, failed: null, reread: true }), { close: true, lines: [], keep: false });
  const refused = { accepted: [], failed: { outcome: "refused", problems: ["cash: too much"] }, reread: true };
  assert.deepEqual(R.outcome(events, refused), { close: false, lines: ["cash: too much"], keep: true });
  const unread = { accepted: [], failed: { outcome: "unknown", problems: ["x"], found: false }, reread: false };
  assert.deepEqual(R.outcome(events, unread), { close: false, lines: [T.fill.unread], keep: false });
  // the re-read ledger shows nothing was recorded: what was typed is kept, and may be sent again
  const unknown = { accepted: [], failed: { outcome: "unknown", problems: ["x"], found: false }, reread: true };
  assert.deepEqual(R.outcome(events, unknown), { close: false, lines: [T.fill.reread(0)], keep: true });
  const unknownAfter = { accepted: [two0()], failed: { outcome: "unknown", problems: ["x"], found: false }, reread: true };
  assert.deepEqual(R.outcome([two0(), { type: "other" }], unknownAfter), { close: false, lines: [T.fill.reread(1)], keep: false });
  const two = [{ type: "other" }, { type: "other" }];
  const partly = { accepted: [two[0]], failed: { outcome: "refused", problems: ["no"] }, reread: true };
  assert.deepEqual(R.outcome(two, partly), { close: false, lines: ["no"], keep: false });
});

test("no dialog that records a present fact has a takeover box; each is dated today", () => {
  const lot = week["/api/book"].lots.find((l) => l.lot === "open-2");
  const forms = [R.setCash(week, ctx), R.cash(week, ctx), R.other(week, ctx), R.trade(week, ctx), R.setShares(week, ctx, lot)];
  for (const f of forms) {
    for (const values of [f.initial, { ...f.initial, side: "sell" }]) assert.ok(!f.fieldsFor(values).some((x) => x.name === "takeover"), f.id);
  }
  assert.equal(built(R.setCash(week, ctx), { cash: "1", takeover: true }).events[0].date, "2008-01-02");
  assert.equal(built(R.cash(week, ctx), { amount: "1", direction: "in", takeover: true }).events[0].date, "2008-01-02");
});

test("the takeover tool: a holding, cash or another asset as it was on the takeover day, dated that day", () => {
  const form = R.takeover(week, ctx);
  assert.equal(form.takeover, "2007-12-24");
  assert.deepEqual(form.facts, [["接手日", "2007/12/24"]]);
  assert.deepEqual(form.fieldsFor({ ...form.initial, kind: "holding" }).map((f) => f.name), ["kind", "code", "shares", "cost", "buyDate"]);
  assert.deepEqual(form.fieldsFor({ ...form.initial, kind: "cash" }).map((f) => f.name), ["kind", "direction", "amount", "note"]);
  assert.deepEqual(form.fieldsFor({ ...form.initial, kind: "other" }).map((f) => f.name), ["kind", "key", "name", "shares", "value"]);

  const open = built(form, { kind: "holding", code: "１１０３", shares: "100", cost: "70", buyDate: "2007-09-25" }).events;
  assert.deepEqual(open, [{ type: "open", date: "2007-12-24", lot: "open-1103", code: "1103", shares: 100, cost: 70, buy_date: "2007-09-25" }]);
  open.forEach(sameShape);
  assert.equal(built(form, { kind: "holding", code: "1103", shares: "1", cost: "1", buyDate: "" }).events[0].buy_date, null);
  assert.deepEqual(built(form, { kind: "holding", code: "1103", shares: "1", cost: "1", buyDate: "2007-12-25" }).errors, { buyDate: "不可晚於接手日" });
  assert.deepEqual(built(form, { kind: "holding", code: "台積電", shares: "1", cost: "1" }).errors, { code: "代號僅限英文字母與數字" });

  const add = built(form, { kind: "cash", amount: "20,000", direction: "add", note: "" }).events;
  assert.deepEqual(add, [{ type: "cash", date: "2007-12-24", amount: 20000, note: "補記接手時的現金" }]);
  add.forEach(sameShape);
  assert.deepEqual(built(form, { kind: "cash", amount: "500", direction: "remove", note: "" }).events,
    [{ type: "cash", date: "2007-12-24", amount: -500, note: "扣除接手時的現金" }]);

  const other = built(form, { kind: "other", key: "00713", name: "元大高息低波", shares: "", value: "30000" }).events;
  assert.deepEqual(other, [{ type: "other", date: "2007-12-24", key: "00713", name: "元大高息低波", shares: null, value: 30000 }]);
  other.forEach(sameShape);
  assert.deepEqual(built(form, { kind: "other", key: "00713" }).errors, { value: "請輸入股數或金額" });

  const setup = fixture("setup");
  assert.equal(R.takeover(setup, { today: setup.today }).takeover, null);
});

test("after a corrected share count, a book that still shows another figure keeps the dialog open with one line", () => {
  const event = { type: "set_shares", date: "2008-01-02", lot: "open-2", shares: 120, note: "對帳" };
  assert.deepEqual(R.sharesShown([event], week), ["帳上此筆仍為 100 股"]);
  const after = structuredClone(week);
  after["/api/book"].lots.find((l) => l.lot === "open-2").shares = 120;
  assert.deepEqual(R.sharesShown([event], after), []);
  // corrected to 0: the lot leaves the book
  const gone = structuredClone(week);
  gone["/api/book"].lots = gone["/api/book"].lots.filter((l) => l.lot !== "open-2");
  assert.deepEqual(R.sharesShown([{ ...event, shares: 0 }], gone), []);
  assert.deepEqual(R.sharesShown([event], gone), ["帳上此筆仍為 0 股"]);
  // a book that could not be read: nothing is claimed here (the send's own lines say so)
  assert.deepEqual(R.sharesShown([event], { "/api/book": null }), []);
});

test("an other asset's key typed full-width or with spaces is the same asset (NFKC and trim, no upper-casing; D9)", () => {
  const first = fixture("first");
  const fctx = { today: first.today };
  // the add fields name an asset the book already has: the event is for that asset (its name kept when none is
  // typed), not a second one
  assert.deepEqual(built(R.other(first, fctx), { key: " ００６７９Ｂ ", value: "70000" }).events,
    [{ type: "other", date: "2008-05-13", key: "00679B", name: "元大美債20年", shares: null, value: 70000 }]);
  // a key that differs in case is another key (the ledger's keys are free text)
  assert.equal(built(R.other(first, fctx), { key: "00679b", value: "1" }).events[0].key, "00679b");
  // an asset the book holds under a full-width key is matched by what is typed in ordinary characters
  const wide = structuredClone(first);
  wide["/api/book"].others[0].key = "００６７９Ｂ";
  assert.equal(built(R.other(wide, fctx), { key: "00679B", value: "1" }).events[0].key, "００６７９Ｂ");
  // the takeover tool reads the key the same way
  const form = R.takeover(week, ctx);
  assert.equal(built(form, { kind: "other", key: "　００７１３　", value: "30000" }).events[0].key, "00713");
});

test("a takeover-day figure a later entry outranks: the dialog says which entry decides the present one (D10)", () => {
  const later = structuredClone(week);
  const seq = Math.max(...later["/api/events"].map((e) => e.seq));
  later["/api/events"].push(
    { type: "set_cash", date: "2007-12-30", cash: 900000, note: "對帳", seq: seq + 1, at: "x" },
    { type: "other", date: "2007-12-28", key: "00713", name: "元大高息低波", shares: null, value: 1, seq: seq + 2, at: "x" },
  );
  const form = R.takeover(later, ctx);
  const factsOf = (values) => form.factsFor({ ...form.initial, ...values });
  assert.deepEqual(factsOf({ kind: "cash" }), [["接手日", "2007/12/24"], ["", "目前現金以 2007/12/30 的對帳為準"]]);
  assert.deepEqual(factsOf({ kind: "holding" }), [["接手日", "2007/12/24"]]);
  assert.deepEqual(factsOf({ kind: "other", key: "００７１３" }),
    [["接手日", "2007/12/24"], ["", "目前元大高息低波以 2007/12/28 的其他資產為準"]]);
  assert.deepEqual(factsOf({ kind: "other", key: "00646" }), [["接手日", "2007/12/24"]]);
  // a voided later entry decides nothing
  later["/api/events"].push({ type: "void", date: "2008-01-02", target: seq + 1, seq: seq + 3, at: "x" });
  assert.deepEqual(R.takeover(later, ctx).factsFor({ kind: "cash" }), [["接手日", "2007/12/24"]]);
  // without one, the facts are the day alone
  assert.deepEqual(R.takeover(week, ctx).factsFor({ kind: "cash" }), [["接手日", "2007/12/24"]]);
});
