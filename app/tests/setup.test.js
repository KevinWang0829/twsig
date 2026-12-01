import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as setup from "../web/js/model/setup.js";
import { shareRows, trendRows } from "../web/js/model/settings.js";
import { T } from "../web/js/text.js";

const { step, run, payload, parsePlace, refusal, confirmLines, build, emptyForm, blankHolding, blankOther, PATHS, canSubmit } = setup;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const U = T.setup;
const C = T.check;

const ok = (data, status = 200) => ({ ok: true, status, data, problems: [], written: [], unauthorised: false });
const bad = (status, problems, extra = {}) => ({ ok: false, status, data: null, problems, written: [], unauthorised: status === 403, ...extra });
const offline = () => bad(0, [T.offline], { offline: true });

// a page load as api.load gives it, from a fixture's answers
function loaded(f, paths = PATHS) {
  const out = { problems: {} };
  for (const p of paths) out[p] = f[p];
  return out;
}

const LIST_DAY = "2007-12-24";

function fullForm() {
  return {
    share: "0.2",
    trend: "off",
    holdings: [
      { code: "1101", shares: "1000", cost: "35.5", buy_date: "" },
      { code: "1102", shares: "2,000", cost: "40", buy_date: "2007-06-01" },
      { code: "", shares: "", cost: "", buy_date: "" },
      { code: "２３３０", shares: "500", cost: "60.2", buy_date: "" },
      { code: "2303", shares: "300", cost: "18", buy_date: "" },
      { code: "2401", shares: "100", cost: "22.15", buy_date: "2007-12-24" },
      { code: "1101", shares: "200", cost: "30", buy_date: "2005-01-03" },
    ],
    cash: "20000",
    others: [
      { key: "00679B", name: "元大美債20年", shares: "", value: "15,500" },
      { key: "", name: "", shares: "", value: "" },
    ],
  };
}

// ---- the payload

test("setup payload: a full form, key by key", () => {
  const out = payload(fullForm(), LIST_DAY);
  assert.equal(out.errors, undefined);
  assert.deepEqual(out.payload, {
    settings: { stock_share: 0.2, trend_rule: false },
    cash: 20000,
    holdings: [
      { code: "1101", shares: 1000, cost: 35.5, buy_date: null },
      { code: "1102", shares: 2000, cost: 40, buy_date: "2007-06-01" },
      { code: "2330", shares: 500, cost: 60.2, buy_date: null },
      { code: "2303", shares: 300, cost: 18, buy_date: null },
      { code: "2401", shares: 100, cost: 22.15, buy_date: "2007-12-24" },
      { code: "1101", shares: 200, cost: 30, buy_date: "2005-01-03" },
    ],
    others: [{ key: "00679B", name: "元大美債20年", shares: null, value: 15500 }],
  });
  assert.deepEqual(Object.keys(out.payload), ["settings", "cash", "holdings", "others"]);
  // where each sent row came from in the form (blank rows dropped)
  assert.deepEqual(out.rows, { holdings: [0, 1, 3, 4, 5, 6], others: [0] });
});

test("setup payload: the trend rule on, an other asset by shares, no holdings at all, cash 0", () => {
  const out = payload({ share: "0", trend: "on", holdings: [blankHolding()], cash: "0", others: [{ key: " 00646 ", name: "", shares: "1000", value: "" }] }, LIST_DAY);
  assert.deepEqual(out.payload, {
    settings: { stock_share: 0, trend_rule: true },
    cash: 0,
    holdings: [],
    others: [{ key: "00646", name: "", shares: 1000, value: null }],
  });
});

