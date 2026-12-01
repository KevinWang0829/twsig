import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as E from "../web/js/model/events.js";
import * as F from "../web/js/model/fills.js";
import { guard } from "../web/js/ui/dialog.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
// the list of 2008-05-13 read the next morning (today 2008-05-14): a fill of the list is dated after its day (R31)
const acted = fixture("acted");
const ctx = ctxOf(acted);               // today 2008-05-14
const view = acted["/api/view"];
const offered = F.rows(acted, ctx);
const itemOf = (id) => view.items.find((i) => i.id === id);

// The inputs of the dialog as first drawn, by row id; `typed` replaces some fields of some rows.
function inputsOf(rows, typed = {}) {
  const out = {};
  for (const r of rows) out[r.id] = { ...r.fields, ...(typed[r.id] || {}) };
  return out;
}
const sellFill = { price: "45.5", fee: "64", tax: "136" };

// A fake post: answers in turn from `answers` (default 200 with the event echoed), recording each call.
function fakeServer(answers = {}) {
  const calls = [];
  let reloads = 0;
  const env = {
    data: acted,
    ctx,
    post: async (path, body) => {
      calls.push({ path, body });
      const a = answers[calls.length];
      if (a) return { ok: false, status: a.status, data: null, problems: a.problems || [`internal error: OSError`], written: [], ...(a.extra || {}) };
      return { ok: true, status: 200, data: { ...body, seq: 100 + calls.length, at: "x" }, problems: [], written: [] };
    },
    reload: async () => {
      reloads += 1;
      return answers.after || acted;
    },
  };
  return { env, calls, reloads: () => reloads };
}

test("the offered rows are the open rows of the list, in its order, never a done, skipped or unknown row", () => {
  for (const name of ["first", "week", "acted", "changed"]) {
    const f = fixture(name);
    const rows = F.rows(f, ctxOf(f));
    const open = f["/api/view"].items.filter((i) => i.action === "buy" || i.action === "sell");
    assert.deepEqual(rows.map((r) => r.id), open.map((i) => i.id), name);
    for (const r of rows) {
      assert.ok(!f["/api/view"].done.includes(r.id) && !f["/api/view"].skipped.includes(r.id), name);
      assert.equal(r.item, f["/api/view"].items.find((i) => i.id === r.id));
    }
  }
  const odd = structuredClone(acted);
  odd["/api/view"].items[0].action = "hold";
  assert.ok(!F.rows(odd, ctx).some((r) => r.id === "sell:2303"));
});

test("price is never prefilled with the estimate; the date is today when today is after the list day or after the row's own first day", () => {
  for (const name of ["first", "week", "acted", "changed"]) {
    const f = fixture(name);
    for (const r of F.rows(f, ctxOf(f))) {
      assert.equal(r.fields.price, "", r.id);
      assert.equal(r.fields.fee, "", r.id);
      // first: today is the list day itself; only a row carried from before it (its signal_date earlier) can be
      // dated today; a row first listed today and the 0050 row are left empty (ruling R34)
      const carried = r.id !== "core" && typeof r.item.signal_date === "string" && r.item.signal_date < f.today;
      assert.equal(r.fields.date, f.today > f["/api/view"].plan_date || carried ? f.today : "", `${name} ${r.id}`);
      assert.equal(r.fields.shares, String(r.item.shares), r.id);
      if (r.side === "sell") assert.equal(r.fields.tax, "", r.id);
      else assert.ok(!("tax" in r.fields), r.id);
    }
  }
  const [sell] = offered;
  assert.deepEqual(
    { id: sell.id, verb: sell.verb, name: sell.name, code: sell.code, side: sell.side },
    { id: "sell:2303", verb: "賣出", name: "聯電", code: "2303", side: "sell" },
  );
  const core = offered.at(-1);
  assert.deepEqual([core.id, core.verb, core.side], ["core", "買進", "buy"]);
});

