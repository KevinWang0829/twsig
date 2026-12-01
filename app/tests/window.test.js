import test from "node:test";
import assert from "node:assert/strict";
import { ROUTES, BAND, dragOf, MENU, menuStep } from "../web/js/route.js";
import { moveWindow } from "../web/js/shell.js";

const press = (extra = {}) => ({ button: 0, detail: 1, y: 20, inNav: false, control: false, modal: false, ...extra });

test("the toolbar band is the top 52px", () => {
  assert.equal(BAND, 52);
});

test("a primary press on the band drags the window; a double click zooms it", () => {
  assert.equal(dragOf(press()), "drag");
  assert.equal(dragOf(press({ y: 0 })), "drag");
  assert.equal(dragOf(press({ y: 51.5 })), "drag");
  assert.equal(dragOf(press({ detail: 2 })), "zoom");
});

test("the navigation's empty part drags at any height", () => {
  assert.equal(dragOf(press({ y: 600, inNav: true })), "drag");
  assert.equal(dragOf(press({ y: 600, inNav: true, detail: 2 })), "zoom");
});

test("below the band, outside the navigation: nothing", () => {
  assert.equal(dragOf(press({ y: 52 })), null);
  assert.equal(dragOf(press({ y: 300 })), null);
  assert.equal(dragOf(press({ y: 300, detail: 2 })), null);
});

test("never on a control, under a dialog, with another button, or on a third click", () => {
  assert.equal(dragOf(press({ control: true })), null);
  assert.equal(dragOf(press({ inNav: true, control: true })), null);
  assert.equal(dragOf(press({ modal: true })), null);
  assert.equal(dragOf(press({ button: 1 })), null);
  assert.equal(dragOf(press({ button: 2 })), null);
  assert.equal(dragOf(press({ detail: 3 })), null);
  assert.equal(dragOf(press({ detail: 0 })), null);
});

const calm = (extra = {}) => ({ stopped: false, setup: false, modal: false, running: false, hash: "#/today", ...extra });

test("the menu's details: a page each, in the order of the navigation, then update", () => {
  assert.deepEqual(MENU, [...ROUTES.map((r) => `go:${r}`), "update"]);
  assert.equal(MENU.length, 8);
});

test("a page item goes to its page; the page already shown is re-read", () => {
  assert.deepEqual(menuStep("go:holdings", calm()), { go: "holdings" });
  assert.deepEqual(menuStep("go:help", calm()), { go: "help" });
  assert.deepEqual(menuStep("go:today", calm()), { reload: true });
  assert.deepEqual(menuStep("go:holdings", calm({ hash: "#/holdings/1103" })), { go: "holdings" });
});

test("update runs unless a run is going", () => {
  assert.deepEqual(menuStep("update", calm()), { update: true });
  assert.equal(menuStep("update", calm({ running: true })), null);
  assert.deepEqual(menuStep("go:settings", calm({ running: true })), { go: "settings" });
});

test("nothing while stopped, during first-time setup or under a dialog", () => {
  for (const state of [{ stopped: true }, { setup: true }, { modal: true }]) {
    for (const detail of MENU) assert.equal(menuStep(detail, calm(state)), null, `${detail} ${JSON.stringify(state)}`);
  }
});

test("any other detail does nothing", () => {
  for (const detail of ["go:", "go:nope", "go:constructor", "today", "reload", "", null, undefined, 3, "update "]) {
    assert.equal(menuStep(detail, calm()), null, String(detail));
  }
});

test("moveWindow(): nothing outside the app; exactly the op inside; anything else sends nothing", async () => {
  moveWindow("drag");
  const sent = [];
  globalThis.window = { webkit: { messageHandlers: { shell: { postMessage: (m) => { sent.push(m); return Promise.resolve({ ok: true }); } } } } };
  try {
    moveWindow("drag");
    moveWindow("zoom");
    moveWindow("close");
    moveWindow("constructor");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.deepEqual(sent, [{ op: "window.drag" }, { op: "window.zoom" }]);
    window.webkit.messageHandlers.shell.postMessage = () => Promise.reject(new Error("no"));
    moveWindow("drag");
    await new Promise((resolve) => setTimeout(resolve, 0));
  } finally {
    delete globalThis.window;
  }
});
