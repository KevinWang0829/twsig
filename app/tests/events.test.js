import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as E from "../web/js/model/events.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const week = fixture("week");
const today = week.today;                       // 2008-01-02
const view = week["/api/view"];
const book = week["/api/book"];
const events = week["/api/events"];
const fill = { date: today, shares: 100, price: 150.5, fee: 21, tax: 45 };

// The key set of every example of docs/本機介面.md section 七, by type.
function documentedKeys() {
  const doc = readFileSync(new URL("../../docs/本機介面.md", import.meta.url), "utf8");
  const part = doc.slice(doc.indexOf("## 七、"), doc.indexOf("## 八、"));
  const found = {};
  for (const m of part.matchAll(/^ *```json\n([\s\S]*?)\n *```/gm)) {
    const ev = JSON.parse(m[1]);
    const keys = Object.keys(ev).sort();
    (found[ev.type] ||= []).push(keys);
  }
  return found;
}
const keys = (ev) => Object.keys(ev).sort();

const candidate = view.candidates.find((c) => c.code === "2301");
const sellItem = view.items.find((i) => i.id === "sell:1104");
const rebuyItem = view.items.find((i) => i.id === "buy:1102");
const coreItem = view.items.find((i) => i.id === "core");
const idea = book.ideas.find((i) => i.id === "i2");
const action = week["/api/actions"][0];

const built = {
  buy: () => E.buy({ item: rebuyItem, fill, book, events, view, today }),
  sell: () => E.sell({ item: sellItem, fill, view, today }),
  manualBuy: () => E.manualBuy({ code: "2330", fill, events, today }),
  manualSell: () => E.manualSell({ code: "1103", fill, today }),
  pick: () => E.pick({ candidate, view, today }),
  pickIdea: () => E.pickIdea({ idea, view, today }),
  unpick: () => E.unpick({ code: "2301", planDate: view.plan_date, today }),
  skip: () => E.skip({ item: sellItem, view, today }),
  manage: () => E.manage({ code: "1103", mode: "self", today }),
  ack: () => E.ack({ action, today }),
  dividend: () => E.dividend({ code: "1103", amount: 1600, note: "x", today }),
  setShares: () => E.setShares({ lot: "open-2", shares: 131, note: "x", today }),
  cash: () => E.cash({ amount: 10000, note: "x", date: today, today }),
  setCash: () => E.setCash({ cash: 80000, note: "x", date: today, today }),
  other: () => E.other({ key: "00646", name: "n", shares: null, value: 15500, date: today, today }),
  settings: () => E.settings({ changes: { fee_discount: 0.6 }, today }),
  idea: () => E.idea({ code: "2330", source: "s", reason: "r", wrongIf: "w", events, today }),
  ideaEnd: () => E.ideaEnd({ id: "i2", today }),
  voidEvent: () => E.voidEvent({ seq: 16, today }),
  open: () => E.open({ code: "1103", shares: 130, cost: 180, buyDate: "2007-09-02", date: "2007-12-24", events, today }),
};
const typeOf = {
  manualBuy: "buy", manualSell: "sell", pickIdea: "pick", setShares: "set_shares", setCash: "set_cash",
  ideaEnd: "idea_end", voidEvent: "void",
};

test("every event has the keys of the document's example", () => {
  const docs = documentedKeys();
  assert.equal(Object.keys(built).length, 20);
  for (const [name, make] of Object.entries(built)) {
    const ev = make();
    assert.equal(ev.type, typeOf[name] || name, name);
    const examples = docs[ev.type];
    assert.ok(examples, `no example for ${ev.type}`);
    assert.ok(examples.some((k) => JSON.stringify(k) === JSON.stringify(keys(ev))), `${name}: ${keys(ev)} vs ${JSON.stringify(examples)}`);
  }
});

test("events never carry seq or at, and a date after today is refused", () => {
  for (const make of Object.values(built)) {
    const ev = make();
    assert.ok(!("seq" in ev) && !("at" in ev));
    assert.match(ev.date, /^\d{4}-\d{2}-\d{2}$/);
    assert.ok(ev.date <= today);
  }
  assert.throws(() => E.buy({ item: rebuyItem, fill: { ...fill, date: "2008-01-03" }, book, events, view, today }), /date/);
  assert.throws(() => E.cash({ amount: 5, note: "", date: "2008-1-3", today }), /date/);
});

