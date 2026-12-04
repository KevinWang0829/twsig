// The Today page, drawn from model/today.js's view model, laid out by what matters first. At the top, full width,
// the account band: the account's value with its gap to 0050 (a link to the Scorecard), the money's make-up as one
// bar with its key, and the chart of the account against 0050 with the area between the two lines tinted. Under it
// the main pane in reading order: 今日操作 (the list for the next open, with what it leads to under its rows), 待確認,
// 候選. In a wide window (1440px and up: WIDE, the same breakpoint as app.css) an inspector stands at the right of
// the main pane and follows what is selected there: nothing selected, the market; a row of the list, that stock
// and, when the row can be recorded, the form that records that one trade; a candidate, that stock and its tick. In
// a window there is no inspector: the market is a strip of four figures at the end of the page, and a click on a row
// that can be recorded opens the fill dialog for that row alone.
// A stock's name opens its detail view when it has one (model/links.js). DOM only: every word and number comes
// from the model or text.js, and every decision about what to send and what to show afterwards is made by
// model/fills.js and model/actions.js. After any write the page is re-read; a row's state comes only from that.
// What is selected, and what was typed into the inspector's form, is the page's own state: it is kept across a
// re-read while the row is still there (model/today.js selectionOf).
import { T } from "../text.js";
import { h, clear } from "../ui/dom.js";
import { icon } from "../ui/icon.js";
import { guard, problemLine, isOpen as dialogOpen } from "../ui/dialog.js";
import { closeMenu, isMenuOpen } from "../ui/menu.js";
import { stockMaybeLink, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { draw as drawChart, shareBar, axisLabels } from "../ui/chart.js";
import { figures } from "../ui/facts.js";
import { get } from "../api.js";
import { fillDialog, fillField, manageDialog, ackDialog } from "./today-dialogs.js";
import * as CR from "./candidate-rows.js";
import * as E from "../model/events.js";
import * as fills from "../model/fills.js";
import * as A from "../model/actions.js";
import { marketChart, selectionOf, inspect } from "../model/today.js";
import { detail as stockDetail } from "../model/holdings.js";
import { linker } from "../model/links.js";

const W = T.today;
const S = T.scorecard;
// The width from which the inspector stands beside the main pane: the same breakpoint as app.css.
const WIDE = "(min-width: 1440px)";

// The page's root and app and the vm drawn last, kept from the last render: a control redrawn by a re-read is found
// again by its key.
// el: the page's own element; aside: the inspector (null in a window); wide: which of the two layouts is drawn.
// href: where a stock's name leads (model/links.js), of the vm drawn last.
// stop / inspStop: the redrawing of the page's and of the inspector's charts (stopped before each is drawn again).
// sel: what is selected ("list:<id>", "cand:<code>" or null).
// form: the inspector's own state for that selection: {key, typed: {field: text} | null, errors, lines, busy}.
// market: the read of GET /api/market of this render; series: the reads of GET /api/series of this render, by code.
const page = {
  root: null, app: null, vm: null, el: null, aside: null, wide: false, href: () => null, stop: [], inspStop: [],
  sel: null, form: null, market: null, series: new Map(), watching: false,
};

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, ...labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" },
    labels.map(([text, cls]) => cell(text, cls)));
}

// A heading with what stands beside it in secondary text (a count, the places, a stock's code).
function barHeading(text, beside) {
  return h("div", { class: "bar-heading" }, h("h2", null, text), beside ? h("span", { class: "beside" }, beside) : null);
}

// A quiet link to another view, with the chevron that says it leads somewhere.
function quietLink(text, href, key) {
  return h("a", { class: "quiet-link", href, "data-key": key }, text, icon("chevron-right"));
}

// What the two lines of a chart are: the first in the primary colour, the second in the secondary.
function legend(first, second) {
  return h("span", { class: "legend" },
    h("span", { class: "legend-item value" }, h("span", { class: "swatch" }), first),
    h("span", { class: "legend-item benchmark" }, h("span", { class: "swatch" }), second));
}