test("an empty row is not sent; a half-filled row is an error on its fields", () => {
  const sell = offered[0];
  assert.equal(F.read(sell.fields, sell, ctx), null);
  assert.equal(F.read({ ...sell.fields, price: "  " }, sell, ctx), null);
  const half = F.read({ ...sell.fields, price: "45" }, sell, ctx);
  assert.deepEqual(Object.keys(half.errors).sort(), ["fee", "tax"]);
  assert.equal(half.errors.fee, "請輸入數字");
  const ok = F.read({ ...sell.fields, ...sellFill }, sell, ctx);
  assert.deepEqual(ok, { fill: { date: "2008-05-14", shares: 2000, price: 45.5, fee: 64, tax: 136 } });
  const core = offered.at(-1);
  assert.deepEqual(F.read({ ...core.fields, price: "67.8", fee: "0" }, core, ctx),
    { fill: { date: "2008-05-14", shares: 32550, price: 67.8, fee: 0 } });
});

test("a future date, zero shares, a negative fee are errors", () => {
  const sell = offered[0];
  const read = (typed) => F.read({ ...sell.fields, ...sellFill, ...typed }, sell, ctx);
  assert.deepEqual(read({ date: "2008-05-15" }).errors, { date: "不可晚於今日" });
  assert.deepEqual(read({ date: "2008-02-30" }).errors, { date: "格式為 YYYY-MM-DD" });
  assert.deepEqual(read({ date: "5/13" }).errors, { date: "格式為 YYYY-MM-DD" });
  assert.deepEqual(read({ shares: "0" }).errors, { shares: "須為大於 0 的整數" });
  assert.deepEqual(read({ shares: "10.5" }).errors, { shares: "須為大於 0 的整數" });
  assert.deepEqual(read({ shares: "" }).errors, { shares: "請輸入數字" });
  assert.deepEqual(read({ fee: "-1" }).errors, { fee: "不可為負數" });
  assert.deepEqual(read({ fee: "1.5" }).errors, { fee: "須為整數" });
  assert.deepEqual(read({ tax: "abc" }).errors, { tax: "請輸入數字" });
  assert.deepEqual(read({ price: "0" }).errors, { price: "須大於 0" });
  assert.deepEqual(read({ price: "-3" }).errors, { price: "須大於 0" });
  // full-width digits are accepted
  assert.deepEqual(read({ date: "２００８-０５-１４", price: "４５．５" }).fill, { date: "2008-05-14", shares: 2000, price: 45.5, fee: 64, tax: 136 });
});

test("rows are posted in list order with the events the document describes", async () => {
  const typed = {};
  for (const r of offered) typed[r.id] = r.side === "sell" ? sellFill : { price: "67.8", fee: "20" };
  // typed in reverse order: the posts still follow the list
  const inputs = inputsOf([...offered].reverse(), typed);
  const s = fakeServer();
  const r = await F.submit(offered, inputs, s.env);
  assert.equal(r.posted, 4);
  assert.equal(r.failed, null);
  assert.equal(s.reloads(), 1);
  assert.deepEqual(s.calls.map((c) => c.path), Array(4).fill("/api/event"));
  const fill = { date: ctx.today, shares: 0, price: 45.5, fee: 64, tax: 136 };
  const expected = view.items.map((item) => (item.action === "sell"
    ? E.sell({ item, fill: { ...fill, shares: item.shares }, view, today: ctx.today })
    : E.buy({ item, fill: { date: ctx.today, shares: item.shares, price: 67.8, fee: 20 }, book: acted["/api/book"], events: acted["/api/events"], view, today: ctx.today })));
  assert.deepEqual(s.calls.map((c) => c.body), expected);
  assert.deepEqual(s.calls.map((c) => c.body.code), ["2303", "2401", "2403", "0050"]);
});

test("nothing typed: nothing is posted and nothing is reloaded", async () => {
  const s = fakeServer();
  const r = await F.submit(offered, inputsOf(offered), s.env);
  assert.deepEqual([r.posted, r.failed, s.calls.length, s.reloads()], [0, null, 0, 0]);
});

