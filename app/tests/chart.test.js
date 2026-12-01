import test from "node:test";
import assert from "node:assert/strict";
import { paths } from "../web/js/ui/chart.js";

const pts = (prices, lines = []) => prices.map((price, i) => ({ date: `2008-01-${String(i + 10).padStart(2, "0")}`, price, line: lines[i] ?? null }));

test("chart.js imports without a DOM", () => {
  assert.equal(typeof globalThis.document, "undefined");
});

test("chart: points are scaled to the box, the highest at the top and the lowest at the bottom", () => {
  const p = paths(pts([10, 20, 30], [null, 15, 25]), 100, 40);
  assert.equal(p.price, "M0,40L50,20L100,0");
  assert.equal(p.line, "M50,30L100,10");
  assert.deepEqual(p.ticks, [{ y: 0, value: 30 }, { y: 20, value: 20 }, { y: 40, value: 10 }]);
  assert.deepEqual(p.first, "2008-01-10");
  assert.deepEqual(p.last, "2008-01-12");
});

test("chart: a null point breaks the line", () => {
  const p = paths(pts([10, null, 30, 40, null], [null, null, 30, null, 40]), 400, 30);
  assert.equal(p.price, "M0,30M200,10L300,0");
  assert.equal(p.line, "M200,10M400,0");
});

test("chart: marks land on their dates; a day without a session moves to the next session; outside the series is dropped", () => {
  const points = [
    { date: "2008-01-02", price: 10, line: null },
    { date: "2008-01-03", price: 20, line: null },
    { date: "2008-01-07", price: 30, line: null },
    { date: "2008-01-08", price: null, line: null },
    { date: "2008-01-09", price: 10, line: null },
  ];
  const marks = [
    { date: "2008-01-03", side: "buy" },
    { date: "2008-01-05", side: "sell" },   // a Saturday: the next session is 01-07
    { date: "2008-01-08", side: "buy" },    // no price that day: the next session with one (01-09)
    { date: "2007-12-31", side: "buy" },    // before the series
    { date: "2008-01-10", side: "sell" },   // after it
  ];
  const p = paths(points, 400, 20, marks);
  assert.deepEqual(p.marks, [{ x: 100, y: 10, side: "buy" }, { x: 200, y: 0, side: "sell" }, { x: 400, y: 20, side: "buy" }]);
  // no later session with a price: dropped
  const tail = paths(points.slice(0, 4), 300, 20, [{ date: "2008-01-08", side: "sell" }]);
  assert.deepEqual(tail.marks, []);
});

test("chart: a series of one point sits in the middle; an empty series draws nothing", () => {
  const one = paths([{ date: "2008-01-02", price: 12.5, line: null }], 100, 40, [{ date: "2008-01-02", side: "buy" }]);
  assert.equal(one.price, "M50,20");
  assert.equal(one.line, "");
  assert.deepEqual(one.marks, [{ x: 50, y: 20, side: "buy" }]);
  assert.deepEqual(one.ticks, [{ y: 20, value: 12.5 }]);
  const none = paths([], 100, 40, [{ date: "2008-01-02", side: "buy" }]);
  assert.deepEqual(none, { price: "", line: "", marks: [], ticks: [], first: null, last: null });
  const blank = paths(pts([null, null]), 100, 40);
  assert.deepEqual([blank.price, blank.line, blank.ticks], ["", "", []]);
});

test("chart: coordinates keep two decimals at most", () => {
  const p = paths(pts([1, 2, 3, 4]), 100, 30);
  assert.equal(p.price, "M0,30L33.33,20L66.67,10L100,0");
});

// ---- the area between the two lines (the account against 0050)

const { bands } = await import("../web/js/ui/chart.js");

test("bands: above the second line is ahead, below is behind, on the lines' own scale", () => {
  // the price line above all the way: one shape along the price line and back along the other
  assert.deepEqual(bands(pts([20, 20, 20], [10, 10, 10]), 100, 10), { ahead: "M0,0L50,0L100,0L100,10L50,10L0,10Z", behind: "" });
  assert.deepEqual(bands(pts([10, 10], [20, 20]), 100, 10), { ahead: "", behind: "M0,10L100,10L100,0L0,0Z" });
  // the shapes meet the lines paths() draws
  const p = paths(pts([20, 20, 20], [10, 10, 10]), 100, 10);
  assert.equal(p.price, "M0,0L50,0L100,0");
  assert.equal(p.line, "M0,10L50,10L100,10");
});

test("bands: the shapes are cut where the lines cross, so neither spills past the crossing", () => {
  // 10 → 20 → 10 against 10 → 10 → 20: ahead from the start to the crossing at three quarters, behind after it
  const b = bands(pts([10, 20, 10], [10, 10, 20]), 100, 20);
  assert.equal(b.ahead, "M0,20L50,0L75,10L75,10L50,20L0,20Z");
  assert.equal(b.behind, "M75,10L100,20L100,0L75,10Z");
  // lines that only touch do not change side: one shape goes on through the touching point
  assert.deepEqual(bands(pts([20, 10, 20], [10, 10, 10]), 100, 10), { ahead: "M0,0L50,10L100,0L100,10L50,10L0,10Z", behind: "" });
});

test("bands: a day without both values ends the shape before it; nothing between the lines draws nothing", () => {
  const b = bands(pts([20, 20, null, 10, 10], [10, 10, 10, 20, 20]), 400, 10);
  assert.deepEqual(b, { ahead: "M0,0L100,0L100,10L0,10Z", behind: "M300,10L400,10L400,0L300,0Z" });
  assert.deepEqual(bands(pts([10, 10], [10, 10]), 100, 20), { ahead: "", behind: "" });
  assert.deepEqual(bands(pts([10, 20], [null, null]), 100, 20), { ahead: "", behind: "" });
  assert.deepEqual(bands(pts([10], [5]), 100, 20), { ahead: "", behind: "" });
  for (const none of [[], null, undefined]) assert.deepEqual(bands(none, 100, 20), { ahead: "", behind: "" });
});
