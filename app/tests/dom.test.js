import test from "node:test";
import assert from "node:assert/strict";
import { h, text } from "../web/js/ui/dom.js";
import { ICONS, icon } from "../web/js/ui/icon.js";
import { T } from "../web/js/text.js";

test("text shows a missing value as a dash and never as null, undefined or NaN", () => {
  assert.equal(text(null), "—");
  assert.equal(text(undefined), "—");
  assert.equal(text(0), "0");
  assert.equal(text(""), "");
  assert.equal(text("台積電"), "台積電");
  assert.equal(T.dash, "—");
});

test("the built-in icon names", () => {
  assert.deepEqual([...ICONS].sort(),
    ["alert", "check", "chevron-right", "close", "more", "plus", "refresh"]);
});

test("an unknown icon name throws before the page is touched", () => {
  assert.throws(() => icon("nope"));
});

test("the shell has seven nav labels, 說明 last", () => {
  assert.deepEqual(Object.keys(T.nav), ["today", "holdings", "candidates", "ideas", "scorecard", "settings", "help"]);
  assert.equal(T.nav.help, "說明");
});

test("text shows a dash for NaN and the infinities too", () => {
  assert.equal(text(NaN), "—");
  assert.equal(text(Infinity), "—");
  assert.equal(text(-Infinity), "—");
  assert.equal(text(-1.5), "-1.5");
});

test("an on-event attribute that is not a function throws", () => {
  assert.throws(() => h("a", { onclick: "x()" }), /onclick/);
  assert.throws(() => h("a", { onmouseover: 1 }), /onmouseover/);
  assert.throws(() => h("a", { onclick: true }), /onclick/);
});
