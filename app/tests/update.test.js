import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { rows, started, installed, sameReply, kept, TIMEOUT } from "../web/js/model/update.js";
import { build } from "../web/js/model/settings.js";
import { shell } from "../web/js/shell.js";
import { T } from "../web/js/text.js";

const C = T.appUpdate;
const reply = (extra = {}) => ({ version: "0.3.0", standalone: true, canUpdate: true, latest: null, state: "idle", problems: [], ...extra });
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));

test("the words of the rows", () => {
  assert.deepEqual([C.version, C.latest, C.install, C.check, C.checking, C.downloading, C.installing],
    ["版本", "新版", "更新", "檢查", "檢查中", "下載中", "安裝中"]);
});

test("no reply (outside the Mac app, the bridge failed or answered something else): no rows", () => {
  for (const bad of [null, undefined, "0.3.0", [], {}, { problems: ["unknown"] }, { installed: "0.3.0" },
    reply({ version: "" }), reply({ version: 3 }), reply({ standalone: "yes" }), reply({ canUpdate: 1 }),
    reply({ latest: undefined }), reply({ latest: "" }), reply({ latest: 4 }), reply({ state: "ready" }), reply({ state: null })]) {
    assert.equal(rows(bad), null, JSON.stringify(bad));
  }
});

test("nothing newer known: only the running version, with 檢查 in the downloadable app", () => {
  assert.deepEqual(rows(reply()), {
    state: "idle",
    rows: [{ key: "version", label: "版本", value: "0.3.0", action: "檢查", status: null }],
    lines: [],
  });
});

test("the development build shows only its version: no action, no second row", () => {
  const r = rows(reply({ standalone: false, canUpdate: false }));
  assert.deepEqual(r.rows, [{ key: "version", label: C.version, value: "0.3.0", action: null, status: null }]);
  assert.deepEqual(r.lines, []);
});

test("a newer version: 新版 with its number and 更新", () => {
  const r = rows(reply({ latest: "0.4.0" }));
  assert.deepEqual(r.rows, [
    { key: "version", label: C.version, value: "0.3.0", action: C.check, status: null },
    { key: "latest", label: "新版", value: "0.4.0", action: "更新", status: null },
  ]);
  assert.deepEqual(r.lines, []);
});

test("while the app works the row says so and no action is offered", () => {
  const checking = rows(reply({ latest: "0.4.0", state: "checking" }));
  assert.deepEqual(checking.rows.map((r) => [r.action, r.status]), [[null, "檢查中"], [null, null]]);
  const downloading = rows(reply({ latest: "0.4.0", state: "downloading" }));
  assert.deepEqual(downloading.rows.map((r) => [r.value, r.action, r.status]), [["0.3.0", null, null], ["0.4.0", null, "下載中"]]);
  const installing = rows(reply({ latest: "0.4.0", state: "installing" }));
  assert.deepEqual(installing.rows.map((r) => [r.value, r.action, r.status]), [["0.3.0", null, null], ["0.4.0", null, "安裝中"]]);
  // checking with nothing known yet: one row
  assert.deepEqual(rows(reply({ state: "checking" })).rows, [{ key: "version", label: C.version, value: "0.3.0", action: null, status: C.checking }]);
});

test("an install that stopped: its lines as written, and 更新 again", () => {
  const r = rows(reply({ latest: "0.4.0", state: "failed", problems: ["check: 無法連線至 GitHub", "install: 下載檔案大小不符", "install: x: y", "not tagged", 3, null] }));
  assert.equal(r.state, "failed");
  assert.deepEqual(r.lines, ["下載檔案大小不符", "x: y"]);
  assert.deepEqual(r.rows.map((x) => x.action), [C.check, C.install]);
});

test("a check that got no answer is silent: its lines are never shown", () => {
  const r = rows(reply({ problems: ["check: 無法連線至 GitHub", "check: The request timed out."] }));
  assert.deepEqual(r.lines, []);
  assert.equal(r.rows.length, 1);
  assert.deepEqual(rows(reply({ problems: "check: x" })).lines, []);
  assert.deepEqual(rows(reply({ problems: undefined })).lines, []);
});

test("an app that cannot replace itself: the number, no 更新, and the app's line of why", () => {
  const r = rows(reply({ latest: "0.4.0", canUpdate: false, problems: ["install: App 所在資料夾無法寫入，無法自行更新"] }));
  assert.deepEqual(r.rows[1], { key: "latest", label: C.latest, value: "0.4.0", action: null, status: null });
  assert.deepEqual(r.lines, ["App 所在資料夾無法寫入，無法自行更新"]);
});