// A chart with no figures of its own (ui/chart.js plain, as high as its place), and under it one line: the first
// day, the names of the two lines, the last day. -> stop()
function plot(place, chartVm, label, names, options = {}) {
  const stop = drawChart(place, chartVm, label, { plain: true, fit: true, ...options });
  const axis = axisLabels(chartVm);
  place.after(h("div", { class: "chart-axis", "aria-hidden": "true" },
    h("span", null, axis.first), legend(...names), h("span", null, axis.last)));
  return stop;
}

// Label and value rows (the inspector's facts): [[label, value]].
function facts(rows) {
  return h("dl", { class: "kv" }, rows.map(([label, value]) => [h("dt", null, label), h("dd", null, value)]));
}

// A bar's key: each part's swatch, name and share.
function mixKey(mix) {
  return h("div", { class: "mix-key" }, mix.parts.map((p) => h("span", { class: "mix-item" },
    h("i", { class: `swatch seg-${p.key}`, "aria-hidden": "true" }), p.label, h("b", null, p.pct))));
}

function mixBar(mix, which) {
  return shareBar(mix.parts, W.shareBarLabel(which, mix.said));
}

// ---- focus and the lines of a section

function focusBack(key) {
  focusOn(page.root, key);
}

function sectionLines(name, lines) {
  const place = page.root && page.root.querySelector(`[data-problems="${name}"]`);
  if (place && lines.length) place.append(...lines.map(problemLine));
}

function problemsPlace(name) {
  return h("div", { class: "section-problems", "data-problems": name, role: "status" });
}

// One write from a row (cancel, skip): app.act re-reads whatever the answer; a refusal's lines (or the line
// of an answer that did not come) are shown in the section's place after the re-read.
const act = guard(async (event, key, section) => {
  const r = await page.app.act(event);
  sectionLines(section, A.linesOf(r));
  focusBack(key);
});

// ---- the dialogs (pages/today-dialogs.js); focus comes back to the opener's key or the heading

// only: a row's id (the dialog then offers that row alone); key: what opened it.
const openFills = guard(async (data, only, key) => {
  await fillDialog(page.app, data, only ? { only } : {});
  focusBack(key || "fill");
});

const openManage = guard(async (row, key) => {
  await manageDialog(page.app, row);
  focusBack(key);
});

const openAck = guard(async (a, data, key) => {
  await ackDialog(page.app, a, data);
  focusBack(key);
});

// ---- selecting a row

// A click on a link, a button, a field or the row's own actions is that control's, not the row's.
function onControl(event) {
  return event.target instanceof Element && event.target.closest("a, button, input, .act") !== null;
}

// The rows of a list are a grid for a screen reader: each part of a row is a cell (a link keeps its own role, inside
// a cell of its own).
function asGridRow(row) {
  row.setAttribute("role", "row");
  for (const child of [...row.children]) {
    if (child.matches("a")) {
      const wrap = h("div", { class: "stock-cell", role: "gridcell" });
      child.replaceWith(wrap);
      wrap.append(child);
    } else {
      child.setAttribute("role", "gridcell");
    }
  }
  return row;
}

function grid(label, ...children) {
  return h("div", { role: "grid", "aria-label": label }, children);
}

// A row that answers a click anywhere on it (not on a control) and Enter or Space while it has focus; the arrows
// move between such rows.
function pressable(row, key, run) {
  row.setAttribute("tabindex", "0");
  row.dataset.key = `row:${key}`;
  row.addEventListener("click", (event) => {
    if (!onControl(event)) run(false);
  });
  row.addEventListener("keydown", (event) => {
    if (event.target !== row) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      run(true);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      const rows = [...page.el.querySelectorAll('[role="row"][tabindex]')];
      const next = rows[rows.indexOf(row) + (event.key === "ArrowDown" ? 1 : -1)];
      if (next) {
        event.preventDefault();
        next.focus();
      }
    }
  });
  return row;
}

