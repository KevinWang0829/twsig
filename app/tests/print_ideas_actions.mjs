// With the arguments "pick <code>" it instead reads a page's data (the shape of a fixture, re-read from the server)
// on stdin and prints the line for buying from that code's idea, decided and built by the page's model.
// Prints one JSON line {name, canBuy, why, events} for each write the Ideas page makes, built through the page's
// own model (model/ideas.js: its forms and its canBuy). Run by tests/test_web_ideas_actions.py, which posts the
// week sequences in this order to one copy of the week home, and the full one to a copy of the full home.
import { readFileSync } from "node:fs";
import { build, registerForm, buyForm, endForm, unpickEvent } from "../web/js/model/ideas.js";
import * as E from "../web/js/model/events.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));

function built(form, values = {}) {
  const out = form.build({ ...form.initial, ...values });
  if (out.errors) throw new Error(JSON.stringify(out.errors));
  return out.events;
}

function print(name, row, events) {
  console.log(JSON.stringify({ name, canBuy: row ? row.canBuy : null, why: row ? row.cannotBuyWhy : null, events }));
}

// With "unpick <code>": the line for unticking that code's idea (its 取消勾選), with the row's state words and
// whether it offers 取消勾選; "row <code>" prints the row only (events []).
if (process.argv[2] === "unpick" || process.argv[2] === "row") {
  const data = JSON.parse(readFileSync(0, "utf8"));
  const ctx = { today: data.today };
  const row = build(data, ctx).open.find((r) => r.code === process.argv[3]);
  const events = process.argv[2] === "unpick" && row.canUnpick ? [unpickEvent(row, ctx)] : [];
  console.log(JSON.stringify({ name: process.argv[2], canUnpick: row.canUnpick, marks: row.marks, events }));
  process.exit(0);
}

if (process.argv[2] === "pick") {
  const data = JSON.parse(readFileSync(0, "utf8"));
  const ctx = { today: data.today };
  const row = build(data, ctx).open.find((r) => r.code === process.argv[3]);
  print("pick", row, built(buyForm(data, ctx, row)));
  process.exit(0);
}

const week = fixture("week");
const wctx = { today: week.today };
const wvm = build(week, wctx);
const i2 = wvm.open.find((r) => r.code === "1109");
// typed with a Chinese input method
print("register", null, built(registerForm(week, wctx), { code: "２３３０", source: "朋友", reason: "營收連續創高", wrongIf: "跌破季線" }));
print("pick", i2, built(buyForm(week, wctx, i2)));
print("end", i2, built(endForm(week, wctx, i2)));

const full = fixture("full");
const fctx = { today: full.today };
const r2303 = build(full, fctx).open.find((r) => r.code === "2303");
print("fullPick", r2303, built(buyForm(full, fctx, r2303)));
// full: the 1101 sale recorded as the list has it (one place frees), then an idea of 1102, whose expired buy-back
// pick of 2007-12-25 the book still holds; the pick is decided after the server's re-read ("pick 1102")
const sale = full["/api/view"].items.find((i) => i.id === "sell:1101");
print("fullSell", null, [E.sell({ item: sale, fill: { date: full.today, shares: sale.shares, price: sale.price, fee: 20, tax: 0 },
  view: full["/api/view"], today: full.today })]);
print("fullIdea", null, built(registerForm(full, fctx), { code: "1102", source: "自己" }));
