import test from "node:test";
import assert from "node:assert/strict";
import { ROUTES, route, routeCode, pageEndpoints, coalesce, background, watchStep } from "../web/js/route.js";
import * as A from "../web/js/model/actions.js";
import * as E from "../web/js/model/events.js";
import * as header from "../web/js/model/header.js";

test("the seven routes, in the order of the navigation: 說明 last", () => {
  assert.deepEqual(ROUTES, ["today", "holdings", "candidates", "ideas", "scorecard", "settings", "help"]);
});

test("a hash names its page; anything else is today", () => {
  for (const r of ROUTES) assert.equal(route(`#/${r}`), r);
  for (const h of ["", "#", "#/", "#/nope", "#today", "#/today/x", "#/constructor", "#/__proto__", undefined, null]) {
    assert.equal(route(h), "today", String(h));
  }
});

test("the detail route: a second segment is the code of the stock the page opens on", () => {
  assert.equal(route("#/holdings/1103"), "holdings");
  assert.equal(routeCode("#/holdings/1103"), "1103");
  assert.equal(routeCode("#/holdings/00679B"), "00679B");
  for (const h of ["#/holdings", "#/holdings/", "", "#/", undefined, null, "#/holdings/1103/x", "#/nope/1103"]) {
    assert.equal(routeCode(h), null, String(h));
  }
  assert.equal(route("#/nope/1103"), "today");
  assert.equal(route("#/holdings/1103/x"), "today");
});

test("a page's endpoints and the header's, each once, the page's first", () => {
  const page = { endpoints: ["/api/view", "/api/day", "/api/book", "/api/view"] };
  assert.deepEqual(pageEndpoints(page, header),
    ["/api/view", "/api/day", "/api/book", "/api/status", "/api/anchor", "/api/run"]);
  assert.ok(header.endpoints.includes("/api/book"));
  assert.deepEqual(pageEndpoints(null, header), header.endpoints);
  assert.deepEqual(pageEndpoints({}, header), header.endpoints);
});

test("overlapping reloads run one after the other and the last one wins", async () => {
  let running = 0, most = 0, calls = 0;
  const gates = [];
  const drawn = [];
  const reload = coalesce(async () => {
    const n = ++calls;
    running++;
    most = Math.max(most, running);
    await new Promise((r) => gates.push(r));
    running--;
    drawn.push(n);
    return n;
  });
  const a = reload();
  const b = reload();
  const c = reload();                    // joins b: one more run, not two
  assert.equal(b, c);
  await Promise.resolve();
  assert.equal(calls, 1);
  gates.shift()();
  assert.equal(await a, 1);
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(calls, 2);
  gates.shift()();
  assert.equal(await b, 2);
  assert.equal(most, 1);
  assert.deepEqual(drawn, [1, 2]);
  const d = reload();                    // nothing running: starts at once
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(calls, 3);
  gates.shift()();
  assert.equal(await d, 3);
});

test("a failed reload does not stop the next one", async () => {
  let calls = 0;
  const reload = coalesce(async () => { calls++; if (calls === 1) throw new Error("x"); return calls; });
  const a = reload(), b = reload();
  await assert.rejects(a, /x/);
  assert.equal(await b, 2);
});

test("watching someone else's run: what each poll answer leads to", () => {
  const ok = (running) => ({ ok: true, status: 200, data: { running, status: null }, problems: [] });
  assert.deepEqual(watchStep(ok(true)), { next: "keep", clearNotice: false });
  assert.deepEqual(watchStep({ ok: false, status: 0, data: null, problems: ["x"], offline: true }),
    { next: "keep", clearNotice: false });
  assert.deepEqual(watchStep(ok(false)), { next: "reload", clearNotice: true });
  assert.deepEqual(watchStep({ ok: false, status: 400, data: null, problems: ["status.json: bad"] }),
    { next: "reload", clearNotice: true });
  assert.deepEqual(watchStep({ ok: false, status: 403, data: null, problems: ["not authorised"], unauthorised: true }),
    { next: "reopen", clearNotice: false });
});

