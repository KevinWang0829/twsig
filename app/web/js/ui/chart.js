// A price chart: the price line, a second line (the 60-day line), and buy and sell marks. paths() is pure and
// imports without a DOM; draw() builds the SVG with DOM calls (no markup strings).
//
//   paths(points: [{date, price, line}], width, height, marks: [{date, side}] = [])
//     -> {price: "M…", line: "M…", marks: [{x, y, side}], ticks: [{y, value}], first, last}
//   Points are spaced evenly by session over the width; values are scaled so the highest of both lines is at the top
//   (y 0) and the lowest at the bottom (y height). A null value breaks its line. A mark goes on the first session on
//   or after its date that has a price, at that price; a mark before the first session or after the last, or with no
//   later session that has a price, is dropped. ticks: the top, the middle and the bottom of the scale (one when the scale is flat).
//   A single point sits in the middle. An empty series (or one without any value) gives empty paths.
//
//   shareBar(parts: [{key, share}], label) -> an SVG bar of the parts side by side, each as wide as its share of
//     their sum (a part without a positive share is left out; nothing positive: an empty bar), its class `seg-<key>`.
//   draw(root, chartVm, label, options = {}): chartVm = {points, marks, axis: {first, last}}; the price line in the primary text colour,
//   the 60-day line in the secondary colour, buy marks red and sell marks green, three values on the y axis and the
//   first and last days under the x axis (chartVm.axis, written by the page's model in the pages' form, ruling R25;
//   axisLabels(chartVm) gives them; 14px, secondary text). options.format writes a y-axis value (prices by
//   default; the Scorecard page passes money) and options.left is the room left of the plot for those values. No fill, no gradient, no animation. Nothing to draw: a dash.
//   The drawing is made at the root's width, one unit to one pixel, and made again whenever that width changes, so
//   the labels stay 14px at any width; it is 240px high, 160px in a narrow place (under 480px: a side column). -> stop(): no more redrawing (the page calls it before it
//   draws again); it also stops by itself once the root has left the page.
import { T } from "../text.js";
import { price as priceText } from "../format.js";

const SVG = "http://www.w3.org/2000/svg";
const HEIGHT = 240;       // the whole drawing; a multiple of 4
const SMALL_HEIGHT = 160; // the same in a place narrower than SMALL_UNDER
const SMALL_UNDER = 480;
const TOP = 12;           // room above the plot (a mark at the top is not cut)
const BOTTOM = 32;        // room under the plot for the dates
const LEFT = 72;          // room left of the plot for the values
const RIGHT = 12;
const MARK = 4;           // a mark's radius

function finite(n) {
  return typeof n === "number" && Number.isFinite(n);
}

// Two decimals at most, no trailing zeros, never "-0".
function num(n) {
  const r = Math.round(n * 100) / 100;
  return String(r === 0 ? 0 : r);
}

function pathOf(xs, ys) {
  let d = "";
  let drawing = false;
  ys.forEach((y, i) => {
    if (y === null) {
      drawing = false;
      return;
    }
    d += `${drawing ? "L" : "M"}${num(xs[i])},${num(y)}`;
    drawing = true;
  });
  return d;
}

export function paths(points, width, height, marks = []) {
  const list = Array.isArray(points) ? points : [];
  const values = list.flatMap((p) => [p.price, p.line]).filter(finite);
  if (list.length === 0 || values.length === 0) {
    return { price: "", line: "", marks: [], ticks: [], first: list.length ? list[0].date : null, last: list.length ? list[list.length - 1].date : null };
  }
  const low = Math.min(...values);
  const high = Math.max(...values);
  const flat = high === low;
  const y = (v) => (finite(v) ? (flat ? height / 2 : ((high - v) / (high - low)) * height) : null);
  const xs = list.map((_, i) => (list.length === 1 ? width / 2 : (i / (list.length - 1)) * width));
  const first = list[0].date;
  const last = list[list.length - 1].date;
  const placed = [];
  for (const m of Array.isArray(marks) ? marks : []) {
    if (typeof m.date !== "string" || m.date < first || m.date > last) continue;
    const i = list.findIndex((p) => p.date >= m.date && finite(p.price));
    if (i === -1) continue;
    placed.push({ x: Number(num(xs[i])), y: Number(num(y(list[i].price))), side: m.side });
  }
  const ticks = flat
    ? [{ y: Number(num(height / 2)), value: high }]
    : [{ y: 0, value: high }, { y: Number(num(height / 2)), value: (high + low) / 2 }, { y: Number(num(height)), value: low }];
  return {
    price: pathOf(xs, list.map((p) => y(p.price))),
    line: pathOf(xs, list.map((p) => y(p.line))),
    marks: placed,
    ticks,
    first,
    last,
  };
}

