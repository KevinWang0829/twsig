import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as E from "../web/js/model/events.js";
import * as A from "../web/js/model/actions.js";
import * as R from "../web/js/model/reconcile.js";
import { T } from "../web/js/text.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const week = fixture("week");
const today = week.today;                 // 2008-01-02; the list is of 2008-01-01
const view = week["/api/view"];
const action = week["/api/actions"][0];   // 1103 exr 2007-12-27

// A fake server for a sequence of posts: `answers[n]` is the n-th answer (1-based), else 200.
function fakeServer(answers = {}, data = week) {
  const log = [];
  const env = {
    data,
    post: async (path, body) => {
      log.push(["post", path, body]);
      const a = answers[log.filter((x) => x[0] === "post").length];
      if (a) return { ok: false, status: a.status, data: null, problems: a.problems || ["internal error: OSError"], written: a.written || [] };
      return { ok: true, status: 200, data: { ...body, seq: 99, at: "x" }, problems: [], written: [] };
    },
    // answers.afters: the successive re-reads (the last one repeats); else answers.after every time
    reload: async () => {
      log.push(["reload"]);
      if (answers.afters) return answers.afters.length > 1 ? answers.afters.shift() : answers.afters[0];
      return answers.after === undefined ? data : answers.after;
    },
    recalc: async () => { log.push(["recalc"]); return { ok: true }; },
  };
  return { env, log, kinds: () => log.map((x) => (x[0] === "post" ? x[2].type || x[1] : x[0])) };
}

test("ticking a candidate picks it for the place's amount exactly; unticking uses the list day", () => {
  const c = view.candidates.find((x) => x.code === "2301");
  assert.equal(A.tickOf(c, view), "pick");
  assert.deepEqual(A.tickEvent(c, view, today), E.pick({ candidate: c, view, today }));
  assert.equal(A.tickEvent(c, view, today).amount, view.slots.amount);
  const picked = { ...c, picked: true, can_pick: false };
  assert.equal(A.tickOf(picked, view), "unpick");
  assert.deepEqual(A.tickEvent(picked, view, today), { type: "unpick", date: today, code: "2301", plan_date: "2008-01-01" });
});

test("an automatic pick can be unticked; a bought one or one that cannot be picked has no tick", () => {
  const changed = fixture("changed");
  const v = changed["/api/view"];
  const auto = v.candidates.find((x) => x.code === "2305");
  assert.equal(A.tickOf(auto, v), "unpick");
  assert.deepEqual(A.tickEvent(auto, v, changed.today), { type: "unpick", date: changed.today, code: "2305", plan_date: "2007-11-20" });
  const bought = { ...v, done: ["buy:2305"] };
  assert.equal(A.tickOf(auto, bought), null);
  const full = fixture("full");
  for (const c of full["/api/view"].candidates) assert.equal(A.tickOf(c, full["/api/view"]), null, c.code);
});

test("a waiting buy from an earlier list is cancelled with its own list day", () => {
  const item = view.items.find((i) => i.id === "buy:1102");
  assert.equal(A.isWaiting(item, view), true);
  assert.deepEqual(A.cancelEvent(item, today), { type: "unpick", date: today, code: "1102", plan_date: "2007-12-31" });
  assert.equal(A.isWaiting(view.items.find((i) => i.id === "core"), view), false);
  assert.equal(A.isWaiting(view.items.find((i) => i.id === "sell:1104"), view), false);
  const changed = fixture("changed");
  // a buy picked on this very list is unticked from its candidate row, not here
  assert.equal(A.isWaiting(changed["/api/view"].items.find((i) => i.id === "buy:2305"), changed["/api/view"]), false);
});

test("a pick made from an idea on this very list can be cancelled from its buy row (ruling R33)", () => {
  const idea = { id: "buy:1109", action: "buy", code: "1109", reason: "idea", signal_date: view.plan_date, shares: 100 };
  assert.equal(A.isWaiting(idea, view), true);
  assert.deepEqual(A.cancelEvent(idea, today), { type: "unpick", date: today, code: "1109", plan_date: view.plan_date });
});

