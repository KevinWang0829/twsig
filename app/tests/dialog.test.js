import test from "node:test";
import assert from "node:assert/strict";
import { guard, nextFocus, closeAll, isOpen, slot } from "../web/js/ui/dialog.js";

test("dialog.js imports without a DOM", () => {
  assert.equal(typeof globalThis.document, "undefined");
});

test("a second call while the first is pending runs once", async () => {
  let n = 0, release;
  const g = guard(() => new Promise((r) => { n++; release = r; }));
  const a = g(), b = g();
  assert.equal(a, b);
  release();
  await a;
  assert.equal(n, 1);
  g();
  assert.equal(n, 2);
});

test("guard passes the arguments and the answer through, and frees itself after a failure", async () => {
  const g = guard(async (x, y) => x + y);
  assert.equal(await g(2, 3), 5);
  let calls = 0;
  const bad = guard(() => { calls++; throw new Error("boom"); });
  await assert.rejects(bad(), /boom/);
  await assert.rejects(bad(), /boom/);
  assert.equal(calls, 2);
});

test("Tab stays inside the dialog: it wraps at both ends", () => {
  const list = ["field", "cancel", "submit"];
  assert.equal(nextFocus(list, "submit", false), "field");
  assert.equal(nextFocus(list, "field", true), "submit");
  assert.equal(nextFocus(list, "field", false), null);     // the browser moves on by itself inside the dialog
  assert.equal(nextFocus(list, "cancel", true), null);
  assert.equal(nextFocus(list, "outside", false), "field"); // focus that escaped comes back
  assert.equal(nextFocus(list, "outside", true), "submit");
  assert.equal(nextFocus([], "x", false), null);
});

test("closeAll dismisses the open dialog and frees the slot, so the next dialog can open", () => {
  let dismissed = 0;
  const entry = { dismiss: () => { dismissed++; } };
  assert.equal(isOpen(), false);
  slot.claim(entry);
  assert.equal(isOpen(), true);
  assert.throws(() => slot.claim({ dismiss() {} }), /already open/);
  closeAll();
  assert.equal(dismissed, 1);
  assert.equal(isOpen(), false);
  closeAll();
  assert.equal(dismissed, 1);
  const next = { dismiss() {} };
  slot.claim(next);
  slot.release({ dismiss() {} });
  assert.equal(isOpen(), true);
  slot.release(next);
  assert.equal(isOpen(), false);
});