test("buy from the list: rebuy, entry, idea and core sources", () => {
  const rebuy = built.buy();
  assert.deepEqual(rebuy.source, { kind: "rebuy", plan_date: "2007-12-31", idea: null });
  assert.equal(rebuy.code, "1102");
  assert.equal(rebuy.date, today);
  assert.deepEqual([rebuy.shares, rebuy.price, rebuy.fee], [100, 150.5, 21]);
  assert.ok(!("tax" in rebuy));
  assert.equal(rebuy.lot, "b-2008-01-02-1102");

  const core = E.buy({ item: coreItem, fill, book, events, view, today });
  assert.deepEqual(core.source, { kind: "core", plan_date: view.plan_date, idea: null });
  assert.equal(core.code, "0050");

  const entry = E.buy({ item: { ...rebuyItem, reason: "entry", signal_date: "2008-01-01", code: "2301" }, fill, book, events, view, today });
  assert.deepEqual(entry.source, { kind: "entry", plan_date: "2008-01-01", idea: null });

  // an idea: the id comes from the book's pick of that code and plan date, not from the row's source text
  const pick = book.picks[0];
  const ideaBook = { ...book, picks: [{ ...pick, code: "1109", kind: "idea", plan_date: "2008-01-01", idea: "i2" }, ...book.picks] };
  const ideaItem = { ...rebuyItem, id: "buy:1109", code: "1109", reason: "idea", signal_date: "2008-01-01", source: "新聞" };
  const bought = E.buy({ item: ideaItem, fill, book: ideaBook, events, view, today });
  assert.deepEqual(bought.source, { kind: "idea", plan_date: "2008-01-01", idea: "i2" });
  // a pick of the same code for another plan day is not the one
  assert.throws(() => E.buy({ item: { ...ideaItem, signal_date: "2007-12-20" }, fill, book: ideaBook, events, view, today }), /pick/);
});

test("buy and sell refuse the wrong kind of row", () => {
  assert.throws(() => E.buy({ item: sellItem, fill, book, events, view, today }), /item/);
  assert.throws(() => E.sell({ item: rebuyItem, fill, view, today }), /item/);
});

test("sell takes the list's plan date, manual sell has none, manual buy is manual", () => {
  const sell = built.sell();
  assert.deepEqual(sell, { type: "sell", date: today, code: "1104", shares: 100, price: 150.5, fee: 21, tax: 45, plan_date: "2008-01-01" });
  assert.equal(built.manualSell().plan_date, null);
  const mb = built.manualBuy();
  assert.deepEqual(mb.source, { kind: "manual", plan_date: null, idea: null });
  assert.equal(mb.lot, "b-2008-01-02-2330");
  assert.ok(!("tax" in mb));
});

test("picks use the list's slot amount and are made by the user", () => {
  const p = built.pick();
  assert.deepEqual(p, { type: "pick", date: today, code: "2301", plan_date: "2008-01-01", kind: "entry", amount: view.slots.amount, by: "user", idea: null });
  const pi = built.pickIdea();
  assert.deepEqual(pi, { type: "pick", date: today, code: "1109", plan_date: "2008-01-01", kind: "idea", amount: view.slots.amount, by: "user", idea: "i2" });
  assert.deepEqual(built.unpick(), { type: "unpick", date: today, code: "2301", plan_date: "2008-01-01" });
  assert.deepEqual(built.skip(), { type: "skip", date: today, code: "1104", plan_date: "2008-01-01" });
});

test("the remaining events carry exactly their fields", () => {
  assert.deepEqual(built.manage(), { type: "manage", date: today, code: "1103", mode: "self" });
  assert.equal(E.manage({ code: "1103", mode: "rules", today }).mode, "rules");
  assert.throws(() => E.manage({ code: "1103", mode: "x", today }), /mode/);
  assert.deepEqual(built.ack(), { type: "ack", date: today, what: "action", code: action.code, on: action.date, kind: action.kind });
  assert.deepEqual(built.dividend(), { type: "dividend", date: today, code: "1103", amount: 1600, note: "x" });
  assert.deepEqual(built.setShares(), { type: "set_shares", date: today, lot: "open-2", shares: 131, note: "x" });
  assert.deepEqual(built.cash(), { type: "cash", date: today, amount: 10000, note: "x" });
  assert.deepEqual(built.setCash(), { type: "set_cash", date: today, cash: 80000, note: "x" });
  assert.deepEqual(built.other(), { type: "other", date: today, key: "00646", name: "n", shares: null, value: 15500 });
  assert.deepEqual(built.settings(), { type: "settings", date: today, fee_discount: 0.6 });
  assert.deepEqual(built.ideaEnd(), { type: "idea_end", date: today, id: "i2" });
  assert.deepEqual(built.voidEvent(), { type: "void", date: today, target: 16 });
  assert.deepEqual(built.open(), { type: "open", date: "2007-12-24", lot: "open-1103", code: "1103", shares: 130, cost: 180, buy_date: "2007-09-02" });
  assert.equal(E.open({ code: "1103", shares: 1, cost: 1, buyDate: null, date: "2007-12-24", events, today }).buy_date, null);
});