// In a wide window a row selects itself for the inspector (again: nothing selected).
function selectable(row, key) {
  row.dataset.sel = key;
  row.setAttribute("aria-selected", page.sel === key ? "true" : "false");
  return pressable(row, key, (byKey) => select(page.sel === key ? null : key, byKey));
}

// by keyboard, focus goes on to the form the selection opened (Escape brings it back to the row)
function select(key, byKey = false) {
  if (page.form && page.form.busy) return;
  page.sel = key;
  page.form = null;
  scrolled.insp = 0;
  if (page.aside) page.aside.scrollTop = 0;
  for (const row of page.el.querySelectorAll("[data-sel]")) row.setAttribute("aria-selected", row.dataset.sel === key ? "true" : "false");
  drawInspector();
  if (byKey && key !== null) {
    const inputs = [...page.aside.querySelectorAll(".rec input")];
    const first = inputs.find((i) => i.value === "") || inputs[0];
    if (first) first.focus();
  }
}

function onKey(event) {
  if (event.key !== "Escape" || event.defaultPrevented) return;
  if (!page.el || !page.el.isConnected || page.sel === null || dialogOpen() || isMenuOpen()) return;
  if (page.form && page.form.busy) return;
  const key = page.sel;
  select(null);
  focusBack(`row:${key}`);
}

// The layout follows the window's width: when it crosses the breakpoint the page is drawn again from what it last
// read. Escape clears the selection. Both listeners are added once, the first time the page is drawn.
function watch() {
  if (page.watching) return;
  page.watching = true;
  document.addEventListener("keydown", onKey);
  window.addEventListener("hashchange", () => { scrolled.main = 0; scrolled.insp = 0; });
  if (typeof matchMedia !== "function") return;
  matchMedia(WIDE).addEventListener("change", () => {
    if (!page.el || !page.el.isConnected || !page.vm) return;
    closeMenu();
    render(clear(page.root), page.vm, page.app);
  });
}

function isWide() {
  return typeof matchMedia === "function" && matchMedia(WIDE).matches;
}

// ---- A. the account band

function accountBand(vm) {
  const a = vm.account;
  if (!a.shown && !a.mix) return null;
  const gap = () => (a.gap ? h("span", { class: "acct-gap" }, h("span", { class: "acct-versus" }, S.gap),
    h("span", { class: `gap ${a.gap.side}` }, a.gap.amount), h("span", { class: `gap ${a.gap.side}` }, a.gap.pct)) : null);
  const figure = a.shown
    ? h("a", { class: "acct-figure", href: "#/scorecard", "data-key": "account" },
      h("span", { class: "acct-label" }, W.accountValue), h("span", { class: "acct-value" }, a.value), gap())
    : null;
  const mix = a.mix ? h("div", { class: "acct-mix" }, mixBar(a.mix, W.mix.now), mixKey(a.mix)) : null;
  const chart = a.shown && a.hasChart ? h("div", { class: "acct-chart" }, h("div", { class: "acct-plot", "data-chart": "account" })) : null;
  // the folded band's one line, never seen: where each part of the band goes when the band folds (panes)
  const mini = h("div", { class: "acct-mini", "aria-hidden": "true" },
    a.shown ? h("span", { class: "mini-value" },
      h("span", { class: "acct-label" }, W.accountValue), h("span", { class: "mini-figure" }, a.value)) : null,
    a.shown ? gap() : null,
    a.mix ? h("div", { class: "mini-mix" }, mixBar(a.mix, W.mix.now), mixKey(a.mix)) : null);
  return [h("div", { class: chart ? "acct-full charted" : "acct-full" }, h("div", { class: "acct-top" }, figure, mix), chart), mini];
}

// ---- the panes: each scrolls on its own; the band folds into one line once the main pane leaves its top