test("setup payload: blank rows dropped, bad numbers named by field, cash required", () => {
  const form = fullForm();
  form.cash = "";
  form.holdings[0].cost = "";
  form.holdings[1].shares = "10.5";
  form.holdings[3].code = "台積電";
  form.holdings[4].buy_date = "2007-12-25";
  form.holdings[5].buy_date = "2007-02-30";
  form.holdings[6].shares = "-5";
  form.others[0].value = "";
  form.others[1].name = "only a name";
  assert.deepEqual(payload(form, LIST_DAY), {
    errors: {
      cash: C.required,
      "holdings[0].cost": C.required,
      "holdings[1].shares": C.positiveWhole,
      "holdings[3].code": C.codeForm,
      "holdings[4].buy_date": C.afterTakeover,
      "holdings[5].buy_date": C.date,
      "holdings[6].shares": C.positiveWhole,
      "others[0].value": C.otherValue,
      "others[1].key": C.code,
      "others[1].value": C.otherValue,
    },
  });
});

test("setup payload: each validation rule", () => {
  const one = (holding) => payload({ ...emptyForm(), share: "0.2", trend: "off", cash: "0", holdings: [{ ...blankHolding(), ...holding }] }, LIST_DAY);
  assert.deepEqual(one({ code: "1101", shares: "0", cost: "1" }).errors, { "holdings[0].shares": C.positiveWhole });
  assert.deepEqual(one({ code: "1101", shares: "1", cost: "0" }).errors, { "holdings[0].cost": C.positive });
  assert.deepEqual(one({ code: "1101", shares: "1", cost: "−3" }).errors, { "holdings[0].cost": C.positive });
  // a partly filled row is an error on its empty fields; the purchase day may stay empty
  assert.deepEqual(one({ code: "1101" }).errors, { "holdings[0].shares": C.required, "holdings[0].cost": C.required });
  assert.deepEqual(one({ shares: "10" }).errors, { "holdings[0].code": C.code, "holdings[0].cost": C.required });
  assert.deepEqual(one({ buy_date: "2007-01-01" }).errors, { "holdings[0].code": C.code, "holdings[0].shares": C.required, "holdings[0].cost": C.required });
  // a full-width code and a full-width date are the same code and day
  assert.deepEqual(one({ code: " ｔｓｍ１ ", shares: "1", cost: "1", buy_date: "２００７－１２－２４" }).payload.holdings,
    [{ code: "TSM1", shares: 1, cost: 1, buy_date: "2007-12-24" }]);
  assert.deepEqual(one({ code: "11 01", shares: "1", cost: "1" }).errors, { "holdings[0].code": C.codeForm });
  // cash: 0 allowed, never negative, never empty
  const cash = (text) => payload({ ...emptyForm(), share: "0.2", trend: "off", cash: text }, LIST_DAY);
  assert.equal(cash("0").payload.cash, 0);
  assert.deepEqual(cash("-1").errors, { cash: C.negative });
  assert.deepEqual(cash(" ").errors, { cash: C.required });
  // an other asset: a key and either shares or a value (both may be given)
  const other = (o) => payload({ ...emptyForm(), share: "0.2", trend: "off", cash: "0", others: [{ ...blankOther(), ...o }] }, LIST_DAY);
  assert.deepEqual(other({ key: "x" }).errors, { "others[0].value": C.otherValue });
  assert.deepEqual(other({ value: "5" }).errors, { "others[0].key": C.code });
  assert.deepEqual(other({ key: "x", shares: "a" }).errors, { "others[0].shares": C.required });
  assert.deepEqual(other({ key: "x", shares: "3", value: "4" }).payload.others, [{ key: "x", name: "", shares: 3, value: 4 }]);
  // both choices must be made
  assert.deepEqual(payload({ ...emptyForm(), cash: "0" }, LIST_DAY).errors, { share: U.choose, trend: U.choose });
  assert.deepEqual(payload({ ...emptyForm(), share: "0.4", cash: "0" }, LIST_DAY).errors, { trend: U.choose });
});

test("the starting form: no choice made, one empty holding row, no other asset", () => {
  assert.deepEqual(emptyForm(), { share: "", trend: "", holdings: [blankHolding()], cash: "", others: [] });
  assert.deepEqual(blankHolding(), { code: "", shares: "", cost: "", buy_date: "" });
  assert.deepEqual(blankOther(), { key: "", name: "", shares: "", value: "" });
});