test("an idea gets a fresh id and keeps empty text", () => {
  const ev = built.idea();
  assert.deepEqual(ev, { type: "idea", date: today, id: "idea-2008-01-02-2330", code: "2330", source: "s", reason: "r", wrong_if: "w" });
  const blank = E.idea({ code: "2330", source: "", reason: "", wrongIf: "", events, today });
  assert.equal(blank.reason, "");
});

test("an idea may carry the day it was had, never a day after today", () => {
  const ev = E.idea({ code: "2330", source: "s", reason: "", wrongIf: "", date: "2007-12-30", events, today });
  assert.equal(ev.date, "2007-12-30");
  assert.equal(ev.id, "idea-2007-12-30-2330");
  assert.throws(() => E.idea({ code: "2330", source: "s", reason: "", wrongIf: "", date: "2008-01-03", events, today }), /date/);
  assert.throws(() => E.idea({ code: "2330", source: "s", reason: "", wrongIf: "", date: "2008/01/01", events, today }), /date/);
});

test("settings take only the nine settings and at least one", () => {
  assert.throws(() => E.settings({ changes: {}, today }), /changes/);
  assert.throws(() => E.settings({ changes: { type: "cash" }, today }), /type/);
  assert.throws(() => E.settings({ changes: { nonsense: 1 }, today }), /nonsense/);
  const all = { trend_rule: true, stock_share: 0.3, fee_rate: 0.001425, fee_discount: 1, fee_min: 20, tax_stock: 0.003, tax_etf: 0.001, min_order: 1000, whole_shares: true };
  assert.deepEqual(E.settings({ changes: all, today }), { type: "settings", date: today, ...all });
});

test("numbers are copied as given, not rounded or coerced", () => {
  const ev = E.buy({ item: rebuyItem, fill: { date: today, shares: 353, price: 145.3357358851273, fee: 73, tax: 0 }, book, events, view, today });
  assert.equal(ev.price, 145.3357358851273);
  assert.throws(() => E.buy({ item: rebuyItem, fill: { ...fill, shares: "100" }, book, events, view, today }), /shares/);
  assert.throws(() => E.buy({ item: rebuyItem, fill: { ...fill, price: NaN }, book, events, view, today }), /price/);
});

test("a missing input is a TypeError naming the field", () => {
  assert.throws(() => E.pick({ candidate, view: { plan_date: "2008-01-01" }, today }), (e) => e instanceof TypeError && /slots/.test(e.message));
  assert.throws(() => E.sell({ item: sellItem, fill: { date: today, shares: 1, price: 1, fee: 1 }, view, today }), (e) => e instanceof TypeError && /tax/.test(e.message));
  assert.throws(() => E.cash({ amount: 5, date: today, today }), (e) => e instanceof TypeError && /note/.test(e.message));
  assert.throws(() => E.manage({ code: "1103", mode: "self" }), (e) => e instanceof TypeError && /today/.test(e.message));
  assert.throws(() => E.voidEvent({ today }), (e) => e instanceof TypeError && /seq/.test(e.message));
  assert.throws(() => E.ack({ action: { code: "1" }, today }), (e) => e instanceof TypeError && /action\.date|on/.test(e.message));
  assert.throws(() => E.dividend({ code: "1103", amount: undefined, note: "", today }), /amount/);
  assert.throws(() => E.buy({ item: rebuyItem, fill, events, view, today }), /book/);
});

