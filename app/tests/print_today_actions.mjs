// Prints one JSON line {"name", "scenario", "events"} for each sequence the Today page sends, built through the
// page's own models: "fills" (acted: the user filled in two of the three sells left), "evening" (first: a carried sale
// filled on the evening of the list day), "carried" (week: the waiting buy filled on the day after its pick), "ack" (week: the 1103 exr confirmed
// with the cash typed), "cancel" (week: cancelling the waiting buy:1102) and "candidates" (week: tick 2301, untick
// it, then the draw of the entry place), built through the candidate rows of both the Today and the Candidates pages
// (pages/candidate-rows.js) — "today" holds what the Today page's rows give for the same three writes. Run by
// tests/test_web_today_actions.py, which posts each sequence to a server.
import { readFileSync } from "node:fs";
import * as F from "../web/js/model/fills.js";
import * as A from "../web/js/model/actions.js";
import * as todayModel from "../web/js/model/today.js";
import * as candidatesModel from "../web/js/model/candidates.js";
import * as CR from "../web/js/pages/candidate-rows.js";

// With the argument "ticks" it instead reads a page's data (the shape of a fixture, re-read from a server) on stdin
// and prints one line {ticks: {code: tick}, canDraw} as the Candidates page's model gives them.
if (process.argv[2] === "ticks") {
  const data = JSON.parse(readFileSync(0, "utf8"));
  const vm = candidatesModel.build(data, { today: data.today });
  console.log(JSON.stringify({ ticks: Object.fromEntries(vm.candidates.map((c) => [c.code, c.tick])), canDraw: vm.slots.canDraw }));
  process.exit(0);
}

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));

// The events a submit posts, caught by a post that accepts everything.
async function caught(run) {
  const events = [];
  const env = {
    post: async (path, body) => {
      events.push(body);
      return { ok: true, status: 200, data: body, problems: [], written: [] };
    },
    reload: async () => null,
    recalc: async () => ({ ok: true }),
  };
  await run(env);
  return events;
}

// acted: the list of 2008-05-13 the next morning (a fill is dated after the list's day, ruling R31)
const acted = fixture("acted");
const ctx = { today: acted.today };
const rows = F.rows(acted, ctx);
const inputs = Object.fromEntries(rows.map((r) => [r.id, { ...r.fields }]));
Object.assign(inputs["sell:2401"], { price: "44.1", fee: "50", tax: "105" });
Object.assign(inputs["sell:2403"], { price: "46.2", fee: "32", tax: "69" });
const fills = await caught((env) => F.submit(rows, inputs, { ...env, data: acted, ctx }));

// first: the list of 2008-05-13 read that same evening; sell:2301 was carried from before it (it first broke its
// line on 2008-03-11), so its fill is dated today with the date the dialog prefills (ruling R34)
const first = fixture("first");
const ctxFirst = { today: first.today };
const firstRows = F.rows(first, ctxFirst);
const firstInputs = Object.fromEntries(firstRows.map((r) => [r.id, { ...r.fields }]));
Object.assign(firstInputs["sell:2301"], { price: "45.9", fee: "65", tax: "137" });
const evening = await caught((env) => F.submit(firstRows, firstInputs, { ...env, data: first, ctx: ctxFirst }));

const week = fixture("week");
// week: the waiting buy:1102 (ticked on 2007-12-31) filled on 2008-01-01, its first allowed day (ruling R34)
const weekCtx = { today: week.today };
const weekRows = F.rows(week, weekCtx);
const weekInputs = Object.fromEntries(weekRows.map((r) => [r.id, { ...r.fields }]));
Object.assign(weekInputs["buy:1102"], { date: "2008-01-01", price: "145", fee: "73" });
const carried = await caught((env) => F.submit(weekRows, weekInputs, { ...env, data: week, ctx: weekCtx }));

const action = week["/api/actions"].find((a) => a.code === "1103");
const built = A.ackEvents(action, A.ackFields(action, week["/api/book"]), { amount: "1600", lots: {} }, week.today);
const ack = await caught((env) => A.send(built.events, { ...env, data: week }));

const waiting = week["/api/view"].items.find((i) => i.id === "buy:1102");
const cancel = A.isWaiting(waiting, week["/api/view"]) ? [A.cancelEvent(waiting, week.today)] : [];

// The three candidate writes as a page's rows make them: tick and untick through the row's action (sent by a
// catching send), the draw through the shared draw (posted by a catching app). The untick is the action of the same
// row once ticked (a copy of the fixture where 2301 is picked: the row then offers 取消).
async function candidateWrites(rowsOf) {
  const sent = [];
  const send = (event) => sent.push({ path: "/api/event", body: event });
  const tickRow = (data) => rowsOf(data).find((c) => c.code === "2301");
  const [tick] = CR.tickActions(tickRow(week), week["/api/view"], week.today, send);
  tick.run(tick.key);
  const picked = structuredClone(week);
  Object.assign(picked["/api/view"].candidates.find((c) => c.code === "2301"), { picked: true, can_pick: false });
  const [untick] = CR.tickActions(tickRow(picked), picked["/api/view"], week.today, send);
  untick.run(untick.key);
  const app = {
    post: async (path, body) => {
      sent.push({ path, body });
      return { ok: true, status: 200, data: { written: [] }, problems: [], written: [] };
    },
    reload: async () => null,
  };
  for (const kind of ["entry", "rebuy"]) if (rowsOf.canDraw(week)[kind]) await CR.drawLines(app, kind);
  return sent;
}
const fromToday = (data) => todayModel.build(data, { today: data.today }).slots.candidates;
fromToday.canDraw = (data) => todayModel.build(data, { today: data.today }).slots.canDraw;
const fromCandidates = (data) => candidatesModel.build(data, { today: data.today }).candidates;
fromCandidates.canDraw = (data) => candidatesModel.build(data, { today: data.today }).slots.canDraw;

console.log(JSON.stringify({ name: "fills", scenario: "acted", events: fills }));
console.log(JSON.stringify({ name: "evening", scenario: "first", events: evening }));
console.log(JSON.stringify({ name: "carried", scenario: "week", events: carried }));
console.log(JSON.stringify({
  name: "candidates", scenario: "week", writes: await candidateWrites(fromCandidates), today: await candidateWrites(fromToday),
}));
console.log(JSON.stringify({ name: "cancel", scenario: "week", events: cancel }));
console.log(JSON.stringify({ name: "ack", scenario: "week", events: ack }));