test("a draw error still reloads and reports what was written", async () => {
  const s = fakeServer({ 1: { status: 500, problems: ["internal error: OSError"], written: [{ type: "pick", code: "2301" }] } });
  const r = await A.draw("entry", s.env);
  assert.deepEqual(s.log.map((x) => x[0]), ["post", "reload"]);
  assert.deepEqual(s.log[0].slice(1), ["/api/draw", { kind: "entry" }]);
  assert.deepEqual(r.lines, ["internal error: OSError", "已抽中 1 檔"]);
  const refused = fakeServer({ 1: { status: 400, problems: ["no place left"] } });
  assert.deepEqual((await A.draw("rebuy", refused.env)).lines, ["no place left"]);
  assert.deepEqual(refused.log.map((x) => x[0]), ["post", "reload"]);
  const ok = fakeServer();
  assert.deepEqual((await A.draw("entry", ok.env)).lines, []);
  assert.deepEqual(ok.log.map((x) => x[0]), ["post", "reload"]);
});

test("the confirm dialog of an exr asks for the cash and each lot of that code; red and par only the lots", () => {
  const f = A.ackFields(action, week["/api/book"]);
  assert.equal(f.amount, true);
  assert.deepEqual(f.lots.map((l) => [l.lot, l.shares]), [["open-2", 100]]);
  assert.equal(A.ackFields({ ...action, kind: "red" }, week["/api/book"]).amount, false);
  assert.equal(A.ackFields({ ...action, kind: "par" }, week["/api/book"]).amount, false);
});

test("acknowledging a dividend posts the dividend, then the ack, re-reads, then starts the recalculation", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1,600", lots: { "open-2": "" } }, today);
  assert.deepEqual(built.events.map((e) => e.type), ["dividend", "ack"]);
  const s = fakeServer();
  const r = await A.send(built.events, s.env);
  assert.deepEqual(s.kinds(), ["dividend", "ack", "reload", "recalc"]);
  assert.deepEqual(s.log[0][2], E.dividend({ code: "1103", amount: 1600, note: "現金股利", today }));
  assert.deepEqual(s.log[1][2], E.ack({ action, today }));
  assert.equal(r.failed, null);
});

test("an exr with a lot changed and an amount: set_shares, dividend, ack, then one recalc", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "110" } }, today);
  const s = fakeServer();
  await A.send(built.events, s.env);
  assert.deepEqual(s.kinds(), ["set_shares", "dividend", "ack", "reload", "recalc"]);
  assert.deepEqual(s.log[0][2], E.setShares({ lot: "open-2", shares: 110, note: "除權息後的股數", today }));
});

test("nothing typed: only the ack, and no recalculation", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: " ", lots: { "open-2": "" } }, today);
  const s = fakeServer();
  await A.send(built.events, s.env);
  assert.deepEqual(s.kinds(), ["ack", "reload"]);
});

test("a bad amount or share count is an error and nothing is built", () => {
  const fields = A.ackFields(action, week["/api/book"]);
  assert.deepEqual(A.ackEvents(action, fields, { amount: "-5", lots: { "open-2": "1.5" } }, today).errors,
    { amount: "須大於 0", lots: { "open-2": "須為大於 0 的整數" } });
  assert.deepEqual(A.ackEvents(action, fields, { amount: "x", lots: {} }, today).errors, { amount: "請輸入數字" });
});

test("a step that fails stops the rest; what was recorded is still recalculated, and the page re-reads", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "110" } }, today);
  const refused = fakeServer({ 2: { status: 400, problems: ["dividend: x"] } });
  const r = await A.send(built.events, refused.env);
  assert.deepEqual(refused.kinds(), ["set_shares", "dividend", "reload", "recalc"]);
  assert.equal(r.failed.outcome, "refused");
  assert.deepEqual(r.accepted.map((e) => e.type), ["set_shares"]);
  // the first step itself unknown and not in the re-read ledger: nothing was recorded, nothing is recalculated
  const unknown = fakeServer({ 1: { status: 500 } });
  const u = await A.send(built.events, unknown.env);
  assert.deepEqual(unknown.kinds(), ["set_shares", "reload"]);
  assert.equal(u.failed.outcome, "unknown");
  assert.deepEqual(u.accepted, []);
});

