// Prints one JSON line {"name", "events"} for each sequence the Holdings page sends on the week scenario, built
// through the page's own forms (model/reconcile.js) and actions.send with a post that accepts everything. Run by
// tests/test_web_holdings_actions.py, which posts the sequences in this order to one copy of the week home.
// With the argument "rows" it instead reads a page's data (the shape of a fixture) on stdin and prints the stock
// rows model/holdings.js builds from it.
import { readFileSync } from "node:fs";
import * as R from "../web/js/model/reconcile.js";
import * as A from "../web/js/model/actions.js";
import { build } from "../web/js/model/holdings.js";

if (process.argv[2] === "rows") {
  const data = JSON.parse(readFileSync(0, "utf8"));
  console.log(JSON.stringify(build(data, { today: data.today, code: null }).stocks));
  process.exit(0);
}

const week = JSON.parse(readFileSync(new URL("./fixtures/week.json", import.meta.url), "utf8"));
const ctx = { today: week.today };

async function sent(form, values) {
  const built = form.build({ ...form.initial, ...values });
  if (built.errors) throw new Error(JSON.stringify(built.errors));
  const events = [];
  const post = async (path, body) => {
    events.push(body);
    return { ok: true, status: 200, data: body, problems: [], written: [] };
  };
  await A.send(built.events, { data: week, post, reload: async () => null, recalc: async () => ({ ok: true }) });
  return events;
}

const lot = (name) => week["/api/book"].lots.find((l) => l.lot === name);
const rows = [
  ["setCash", await sent(R.setCash(week, ctx), { cash: "1,000,000" })],
  ["deposit", await sent(R.cash(week, ctx), { amount: "10000", direction: "in" })],
  ["withdrawal", await sent(R.cash(week, ctx), { amount: "5000", direction: "out" })],
  ["setShares", await sent(R.setShares(week, ctx, lot("open-1")), { shares: "3100" })],
  ["other", await sent(R.other(week, ctx), { key: "00646", name: "元大S&P500", value: "15500" })],
  // typed with a Chinese input method: recorded as the ASCII code
  ["buy", await sent(R.trade(week, ctx), { side: "buy", code: "１１０３", date: "2008-01-02", shares: "200", price: "86", fee: "25" })],
  ["sell", await sent(R.trade(week, ctx), { side: "sell", code: "1104", date: "2008-01-02", shares: "100", price: "150", fee: "21", tax: "45" })],
  ["void", [
    ...await sent(R.voidLine(week, ctx, 3), {}),
    ...await sent(R.takeover(week, ctx), { kind: "holding", code: "1103", shares: "100", cost: "70", buyDate: "2007-09-25" }),
  ]],
  ["takeoverCash", await sent(R.takeover(week, ctx), { kind: "cash", direction: "add", amount: "20000" })],
  ["takeoverOther", await sent(R.takeover(week, ctx), { kind: "other", key: "00713", name: "元大高息低波", value: "30000" })],
];
for (const [name, events] of rows) console.log(JSON.stringify({ name, events }));
// 恢復依規則 for 2403 is the page's one app.act write
const { manage } = await import("../web/js/model/events.js");
console.log(JSON.stringify({ name: "rules", events: [manage({ code: "2403", mode: "rules", today: week.today })] }));
