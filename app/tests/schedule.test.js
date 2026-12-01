import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { rows, timeOf, changeOf, sameReply, kept } from "../web/js/model/schedule.js";
import { shell, acceptCopy } from "../web/js/shell.js";
import { T } from "../web/js/text.js";

const C = T.schedule;
const reply = (extra = {}) => ({ evening: "21:30", morning: "07:00", enabled: true, state: "current", problems: [], ...extra });

test("no reply (outside the Mac app, or the bridge failed): no rows", () => {
  assert.equal(rows(null), null);
  assert.equal(rows(undefined), null);
  assert.equal(rows({ problems: ["unknown"] }), null);
  assert.equal(rows({ ...reply(), enabled: "yes" }), null);
});

test("a reply: the three rows with their values and actions", () => {
  const r = rows(reply());
  assert.equal(r.enabled, true);
  assert.equal(r.state, "current");
  assert.deepEqual(r.rows, [
    { key: "auto", label: C.auto, value: T.settings.trendWord.on, action: C.turnOff },
    { key: "evening", label: C.evening, value: "21:30", action: C.change },
    { key: "morning", label: C.morning, value: "07:00", action: C.change },
  ]);
  assert.deepEqual(r.lines, []);
  assert.deepEqual([C.auto, C.evening, C.morning, C.turnOff, C.turnOn, C.change], ["自動更新", "晚上更新", "早上確認", "關掉", "打開", "改"]);
});

test("off: 關 and 打開; absent or stale while on: 沒有裝好", () => {
  const off = rows(reply({ enabled: false, state: "off" }));
  assert.deepEqual(off.rows[0], { key: "auto", label: C.auto, value: T.settings.trendWord.off, action: C.turnOn });
  for (const state of ["absent", "stale"]) {
    assert.equal(rows(reply({ state })).rows[0].value, "沒有裝好");
    assert.equal(rows(reply({ state })).rows[0].action, C.turnOff);
  }
  assert.equal(rows(reply({ enabled: false, state: "absent" })).rows[0].value, T.settings.trendWord.off);
});

test("install lines are shown as written; the range words are the dialog's", () => {
  const r = rows(reply({ state: "stale", problems: ["install: Bootstrap failed: 5", "evening", "not a string", 3] }));
  assert.deepEqual(r.lines, ["Bootstrap failed: 5"]);
  const off = rows(reply({ enabled: false, state: "off", problems: ["remove: Operation not permitted"] }));
  assert.deepEqual(off.lines, ["Operation not permitted"]);
});

test("a time: H:MM or HH:MM, full-width accepted, within its key's range", () => {
  assert.deepEqual(timeOf("２１：３０", "evening"), { value: "21:30" });
  assert.deepEqual(timeOf(" 7:00 ", "morning"), { value: "07:00" });
  assert.deepEqual(timeOf("15:00", "evening"), { value: "15:00" });
  assert.deepEqual(timeOf("22:00", "evening"), { value: "22:00" });
  assert.deepEqual(timeOf("08:30", "morning"), { value: "08:30" });
  assert.deepEqual(timeOf("23:00", "evening"), { error: "要在 15:00 到 22:00 之間" });
  assert.deepEqual(timeOf("14:59", "evening"), { error: C.range.evening });
  assert.deepEqual(timeOf("06:00", "morning"), { error: "要在 07:00 到 08:30 之間" });
  assert.deepEqual(timeOf("08:31", "morning"), { error: C.range.morning });
  assert.deepEqual(timeOf("9pm", "evening"), { error: "時間寫成 21:30 這樣" });
  for (const bad of ["", "2130", "21:3", "21:300", "24:00", "21:60", "021:30", null]) {
    assert.deepEqual(timeOf(bad, "evening"), { error: C.form }, String(bad));
  }
});