test("what the main area of Today shows: the setup, the page, or a way to make the missing list", async () => {
  const { mainOf } = await import("../web/js/route.js");
  assert.equal(mainOf({ needed: true, route: "today", view: null, viewRefused: false, running: false }), "setup");
  assert.equal(mainOf({ needed: false, route: "today", view: { items: [] }, viewRefused: false, running: false }), "page");
  // the ledger is written, no list exists and no run is going: one line and 產生清單
  assert.equal(mainOf({ needed: false, route: "today", view: null, viewRefused: false, running: false }), "make");
  // a run is going: the line, and the run is waited for
  assert.equal(mainOf({ needed: false, route: "today", view: null, viewRefused: false, running: true }), "wait");
  // a refused view is a problem line of the header, not a missing list
  assert.equal(mainOf({ needed: false, route: "today", view: null, viewRefused: true, running: false }), "page");
  // the other pages draw themselves (the Holdings page is where a ledger is corrected)
  assert.equal(mainOf({ needed: false, route: "holdings", view: null, viewRefused: false, running: false }), "page");
});

// ---- a window left open re-reads itself (ruling R31)

test("one return to the window re-reads once; nothing while a dialog, a menu or a write is open", async () => {
  const { windowStep } = await import("../web/js/route.js");
  // leaving (blur or hidden), then the two events of one return (visible, then focus)
  let s = windowStep(false, "leave", false);
  assert.deepEqual(s, { away: true, reread: false, pending: false });
  s = windowStep(s.away, "return", false);
  assert.deepEqual(s, { away: false, reread: true, pending: false });
  s = windowStep(s.away, "return", false);
  assert.deepEqual(s, { away: false, reread: false, pending: false });
  // a return while something is open: no re-read now, and the return is used up as a return; it is kept as one
  // re-read pending until the dialog or menu closes (N6)
  s = windowStep(windowStep(false, "leave", false).away, "return", true);
  assert.deepEqual(s, { away: false, reread: false, pending: true });
  assert.deepEqual(windowStep(s.away, "return", false), { away: false, reread: false, pending: false });
  // a focus without having left (the first focus of a new window) is no return
  assert.deepEqual(windowStep(false, "return", false), { away: false, reread: false, pending: false });
});

test("a finished run re-reads at once, or leaves one re-read pending while something is open; away is kept", async () => {
  const { windowStep } = await import("../web/js/route.js");
  assert.deepEqual(windowStep(false, "ran", false), { away: false, reread: true, pending: false });
  assert.deepEqual(windowStep(true, "ran", true), { away: true, reread: false, pending: true });
  assert.deepEqual(windowStep(true, "ran", false), { away: true, reread: true, pending: false });
  assert.deepEqual(windowStep(false, "ran", true), { away: false, reread: false, pending: true });
});

test("a return used up by an open dialog or menu re-reads once when it closes, unless a re-read came meanwhile (N6)", async () => {
  const { closedStep } = await import("../web/js/route.js");
  // closed with nothing else open: the one pending re-read
  assert.deepEqual(closedStep(true, false), { pending: false, reread: true });
  // a menu closed into a dialog (or a write still going): still pending
  assert.deepEqual(closedStep(true, true), { pending: true, reread: false });
  // nothing pending (no return happened, or the dialog's own re-read cleared it): nothing
  assert.deepEqual(closedStep(false, false), { pending: false, reread: false });
  assert.deepEqual(closedStep(false, true), { pending: false, reread: false });
});

test("after a return re-read focus goes back to the same control, else the heading, only when it was in the page (N2)", async () => {
  const { refocusOf } = await import("../web/js/route.js");
  // focus outside the page area (the nav, the header, nothing): never moved
  assert.equal(refocusOf({ inPage: false, kept: false }), "none");
  // the focused control survived the re-read (nothing was redrawn): left as it is
  assert.equal(refocusOf({ inPage: true, kept: true }), "none");
  // it was redrawn: the control with the same key, else the heading
  assert.equal(refocusOf({ inPage: true, kept: false }), "back");
});

test("the nav link of the page already shown re-reads it", async () => {
  const { sameLink } = await import("../web/js/route.js");
  assert.equal(sameLink("#/today", "today"), true);
  assert.equal(sameLink("#/holdings", "holdings"), true);
  // these change the hash: hashchange re-reads
  assert.equal(sameLink("#/holdings/1103", "holdings"), false);
  assert.equal(sameLink("", "today"), false);
  assert.equal(sameLink("#/today", "ideas"), false);
});