test("one invalid row stops the whole batch: nothing is sent", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2403": { ...sellFill, fee: "" } });
  const s = fakeServer();
  const r = await F.submit(offered, inputs, s.env);
  assert.equal(s.calls.length, 0);
  assert.equal(s.reloads(), 0);
  assert.deepEqual(r.errors, { "sell:2403": { fee: "請輸入數字" } });
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.errors, r.errors);
  assert.deepEqual(next.lines, []);
});

test("a failed row stops the batch and reloads", async () => {
  const rows = offered;
  const inputs = inputsOf(rows, { "sell:2303": sellFill, "sell:2401": sellFill, "sell:2403": sellFill });
  const s = fakeServer({ 2: { status: 500 } });
  const r = await F.submit(rows, inputs, s.env);
  assert.equal(r.posted, 1);
  assert.equal(r.failed.id, rows[1].id);
  assert.equal(r.failed.outcome, "unknown");
  assert.equal(s.reloads(), 1);
  assert.equal(s.calls.length, 2);
});

test("an offline or unreadable answer is unknown too, never refused or recorded", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill });
  for (const answer of [{ status: 0, extra: { offline: true } }, { status: 200 }, { status: 502 }]) {
    const s = fakeServer({ 1: answer });
    const r = await F.submit(offered, inputs, s.env);
    assert.deepEqual([r.posted, r.failed.id, r.failed.outcome, s.calls.length, s.reloads()], [0, "sell:2303", "unknown", 1, 1]);
  }
});

test("a refused fill shows the problem and reloads the list", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill, "sell:2403": sellFill });
  // after the re-read, 2303 is done (the first post was accepted); 2401 was refused
  const after = structuredClone(acted);
  after["/api/view"].items = after["/api/view"].items.filter((i) => i.id !== "sell:2303");
  after["/api/view"].done = ["sell:2303"];
  const s = fakeServer({ 2: { status: 400, problems: ["sell 2401: 900 shares but 800 held"] }, after });
  const r = await F.submit(offered, inputs, s.env);
  assert.deepEqual([r.posted, r.failed.id, r.failed.outcome, s.calls.length, s.reloads()], [1, "sell:2401", "refused", 2, 1]);
  assert.deepEqual(r.failed.problems, ["sell 2401: 900 shares but 800 held"]);
  assert.equal(r.data, after);
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, ["凌陽 2401：sell 2401: 900 shares but 800 held"]);
  // the rows come from the re-read view: the recorded one is gone, what was typed in the others is kept
  assert.deepEqual(next.rows.map((x) => x.id), ["sell:2401", "sell:2403", "core"]);
  assert.deepEqual(next.inputs["sell:2401"], { ...offered[1].fields, ...sellFill });
  assert.deepEqual(next.inputs["sell:2403"], { ...offered[2].fields, ...sellFill });
});

test("after an unknown answer the line says what the re-read ledger holds, and a written row cannot be sent twice", async () => {
  const inputs = inputsOf(offered, { "sell:2303": { ...sellFill, shares: "1200" }, "sell:2401": sellFill });
  // the 500 came after the line was written: the re-read ledger has it; 2303 was a part sale and is still listed
  const last = Math.max(...acted["/api/events"].map((e) => e.seq));
  const reread = (written) => {
    const data = structuredClone(acted);
    written.forEach((c, i) => data["/api/events"].push({ ...c.body, seq: last + 1 + i, at: "x" }));
    if (written.length === 2) data["/api/view"].items = data["/api/view"].items.filter((i) => i.id !== "sell:2401");
    data["/api/view"].items[0].shares = 800;
    return data;
  };
  const s = fakeServer({ 2: { status: 500 } });
  s.env.reload = async () => reread(s.calls);
  const r = await F.submit(offered, inputs, s.env);
  assert.deepEqual([r.posted, r.failed.outcome, r.failed.found], [1, "unknown", true]);
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, ["已重新讀取帳本：本次記錄 2 筆"]);
  assert.ok(!next.rows.some((x) => x.id === "sell:2401"));
  // the part sale still on the list starts again from the list's numbers, not from what was sent
  assert.deepEqual(next.inputs["sell:2303"], { date: ctx.today, shares: "800", price: "", fee: "", tax: "" });
  // not in the ledger: one recorded, the typed row kept as typed
  const t = fakeServer({ 2: { status: 500 } });
  t.env.reload = async () => reread(t.calls.slice(0, 1));
  const r2 = await F.submit(offered, inputs, t.env);
  assert.equal(r2.failed.found, false);
  const again = F.after(offered, inputs, r2, ctx);
  // the step that was not written: the server's own line follows (D5)
  assert.deepEqual(again.lines, ["已重新讀取帳本：本次記錄 1 筆", "凌陽 2401：internal error: OSError"]);
  assert.deepEqual(again.inputs["sell:2401"], { ...offered[1].fields, ...sellFill });
});