test("started(): the state at once, an earlier install's lines gone, a check keeps them", () => {
  const failed = reply({ latest: "0.4.0", state: "failed", problems: ["check: a", "install: b"] });
  assert.deepEqual(started(failed, "downloading"), { ...failed, state: "downloading", problems: ["check: a"] });
  assert.deepEqual(rows(started(failed, "downloading")).lines, []);
  assert.deepEqual(rows(started(failed, "downloading")).rows[1], { key: "latest", label: C.latest, value: "0.4.0", action: null, status: C.downloading });
  assert.deepEqual(started(failed, "checking"), { ...failed, state: "checking" });
  assert.deepEqual(rows(started(failed, "checking")).lines, ["b"]);
  assert.deepEqual(started(reply({ problems: undefined }), "checking").problems, []);
  // the reply given is not changed
  assert.equal(failed.state, "failed");
});

test("installed(): only the app's answer that the new version is in place", () => {
  assert.equal(installed({ installed: "0.4.0" }), true);
  for (const other of [null, undefined, reply(), { installed: "" }, { installed: true }, { problems: ["unknown"] }, "0.4.0"]) {
    assert.equal(installed(other), false, JSON.stringify(other));
  }
});

test("a reply that draws the same rows is the same: the page does not draw it again", () => {
  assert.equal(sameReply(reply(), reply()), true);
  assert.equal(sameReply(null, { problems: ["unknown"] }), true);
  assert.equal(sameReply(reply(), reply({ problems: ["check: x"] })), true);
  assert.equal(sameReply(reply({ latest: "0.4.0" }), reply({ latest: "0.4.0", state: "failed" })), true);
  assert.equal(sameReply(reply(), null), false);
  assert.equal(sameReply(reply(), reply({ latest: "0.4.0" })), false);
  assert.equal(sameReply(reply({ latest: "0.4.0" }), reply({ latest: "0.4.0", state: "downloading" })), false);
  assert.equal(sameReply(reply({ latest: "0.4.0", state: "downloading" }), reply({ latest: "0.4.0", state: "installing" })), false);
  assert.equal(sameReply(reply({ latest: "0.4.0" }), reply({ latest: "0.4.0", canUpdate: false })), false);
  assert.equal(sameReply(reply({ state: "failed" }), reply({ state: "failed", problems: ["install: x"] })), false);
  assert.equal(sameReply(reply(), reply({ version: "0.3.1" })), false);
});

test("kept(): a readable reply, else the last one the rows were drawn from", () => {
  const last = reply();
  const next = reply({ latest: "0.4.0" });
  assert.equal(kept(next, last), next);
  for (const bad of [null, undefined, { problems: ["unknown"] }, { installed: "0.4.0" }, "x"]) assert.equal(kept(bad, last), last);
  assert.equal(kept(null, null), null);
});

test("the page waits longer than the app's own time-outs (30 s for the feed; ten minutes and five for an install)", () => {
  assert.ok(TIMEOUT.check > 30 * 1000 && TIMEOUT.check <= 60 * 1000);
  assert.ok(TIMEOUT.install > (30 + 600 + 300) * 1000);
});

test("the three messages are exactly their op, and a long wait is the caller's", async () => {
  const sent = [];
  globalThis.window = { webkit: { messageHandlers: { shell: { postMessage: (m) => { sent.push(m); return Promise.resolve(reply()); } } } } };
  try {
    for (const op of ["update.get", "update.check", "update.install"]) assert.deepEqual(await shell(TIMEOUT.check).call({ op }), reply());
    assert.deepEqual(sent, [{ op: "update.get" }, { op: "update.check" }, { op: "update.install" }]);
  } finally {
    delete globalThis.window;
  }
});

test("the Settings view model has no version rows: they come only from the app's reply", () => {
  const f = fixture("week");
  const vm = build(f, { today: f.today });
  assert.equal(vm.appUpdate, undefined);
  const labels = vm.update.map(([label]) => label);
  assert.equal(labels.length, 5);
  for (const word of [C.latest, C.install, C.check]) assert.ok(!labels.includes(word), word);
});

test("no sentence on the rows: every word of the group is a label, an action or a state", () => {
  for (const [key, word] of Object.entries(C)) {
    assert.equal(typeof word, "string", key);
    assert.ok(word.length <= 4, `${key}: ${word}`); // 檢查更新 is the longest: a button, not a sentence
    assert.doesNotMatch(word, /[。，；]/, key);
  }
});