// The folded band's height: one 24px line with 16px above and below, and the band's hairline.
const FOLDED = 57;
// How far the main pane scrolls before the band folds; it unfolds when the main pane is back at its top.
const FOLD_AT = 24;

// The parts of the band that move into the folded line, each to where its twin in `.acct-mini` stands; text keeps
// its proportions, the bar does not.
const MOVES = [
  [".acct-figure .acct-label", ".mini-value .acct-label", true],
  [".acct-value", ".mini-figure", true],
  [".acct-figure .acct-gap", ".acct-mini .acct-gap", true],
  [".acct-mix .share-bar", ".mini-mix .share-bar", false],
  [".acct-mix .mix-key", ".mini-mix .mix-key", true],
];

// What the main pane and the inspector had scrolled to, kept across a re-read and a change of layout; a visit to
// another page starts this one at the top again.
const scrolled = { main: 0, insp: 0 };

// The band stands above the panes. When the main pane scrolls past FOLD_AT the band folds, as one eased motion of
// its own (app.css): it shrinks to one line while the value, its gap, the make-up's bar and key move and shrink into
// that line and the chart rolls up from its foot; the panes grow into the room it leaves. Back at the top, it
// unfolds the same way. The inspector's scroll moves nothing else. Returns the stop function.
function panes(el) {
  const band = el.querySelector(".t-account");
  const main = el.querySelector(".today-main");
  const aside = el.querySelector(".today-insp");
  const full = band ? band.querySelector(".acct-full") : null;
  const mini = band ? band.querySelector(".acct-mini") : null;
  const chart = band ? band.querySelector(".acct-chart") : null;
  let fullHeight = 0;
  let moves = [];
  let drops = [];                          // the parts the one line has no room for: they roll up like the chart
  let folded = false;
  const show = () => {
    band.style.height = `${folded ? FOLDED : fullHeight}px`;
    for (const m of moves) m.el.style.transform = folded ? `translate(${m.dx}px, ${m.dy}px) scale(${m.sx}, ${m.sy})` : "";
    for (const d of [chart, ...drops]) if (d) d.style.clipPath = folded ? "inset(0 0 100% 0)" : "inset(0 0 0 0)";
  };
  // where each moving part stands unmoved and where it goes, from the band's layout as it is now (without motion)
  const measure = () => {
    if (!band) return;
    band.classList.add("still");
    for (const m of moves) m.el.style.transform = "";
    for (const d of drops) d.style.clipPath = "";
    fullHeight = full.offsetHeight + 1;
    // the one line as full as its width allows: without the key, then without the bar
    mini.classList.remove("no-key", "no-mix");
    if (mini.scrollWidth > mini.clientWidth) mini.classList.add("no-key");
    if (mini.scrollWidth > mini.clientWidth) mini.classList.add("no-mix");
    moves = [];
    drops = [];
    for (const [from, to, even] of MOVES) {
      const a = full.querySelector(from);
      const b = mini.querySelector(to);
      if (!a) continue;
      const r = a.getBoundingClientRect();
      const t = b ? b.getBoundingClientRect() : null;
      if (!r.width || !r.height) continue;
      if (!t || !t.width) {
        drops.push(a);
        continue;
      }
      const sx = t.width / r.width;
      const sy = t.height / r.height;
      // a part kept in shape whose own shape differs from its twin's (the key on two lines, its twin on one) cannot
      // move there without being stretched: it rolls up instead
      if (even && Math.abs(sy - sx) > 0.25 * sx) {
        drops.push(a);
        continue;
      }
      moves.push({ el: a, dx: t.left - r.left, dy: t.top - r.top, sx, sy: even ? sx : sy });
    }
    show();
    void band.offsetHeight;                // the still state is laid out before motion is allowed again
    band.classList.remove("still");
  };
  // the fold gives the pane the band's room back; a pane that would then scroll less than it has now gets that much
  // more room at its foot, so the fold never moves its scroll
  const setFolded = (on) => {
    const at = main.scrollTop;
    const left = main.scrollHeight - main.clientHeight - (fullHeight - FOLDED);
    main.style.paddingBottom = on && left < at ? `calc(var(--space-24) + ${at - left}px)` : "";
    folded = on;
    show();
  };
  const onMain = () => {
    scrolled.main = main.scrollTop;
    if (!band) return;
    if (!folded && main.scrollTop > FOLD_AT) setFolded(true);
    else if (folded && main.scrollTop <= 0) setFolded(false);
  };
  const onAside = () => { scrolled.insp = aside.scrollTop; };
  measure();
  main.scrollTop = scrolled.main;
  if (aside) aside.scrollTop = scrolled.insp;
  if (band && main.scrollTop > FOLD_AT) {   // drawn again where it was: folded at once, without motion
    band.classList.add("still");
    setFolded(true);
    void band.offsetHeight;
    band.classList.remove("still");
  }
  main.addEventListener("scroll", onMain, { passive: true });
  if (aside) aside.addEventListener("scroll", onAside, { passive: true });
  // the band's own size changes (the chart drawn, the window's width): measured again, folded or not (the parts are
  // measured unmoved and put back where the state says, without motion)
  const seen = band && typeof ResizeObserver === "function" ? new ResizeObserver(() => measure()) : null;
  if (seen) {
    seen.observe(full);
    seen.observe(band.parentElement);
  }
  return () => {
    main.removeEventListener("scroll", onMain);
    if (aside) aside.removeEventListener("scroll", onAside);
    if (seen) seen.disconnect();
  };
}