test("an unknown answer whose line the re-read ledger holds counts as recorded", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "" } }, today);
  const last = Math.max(...week["/api/events"].map((e) => e.seq));
  const after = structuredClone(week);
  after["/api/events"].push({ ...built.events[0], seq: last + 1, at: "x" });
  const s = fakeServer({ 1: { status: 500 }, after });
  const r = await A.send(built.events, s.env);
  assert.deepEqual(r.accepted.map((e) => e.type), ["dividend"]);
  assert.equal(r.failed.outcome, "unknown");
  assert.equal(r.failed.found, true);
  // the re-read that settled it is the one returned; the recalculation is started after it
  assert.deepEqual(s.kinds(), ["dividend", "reload", "recalc"]);
});

test("inLedger matches a line written after the given point, not voided, with exactly the event's fields", () => {
  const ev = { type: "cash", date: "2008-01-02", amount: 10, note: "n" };
  const lines = [{ ...ev, seq: 5, at: "x" }];
  assert.equal(A.inLedger(ev, lines, 4), true);
  assert.equal(A.inLedger(ev, lines, 5), false);
  assert.equal(A.inLedger({ ...ev, amount: 11 }, lines, 4), false);
  assert.equal(A.inLedger(ev, [...lines, { type: "void", target: 5, seq: 6, at: "y", date: "2008-01-02" }], 4), false);
  assert.equal(A.inLedger(ev, [{ ...ev, extra: 1, seq: 5, at: "x" }], 4), false);
  assert.equal(A.lastSeq(week["/api/events"]), Math.max(...week["/api/events"].map((e) => e.seq)));
  assert.equal(A.lastSeq(null), 0);
});

test("after a failed confirm the recorded steps leave the dialog and the lines say what happened", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "110" } }, today);
  const refused = await A.send(built.events, fakeServer({ 3: { status: 400, problems: ["ack: x"] } }).env);
  assert.deepEqual(A.ackAfter(built.events, refused), { close: false, lines: ["ack: x"], dividend: true, lots: ["open-2"] });
  const unknown = await A.send(built.events, fakeServer({ 2: { status: 500 } }).env);
  assert.deepEqual(A.ackAfter(built.events, unknown), { close: false, lines: ["已重新讀取帳本：本次記錄 1 筆"], dividend: false, lots: ["open-2"] });
  const blind = await A.send(built.events, fakeServer({ 2: { status: 500 }, after: null }).env);
  assert.deepEqual(A.ackAfter(built.events, blind), { close: false, lines: ["無法重新讀取帳本，本次記錄結果尚未確認"], dividend: true, lots: ["open-2"] });
  const ok = await A.send(built.events, fakeServer().env);
  assert.equal(A.ackAfter(built.events, ok).close, true);
});

test("a set_shares accepted and the dividend refused: no ack, one recalc, a re-read, the server's lines", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "110" } }, today);
  const s = fakeServer({ 2: { status: 400, problems: ["dividend: refused"] } });
  const out = await A.send(built.events, s.env);
  assert.deepEqual(s.kinds(), ["set_shares", "dividend", "reload", "recalc"]);
  assert.deepEqual(A.ackAfter(built.events, out), { close: false, lines: ["dividend: refused"], dividend: false, lots: ["open-2"] });
});

const UNREAD = "無法重新讀取帳本，本次記錄結果尚未確認";

test("the confirm flow with a ledger that could not be re-read drops the unknown step", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: {} }, today);
  const broken = { ...structuredClone(week), "/api/events": null };
  const s = fakeServer({ 1: { status: 500 }, after: broken });
  const out = await A.send(built.events, s.env);
  assert.equal(out.reread, false);
  assert.deepEqual(s.kinds(), ["dividend", "reload", "recalc", "reload"]);
  const next = A.ackAfter(built.events, out);
  assert.deepEqual(next, { close: false, lines: [UNREAD], dividend: true, lots: [] });
  // the dialog drops the cash field: a second confirm sends the ack only
  const again = A.ackEvents(action, { ...fields, amount: !next.dividend }, { amount: "1600", lots: {} }, today);
  assert.deepEqual(again.events.map((e) => e.type), ["ack"]);
});

test("the confirm flow with a re-read that throws: nothing sendable twice, no exception", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: { "open-2": "110" } }, today);
  const s = fakeServer({ 2: { status: 500 } });
  s.env.reload = async () => { throw new Error("boom"); };
  const out = await A.send(built.events, s.env);
  assert.equal(out.reread, false);
  assert.deepEqual(A.ackAfter(built.events, out), { close: false, lines: [UNREAD], dividend: true, lots: ["open-2"] });
  const ok = fakeServer();
  ok.env.reload = async () => { throw new Error("boom"); };
  const all = await A.send(built.events, ok.env);
  assert.deepEqual(A.ackAfter(built.events, all).close, true);
});