// ---- the refusal

test("a refusal at holdings[1].cost lands on that row's cost field", () => {
  assert.deepEqual(parsePlace("holdings[1].cost: must be a number > 0"), { section: "holdings", index: 1, field: "cost", message: "must be a number > 0" });
  assert.deepEqual(parsePlace("cash: must be a number >= 0"), { section: "cash", index: null, field: null, message: "must be a number >= 0" });
  assert.deepEqual(parsePlace("settings.stock_share: must be a number from 0 to 1"), { section: "settings", index: null, field: "stock_share", message: "must be a number from 0 to 1" });
  assert.deepEqual(parsePlace("others[0].value: must be a number or null"), { section: "others", index: 0, field: "value", message: "must be a number or null" });
  assert.deepEqual(parsePlace("holdings[2]: line 3: sell of more shares than held"), { section: "holdings", index: 2, field: null, message: "line 3: sell of more shares than held" });
  assert.equal(parsePlace("the ledger already has events; setup is only for an empty ledger"), null);
  assert.equal(parsePlace("no listed price data; run the update first"), null);
  // the payload's row 1 is the form's row 1 here; with a blank row before it, the form's row 2
  const rows = { holdings: [0, 2, 3], others: [1] };
  assert.deepEqual(refusal([
    "holdings[1].cost: must be a number > 0",
    "holdings[2].buy_date: is after the list day 2007-12-24",
    "others[0].value: must be a number or null",
    "settings.trend_rule: must be true or false",
    "settings.stock_share: must be a number from 0 to 1",
    "cash: must be a number >= 0",
    "holdings[0]: line 3: something about the batch",
    "holdings[9].cost: a row the form does not have",
    "holdings[0].lot: unknown key",
    "the ledger already has events; setup is only for an empty ledger",
  ], rows), {
    errors: {
      "holdings[2].cost": "must be a number > 0",
      "holdings[3].buy_date": "is after the list day 2007-12-24",
      "others[1].value": "must be a number or null",
      trend: "must be true or false",
      share: "must be a number from 0 to 1",
      cash: "must be a number >= 0",
    },
    lines: [
      "holdings[0]: line 3: something about the batch",
      "holdings[9].cost: a row the form does not have",
      "holdings[0].lot: unknown key",
      "the ledger already has events; setup is only for an empty ledger",
    ],
  });
  // two problems on one field: both, in order
  assert.deepEqual(refusal(["cash: a", "cash: b"], { holdings: [], others: [] }).errors, { cash: "a; b" });
});

// ---- the confirmation

test("the confirmation counts rows written: two lots of one code are two", () => {
  const { payload: p } = payload(fullForm(), LIST_DAY);
  assert.equal(p.holdings.filter((h) => h.code === "1101").length, 2);
  assert.deepEqual(confirmLines(p, LIST_DAY, "2007-12-24")[3], [U.section.holdings, "6 筆"]);
});

test("the confirmation lists what will be written, as data", () => {
  const { payload: p } = payload(fullForm(), LIST_DAY);
  assert.deepEqual(confirmLines(p, LIST_DAY, "2007-12-24"), [
    [U.listDay, "12/24"],
    [T.settings.section.shares, "20%"],
    [T.settings.section.trend, T.settings.trendWord.off],
    [U.section.holdings, U.rows(6)],
    ["", U.holding("1101", "1,000", "35.5", "")],
    ["", U.holding("1102", "2,000", "40", U.bought("6/1"))],
    ["", U.holding("2330", "500", "60.2", "")],
    ["", U.holding("2303", "300", "18", "")],
    ["", U.holding("2401", "100", "22.15", U.bought("12/24"))],
    ["", U.holding("1101", "200", "30", U.bought("2005/1/3"))],
    [U.section.cash, T.settings.yuan("20,000")],
    [U.section.others, U.rows(1)],
    ["", U.otherValue("00679B 元大美債20年", "15,500")],
  ]);
  const lines = confirmLines({ settings: { stock_share: 1, trend_rule: true }, cash: 0, holdings: [], others: [{ key: "00646", name: "", shares: 1000, value: null }] }, LIST_DAY, "2008-01-02");
  assert.deepEqual(lines, [
    [U.listDay, "2007/12/24"],
    [T.settings.section.shares, "100%"],
    [T.settings.section.trend, T.settings.trendWord.on],
    [U.section.holdings, U.rows(0)],
    [U.section.cash, T.settings.yuan("0")],
    [U.section.others, U.rows(1)],
    ["", U.otherShares("00646", "1,000")],
  ]);
});