// A second press of 記錄 with what the dialog then holds: what it sends.
async function secondPress(next) {
  const again = fakeServer();
  await F.submit(next.rows, next.inputs, again.env);
  return again.calls.map((c) => c.body.code);
}
const UNREAD = "無法重新讀取帳本，本次記錄結果尚未確認";

test("when the re-read itself fails nothing is claimed and no sent row can be sent again", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill });
  const s = fakeServer({ 2: { status: 500 }, after: null });
  s.env.reload = async () => null;
  const r = await F.submit(offered, inputs, s.env);
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, [UNREAD]);
  assert.deepEqual(next.inputs["sell:2303"], offered[0].fields);
  assert.deepEqual(next.inputs["sell:2401"], offered[1].fields);
  assert.deepEqual(await secondPress(next), []);
});

test("a re-read whose ledger could not be read settles nothing (a 500 on row 2 of 3)", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill, "sell:2403": sellFill });
  const broken = { ...structuredClone(acted), "/api/events": null, problems: { "/api/events": ["internal error: OSError"] } };
  const s = fakeServer({ 2: { status: 500 }, after: broken });
  const r = await F.submit(offered, inputs, s.env);
  assert.equal(s.calls.length, 2);
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, [UNREAD]);
  assert.deepEqual(next.inputs["sell:2401"], offered[1].fields);
  // the third row was never sent: what was typed stays, and only it goes on a second press
  assert.deepEqual(next.inputs["sell:2403"], { ...offered[2].fields, ...sellFill });
  assert.deepEqual(await secondPress(next), ["2403"]);
  const noView = { ...structuredClone(acted), "/api/view": null };
  const t = fakeServer({ 2: { status: 500 }, after: noView });
  const n2 = F.after(offered, inputs, await F.submit(offered, inputs, t.env), ctx);
  assert.deepEqual(n2.lines, [UNREAD]);
  assert.deepEqual(await secondPress(n2), ["2403"]);
});

test("a re-read that throws after accepted posts leaves nothing sendable", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill });
  const s = fakeServer();
  s.env.reload = async () => { throw new Error("boom"); };
  const r = await F.submit(offered, inputs, s.env);
  assert.equal(r.posted, 2);
  const next = F.after(offered, inputs, r, ctx);
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, [UNREAD]);
  assert.deepEqual(await secondPress(next), []);
});

test("a refusal with no lines still says something", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill });
  const s = fakeServer({ 1: { status: 400, problems: [] } });
  const next = F.after(offered, inputs, await F.submit(offered, inputs, s.env), ctx);
  assert.deepEqual(next.lines, ["聯電 2303：伺服器回應錯誤（400）"]);
});

test("a refusal followed by a re-read that failed shows the server's lines and the could-not-read line", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill });
  const s = fakeServer({ 2: { status: 400, problems: ["sell 2401: refused"] } });
  s.env.reload = async () => null;
  const next = F.after(offered, inputs, await F.submit(offered, inputs, s.env), ctx);
  assert.deepEqual(next.lines, ["凌陽 2401：sell 2401: refused", UNREAD]);
  // the refused row wrote nothing: it stays typed; the accepted one is cleared
  assert.deepEqual(next.inputs["sell:2401"], { ...offered[1].fields, ...sellFill });
  assert.deepEqual(next.inputs["sell:2303"], offered[0].fields);
});

