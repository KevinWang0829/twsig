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
//   bands(points, width, height) -> {ahead: "M…Z…", behind: "M…Z…"}: the area between the two lines on the same
//   scale as paths(), as closed shapes: `ahead` where the price line is above the second line, `behind` where it is
//   below. The lines are followed point to point and cut where they cross, so a shape never spills past the line;
//   a point without both values ends the shape before it. Nothing between the lines: "".
//
//   shareBar(parts: [{key, share}], label) -> a bar of the parts side by side, each as wide as its share of their
//     sum (a part without a positive share is left out; nothing positive: an empty bar), its class `seg-<key>`.
//   draw(root, chartVm, label, options = {}): chartVm = {points, marks, axis: {first, last}}; the price line in the primary text colour,
//   the 60-day line in the secondary colour, buy marks red and sell marks green, three values on the y axis and the
//   first and last days under the x axis (chartVm.axis, written by the page's model in the pages' form, ruling R25;
//   axisLabels(chartVm) gives them; 14px, secondary text). options.format writes a y-axis value (prices by
//   default; the Scorecard page passes money) and options.left is the room left of the plot for those values.
//   options.plain: the two lines alone, edge to edge, without the values and the days (the page writes the days and
//   the lines' names under it); options.fit: as high as the root itself (its height is the stylesheet's);
//   options.gap: the area between the lines tinted, red where the price line is above and green where it is below
//   (bands(); the lines stay on top). No gradient, no animation. Nothing to draw: a dash.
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
const PLAIN = 4;          // room above and under a plain plot (a line's own thickness is not cut)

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

// The scale both lines share: null when there is no value at all.
function scaleOf(list, width, height) {
  const values = list.flatMap((p) => [p.price, p.line]).filter(finite);
  if (list.length === 0 || values.length === 0) return null;
  const low = Math.min(...values);
  const high = Math.max(...values);
  const flat = high === low;
  const y = (v) => (finite(v) ? (flat ? height / 2 : ((high - v) / (high - low)) * height) : null);
  const xs = list.map((_, i) => (list.length === 1 ? width / 2 : (i / (list.length - 1)) * width));
  return { low, high, flat, y, xs };
}