test("newLot avoids every name already used, voided lines and void lines included", () => {
  const lot = (name) => ({ type: "buy", lot: name });
  assert.equal(E.newLot([], "2008-01-02", "1802"), "b-2008-01-02-1802");
  assert.equal(E.newLot([lot("b-2008-01-02-1802")], "2008-01-02", "1802"), "b-2008-01-02-1802-2");
  assert.equal(E.newLot([lot("b-2008-01-02-1802"), lot("b-2008-01-02-1802-2")], "2008-01-02", "1802"), "b-2008-01-02-1802-3");
  assert.equal(E.newLot([lot("b-2008-01-02-1802-2")], "2008-01-02", "1802"), "b-2008-01-02-1802");
  assert.equal(E.newLot([lot("b-2008-01-02-1802"), { type: "void", target: 1 }], "2008-01-02", "1802"), "b-2008-01-02-1802-2");
  assert.equal(E.newLot([lot("b-2008-01-02-1803")], "2008-01-02", "1802"), "b-2008-01-02-1802");
  // a buy placed twice in one event list
  const first = E.manualBuy({ code: "2330", fill, events, today });
  const second = E.manualBuy({ code: "2330", fill, events: [...events, first], today });
  assert.notEqual(first.lot, second.lot);
  assert.equal(second.lot, "b-2008-01-02-2330-2");
});

test("newOpenLot and newIdeaId follow the same rule", () => {
  const ev = (o) => ({ type: "x", ...o });
  assert.equal(E.newOpenLot([], "2313"), "open-2313");
  assert.equal(E.newOpenLot([ev({ lot: "open-2313" })], "2313"), "open-2313-2");
  assert.equal(E.newIdeaId([], "2008-01-02", "2330"), "idea-2008-01-02-2330");
  assert.equal(E.newIdeaId([ev({ id: "idea-2008-01-02-2330" })], "2008-01-02", "2330"), "idea-2008-01-02-2330-2");
  assert.equal(E.newIdeaId([ev({ id: "idea-2008-01-02-2330" }), ev({ id: "idea-2008-01-02-2330-2" })], "2008-01-02", "2330"), "idea-2008-01-02-2330-3");
  // an ended idea still holds its name
  assert.equal(E.newIdeaId([ev({ id: "idea-2008-01-02-2330" }), { type: "idea_end", id: "idea-2008-01-02-2330" }], "2008-01-02", "2330"), "idea-2008-01-02-2330-2");
});

test("needsRecalc is true for exactly the ten events that change the list", () => {
  const yes = ["settings", "cash", "set_cash", "set_shares", "open", "other", "dividend", "idea", "idea_end", "void"];
  const no = ["buy", "sell", "pick", "unpick", "skip", "manage", "ack"];
  for (const t of yes) assert.equal(E.needsRecalc(t), true, t);
  for (const t of no) assert.equal(E.needsRecalc(t), false, t);
  assert.equal(E.needsRecalc("nonsense"), false);
});

test("unpick takes the list day of the pick itself", () => {
  const waiting = E.unpick({ code: rebuyItem.code, planDate: rebuyItem.signal_date, today });
  assert.deepEqual(waiting, { type: "unpick", date: today, code: "1102", plan_date: "2007-12-31" });
  const fromBook = E.unpick({ code: book.picks[0].code, planDate: book.picks[0].plan_date, today });
  assert.equal(fromBook.plan_date, "2007-12-31");
  assert.throws(() => E.unpick({ code: "1102", today }), /planDate/);
});

test("an idea row with no pick in the book is refused", () => {
  const ideaItem = { ...rebuyItem, id: "buy:1109", code: "1109", reason: "idea", signal_date: "2008-01-01" };
  assert.throws(() => E.buy({ item: ideaItem, fill, book, events, view, today }), /pick/);
});

test("dates after today are refused for cash, set_cash, other and open", () => {
  assert.throws(() => E.cash({ amount: 5, note: "", date: "2008-01-03", today }), /date/);
  assert.throws(() => E.setCash({ cash: 5, note: "", date: "2008-01-03", today }), /date/);
  assert.throws(() => E.other({ key: "k", name: "n", shares: null, value: 1, date: "2008-01-03", today }), /date/);
  assert.throws(() => E.open({ code: "1103", shares: 1, cost: 1, buyDate: null, date: "2008-01-03", events, today }), /date/);
  assert.throws(() => E.open({ code: "1103", shares: 1, cost: 1, buyDate: "2007-12-25", date: "2007-12-24", events, today }), /buyDate/);
});