// ---- B. the main pane

// Red only on the word 買進 and green only on 賣出, and only while the row is still to do.
function listRow(row, vm) {
  const view = vm.data["/api/view"];
  const verbClass = row.state === "open" ? `verb ${row.side}` : "verb";
  const today = page.app.today;
  const actions = [];
  if (row.canSkip) {
    actions.push({ label: T.act.skip, key: `skip:${row.id}`,
      run: (key) => act(E.skip({ item: row.item, view, today }), key, "list") });
  }
  if (row.canManage) actions.push({ label: T.act.manage, key: `manage:${row.id}`, run: (key) => openManage(row, key) });
  if (row.item && A.isWaiting(row.item, view)) {
    actions.push({ label: T.act.cancel, key: `cancel:${row.id}`,
      run: (key) => act(A.cancelEvent(row.item, today), key, "list") });
  }
  const el = asGridRow(h("div", { class: `row list ${row.state === "open" ? "" : "closed"}`, "data-id": row.id },
    cell(row.verb, verbClass),
    h("div", { class: "stock-cell" }, stockMaybeLink(row, page.href(row.code), `detail:list:${row.id}`)),
    cell(row.shares, "num"),
    cell(row.amount, "num"),
    cell(row.reason, "reason"),
    rowActions(row, actions, `more:${row.id}`) || cell("")));
  if (page.wide) return selectable(el, row.key);
  // in a window: a row that can be recorded opens the dialog for that one trade
  if (!row.canFill) return el;
  el.setAttribute("aria-haspopup", "dialog");
  return pressable(el, row.key, () => openFills(vm.data, row.id, `row:${row.key}`));
}

// Under the rows: the money once the list is carried out, and what carrying it out is estimated to cost.
function summary(s) {
  if (!s) return null;
  return h("dl", { class: "list-summary" },
    s.mix ? [h("dt", null, W.summary.after), h("dd", { class: "sum-mix" }, mixBar(s.mix, W.mix.after), mixKey(s.mix))] : null,
    h("dt", null, W.summary.cost), h("dd", null, s.cost));
}