export function paths(points, width, height, marks = []) {
  const list = Array.isArray(points) ? points : [];
  const scale = scaleOf(list, width, height);
  if (scale === null) {
    return { price: "", line: "", marks: [], ticks: [], first: list.length ? list[0].date : null, last: list.length ? list[list.length - 1].date : null };
  }
  const { low, high, flat, y, xs } = scale;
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

export function bands(points, width, height) {
  const list = Array.isArray(points) ? points : [];
  const scale = scaleOf(list, width, height);
  const out = { ahead: "", behind: "" };
  if (scale === null) return out;
  // a run: one closed shape, along the price line (top) and back along the second line (bottom)
  let run = null;
  const close = () => {
    if (run) {
      const around = [...run.top, ...run.bottom.reverse()];
      out[run.side] += `${around.map(([x, y], i) => `${i ? "L" : "M"}${num(x)},${num(y)}`).join("")}Z`;
    }
    run = null;
  };
  const piece = (side, from, to) => {
    if (!run || run.side !== side || run.end !== from) {
      close();
      run = { side, top: [[from.x, from.a]], bottom: [[from.x, from.b]], end: from };
    }
    run.top.push([to.x, to.a]);
    run.bottom.push([to.x, to.b]);
    run.end = to;
  };
  const sideOf = (d) => (d > 0 ? "ahead" : "behind");
  let prev = null;
  list.forEach((p, i) => {
    if (!finite(p.price) || !finite(p.line)) {
      prev = null;
      return;
    }
    // d: how far the price line is above the second line (in value, so its sign is the side)
    const cur = { x: scale.xs[i], a: scale.y(p.price), b: scale.y(p.line), d: p.price - p.line };
    if (prev) {
      if (prev.d * cur.d < 0) {
        const t = prev.d / (prev.d - cur.d);
        const y = prev.a + t * (cur.a - prev.a);
        const cross = { x: prev.x + t * (cur.x - prev.x), a: y, b: y, d: 0 };
        piece(sideOf(prev.d), prev, cross);
        piece(sideOf(cur.d), cross, cur);
      } else if (prev.d !== 0 || cur.d !== 0) {
        piece(sideOf(prev.d + cur.d), prev, cur);
      }
    }
    prev = cur;
  });
  close();
  return out;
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
  const opts = { format: priceText, left: LEFT, plain: false, fit: false, gap: false, ...options };
  let drawn = drawAt(root, chartVm, label, opts);
  if (typeof ResizeObserver === "undefined") return () => {};
  const observer = new ResizeObserver(() => {
    if (!root.isConnected) {
      observer.disconnect();
      return;
    }
    if (sizeOf(root, opts) !== drawn) drawn = drawAt(root, chartVm, label, opts);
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

// The parts are plain elements whose widths follow their shares (set on the element: the page allows no inline
// style in markup); the stylesheet gives the bar its height and the parts their greys.
export function shareBar(parts, label) {
  const bar = document.createElement("div");
  bar.className = "share-bar";
  bar.setAttribute("role", "img");
  bar.setAttribute("aria-label", label || "");
  for (const p of shareParts(parts)) {
    const seg = document.createElement("i");
    seg.className = `seg-${p.key}`;
    seg.style.flexGrow = String(p.width);
    bar.append(seg);
  }
  return bar;
}

function widthOf(root) {
  return Math.max(240, Math.round(root.clientWidth || 640));
}

// The root's own height when the drawing fits it (options.fit), else the height that goes with its width.
function heightOf(root, width, fit) {
  const own = fit ? Math.round(root.clientHeight || 0) : 0;
  return own > 0 ? own : heightAt(width);
}

// What a drawing was made for: the root's width, and its height too when the drawing fits it.
function sizeOf(root, { fit }) {
  const width = widthOf(root);
  return `${width}x${heightOf(root, width, fit)}`;
}

// Draws into `root` (emptied first) at the root's present size, one viewBox unit to one pixel; -> that size.
function drawAt(root, chartVm, label, { format, left, plain, fit, gap }) {
  const size = sizeOf(root, { fit });
  const width = widthOf(root);
  const HEIGHT = heightOf(root, width, fit);
  root.replaceChildren();
  const box = plain ? { left: 0, right: 0, top: PLAIN, bottom: PLAIN } : { left, right: RIGHT, top: TOP, bottom: BOTTOM };
  const plotW = width - box.left - box.right;
  const plotH = HEIGHT - box.top - box.bottom;
  const p = paths(chartVm && chartVm.points, plotW, plotH, chartVm && chartVm.marks);
  if (p.price === "" && p.line === "") {
    const dash = document.createElement("p");
    dash.className = "chart-empty";
    dash.textContent = T.dash;
    root.append(dash);
    return size;
  }
  const chart = svg("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, width, height: HEIGHT, class: "chart-svg", role: "img", "aria-label": label || "" });
  const plot = svg("g", { transform: `translate(${box.left},${box.top})` });
  if (gap) {
    const b = bands(chartVm && chartVm.points, plotW, plotH);
    if (b.behind) plot.append(svg("path", { d: b.behind, class: "chart-band behind" }));
    if (b.ahead) plot.append(svg("path", { d: b.ahead, class: "chart-band ahead" }));
  }
  if (p.line) plot.append(svg("path", { d: p.line, class: "chart-line" }));
  if (p.price) plot.append(svg("path", { d: p.price, class: "chart-price" }));
  for (const m of p.marks) plot.append(svg("circle", { cx: m.x, cy: m.y, r: MARK, class: `chart-mark ${m.side === "sell" ? "sell" : "buy"}` }));
  chart.append(plot);
  if (!plain) {
    for (const t of p.ticks) chart.append(text(left - 12, TOP + t.y + 5, "end", format(t.value)));
    const axis = axisLabels(chartVm);
    chart.append(text(left, HEIGHT - 8, "start", axis.first), text(width - RIGHT, HEIGHT - 8, "end", axis.last));
  }
  root.append(chart);
  return size;
}