test("a fill of a list row is dated after the row's own first day, not after the list's (ruling R34)", () => {
  const sell = offered[0];
  const read = (date) => F.read({ ...sell.fields, ...sellFill, date }, sell, ctx);
  // acted: list of 2008-05-13, today 2008-05-14; sell:2303 first broke its line on 2008-05-06
  assert.equal(sell.item.signal_date, "2008-05-06");
  assert.equal(sell.fields.date, "2008-05-14");
  assert.ok(read("2008-05-14").fill);
  assert.ok(read("2008-05-13").fill);
  assert.ok(read("2008-05-07").fill);
  assert.deepEqual(read("2008-05-06").errors, { date: "須晚於 5/6" });
  assert.deepEqual(read("2008-05-15").errors, { date: "不可晚於今日" });
  assert.deepEqual(read("2008-2-3").errors, { date: "格式為 YYYY-MM-DD" });
});

test("week: a waiting buy is dated after the day it was ticked, a sale after its breach, 0050 any day up to today (R34)", () => {
  const week = fixture("week");          // list 2008-01-01, today 2008-01-02
  const ctxW = ctxOf(week);
  const byId = Object.fromEntries(F.rows(week, ctxW).map((r) => [r.id, r]));
  const read = (id, date, money) => F.read({ ...byId[id].fields, ...money, date }, byId[id], ctxW);
  const buyFill = { price: "67.8", fee: "20" };
  // buy:1102 was ticked on the list of 2007-12-31
  assert.equal(byId["buy:1102"].item.signal_date, "2007-12-31");
  assert.ok(read("buy:1102", "2008-01-01", buyFill).fill);
  assert.deepEqual(read("buy:1102", "2007-12-31", buyFill).errors, { date: "須晚於 2007/12/31" });
  // sell:1104 first broke its line on the list day itself
  assert.equal(byId["sell:1104"].item.signal_date, "2008-01-01");
  assert.deepEqual(read("sell:1104", "2008-01-01", sellFill).errors, { date: "須晚於 1/1" });
  assert.ok(read("sell:1104", "2008-01-02", sellFill).fill);
  // the 0050 row has no lower bound
  for (const day of ["2008-01-02", "2008-01-01", "2007-12-31", "2007-06-01"]) assert.ok(read("core", day, buyFill).fill, day);
  assert.deepEqual(read("core", "2008-01-03", buyFill).errors, { date: "不可晚於今日" });
});

test("the evening of the list day: a carried row is dated today, a row first listed today cannot be (ruling R34)", () => {
  // first: list 2008-05-13 read that same evening; sell:2301 first broke its line on 2008-03-11 (carried),
  // sell:2304 on the list day itself
  const first = fixture("first");
  const ctxF = ctxOf(first);
  assert.equal(first.today, first["/api/view"].plan_date);
  const byId = Object.fromEntries(F.rows(first, ctxF).map((r) => [r.id, r]));
  const read = (id, date, money = sellFill) => F.read({ ...byId[id].fields, ...money, ...(date === undefined ? {} : { date }) }, byId[id], ctxF);
  assert.equal(byId["sell:2301"].fields.date, "2008-05-13");
  assert.deepEqual(read("sell:2301").fill, { date: "2008-05-13", shares: 1000, price: 45.5, fee: 64, tax: 136 });
  assert.equal(byId["sell:2304"].fields.date, "");
  assert.deepEqual(read("sell:2304").errors, { date: "格式為 YYYY-MM-DD" });
  assert.deepEqual(read("sell:2304", "2008-05-13").errors, { date: "須晚於 5/13" });
  // the 0050 row: empty on the list day, any day up to today accepted
  assert.equal(byId.core.fields.date, "");
  assert.ok(read("core", "2008-05-13", { price: "67.8", fee: "20" }).fill);
  assert.ok(read("core", "2008-05-12", { price: "67.8", fee: "20" }).fill);
  // a copy of week read on its list day: the waiting buy (ticked 2007-12-31) is dated today, the sale first listed
  // today is left empty
  const week = structuredClone(fixture("week"));
  week.today = week["/api/view"].plan_date;
  const ctxW = ctxOf(week);
  const w = Object.fromEntries(F.rows(week, ctxW).map((r) => [r.id, r]));
  assert.equal(w["buy:1102"].fields.date, "2008-01-01");
  assert.ok(F.read({ ...w["buy:1102"].fields, price: "67.8", fee: "20" }, w["buy:1102"], ctxW).fill);
  assert.equal(w["sell:1104"].fields.date, "");
  assert.equal(w.core.fields.date, "");
});

