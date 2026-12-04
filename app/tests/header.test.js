import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as header from "../web/js/model/header.js";
import { T } from "../web/js/text.js";

const { build, endpoints } = header;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

// Every string anywhere in a value; none may read NaN, null or undefined.
function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) scan(v, `${where}.${k}`);
  } else {
    assert.ok(typeof value === "boolean", `${where} is ${value}`);
  }
}

test("the header reads exactly status, view, anchor, run and the book", () => {
  // the book too: a refused read of it is what says the ledger cannot be read (D17)
  assert.deepEqual(endpoints, ["/api/status", "/api/view", "/api/anchor", "/api/run", "/api/book"]);
});

test("first: title is the next open day and the list is marked", () => {
  const vm = build(fixture("first"), ctxOf(fixture("first")));
  assert.equal(vm.title, "5月14日 週三 開盤");
  assert.equal(vm.sub, "依 5/13 收盤計算・暫定");
  assert.deepEqual(vm.notes, []);
  assert.deepEqual(vm.problems, []);
  assert.equal(vm.canRestart, false);
  assert.equal(vm.running, false);
});

test("a final list says so", () => {
  const vm = build(fixture("week"), ctxOf(fixture("week")));
  assert.equal(vm.title, "1月2日 週三 開盤");
  assert.equal(vm.sub, "依 1/1 收盤計算・正式");
});

test("behind: the sub line says which market is behind and the notes name the stock", () => {
  const f = fixture("behind");
  const vm = build(f, ctxOf(f));
  assert.equal(vm.title, "10月30日 週二 開盤");
  assert.equal(vm.sub, "依 10/29 收盤計算・暫定・上櫃資料僅至 10/23");
  assert.deepEqual(vm.notes, ["6490 資料落後，本清單無法完整判斷"]);
  assert.deepEqual(vm.problems, []);
});

test("the data_behind note never carries a day: the last run's data days need not be the list's", () => {
  const f = fixture("behind");
  const note = ["6490 資料落後，本清單無法完整判斷"];
  const withThrough = (through) => ({ ...f, "/api/status": { ...f["/api/status"], data_through: through } });
  // a later run stopped after moving the data on
  assert.deepEqual(build(withThrough({ twse: "2007-10-30", tpex: "2007-10-24" }), ctxOf(f)).notes, note);
  // both markets behind the list day
  assert.deepEqual(build(withThrough({ twse: "2007-10-26", tpex: "2007-10-23" }), ctxOf(f)).notes, note);
  // no market behind at all, or no status
  assert.deepEqual(build(withThrough({ twse: "2007-10-29", tpex: "2007-10-29" }), ctxOf(f)).notes, note);
  assert.deepEqual(build({ ...f, "/api/status": null }, ctxOf(f)).notes, note);
});

test("an issue's missing parts are dashes, and a row with neither code nor status is dropped", () => {
  const f = fixture("first");
  const data = { ...f, "/api/view": { ...f["/api/view"], issues: [
    { code: null, status: null }, {}, { code: "2330", status: null }, { code: null, status: "no_price" },
  ] } };
  assert.deepEqual(build(data, ctxOf(f)).notes, ["2330 —", "— 無報價，本次未列入買進"]);
});

test("a listed market behind the other is named even when both are at or after the list day", () => {
  const f = fixture("week");
  const data = { ...f, "/api/status": { ...f["/api/status"], data_through: { twse: "2008-01-02", tpex: "2008-01-01" } } };
  assert.equal(build(data, ctxOf(f)).sub, "依 1/1 收盤計算・正式・上櫃資料僅至 1/1");
  const both = { ...f, "/api/view": { ...f["/api/view"], plan_date: "2008-01-03" } };
  assert.equal(build(both, ctxOf(f)).sub, "依 1/3 收盤計算・正式・上市資料僅至 1/1・上櫃資料僅至 1/1");
});

test("acted: a ledger changed after the list and a pick with no price are notes", () => {
  const f = fixture("acted");
  const vm = build(f, ctxOf(f));
  assert.equal(vm.sub, "依 5/13 收盤計算・正式");
  assert.deepEqual(vm.notes, ["2303 的帳目於清單產生後有異動", "2330 無報價，本次未列入買進"]);
});

test("trouble: every problem line is shown, the common ones in the app's words, and restart is offered", () => {
  const f = fixture("trouble");
  const vm = build(f, ctxOf(f));
  assert.deepEqual(vm.problems, [
    "上市資料更新失敗，稍後的排程會再試一次",
    "the log has 1 lines, fewer than the 2 recorded on 2007-12-06T07:30+08:00",
  ]);
  assert.equal(vm.canRestart, true);
  // the list to act on is the newest final one (12/5, for the open of 12/6), not the provisional one of 12/6
  assert.equal(vm.title, "12月6日 週四 開盤");
});

test("nodownload: the failed updates are problems with no list", () => {
  const f = fixture("nodownload");
  const vm = build(f, ctxOf(f));
  assert.equal(vm.title, T.noList);
  assert.equal(vm.sub, "");
  assert.deepEqual(vm.problems, [T.problemText("update of twse failed"), T.problemText("update of tpex failed")]);
  assert.equal(vm.canRestart, false);
});