test("linesOf: a not-ok answer always gives at least one line", () => {
  assert.deepEqual(A.linesOf({ ok: false, status: 400, problems: [] }), ["伺服器回應錯誤（400）"]);
  assert.deepEqual(A.linesOf({ ok: false, status: 400, problems: ["x"] }), ["x"]);
  assert.deepEqual(A.linesOf({ ok: true, status: 200, problems: [] }), []);
});

test("a draw whose re-read throws still reports its lines", async () => {
  const s = fakeServer({ 1: { status: 400, problems: [] } });
  s.env.reload = async () => { throw new Error("boom"); };
  assert.deepEqual((await A.draw("entry", s.env)).lines, ["伺服器回應錯誤（400）"]);
});

test("a step needing a recalculation left unknown by an unreadable re-read is still recalculated", async () => {
  const fields = A.ackFields(action, week["/api/book"]);
  const built = A.ackEvents(action, fields, { amount: "1600", lots: {} }, today);
  const s = fakeServer({ 1: { status: 500 }, after: { ...structuredClone(week), "/api/events": null } });
  await A.send(built.events, s.env);
  assert.deepEqual(s.kinds(), ["dividend", "reload", "recalc", "reload"]);
  // an unknown ack (no recalculation needed) is not
  const t = fakeServer({ 1: { status: 500 }, after: null });
  await A.send([E.ack({ action, today })], t.env);
  assert.deepEqual(t.kinds(), ["ack", "reload"]);
});

test("the dialog keeps its data unless the re-read could read both the book and the ledger", () => {
  const old = week;
  const fresh = structuredClone(week);
  assert.equal(A.nextData(old, { data: fresh }), fresh);
  assert.equal(A.nextData(old, { data: { ...fresh, "/api/events": null } }), old);
  assert.equal(A.nextData(old, { data: { ...fresh, "/api/book": null } }), old);
  assert.equal(A.nextData(old, { data: null }), old);
});

// An idea registered: its POST written but answered 500, the first re-read of the ledger failing too. The
// recalculation is made (an idea needs one) and the page re-read once more; that re-read settles the step.
test("an unknown step the first re-read could not settle is settled by the re-read after the recalculation", async () => {
  const idea = E.idea({ code: "2330", source: "s", reason: "", wrongIf: "", events: week["/api/events"], today });
  const unread = { ...structuredClone(week), "/api/events": null };
  const written = structuredClone(week);
  written["/api/events"].push({ ...idea, seq: A.lastSeq(week["/api/events"]) + 1, at: "x" });
  const s = fakeServer({ 1: { status: 500 }, afters: [unread, written] });
  const out = await A.send([idea], s.env);
  assert.deepEqual(s.kinds(), ["idea", "reload", "recalc", "reload"]);
  assert.equal(out.reread, true);
  assert.equal(out.failed.found, true);
  assert.deepEqual(out.accepted, [idea]);
  assert.deepEqual(R.outcome([idea], out), { close: true, lines: [], keep: false });
  // the line is not in that re-read: nothing was recorded, what was typed stays and may be sent again
  const t = fakeServer({ 1: { status: 500 }, afters: [unread, structuredClone(week)] });
  const none = await A.send([idea], t.env);
  assert.equal(none.reread, true);
  assert.equal(none.failed.found, false);
  assert.deepEqual(none.accepted, []);
  assert.deepEqual(R.outcome([idea], none), { close: false, lines: [T.fill.reread(0)], keep: true });
  // still unreadable after the recalculation: the could-not-read line
  const u = fakeServer({ 1: { status: 500 }, afters: [unread] });
  const blind = await A.send([idea], u.env);
  assert.equal(blind.reread, false);
  assert.deepEqual(R.outcome([idea], blind), { close: false, lines: [T.fill.unread], keep: false });
});

test("a dividend left unknown by an unreadable first re-read and found after the recalculation is recorded", async () => {
  const dividend = E.dividend({ code: "1103", amount: 1600, note: "n", today });
  const unread = { ...structuredClone(week), "/api/events": null };
  const written = structuredClone(week);
  written["/api/events"].push({ ...dividend, seq: A.lastSeq(week["/api/events"]) + 1, at: "x" });
  const out = await A.send([dividend], fakeServer({ 1: { status: 500 }, afters: [unread, written] }).env);
  assert.equal(A.ackAfter([dividend], out).close, true);
});