// ---- the view model

test("ready: the heading names the list day; the choices carry the Settings page's figures", () => {
  const f = fixture("setup");
  const data = loaded(f);
  const vm = build(data, { today: f.today, trend: "" });
  assert.equal(vm.basis, U.basis("12月24日 週一"));
  assert.equal(vm.listDay, LIST_DAY);
  const rules = f["/api/rules"];
  // no trend chosen yet: the figures under the book's own trend setting (off), named in the head
  assert.deepEqual(vm.shares, shareRows(rules, false, null));
  assert.deepEqual(build(data, { today: f.today, trend: "on" }).shares, shareRows(rules, true, null));
  assert.deepEqual(build(data, { today: f.today, trend: "off" }).shares, shareRows(rules, false, null));
  assert.deepEqual(vm.trend, trendRows(rules, null));
  // the trend rule's level and trade are on the Help page
  assert.equal(vm.trendNotes, undefined);
  assert.ok(vm.shares.rows.every((r) => !r.current) && vm.trend.every((r) => !r.current));
});

// ---- the state machine

test("downloading: a list day gives the form; the status' problem lines come along", () => {
  const f = fixture("setup");
  const s = step({ name: "downloading" }, { type: "downloaded", run: ok({ running: false }), loaded: loaded(f) });
  assert.equal(s.name, "ready");
  assert.deepEqual(s.lines, []);
  assert.equal(s.data["/api/setup"].list_day, LIST_DAY);
  const g = loaded(f);
  g["/api/status"] = { problems: ["update of tpex failed"] };
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: g }).lines, ["update of tpex failed"]);
});

test("no list day: no form, the problem lines and a retry", () => {
  const nd = fixture("nodownload");
  const s = step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: loaded(nd) });
  assert.deepEqual(s, { name: "nodata", lines: ["update of twse failed", "update of tpex failed"] });
  // no status lines at all: one line says there is no listed data
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: loaded(fixture("nodata")) }),
    { name: "nodata", lines: [U.noData] });
  // the run timed out, or the server could not be reached: that line
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: bad(0, [T.runTimeout], { timedOut: true }) }),
    { name: "nodata", lines: [T.runTimeout] });
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: offline() }), { name: "nodata", lines: [T.offline] });
  const off = loaded(fixture("setup"));
  off.offline = true;
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: off }), { name: "nodata", lines: [T.offline] });
  // the setup endpoint refused
  const refused = { ...loaded(fixture("setup")), "/api/setup": null, problems: { "/api/setup": ["line 1: not JSON"] } };
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: refused }), { name: "nodata", lines: ["line 1: not JSON"] });
  // 再試一次 downloads again; nothing else leaves the view
  assert.deepEqual(step(s, { type: "retry" }), { name: "downloading" });
  assert.equal(step(s, { type: "submit", payload: {}, rows: {} }), s);
  assert.equal(canSubmit(s), false);
});

test("downloading: the ledger was set up meanwhile, or the key no longer works", () => {
  const f = loaded(fixture("week"), PATHS);
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: f }), { name: "done", result: null });
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: bad(403, ["not authorised"]) }), { name: "stopped" });
  assert.deepEqual(step({ name: "downloading" }, { type: "downloaded", run: ok({}), loaded: { problems: {}, unauthorised: true } }), { name: "stopped" });
});

