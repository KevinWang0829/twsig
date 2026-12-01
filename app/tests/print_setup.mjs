// What the first-time setup page and the Settings page send, built through their own models, for
// tests/test_web_setup.py to post to a real server.
//
//   node print_setup.mjs            one JSON line per case: {"name", "payload"} or {"name", "event"}
//     good:      the user's kind of starting position (six holdings, cash 20,000, one other asset with a value,
//                share 20%, trend rule off), through setup.payload on the setup scenario's list day
//     bad_cost:  the same with the second holding's cost made one the server refuses (the page's own check would mark
//                it first; this is how a refusal of that field reaches the page) and its rows
//     share, fee: a settings event from the Settings page's forms on the week scenario
//   node print_setup.mjs refusal '<problems JSON>' '<rows JSON>'   the page's placing of a refusal's lines
import { readFileSync } from "node:fs";
import * as setup from "../web/js/model/setup.js";
import * as settings from "../web/js/model/settings.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));

if (process.argv[2] === "refusal") {
  console.log(JSON.stringify(setup.refusal(JSON.parse(process.argv[3]), JSON.parse(process.argv[4]))));
  process.exit(0);
}

const listDay = fixture("setup")["/api/setup"].list_day;
const form = {
  share: "0.2",
  trend: "off",
  holdings: [
    { code: "1101", shares: "1000", cost: "35.5", buy_date: "" },
    { code: "1102", shares: "2000", cost: "40", buy_date: "2007-06-01" },
    { code: "１１０３", shares: "500", cost: "18.2", buy_date: "" },
    { code: "2301", shares: "300", cost: "60", buy_date: "" },
    { code: "2302", shares: "100", cost: "22.15", buy_date: listDay },
    { code: "1101", shares: "200", cost: "30", buy_date: "2005-01-03" },
  ],
  cash: "20000",
  others: [{ key: "00679B", name: "元大美債20年", shares: "", value: "15500" }],
};
const good = setup.payload(form, listDay);
if (good.errors) throw new Error(JSON.stringify(good.errors));
const bad = structuredClone(good.payload);
bad.holdings[1].cost = 0;

const week = fixture("week");
const ctx = { today: week.today };
const lines = [
  { name: "good", payload: good.payload, rows: good.rows },
  { name: "bad_cost", payload: bad, rows: good.rows },
  { name: "share", event: settings.shareForm(0.4, ctx).build({}).events[0] },
  { name: "trend", event: settings.trendForm(true, ctx).build({}).events[0] },
  { name: "fee", event: settings.feeForm("fee_rate", week, ctx).build({ value: "0.0855" }).events[0] },
];
for (const l of lines) console.log(JSON.stringify(l));
