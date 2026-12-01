import test from "node:test";
import assert from "node:assert/strict";
import { configure, get, post, load, runAndWait, recalc } from "../web/js/api.js";
import { T } from "../web/js/text.js";

// A fake fetch that answers from a script and records every call as "METHOD path".
function fake(script) {
  const calls = [];
  const queue = typeof script === "function" ? [] : [...script];
  const fetch = async (path, opts = {}) => {
    calls.push({ method: opts.method || "GET", path, opts });
    const next = typeof script === "function" ? script(path, opts) : queue.shift();
    if (next instanceof Error) throw next;
    if (next === undefined) throw new Error(`no answer scripted for ${opts.method || "GET"} ${path}`);
    const [status, body] = next;
    return { status, text: async () => (typeof body === "string" ? body : JSON.stringify(body)) };
  };
  return { fetch, calls, names: () => calls.map((c) => `${c.method} ${c.path}`) };
}
const waits = [];
const wait = async (ms) => { waits.push(ms); };
function use(script) {
  waits.length = 0;
  const f = fake(script);
  configure({ fetch: f.fetch, wait });
  return f;
}

test("a 200 gives its data, ok true and no problems", async () => {
  use([[200, { today: "2008-01-02" }]]);
  const r = await get("/api/setup");
  assert.deepEqual(r, { ok: true, status: 200, data: { today: "2008-01-02" }, problems: [], written: [], unauthorised: false });
});

test("a 200 with null is ok with null data", async () => {
  use([[200, "null"]]);
  const r = await get("/api/view");
  assert.equal(r.ok, true);
  assert.equal(r.data, null);
  assert.deepEqual(r.problems, []);
});

test("a 400 gives its problems and ok false", async () => {
  use([[400, { problems: ["date: 2008-01-03 is after today (2008-01-02, Taipei time)", "second line"] }]]);
  const r = await post("/api/event", { type: "cash" });
  assert.equal(r.ok, false);
  assert.equal(r.status, 400);
  assert.deepEqual(r.problems, ["date: 2008-01-03 is after today (2008-01-02, Taipei time)", "second line"]);
  assert.deepEqual(r.written, []);
});

test("a refused draw keeps what it wrote", async () => {
  const written = [{ type: "pick", seq: 19 }];
  use([[400, { problems: ["no slot left"], written }]]);
  const r = await post("/api/draw", { kind: "entry" });
  assert.equal(r.ok, false);
  assert.deepEqual(r.written, written);
});

test("a 500 makes the caller reload", async () => {
  use([[500, { problems: ["internal error: OSError"], written: [{ seq: 3 }] }]]);
  const r = await post("/api/event", { type: "cash" });
  assert.equal(r.ok, false);
  assert.equal(r.status, 500);
  assert.deepEqual(r.problems, ["internal error: OSError"]);
  assert.ok(Array.isArray(r.written));
  assert.deepEqual(r.written, [{ seq: 3 }]);
});

test("a body that is not JSON, or has no problems list, is one line from the status", async () => {
  use([[502, "<html>bad gateway</html>"]]);
  let r = await get("/api/view");
  assert.equal(r.ok, false);
  assert.deepEqual(r.problems, [T.httpError(502)]);
  use([[500, { error: "x" }]]);
  r = await get("/api/view");
  assert.deepEqual(r.problems, [T.httpError(500)]);
  assert.deepEqual(r.written, []);
  use([[400, { problems: "one line" }]]);
  r = await get("/api/view");
  assert.deepEqual(r.problems, [T.httpError(400)]);
});

test("a 200 that cannot be read is not ok", async () => {
  use([[200, "not json"]]);
  const r = await get("/api/view");
  assert.equal(r.ok, false);
  assert.deepEqual(r.problems, [T.httpError(200)]);
});

test("a 403 is marked unauthorised", async () => {
  use([[403, { problems: ["not authorised"] }]]);
  const r = await get("/api/view");
  assert.equal(r.ok, false);
  assert.equal(r.unauthorised, true);
  assert.deepEqual(r.problems, ["not authorised"]);
});

test("a network failure is status 0 with one line", async () => {
  use([new TypeError("Failed to fetch"), new TypeError("Failed to fetch")]);
  for (const call of [() => get("/api/view"), () => post("/api/event", {})]) {
    const r = await call();
    assert.deepEqual(r, { ok: false, status: 0, data: null, problems: [T.offline], written: [], unauthorised: false, offline: true });
  }
});

test("post sends one JSON object with the JSON content type", async () => {
  const f = use([[200, { seq: 1 }]]);
  await post("/api/event", { type: "cash", amount: 5 });
  const { method, opts, path } = f.calls[0];
  assert.equal(method, "POST");
  assert.equal(path, "/api/event");
  assert.equal(opts.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(opts.body), { type: "cash", amount: 5 });
});

test("202 counts as ok", async () => {
  use([[202, { started: true }]]);
  const r = await post("/api/run", { update: false });
  assert.equal(r.ok, true);
  assert.equal(r.status, 202);
});