test("submit: only from the form, and only once until it is answered", () => {
  const data = loaded(fixture("setup"));
  const ready = { name: "ready", data, lines: [] };
  const sent = { payload: { cash: 0 }, rows: { holdings: [], others: [] } };
  const s = step(ready, { type: "submit", ...sent });
  assert.deepEqual(s, { name: "submitting", data, ...sent });
  assert.equal(canSubmit(ready), true);
  assert.equal(canSubmit(s), false);
  assert.equal(step(s, { type: "submit", ...sent }), s);
  const refused = { name: "refused", data, problems: ["cash: x"], rows: sent.rows };
  assert.equal(canSubmit(refused), true);
  assert.equal(step(refused, { type: "submit", ...sent }).name, "submitting");
});

test("answered: 200 makes the first list; 400 is a refusal with its lines; anything else is unknown", () => {
  const data = loaded(fixture("setup"));
  const submitting = { name: "submitting", data, payload: {}, rows: { holdings: [0], others: [] } };
  assert.deepEqual(step(submitting, { type: "answered", result: ok({ list_day: LIST_DAY, events: [] }) }), { name: "listing" });
  assert.deepEqual(step(submitting, { type: "answered", result: bad(400, ["holdings[0].cost: must be a number > 0"]) }),
    { name: "refused", data, problems: ["holdings[0].cost: must be a number > 0"], rows: { holdings: [0], others: [] } });
  for (const result of [bad(500, ["internal error: OSError"]), offline(), bad(200, [T.httpError(200)])]) {
    assert.deepEqual(step(submitting, { type: "answered", result }),
      { name: "unknown", outcome: "checking", data, problems: result.problems, rows: submitting.rows });
  }
  assert.deepEqual(step(submitting, { type: "answered", result: bad(403, ["not authorised"]) }), { name: "stopped" });
});

test("unknown: the re-read decides, and nothing is ever posted again", () => {
  const data = loaded(fixture("setup"));
  const checking = { name: "unknown", outcome: "checking", data, problems: ["internal error: OSError"], rows: { holdings: [], others: [] } };
  // lines were written: how many the ledger holds, and only 繼續
  const written = step(checking, { type: "reread", loaded: { "/api/setup": { needed: false, list_day: LIST_DAY, today: LIST_DAY }, "/api/events": [{ seq: 1 }, { seq: 2 }, { seq: 3 }], problems: {} } });
  assert.deepEqual(written, { name: "unknown", outcome: "written", count: 3 });
  assert.equal(canSubmit(written), false);
  assert.equal(step(written, { type: "submit", payload: {}, rows: {} }), written);
  assert.deepEqual(step(written, { type: "continue" }), { name: "listing" });
  // nothing was written: back to the form with the server's line
  const back = step(checking, { type: "reread", loaded: { "/api/setup": { needed: true, list_day: LIST_DAY, today: LIST_DAY }, "/api/events": [], problems: {} } });
  assert.deepEqual(back, { name: "ready", data, lines: ["internal error: OSError"] });
  assert.equal(canSubmit(back), true);
  // the re-read itself failed: the ledger could not be read; submit stays off until a re-read succeeds
  const unread = step(checking, { type: "reread", loaded: { "/api/setup": null, "/api/events": null, problems: { "/api/setup": [T.offline] }, offline: true } });
  assert.deepEqual(unread, { ...checking, outcome: "unread" });
  assert.equal(canSubmit(unread), false);
  assert.equal(step(unread, { type: "submit", payload: {}, rows: {} }), unread);
  assert.deepEqual(step(unread, { type: "reread-again" }), checking);
  // a ledger read that disagrees with itself (needed, yet lines) is not decided either
  assert.deepEqual(step(checking, { type: "reread", loaded: { "/api/setup": { needed: true }, "/api/events": [{ seq: 1 }], problems: {} } }).outcome, "unread");
  assert.deepEqual(step(checking, { type: "reread", loaded: { "/api/setup": { needed: false }, "/api/events": null, problems: {} } }).outcome, "unread");
});