test("a sale whose first day is missing has no lower bound (R34)", () => {
  const odd = structuredClone(acted);
  odd["/api/view"].items[0].signal_date = null;
  const row = F.rows(odd, ctx)[0];
  assert.ok(F.read({ ...row.fields, ...sellFill, date: "2008-01-02" }, row, ctx).fill);
});

test("the submit fetches the server's today again and checks against it (a dialog left open across midnight)", async () => {
  // the dialog was opened on the list day (nothing could be dated yet); at submit the server says the next day
  const first = fixture("first");
  const ctxFirst = ctxOf(first);
  const rows = F.rows(first, ctxFirst);
  const inputs = inputsOf(rows, { "sell:2301": { ...sellFill, date: "2008-05-14" } });
  const fresh = fakeServer();
  Object.assign(fresh.env, { data: first, ctx: ctxFirst, freshToday: async () => ({ today: "2008-05-14" }) });
  const r = await F.submit(rows, inputs, fresh.env);
  assert.equal(r.posted, 1);
  assert.equal(fresh.calls[0].body.date, "2008-05-14");
  assert.equal(ctxFirst.today, "2008-05-14");          // what the dialog shows next is built with it too
  // without the fresh read the old today refuses the date
  const stale = fakeServer();
  Object.assign(stale.env, { data: first, ctx: ctxOf(first) });
  assert.deepEqual((await F.submit(rows, inputs, stale.env)).errors, { "sell:2301": { date: "不可晚於今日" } });
  // the read fails: nothing is sent, the line is shown, what was typed stays
  const off = fakeServer();
  Object.assign(off.env, { data: first, ctx: ctxOf(first), freshToday: async () => ({ today: null, reopen: false, lines: ["無法連線至本機伺服器"] }) });
  const r3 = await F.submit(rows, inputs, off.env);
  assert.equal(off.calls.length, 0);
  const next = F.after(rows, inputs, r3, ctxOf(first));
  assert.deepEqual([next.close, next.lines, next.inputs], [false, ["無法連線至本機伺服器"], inputs]);
});

test("everything accepted: the dialog closes", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill });
  const s = fakeServer();
  const r = await F.submit(offered, inputs, s.env);
  assert.deepEqual(F.after(offered, inputs, r, ctx).close, true);
});

test("submit is ignored while a post is pending", async () => {
  const inputs = inputsOf(offered, { "sell:2303": sellFill, "sell:2401": sellFill });
  let release;
  const gate = new Promise((resolve) => { release = resolve; });
  const s = fakeServer();
  const post = s.env.post;
  s.env.post = async (...args) => { await gate; return post(...args); };
  const send = guard(() => F.submit(offered, inputs, s.env));
  const a = send();
  const b = send();
  assert.equal(a, b);
  release();
  await Promise.all([a, b]);
  assert.equal(s.calls.length, 2);
  assert.equal(s.reloads(), 1);
});

// ---- recording one trade from its own row (the Today page's inspector, and the dialog limited to one row)

test("only: the one row of that id, or none when the list no longer has it", () => {
  assert.deepEqual(F.rows(acted, ctx, "sell:2401"), offered.filter((r) => r.id === "sell:2401"));
  assert.equal(F.rows(acted, ctx, "sell:2401").length, 1);
  assert.deepEqual(F.rows(acted, ctx, "core").map((r) => r.id), ["core"]);
  // a done row, a skipped row and an id that never was: nothing to record
  for (const id of ["sell:2301", "sell:2302", "sell:9999", ""]) assert.deepEqual(F.rows(acted, ctx, id), []);
  // no id: every row, as before
  for (const all of [undefined, null]) assert.deepEqual(F.rows(acted, ctx, all), offered);
});