function listSection(vm) {
  const bar = h("div", { class: "bar" }, barHeading(W.section.list, vm.count),
    vm.fill ? h("button", { type: "button", class: "btn-neutral", "data-key": "fill", onclick: () => openFills(vm.data) }, vm.fill) : null);
  if (vm.empty) return [bar, h("p", { class: "nothing" }, vm.nothing), problemsPlace("list")];
  return [
    bar,
    grid(W.section.list,
      head("list", [T.col.signal], [T.col.stock], [W.head.shares, "num"], [W.head.amount, "num"], [W.head.reason], [""]),
      vm.rows.map((row) => listRow(row, vm))),
    problemsPlace("list"),
    summary(vm.summary),
  ];
}

function actionRow(a, vm) {
  const key = `ack:${a.code}:${a.kind}:${a.action.date}`;
  return h("div", { class: "row pending-action" }, stockMaybeLink(a, page.href(a.code), `detail:${key}`), cell(a.label), cell(a.date, "secondary"),
    h("button", { type: "button", class: "btn-neutral", "data-key": key, "aria-label": T.act.on(T.act.confirm, stockLabel(a)),
      onclick: () => openAck(a, vm.data, key) }, T.act.confirm));
}

function actionsSection(vm) {
  if (vm.actions.length === 0) return null;
  return [h("div", { class: "bar" }, barHeading(W.section.actions, vm.actionsCount)),
    vm.actions.map((a) => actionRow(a, vm)), problemsPlace("actions")];
}

const tick = guard(async (event, key, data) => {
  sectionLines("slots", await CR.tickLines(page.app, event, data));
  focusBack(key);
});

function tickActionsOf(c, vm) {
  return CR.tickActions(c, vm.data["/api/view"], page.app.today, (event, key) => tick(event, key, vm.data));
}

function candidateRow(c, vm) {
  const row = CR.candidateRow(c, tickActionsOf(c, vm));
  return page.wide ? selectable(asGridRow(row), `cand:${c.code}`) : row;
}

const runDraw = guard(async (kind, key) => {
  sectionLines("slots", await CR.drawLines(page.app, kind));
  focusBack(key);
});

function slotsSection(vm) {
  const s = vm.slots;
  const rows = s.candidates.map((c) => candidateRow(c, vm));
  return [
    h("div", { class: "bar" }, barHeading(W.section.slots, vm.places),
      h("div", { class: "bar-buttons" }, CR.drawButtons(s.canDraw, runDraw), quietLink(W.allCandidates, "#/candidates", "all-candidates"))),
    rows.length ? (page.wide ? grid(W.section.slots, CR.candidateHead(), rows) : [CR.candidateHead(), rows]) : null,
    problemsPlace("slots"),
  ];
}

function alertLines(alerts) {
  return alerts.length
    ? h("div", { class: "market-alerts" }, alerts.map((a) => h("p", { class: a.lead ? "market-alert" : "market-alert secondary" }, a.text)))
    : null;
}

// In a window: the market as four figures at the end of the page, with its alert lines; no chart.
function marketStrip(vm) {
  const m = vm.market;
  const H = W.marketHead;
  return [
    h("div", { class: "bar" }, barHeading(W.section.market)),
    figures([[H.index, m.index], [H.line, m.line], [H.dd20, m.dd20], [H.trend, m.trend]]),
    alertLines(vm.alerts),
  ];
}

// ---- C. the inspector

// A figure that leads a view of the inspector, with what it is beside it.
function lead(value, what) {
  return h("div", { class: "insp-lead" }, h("span", { class: "insp-figure" }, value), h("span", { class: "beside" }, what));
}

// Nothing selected: the market. Its chart is read after the view is drawn (the server computes it when asked) and
// drawn in its place; nothing to draw (no index by that day, or the database could not be read): no chart, no legend.
function marketView(v) {
  const m = v.market;
  const H = W.marketHead;
  const place = h("div", { class: "insp-plot" });
  clear(page.aside).append(
    h("div", { class: "bar" }, barHeading(W.section.market)),
    lead(m.index, H.index),
    ...[alertLines(v.alerts)].filter(Boolean),
    place,
    facts([[H.line, m.line], [H.dd20, m.dd20], [H.trend, m.trend], [H.lastAlert, m.lastAlert]]));
  loadMarket(place);
}