test("a change: the schedule.set message with the stored values and the one changed", () => {
  const r = reply({ evening: "20:00", morning: "07:30" });
  assert.deepEqual(changeOf(r, "auto"), { op: "schedule.set", evening: "20:00", morning: "07:30", enabled: false });
  assert.deepEqual(changeOf({ ...r, enabled: false }, "auto"), { op: "schedule.set", evening: "20:00", morning: "07:30", enabled: true });
  assert.deepEqual(changeOf(r, "evening", "21:00"), { op: "schedule.set", evening: "21:00", morning: "07:30", enabled: true });
  assert.deepEqual(changeOf(r, "morning", "08:00"), { op: "schedule.set", evening: "20:00", morning: "08:00", enabled: true });
});

test("a reply that draws the same rows is the same: the page does not draw it again", () => {
  assert.equal(sameReply(reply(), reply()), true);
  assert.equal(sameReply(null, null), true);
  assert.equal(sameReply(null, { problems: ["unknown"] }), true);
  assert.equal(sameReply(reply(), { ...reply(), problems: ["evening"] }), true);
  assert.equal(sameReply(reply(), null), false);
  assert.equal(sameReply(null, reply()), false);
  assert.equal(sameReply(reply(), reply({ evening: "20:00" })), false);
  assert.equal(sameReply(reply(), reply({ state: "stale" })), false);
  assert.equal(sameReply(reply(), reply({ enabled: false, state: "off" })), false);
  assert.equal(sameReply(reply({ state: "stale" }), reply({ state: "stale", problems: ["install: Bootstrap failed: 5"] })), false);
  // current or (enabled) nothing else that shows: 開 either way
  assert.equal(sameReply(reply({ state: "current" }), reply({ state: "current", problems: [] })), true);
});

test("shell(): null outside the Mac app; the handler's answer inside; a rejection after the time-out", async () => {
  assert.equal(shell(), null);
  const sent = [];
  globalThis.window = { webkit: { messageHandlers: { shell: { postMessage: (m) => { sent.push(m); return Promise.resolve(reply()); } } } } };
  try {
    assert.deepEqual(await shell().call({ op: "schedule.get" }), reply());
    assert.deepEqual(sent, [{ op: "schedule.get" }]);
    window.webkit.messageHandlers.shell.postMessage = () => new Promise(() => {});
    await assert.rejects(shell(20).call({ op: "schedule.get" }));
    globalThis.window = {};
    assert.equal(shell(), null);
  } finally {
    delete globalThis.window;
  }
});

test("acceptCopy(): nothing outside the Mac app; exactly {op: \"copy.accept\"} inside; a failure or time-out is null", async () => {
  assert.equal(await acceptCopy(), null);
  const sent = [];
  globalThis.window = { webkit: { messageHandlers: { shell: { postMessage: (m) => { sent.push(m); return Promise.resolve({ ok: true }); } } } } };
  try {
    assert.deepEqual(await acceptCopy(), { ok: true });
    assert.deepEqual(sent, [{ op: "copy.accept" }]);
    window.webkit.messageHandlers.shell.postMessage = () => Promise.reject(new Error("no"));
    assert.equal(await acceptCopy(), null);
    window.webkit.messageHandlers.shell.postMessage = () => { throw new Error("no"); };
    assert.equal(await acceptCopy(), null);
    window.webkit.messageHandlers.shell.postMessage = () => new Promise(() => {});
    assert.equal(await acceptCopy(shell(20)), null);
  } finally {
    delete globalThis.window;
  }
});

test("kept(): a readable reply, else the last one the rows were drawn from", () => {
  const last = reply();
  const next = reply({ enabled: false, state: "off" });
  assert.equal(kept(next, last), next);
  for (const bad of [null, undefined, { problems: ["unknown"] }, "x"]) assert.equal(kept(bad, last), last);
  assert.equal(kept(null, null), null);
});

test("shell.js is the only script that reads window.webkit", () => {
  const root = new URL("../web/js/", import.meta.url);
  const files = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const url = new URL(name, dir);
      if (statSync(url).isDirectory()) walk(new URL(`${name}/`, dir));
      else if (name.endsWith(".js")) files.push(url);
    }
  };
  walk(root);
  const readers = files.filter((u) => readFileSync(u, "utf8").includes("webkit")).map((u) => u.pathname.split("/js/")[1]);
  assert.deepEqual(readers, ["shell.js"]);
});