test("runAndWait polls until running is false and returns the last answer", async () => {
  const f = use([[202, { started: true }], [200, { running: true, status: null }], [200, { running: true, status: null }],
    [200, { running: false, status: { ok: true } }]]);
  const r = await runAndWait(true);
  assert.deepEqual(f.names(), ["POST /api/run", "GET /api/run", "GET /api/run", "GET /api/run"]);
  assert.deepEqual(JSON.parse(f.calls[0].opts.body), { update: true });
  assert.equal(r.ok, true);
  assert.deepEqual(r.data, { running: false, status: { ok: true } });
  assert.deepEqual(waits, [1500, 1500]);
});

test("runAndWait also waits after a 409", async () => {
  const f = use([[409, { problems: ["a run is already in progress"] }], [200, { running: true }], [200, { running: false, status: null }]]);
  const r = await runAndWait(false);
  assert.deepEqual(f.names(), ["POST /api/run", "GET /api/run", "GET /api/run"]);
  assert.equal(r.ok, true);
  assert.equal(r.data.running, false);
});

test("runAndWait gives the refusal of any other answer", async () => {
  const f = use([[400, { problems: ["update: must be a boolean"] }]]);
  const r = await runAndWait(true);
  assert.deepEqual(f.names(), ["POST /api/run"]);
  assert.equal(r.ok, false);
  assert.deepEqual(r.problems, ["update: must be a boolean"]);
});

test("runAndWait stops with the failed poll's answer", async () => {
  use([[202, {}], [200, { running: true }], [500, { problems: ["internal error: X"] }]]);
  const r = await runAndWait(false);
  assert.equal(r.ok, false);
  assert.equal(r.status, 500);
});

test("a run that never ends stops after ten minutes", async () => {
  use((path, opts) => (opts.method === "POST" ? [202, { started: true }] : [200, { running: true, status: null }]));
  const r = await runAndWait(true);
  assert.equal(r.ok, false);
  assert.deepEqual(r.problems, [T.runTimeout]);
  assert.equal(r.timedOut, true);
  assert.equal(r.status, 0);
  assert.notEqual(r.offline, true);
  assert.equal(waits.length, 400);
  assert.ok(waits.every((ms) => ms === 1500));
  assert.deepEqual(r.written, []);
});

test("recalc posts again after a 409 once the earlier run ends", async () => {
  const f = use([[409, { problems: ["a run is already in progress"] }], [200, { running: true }], [200, { running: false, status: null }],
    [202, { started: true }], [200, { running: true }], [200, { running: false, status: { ok: true } }]]);
  const r = await recalc();
  assert.deepEqual(f.names(), ["POST /api/run", "GET /api/run", "GET /api/run", "POST /api/run", "GET /api/run", "GET /api/run"]);
  assert.deepEqual(f.calls.filter((c) => c.method === "POST").map((c) => JSON.parse(c.opts.body)), [{ update: false }, { update: false }]);
  assert.equal(r.ok, true);
  assert.deepEqual(r.data.status, { ok: true });
});

test("recalc after a 202 is just one run", async () => {
  const f = use([[202, {}], [200, { running: false, status: null }]]);
  const r = await recalc();
  assert.deepEqual(f.names(), ["POST /api/run", "GET /api/run"]);
  assert.equal(r.ok, true);
});

test("recalc gives up when the earlier run's polling fails", async () => {
  const f = use([[409, {}], [403, { problems: ["not authorised"] }]]);
  const r = await recalc();
  assert.deepEqual(f.names(), ["POST /api/run", "GET /api/run"]);
  assert.equal(r.ok, false);
  assert.equal(r.unauthorised, true);
});

test("load reads in parallel and keeps the problems of a refused endpoint apart", async () => {
  let inFlight = 0, most = 0;
  configure({
    wait,
    fetch: async (path) => {
      inFlight++; most = Math.max(most, inFlight);
      await new Promise((r) => setTimeout(r, 5));
      inFlight--;
      const answers = {
        "/api/view": [200, { plan_date: "2008-01-01" }],
        "/api/book": [400, { problems: ["line 3: bad"] }],
        "/api/status": [200, "null"],
      };
      const [status, body] = answers[path];
      return { status, text: async () => (typeof body === "string" ? body : JSON.stringify(body)) };
    },
  });
  const out = await load(["/api/view", "/api/book", "/api/status"]);
  assert.equal(most, 3);
  assert.deepEqual(out, { "/api/view": { plan_date: "2008-01-01" }, "/api/book": null, "/api/status": null, problems: { "/api/book": ["line 3: bad"] } });
});

test("load of a 403 says unauthorised", async () => {
  use((path) => (path === "/api/view" ? [403, { problems: ["not authorised"] }] : [200, {}]));
  const out = await load(["/api/view", "/api/book"]);
  assert.equal(out.unauthorised, true);
  assert.equal(out["/api/view"], null);
  assert.deepEqual(out.problems, { "/api/view": ["not authorised"] });
});

test("load of an unreachable server gives the offline line for every path and says offline", async () => {
  use(() => new TypeError("Failed to fetch"));
  const out = await load(["/api/view", "/api/book"]);
  assert.deepEqual(out, { "/api/view": null, "/api/book": null, problems: { "/api/view": [T.offline], "/api/book": [T.offline] }, offline: true });
});

test("load says offline when any one path could not be reached", async () => {
  use((path) => (path === "/api/book" ? new TypeError("Failed to fetch") : [200, {}]));
  const out = await load(["/api/view", "/api/book"]);
  assert.equal(out.offline, true);
  assert.deepEqual(out["/api/view"], {});
});