async function loadMarket(place) {
  if (!page.market) page.market = get("/api/market");
  const r = await page.market;
  if (!place.isConnected) return;
  const chartVm = marketChart(r.ok ? r.data : null, page.app.today);
  if (chartVm.points.length < 2) return place.remove();
  page.inspStop.push(plot(place, chartVm, W.marketChartLabel, [W.legend.index, W.marketHead.line]));
}

// The form that records the selected row's trade: the same fields, checks and error lines as the dialog's row
// (pages/today-dialogs.js fillField, model/fills.js), and the page's one primary button.
function recordForm(v, form) {
  const r = v.record;
  const ids = { n: 0, prefix: "insp-fill" };
  const fields = Object.keys(r.row.fields).map((name) => {
    const f = fillField(r.row, name, form.typed[name], form.errors && form.errors[name], ids);
    f.input.dataset.key = `insp:${name}`;
    f.input.readOnly = form.busy;
    f.input.addEventListener("input", () => { form.typed[name] = f.input.value; });
    return f.el;
  });
  return h("form", {
    class: "rec", novalidate: true, "aria-label": T.act.on(T.fill.title, stockLabel(v)), "aria-busy": form.busy ? "true" : "false",
    onsubmit: (event) => { event.preventDefault(); record(); },
  },
  h("div", { class: "rec-what" }, h("span", { class: `verb ${r.side}` }, r.verb), h("span", null, r.shares), h("span", { class: "secondary" }, r.amount)),
  h("div", { class: "rec-fields" }, fields,
    h("div", { class: "rec-go" }, h("button", { type: "submit", class: "btn", "data-key": "insp:record", disabled: form.busy }, T.fill.open))));
}

// A row of the list or a candidate: the stock, the form when the row can be recorded, a candidate's own tick, then
// the stock's last close, its chart and its facts (a stock without a detail view has none of the three).
function stockView(v) {
  if (!page.form || page.form.key !== v.key) page.form = { key: v.key, typed: null, errors: null, lines: [], busy: false };
  const form = page.form;
  if (v.record && form.typed === null) form.typed = { ...v.record.row.fields };
  const ticks = v.candidate ? tickActionsOf(v.candidate, page.vm) : [];
  const place = v.stock ? h("div", { class: "insp-plot" }) : null;
  clear(page.aside).append(...[
    h("div", { class: "bar" }, barHeading(v.name, v.named ? v.code : ""), v.href ? quietLink(W.full, v.href, "insp:full") : null),
    v.record ? recordForm(v, form) : null,
    h("div", { class: "section-problems", role: "status" }, form.lines.map(problemLine)),
    ticks.length ? h("div", { class: "insp-actions" }, ticks.map((a) => h("button", {
      type: "button", class: "btn-neutral", "data-key": `insp:${a.key}`, "aria-label": T.act.on(a.label, stockLabel(v)),
      onclick: () => a.run(`insp:${a.key}`),
    }, a.label))) : null,
    v.stock ? [lead(v.stock.close, v.stock.closeLabel), place, facts(v.stock.facts)] : null,
  ].flat().filter(Boolean));
  if (place) loadSeries(v, place);
}

// The stock's chart as its detail view draws it (GET /api/series and model/holdings.js detail, with the user's own
// buys and sells marked); a series that cannot be read or has nothing to draw leaves no empty frame.
async function loadSeries(v, place) {
  if (!page.series.has(v.code)) page.series.set(v.code, get(`/api/series?code=${encodeURIComponent(v.code)}`));
  const data = page.vm.data;
  const r = await page.series.get(v.code);
  if (!place.isConnected) return;
  const chartVm = stockDetail(v.code, r.ok ? r.data : null, data, page.app.today).chart;
  if (chartVm.points.length < 2) return place.remove();
  page.inspStop.push(plot(place, chartVm, T.holdings.chartLabel(stockLabel(v)),
    [W.legend.price, v.stock.held ? W.legend.exitLine : W.legend.line]));
}