test("the engine's common lines in the app's words; any other line as received", () => {
  assert.equal(T.problemText("update of twse failed"), "上市資料更新失敗，稍後的排程會再試一次");
  assert.equal(T.problemText("update of tpex failed"), "上櫃資料更新失敗，稍後的排程會再試一次");
  assert.equal(T.problemText("the update failed"), "資料更新失敗，稍後的排程會再試一次");
  assert.equal(T.problemText("backup failed: ledger.jsonl: OSError"), "備份失敗：ledger.jsonl（OSError）");
  for (const raw of ["update of xyz failed", "ledger.jsonl line 3: bad", "", "update of twse failed again"]) {
    assert.equal(T.problemText(raw), raw);
  }
});

test("the stamp is the run the lines belong to", () => {
  const f = fixture("trouble");
  assert.equal(build(f, ctxOf(f)).stamp, f["/api/status"].ran_at);
  assert.equal(build({ ...f, "/api/status": null }, ctxOf(f)).stamp, "");
});

test("a refused endpoint's lines are problems too, once each", () => {
  const f = fixture("trouble");
  const data = { ...f, "/api/view": null,
    problems: { "/api/view": ["update of twse failed", "ledger.jsonl line 3: bad"] } };
  const vm = build(data, ctxOf(f));
  assert.deepEqual(vm.problems, [
    "上市資料更新失敗，稍後的排程會再試一次",
    "the log has 1 lines, fewer than the 2 recorded on 2007-12-06T07:30+08:00",
    "ledger.jsonl line 3: bad",
  ]);
  assert.equal(vm.title, T.noList);
});

test("changed: the note that the final list differs from last night", () => {
  const f = fixture("changed");
  const vm = build(f, ctxOf(f));
  assert.deepEqual(vm.notes, [T.changed]);
  assert.equal(vm.sub, "依 11/20 收盤計算・正式");
});

test("setup and no list: a plain title, no notes", () => {
  for (const name of ["setup", "nodata"]) {
    const f = fixture(name);
    const vm = build(f, ctxOf(f));
    assert.deepEqual(vm, { title: T.noList, sub: "", problems: [], notes: [], canRestart: false, running: false, stamp: "" }, name);
  }
});

test("a run in progress is read from /api/run", () => {
  const f = fixture("first");
  assert.equal(build({ ...f, "/api/run": { running: true, status: null } }, ctxOf(f)).running, true);
  assert.equal(build({ ...f, "/api/run": null }, ctxOf(f)).running, false);
});

test("an unknown issue is still shown, with its code and status", () => {
  const f = fixture("first");
  const data = { ...f, "/api/view": { ...f["/api/view"], issues: [{ code: "2330", status: "halted_by_moon" }] } };
  assert.deepEqual(build(data, ctxOf(f)).notes, ["2330 halted_by_moon"]);
});

test("no model text is NaN or null", () => {
  assert.equal(SCENARIOS.length, 13);
  for (const s of SCENARIOS) {
    const f = fixture(s);
    const vm = build(f, ctxOf(f));
    scan(vm, s);
    assert.deepEqual(Object.keys(vm).sort(), ["canRestart", "notes", "problems", "running", "stamp", "sub", "title"], s);
  }
});

test("a later year's today: the sub line's days carry their year (ruling R25)", () => {
  const f = fixture("behind");
  const vm = build(f, { today: "2009-06-01" });
  assert.equal(vm.sub, "依 2007/10/29 收盤計算・暫定・上櫃資料僅至 2007/10/23");
  assert.equal(vm.title, "10月30日 週二 開盤");
});

test("a stock-state status of an issue is a Chinese line; an unknown one is shown as received", () => {
  const f = fixture("first");
  const statuses = ["no_data", "locked", "future_date", "moved_market", "before_data", "not_trading", "something_new"];
  const data = { ...f, "/api/view": { ...f["/api/view"], issues: statuses.map((status) => ({ code: "1101", status })) } };
  assert.deepEqual(build(data, ctxOf(f)).notes, [
    T.issue.no_data("1101"), T.issue.locked("1101"), T.issue.future_date("1101"), T.issue.moved_market("1101"),
    T.issue.before_data("1101"), T.issue.not_trading("1101"), "1101 something_new",
  ]);
  for (const s of statuses.slice(0, 6)) assert.match(T.issue[s]("1101"), /^1101 /u);
  // the user's words: the buy day and the list day (D14)
  assert.equal(T.issue.before_data("1101"), "1101 的買進日早於該股票的第一筆股價");
  assert.equal(T.issue.future_date("1101"), "1101 的買進日晚於清單日");
  assert.equal(T.issue.no_data("2330"), "2330 不在上市或上櫃資料庫中，請確認代號");
});

test("a ledger that cannot be read: the title says so and the lines stay as received (D17)", () => {
  const f = fixture("week");
  const line = "ledger.jsonl line 12: not JSON";
  const data = { ...f, "/api/view": null, "/api/book": null, problems: { "/api/view": [line], "/api/book": [line] } };
  const vm = build(data, ctxOf(f));
  assert.equal(vm.title, "無法讀取帳本");
  assert.equal(vm.sub, "");
  assert.deepEqual(vm.problems.filter((p) => p === line), [line]);
  // no list, the ledger read: the title of a missing list
  assert.equal(build({ ...f, "/api/view": null }, ctxOf(f)).title, "尚無清單");
});
