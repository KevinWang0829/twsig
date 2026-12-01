import test from "node:test";
import assert from "node:assert/strict";
import { nextIndex, placement, keyOutcome } from "../web/js/ui/menu.js";

test("menu.js imports without a DOM", () => {
  assert.equal(typeof globalThis.document, "undefined");
});

test("arrows move and wrap, Home and End jump, other keys do not move", () => {
  assert.equal(nextIndex("ArrowDown", 0, 2), 1);
  assert.equal(nextIndex("ArrowDown", 1, 2), 0);
  assert.equal(nextIndex("ArrowUp", 0, 2), 1);
  assert.equal(nextIndex("ArrowUp", 1, 2), 0);
  assert.equal(nextIndex("ArrowDown", -1, 3), 0);
  assert.equal(nextIndex("ArrowUp", -1, 3), 2);
  assert.equal(nextIndex("Home", 2, 3), 0);
  assert.equal(nextIndex("End", 0, 3), 2);
  assert.equal(nextIndex("a", 0, 3), null);
  assert.equal(nextIndex("ArrowDown", 0, 0), null);
});

const viewport = { width: 800, height: 900 };
const size = { width: 120, height: 80 };
const at = (top, right) => ({ top, bottom: top + 24, left: right - 24, right });

test("below the button when it fits, its right edge on the button's", () => {
  assert.deepEqual(placement(at(100, 700), size, viewport), { top: 128, left: 580, above: false });
});

test("above the button near the bottom of the viewport", () => {
  assert.deepEqual(placement(at(820, 700), size, viewport), { top: 736, left: 580, above: true });
});

test("never outside the viewport on either side", () => {
  assert.equal(placement(at(100, 60), size, viewport).left, 8);
  assert.equal(placement(at(100, 900), size, viewport).left, 672);
  // too tall for either side: it stays where there is more room, never above the top margin
  const tall = placement(at(20, 700), { width: 120, height: 2000 }, viewport);
  assert.equal(tall.above, false);
  assert.equal(placement(at(860, 700), { width: 120, height: 2000 }, viewport).top, 8);
});

test("keys inside an open menu: Esc closes it back on its button; Tab closes it on its button and lets Tab go on", () => {
  assert.deepEqual(keyOutcome("Escape", false, 0, 2), { close: true, refocus: true, prevent: true });
  assert.deepEqual(keyOutcome("Tab", false, 1, 2), { close: true, refocus: true, prevent: false });
  assert.deepEqual(keyOutcome("Tab", true, 0, 2), { close: true, refocus: true, prevent: false });
  assert.deepEqual(keyOutcome("ArrowDown", false, 1, 2), { move: 0, prevent: true });
  assert.equal(keyOutcome("a", false, 0, 2), null);
});