// What draw() writes under the x axis: the model's own words for the first and the last day (never a raw date).
export function axisLabels(chartVm) {
  const axis = chartVm && chartVm.axis;
  const label = (v) => (typeof v === "string" ? v : "");
  return { first: label(axis && axis.first), last: label(axis && axis.last) };
}

function svg(tag, attrs) {
  const el = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, String(value));
  return el;
}

function text(x, y, anchor, content) {
  const el = svg("text", { x, y, "text-anchor": anchor, class: "chart-label" });
  el.textContent = content;
  return el;
}

export function draw(root, chartVm, label, options = {}) {
  const opts = { format: priceText, left: LEFT, ...options };
  let drawn = drawAt(root, chartVm, label, opts);
  if (typeof ResizeObserver === "undefined") return () => {};
  const observer = new ResizeObserver(() => {
    if (!root.isConnected) {
      observer.disconnect();
      return;
    }
    if (widthOf(root) !== drawn) drawn = drawAt(root, chartVm, label, opts);
  });
  observer.observe(root);
  return () => observer.disconnect();
}

// The drawing's height at a width.
export function heightAt(width) {
  return width < SMALL_UNDER ? SMALL_HEIGHT : HEIGHT;
}

// The widths of the parts of a share bar out of `total` units: [{key, x, width}], in order, parts without a positive
// share left out.
export function shareParts(parts, total = 100) {
  const shown = (Array.isArray(parts) ? parts : []).filter((p) => p && finite(p.share) && p.share > 0);
  const sum = shown.reduce((a, p) => a + p.share, 0);
  let x = 0;
  return shown.map((p) => {
    const width = (p.share / sum) * total;
    const part = { key: p.key, x: Number(num(x)), width: Number(num(width)) };
    x += width;
    return part;
  });
}

export function shareBar(parts, label) {
  const bar = svg("svg", { viewBox: "0 0 100 12", preserveAspectRatio: "none", class: "share-bar", role: "img", "aria-label": label || "" });
  for (const p of shareParts(parts)) bar.append(svg("rect", { x: p.x, y: 0, width: p.width, height: 12, class: `seg-${p.key}` }));
  return bar;
}

function widthOf(root) {
  return Math.max(240, Math.round(root.clientWidth || 640));
}

// Draws into `root` (emptied first) at the root's present width, one viewBox unit to one pixel; -> that width.
function drawAt(root, chartVm, label, { format, left }) {
  root.replaceChildren();
  const width = widthOf(root);
  const HEIGHT = heightAt(width);
  const plotW = width - left - RIGHT;
  const plotH = HEIGHT - TOP - BOTTOM;
  const p = paths(chartVm && chartVm.points, plotW, plotH, chartVm && chartVm.marks);
  if (p.price === "" && p.line === "") {
    const dash = document.createElement("p");
    dash.className = "chart-empty";
    dash.textContent = T.dash;
    root.append(dash);
    return width;
  }
  const chart = svg("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, width, height: HEIGHT, class: "chart-svg", role: "img", "aria-label": label || "" });
  const plot = svg("g", { transform: `translate(${left},${TOP})` });
  if (p.line) plot.append(svg("path", { d: p.line, class: "chart-line" }));
  if (p.price) plot.append(svg("path", { d: p.price, class: "chart-price" }));
  for (const m of p.marks) plot.append(svg("circle", { cx: m.x, cy: m.y, r: MARK, class: `chart-mark ${m.side === "sell" ? "sell" : "buy"}` }));
  chart.append(plot);
  for (const t of p.ticks) chart.append(text(left - 12, TOP + t.y + 5, "end", format(t.value)));
  const axis = axisLabels(chartVm);
  chart.append(text(left, HEIGHT - 8, "start", axis.first), text(width - RIGHT, HEIGHT - 8, "end", axis.last));
  root.append(chart);
  return width;
}