test("listing ends the setup; its result goes to the app", () => {
  const r = ok({ running: false });
  assert.deepEqual(step({ name: "listing" }, { type: "listed", result: r }), { name: "done", result: r });
});

// ---- the effects

function fakeEnv(answers) {
  const calls = [];
  const bodies = [];
  return {
    calls,
    bodies,
    runAndWait: async (update) => { calls.push(`run ${update}`); return answers.run; },
    load: async (paths) => { calls.push(`load ${paths.join(" ")}`); return answers.load; },
    post: async (path, body) => { calls.push(`POST ${path}`); bodies.push(body); return answers.post; },
  };
}

test("each state's one effect: download then read, post once, re-read, make the list", async () => {
  const f = fixture("setup");
  let env = fakeEnv({ run: ok({ running: false }), load: loaded(f) });
  let ev = await run({ name: "downloading" }, env);
  assert.deepEqual(env.calls, ["run true", `load ${PATHS.join(" ")}`]);
  assert.deepEqual(PATHS, ["/api/setup", "/api/status", "/api/rules", "/api/book"]);
  assert.equal(ev.type, "downloaded");
  // a failed run reads nothing more
  env = fakeEnv({ run: offline() });
  ev = await run({ name: "downloading" }, env);
  assert.deepEqual(env.calls, ["run true"]);
  assert.deepEqual(ev, { type: "downloaded", run: offline() });

  env = fakeEnv({ post: ok({ events: [] }) });
  ev = await run({ name: "submitting", payload: { cash: 1 } }, env);
  assert.deepEqual(env.calls, ["POST /api/setup"]);
  assert.deepEqual(env.bodies, [{ cash: 1 }]);
  assert.equal(ev.type, "answered");

  env = fakeEnv({ load: { problems: {} } });
  ev = await run({ name: "unknown", outcome: "checking" }, env);
  assert.deepEqual(env.calls, ["load /api/setup /api/events"]);
  assert.equal(ev.type, "reread");

  env = fakeEnv({ run: ok({}) });
  ev = await run({ name: "listing" }, env);
  assert.deepEqual(env.calls, ["run false"]);
  assert.deepEqual(ev, { type: "listed", result: ok({}) });

  // the states that wait for the user do nothing
  for (const s of [{ name: "ready" }, { name: "refused" }, { name: "nodata" }, { name: "unknown", outcome: "written" }, { name: "unknown", outcome: "unread" }, { name: "done" }]) {
    env = fakeEnv({});
    assert.equal(await run(s, env), null);
    assert.deepEqual(env.calls, []);
  }
});

test("the whole unknown path posts the setup exactly once", async () => {
  const f = fixture("setup");
  const env = fakeEnv({ run: ok({ running: false }), load: loaded(f), post: bad(500, ["internal error: OSError"]) });
  let s = step({ name: "downloading" }, await run({ name: "downloading" }, env));
  const { payload: p, rows } = payload(fullForm(), LIST_DAY);
  s = step(s, { type: "submit", payload: p, rows });
  s = step(s, await run(s, env));
  assert.equal(s.outcome, "checking");
  env.load = async (paths) => { env.calls.push(`load ${paths.join(" ")}`); return { "/api/setup": { needed: false }, "/api/events": [1, 2, 3, 4, 5, 6, 7, 8, 9], problems: {} }; };
  s = step(s, await run(s, env));
  assert.deepEqual(s, { name: "unknown", outcome: "written", count: 9 });
  s = step(s, { type: "submit", payload: p, rows });
  s = step(s, { type: "continue" });
  s = step(s, await run(s, env));
  assert.equal(s.name, "done");
  assert.equal(env.calls.filter((c) => c === "POST /api/setup").length, 1);
});

test("every fixture's setup state builds without NaN or null text", () => {
  for (const name of ["setup", "nodata", "nodownload", "week"]) {
    const f = fixture(name);
    const vm = build(loaded(f), { today: f.today, trend: "" });
    const text = JSON.stringify(vm);
    assert.doesNotMatch(text, /NaN|null|undefined|Infinity/, name);
  }
});