function drawInspector() {
  if (!page.aside) return;
  for (const stop of page.inspStop) stop();
  page.inspStop = [];
  const v = inspect(page.vm, page.sel, { today: page.app.today });
  if (v.kind === "market") {
    page.form = null;
    marketView(v);
  } else {
    stockView(v);
  }
}

// 記錄成交 in the inspector: the selected row's trade goes through the dialog's own path (model/fills.js submit and
// after, as a batch of that one row; an empty form has nothing to send, so its empty fields are its errors). When it
// is recorded the page has been re-read and the selection is cleared; else the form stays with the field errors or
// the lines of what happened.
const record = guard(async () => {
  const form = page.form;
  if (!form || form.busy || form.typed === null) return;
  const id = form.key.slice("list:".length);
  const ctx = { today: page.app.today };
  const data = page.vm.data;
  const rows = fills.rows(data, ctx, id);
  if (rows.length === 0) return;
  const inputs = { [id]: { ...form.typed } };
  form.busy = true;
  form.lines = [];
  for (const input of page.aside.querySelectorAll(".rec input")) input.readOnly = true;
  for (const button of page.aside.querySelectorAll(".rec button")) button.disabled = true;
  let next;
  try {
    const result = await fills.submit(rows, inputs, {
      data, ctx, must: true, post: page.app.post, reload: page.app.reload, freshToday: page.app.freshToday,
    });
    next = fills.after(rows, inputs, result, ctx, id);
  } finally {
    form.busy = false;
  }
  if (next.close) {
    if (page.el && page.el.isConnected && page.aside) select(null);
    else page.sel = null;
    focusBack("fill");
    return;
  }
  // the re-read took the row off the page (and the selection with it): the lines go under the list
  if (page.form !== form) return sectionLines("list", next.lines);
  form.errors = next.errors ? next.errors[id] || null : null;
  form.lines = next.lines;
  if (next.rows.some((r) => r.id === id)) form.typed = { ...next.inputs[id] };
  drawInspector();
  const target = page.aside.querySelector(".rec [aria-invalid='true']") || page.aside.querySelector(".rec button");
  if (target) target.focus();
});

// ---- the page

function section(name, children) {
  return children ? h("section", { class: `t-${name}` }, children) : null;
}

function stopCharts() {
  for (const stop of [...page.stop, ...page.inspStop]) stop();
  page.stop = [];
  page.inspStop = [];
}

export function render(root, vm, app) {
  stopCharts();
  if (!vm) {
    page.vm = null;
    page.el = null;
    return;
  }
  page.root = root;
  page.app = app;
  page.vm = vm;
  page.href = linker(vm.data);
  page.wide = isWide();
  page.market = null;
  page.series = new Map();
  // the selection stays while its row is still there (and only where there is an inspector to show it)
  const sel = page.wide ? selectionOf(vm, page.sel) : null;
  if (sel !== page.sel) page.form = null;
  page.sel = sel;
  watch();
  page.aside = page.wide ? h("aside", { class: "today-insp", "aria-label": W.inspector }) : null;
  const band = accountBand(vm);
  page.el = h("div", { class: "today" },
    band ? h("section", { class: "t-account" }, band) : null,
    h("div", { class: "today-panes" },
      h("div", { class: "today-main" },
        section("list", listSection(vm)),
        section("actions", actionsSection(vm)),
        section("slots", slotsSection(vm)),
        page.wide ? null : section("market", marketStrip(vm))),
      page.aside));
  root.append(page.el);
  const account = page.el.querySelector('[data-chart="account"]');
  if (account) page.stop.push(plot(account, vm.account.chart, S.chartLabel, [S.legend.value, W.allocation.core], { gap: true }));
  page.stop.push(panes(page.el));
  drawInspector();
}