test("a form of one row: an empty form is not 'nothing to send', its empty fields are its errors", () => {
  const [row] = F.rows(acted, ctx, "sell:2401");
  assert.equal(F.read({ ...row.fields }, row, ctx), null);
  assert.deepEqual(F.read({ ...row.fields }, row, ctx, true), { errors: { price: "請輸入數字", fee: "請輸入數字", tax: "請輸入數字" } });
  assert.deepEqual(F.read({ ...row.fields, ...sellFill }, row, ctx, true), F.read({ ...row.fields, ...sellFill }, row, ctx));
  const [core] = F.rows(acted, ctx, "core");
  assert.deepEqual(Object.keys(F.read({ ...core.fields }, core, ctx, true).errors), ["price", "fee"]);
});

test("one row submitted empty with must: nothing is posted, the errors come back and the form stays", async () => {
  const s = fakeServer();
  const rows = F.rows(acted, ctx, "sell:2401");
  const inputs = inputsOf(rows);
  const result = await F.submit(rows, inputs, { ...s.env, must: true });
  assert.equal(s.calls.length, 0);
  assert.equal(s.reloads(), 0);
  assert.deepEqual(result.errors, { "sell:2401": { price: "請輸入數字", fee: "請輸入數字", tax: "請輸入數字" } });
  const next = F.after(rows, inputs, result, ctx, "sell:2401");
  assert.deepEqual([next.close, next.lines, next.errors], [false, [], result.errors]);
  assert.deepEqual(next.rows, rows);
});

test("one row recorded: only that row is posted, with the event the dialog would send, and the form closes", async () => {
  const s = fakeServer();
  const rows = F.rows(acted, ctx, "sell:2401");
  const inputs = inputsOf(rows, { "sell:2401": sellFill });
  const result = await F.submit(rows, inputs, { ...s.env, must: true });
  assert.equal(s.calls.length, 1);
  // the same event as the same row typed the same way in the dialog of every row
  const all = fakeServer();
  await F.submit(offered, inputsOf(offered, { "sell:2401": sellFill }), all.env);
  assert.deepEqual(s.calls, all.calls);
  assert.equal(s.reloads(), 1);
  assert.deepEqual(F.after(rows, inputs, result, ctx, "sell:2401").close, true);
});

test("one row refused: the lines name the stock and the rows rebuilt from the re-read are that row alone", async () => {
  const s = fakeServer({ 1: { status: 409, problems: ["帳上沒有這麼多股"] } });
  const rows = F.rows(acted, ctx, "sell:2401");
  const inputs = inputsOf(rows, { "sell:2401": sellFill });
  const result = await F.submit(rows, inputs, { ...s.env, must: true });
  const next = F.after(rows, inputs, result, ctx, "sell:2401");
  assert.equal(next.close, false);
  assert.deepEqual(next.lines, ["凌陽 2401：帳上沒有這麼多股"]);
  assert.deepEqual(next.rows.map((r) => r.id), ["sell:2401"]);
  // what was typed is kept: the row was not recorded
  assert.deepEqual(next.inputs["sell:2401"], inputs["sell:2401"]);
  // without `only` the same result rebuilds every row (the dialog of all rows)
  assert.deepEqual(F.after(rows, inputs, result, ctx).rows.map((r) => r.id), offered.map((r) => r.id));
});

test("one row whose answer is unknown and which the re-read no longer lists: no row is left to send again", async () => {
  const afterData = structuredClone(acted);
  afterData["/api/view"].items = afterData["/api/view"].items.filter((i) => i.id !== "sell:2401");
  afterData["/api/view"].done = [...afterData["/api/view"].done, "sell:2401"];
  const s = fakeServer({ 1: { status: 500 }, after: afterData });
  const rows = F.rows(acted, ctx, "sell:2401");
  const inputs = inputsOf(rows, { "sell:2401": sellFill });
  const result = await F.submit(rows, inputs, { ...s.env, must: true });
  const next = F.after(rows, inputs, result, ctx, "sell:2401");
  assert.equal(next.close, false);
  assert.deepEqual(next.rows, []);
  assert.ok(next.lines.length > 0);
});