test("the server's today for a dialog: a date, or the reopen or offline line", async () => {
  const { todayOf } = await import("../web/js/route.js");
  assert.deepEqual(todayOf({ ok: true, status: 200, data: { today: "2008-05-14", needed: false } }), { today: "2008-05-14" });
  assert.deepEqual(todayOf({ ok: false, status: 403, data: null, problems: ["not authorised"], unauthorised: true }),
    { today: null, reopen: true, lines: [] });
  assert.deepEqual(todayOf({ ok: false, status: 0, data: null, problems: ["無法連線至本機伺服器"], offline: true }),
    { today: null, reopen: false, lines: ["無法連線至本機伺服器"] });
  assert.deepEqual(todayOf({ ok: false, status: 500, data: null, problems: ["internal error: OSError"] }),
    { today: null, reopen: false, lines: ["internal error: OSError"] });
  assert.deepEqual(todayOf({ ok: true, status: 200, data: { needed: false } }),
    { today: null, reopen: false, lines: ["伺服器回應錯誤（200）"] });
});

test("a page with nothing to draw for want of a list says so in one line", async () => {
  const { blankOf } = await import("../web/js/route.js");
  assert.equal(blankOf({ view: null, viewRefused: false, vm: null }), "noList");
  assert.equal(blankOf({ view: null, viewRefused: true, vm: null }), null);
  assert.equal(blankOf({ view: { items: [] }, viewRefused: false, vm: null }), null);
  assert.equal(blankOf({ view: null, viewRefused: false, vm: { open: [] } }), null);
});

// ---- the recalculation a write leaves behind (route.background)

const tick = () => new Promise((r) => setTimeout(r, 0));

// A run per call that ends when the test says so; log: what happened, in order.
function runs(log) {
  const going = [];
  return {
    going,
    run: () => new Promise((resolve) => { log.push(`run${going.length + 1}`); going.push(resolve); }),
  };
}

test("several writes in a row: each line is read by a run started after it, one run waits at most, one re-read at the end", async () => {
  const log = [];
  const r = runs(log);
  const recalc = background({ run: r.run, lines: (l) => log.push(["lines", l]), reread: () => log.push("reread") });
  const data = { "/api/events": [], "/api/book": {} };
  const env = {
    data,
    post: async (path, body) => { log.push(`post:${body.amount}`); return { ok: true, status: 200 }; },
    reload: async () => data,
    recalc,
  };
  const cash = (amount) => E.cash({ amount, note: "n", date: "2008-01-02", today: "2008-01-02" });
  // each send answers while its recalculation is still going
  await A.send([cash(1)], env);
  await A.send([cash(2)], env);
  await A.send([cash(3)], env);
  assert.deepEqual(log, ["post:1", "run1", "post:2", "post:3"]);
  r.going[0]({ ok: true });
  await tick();
  assert.deepEqual(log, ["post:1", "run1", "post:2", "post:3", "run2"]);
  r.going[1]({ ok: true });
  await tick();
  assert.deepEqual(log, ["post:1", "run1", "post:2", "post:3", "run2", "reread"]);
  assert.equal(r.going.length, 2);
  // idle() ends with the last run asked for
  let idle = false;
  recalc();
  recalc.idle().then(() => { idle = true; });
  await tick();
  assert.equal(idle, false);
  r.going[2]({ ok: true });
  await tick();
  assert.equal(idle, true);
  assert.deepEqual(log.slice(-2), ["run3", "reread"]);
});

test("a background run that did not end well hands its lines over, then the page re-reads", async () => {
  const log = [];
  const start = background({
    run: async () => ({ ok: false, status: 0, problems: ["run timed out"] }),
    lines: (l) => log.push(["lines", l]),
    reread: () => log.push("reread"),
  });
  const r = await start();
  assert.equal(r.ok, false);
  await tick();
  assert.deepEqual(log, [["lines", ["run timed out"]], "reread"]);
  // a run that throws is a run that did not end well; the promise still resolves
  const thrown = [];
  const t = background({ run: async () => { throw new Error("x"); }, lines: (l) => thrown.push(l), reread: () => thrown.push("reread") });
  assert.equal(await t(), null);
  await tick();
  assert.deepEqual(thrown, [[], "reread"]);
  // nothing asked for: idle() is already resolved
  assert.equal(await background({ run: async () => ({ ok: true }), lines() {}, reread() {} }).idle(), null);
});
