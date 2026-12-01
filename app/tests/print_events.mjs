// Prints one JSON line {"name", "event"} for each event builder, built from the week fixture; a builder whose row
// the week fixture lacks says which scenario it needs ("needs") and is built from that fixture.
// Run by tests/test_web_events.py, which posts each line to a server on that scenario.
import { readFileSync } from "node:fs";
import * as E from "../web/js/model/events.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const week = fixture("week");
const today = week.today;
const view = week["/api/view"];
const book = week["/api/book"];
const events = week["/api/events"];
const find = (list, test) => list.find(test);
const fill = { date: today, shares: 100, price: 150.5, fee: 21, tax: 45 };

const item = (id) => find(view.items, (i) => i.id === id);
const lines = [
  ["buy", () => E.buy({ item: item("buy:1102"), fill: { ...fill, tax: 0 }, book, events, view, today })],
  ["buy_core", () => E.buy({ item: item("core"), fill: { ...fill, shares: 1000, price: 63, tax: 0 }, book, events, view, today })],
  ["sell", () => E.sell({ item: item("sell:1104"), fill, view, today })],
  ["manualBuy", () => E.manualBuy({ code: "2330", fill: { ...fill, price: 60 }, events, today })],
  ["manualSell", () => E.manualSell({ code: "1103", fill: { ...fill, shares: 50, price: 80 }, today })],
  ["pick", () => E.pick({ candidate: find(view.candidates, (c) => c.can_pick), view, today })],
  ["pickIdea", () => E.pickIdea({ idea: find(book.ideas, (i) => i.id === "i2"), view, today })],
  ["unpick", () => E.unpick({ code: find(view.candidates, (c) => c.can_pick).code, planDate: view.plan_date, today })],
  ["unpick_waiting", () => E.unpick({ code: item("buy:1102").code, planDate: item("buy:1102").signal_date, today })],
  ["skip", () => E.skip({ item: item("sell:1104"), view, today })],
  ["manage", () => E.manage({ code: "1103", mode: "self", today })],
  ["ack", () => E.ack({ action: week["/api/actions"][0], today })],
  ["dividend", () => E.dividend({ code: "1103", amount: 1600, note: "cash dividend", today })],
  ["setShares", () => E.setShares({ lot: "open-2", shares: 90, note: "after the ex-date", today })],
  ["cash", () => E.cash({ amount: 10000, note: "deposit", date: today, today })],
  ["setCash", () => E.setCash({ cash: 800000, note: "reconciled", date: today, today })],
  ["other", () => E.other({ key: "00646", name: "other fund", shares: null, value: 15500, date: today, today })],
  ["settings", () => E.settings({ changes: { fee_discount: 0.6 }, today })],
  ["idea", () => E.idea({ code: "2330", source: "a friend", reason: "revenue", wrongIf: "below the line", events, today })],
  ["ideaEnd", () => E.ideaEnd({ id: "i2", today })],
  ["voidEvent", () => E.voidEvent({ seq: find(events, (e) => e.type === "skip").seq, today })],
  ["open", () => E.open({ code: "1103", shares: 130, cost: 72, buyDate: "2007-09-25", date: events[0].date, events, today })],
];
for (const [name, make, needs] of lines) {
  const row = { name, event: make() };
  if (needs) row.needs = needs;
  console.log(JSON.stringify(row));
}