test("a date typed full-width is read as the same day", () => {
  assert.deepEqual(A.check.date("２００８-０１-０１", today), { value: "2008-01-01" });
  assert.deepEqual(A.check.date(" ２００８－０１－０２ ", today), { value: "2008-01-02" });
  assert.deepEqual(A.check.date("２００８-０１-０３", today), { error: T.check.future });
});

test("a date with a lower bound is later than it; the phrase names the bound's day (ruling R34)", () => {
  assert.deepEqual(A.check.date("2008-01-01", today, "2007-12-31"), { value: "2008-01-01" });
  assert.deepEqual(A.check.date("2007-12-31", today, "2007-12-31"), { error: T.check.after("2007/12/31") });
  assert.deepEqual(A.check.date("2008-01-01", today, "2008-01-01"), { error: "須晚於 1/1" });
  assert.deepEqual(A.check.date("2007-01-01", today, null), { value: "2007-01-01" });
  assert.deepEqual(A.check.date("2008-01-03", today, "2007-12-31"), { error: T.check.future });
});

// ---- the recalculation after a write runs in the background

const never = () => new Promise(() => {});

test("a write that needs a recalculation answers without waiting for it", async () => {
  const s = fakeServer();
  s.env.recalc = () => { s.log.push(["recalc"]); return never(); };
  const cash = E.cash({ amount: 100, note: "n", date: today, today });
  const out = await Promise.race([A.send([cash], s.env), new Promise((r) => setTimeout(() => r("waited"), 50))]);
  assert.notEqual(out, "waited");
  assert.deepEqual(out.accepted, [cash]);
  assert.deepEqual(s.kinds(), ["cash", "reload", "recalc"]);
});

test("the data answered is the re-read made before the recalculation", async () => {
  const first = structuredClone(week);
  const second = structuredClone(week);
  const s = fakeServer({ afters: [first, second] });
  const out = await A.send([E.cash({ amount: 100, note: "n", date: today, today })], s.env);
  assert.equal(out.data, first);
  assert.equal(out.reread, true);
  assert.equal(s.log.filter((x) => x[0] === "reload").length, 1);
  assert.deepEqual(s.kinds(), ["cash", "reload", "recalc"]);
});

test("an unknown step the re-read could not settle still waits for the recalculation and the re-read after it", async () => {
  const idea = E.idea({ code: "2330", source: "s", reason: "", wrongIf: "", events: week["/api/events"], today });
  const unread = { ...structuredClone(week), "/api/events": null };
  const s = fakeServer({ 1: { status: 500 }, afters: [unread, structuredClone(week)] });
  let finish;
  s.env.recalc = () => { s.log.push(["recalc"]); return new Promise((r) => { finish = r; }); };
  let done = false;
  const sent = A.send([idea], s.env).then((out) => { done = true; return out; });
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(done, false);
  assert.deepEqual(s.kinds(), ["idea", "reload", "recalc"]);
  finish({ ok: true });
  const out = await sent;
  assert.deepEqual(s.kinds(), ["idea", "reload", "recalc", "reload"]);
  assert.equal(out.reread, true);
});

test("a write checked against the list waits for the page's recalculation; others do not", async () => {
  const s = fakeServer();
  let finish;
  const going = new Promise((r) => { finish = r; });
  s.env.settled = () => { s.log.push(["settled"]); return going; };
  const c = view.candidates.find((x) => x.code === "2301");
  const pick = A.send([A.tickEvent(c, view, today)], s.env);
  const cash = await A.send([E.cash({ amount: 1, note: "n", date: today, today })], s.env);
  assert.deepEqual(cash.accepted.map((e) => e.type), ["cash"]);
  assert.deepEqual(s.kinds(), ["settled", "cash", "reload", "recalc"]);
  finish();
  await pick;
  assert.deepEqual(s.kinds().slice(4), ["pick", "reload"]);
  // the draw too
  const d = fakeServer();
  d.env.settled = async () => { d.log.push(["settled"]); };
  await A.draw("entry", d.env);
  assert.deepEqual(d.kinds(), ["settled", "/api/draw", "reload"]);
});
