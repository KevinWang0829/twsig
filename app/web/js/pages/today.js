// The Today page, drawn from model/today.js's view model, and its controls. Two groups: what is to do (the list, the
// corporate actions to confirm, the free places and their candidates) and what it looks like (the allocation as two
// bars and its table, the market with its chart, the account against 0050 with its chart). In a window they are one
// column in reading order; in a wide window (full screen) the second group is a column at the right (app.css).
// A stock's name opens its detail view when it has one (model/links.js). DOM only: every word and number comes
// from the model or text.js, and every decision about what to send and what to show afterwards is made by
// model/fills.js and model/actions.js. After any write the page is re-read; a row's state comes only from that.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stockMaybeLink, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { draw as drawChart, shareBar } from "../ui/chart.js";
import { get } from "../api.js";
import { fixed2, money } from "../format.js";
import { fillDialog, manageDialog, ackDialog } from "./today-dialogs.js";
import * as CR from "./candidate-rows.js";
import * as E from "../model/events.js";
import * as fills from "../model/fills.js";
import * as A from "../model/actions.js";
import { marketChart } from "../model/today.js";
import { linker } from "../model/links.js";

const W = T.today;

// The page's root and app, kept from the last render: a control redrawn by a re-read is found again by its key.
// href: where a stock's name leads (model/links.js), of the vm drawn last.
// stop: the charts' redrawing (stopped before every draw).
const page = { root: null, app: null, href: () => null, stop: [] };
const S = T.scorecard;

function heading(text) {
  return h("h2", null, text);
}

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, ...labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" },
    labels.map(([text, cls]) => cell(text, cls)));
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

// One write from a row (tick, cancel, skip): app.act re-reads whatever the answer; a refusal's lines (or the line
// of an answer that did not come) are shown in the section's place after the re-read.
const act = guard(async (event, key, section) => {
  const r = await page.app.act(event);
  sectionLines(section, A.linesOf(r));
  focusBack(key);
});

// ---- the dialogs (pages/today-dialogs.js); focus comes back to the opener's key or the heading

const openFills = guard(async (data) => {
  await fillDialog(page.app, data);
  focusBack("fill");
});

const openManage = guard(async (row, key) => {
  await manageDialog(page.app, row);
  focusBack(key);
});

const openAck = guard(async (a, data, key) => {
  await ackDialog(page.app, a, data);
  focusBack(key);
});

// ---- the sections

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
  return h("div", { class: `row list ${row.state === "open" ? "" : "closed"}`, "data-id": row.id },
    cell(row.verb, verbClass),
    stockMaybeLink(row, page.href(row.code), `detail:list:${row.id}`),
    cell(row.shares, "num"),
    cell(row.amount, "num"),
    cell(row.reason, "reason"),
    rowActions(row, actions, `more:${row.id}`));
}

function listSection(vm) {
  const canFill = fills.rows(vm.data, { today: page.app.today }).length > 0;
  const bar = h("div", { class: "bar" }, heading(W.section.list),
    canFill ? h("button", { type: "button", class: "btn", "data-key": "fill", onclick: () => openFills(vm.data) }, T.fill.open) : null);
  if (vm.empty) return [bar, h("p", { class: "nothing" }, vm.nothing), problemsPlace("list")];
  return [
    bar,
    head("list", [""], [""], [W.head.shares, "num"], [W.head.amount, "num"], [W.head.reason]),
    vm.rows.map((row) => listRow(row, vm)),
    problemsPlace("list"),
    vm.note ? h("p", { class: "note" }, vm.note) : null,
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
  return [heading(W.section.actions), vm.actions.map((a) => actionRow(a, vm)), problemsPlace("actions")];
}

// A row of the allocation: its swatch is the colour of its part of the two bars.
function allocationRow(r) {
  return h("div", { class: "row alloc" },
    h("div", { class: "alloc-label" }, h("span", { class: `swatch seg-${r.key}`, "aria-hidden": "true" }), r.label),
    cell(r.now, "num"), cell(r.after, "num"), cell(r.extra, "secondary"));
}

// The money now and after the list as two bars of the same four parts (the table under them is their legend).
function allocationBars(vm) {
  const bar = (when, field) => {
    const parts = vm.allocation.map((r) => ({ key: r.key, share: r[field] }));
    if (!parts.some((p) => p.share > 0)) return null;
    const said = vm.allocation.map((r) => `${r.label} ${field === "nowShare" ? r.now : r.after}`).join(W.listJoiner);
    return h("div", { class: "share-row" }, h("div", { class: "share-when" }, when), shareBar(parts, W.shareBarLabel(when, said)));
  };
  const bars = [bar(W.head.now, "nowShare"), bar(W.head.after, "afterShare")].filter(Boolean);
  return bars.length ? h("div", { class: "shares" }, bars) : null;
}

function allocationSection(vm) {
  return [
    heading(W.section.after),
    allocationBars(vm),
    head("alloc", [""], [W.head.now, "num"], [W.head.after, "num"], [""]),
    vm.allocation.map(allocationRow),
  ];
}

const tick = guard(async (event, key, data) => {
  sectionLines("slots", await CR.tickLines(page.app, event, data));
  focusBack(key);
});

function candidateRow(c, vm) {
  const actions = CR.tickActions(c, vm.data["/api/view"], page.app.today, (event, key) => tick(event, key, vm.data));
  return CR.candidateRow(c, actions);
}

const runDraw = guard(async (kind, key) => {
  sectionLines("slots", await CR.drawLines(page.app, kind));
  focusBack(key);
});

function slotsSection(vm) {
  const s = vm.slots;
  const draws = CR.drawButtons(s.canDraw, runDraw);
  return [
    h("div", { class: "bar" }, heading(W.section.slots), draws.length ? h("div", { class: "bar-buttons" }, draws) : null),
    head("slot", [W.slotHead.free], [W.slotHead.amount], [W.slotHead.count]),
    h("div", { class: "row slot" }, cell(s.free), cell(s.amount), cell(s.count)),
    s.candidates.length ? [CR.candidateHead(), s.candidates.map((c) => candidateRow(c, vm))] : null,
    problemsPlace("slots"),
  ];
}

function alertLine(a) {
  return h("p", { class: a.lead ? "market-alert" : "market-alert secondary" }, a.text);
}

function marketSection(vm) {
  const m = vm.market;
  const H = W.marketHead;
  return [
    heading(W.section.market),
    h("div", { class: "market" },
      [[H.index, m.index], [H.dd20, m.dd20], [H.line, m.line], [H.lastAlert, m.lastAlert], [H.trend, m.trend]]
        .map(([label, value]) => h("div", { class: "figure" }, h("div", { class: "figure-label" }, label), h("div", null, value)))),
    vm.alerts.length ? h("div", { class: "market-alerts" }, vm.alerts.map(alertLine)) : null,
    h("div", { class: "chart", "data-chart": "market" }),
    legend(H.index, H.line),
  ];
}

// What the two lines of a chart are: the first in the primary colour, the second in the secondary.
function legend(first, second) {
  return h("div", { class: "legend", "aria-hidden": "true" },
    h("span", { class: "legend-item value" }, h("span", { class: "swatch" }), first),
    h("span", { class: "legend-item benchmark" }, h("span", { class: "swatch" }), second));
}

// The account against the same money all in 0050 (the Scorecard page's own figures and chart).
function accountSection(vm) {
  const a = vm.account;
  if (!a.shown) return null;
  const figure = (labelText, value) => h("div", { class: "figure" }, h("div", { class: "figure-label" }, labelText), h("div", { class: "amount" }, value));
  return [
    heading(S.section.account),
    h("div", { class: "market amounts" }, figure(S.value, a.value), figure(S.benchmark, a.benchmark)),
    a.hasChart ? [h("div", { class: "chart", "data-chart": "account" }), legend(S.legend.value, S.legend.benchmark)] : null,
  ];
}

function section(name, children) {
  return children ? h("section", { class: `t-${name}` }, children) : null;
}

function stopCharts() {
  for (const stop of page.stop) stop();
  page.stop = [];
}

// The market's chart is read after the page is drawn (the server computes it when asked), then drawn in its place.
async function loadMarket(root) {
  const place = root.querySelector('[data-chart="market"]');
  if (!place) return;
  const r = await get("/api/market");
  if (!place.isConnected) return;
  const chartVm = marketChart(r.ok ? r.data : null, page.app.today);
  if (chartVm.points.length < 2) {
    // nothing to draw (no index by that day, or the database could not be read): no empty frame, no legend
    if (place.nextElementSibling && place.nextElementSibling.classList.contains("legend")) place.nextElementSibling.remove();
    place.remove();
    return;
  }
  page.stop.push(drawChart(place, chartVm, W.marketChartLabel, { format: fixed2, left: 88 }));
}

export function render(root, vm, app) {
  if (!vm) {
    stopCharts();
    return;
  }
  page.root = root;
  page.app = app;
  page.href = linker(vm.data);
  stopCharts();
  root.append(h("div", { class: "today" },
    h("div", { class: "today-main" },
      section("list", listSection(vm)),
      section("actions", actionsSection(vm)),
      section("slots", slotsSection(vm))),
    h("div", { class: "today-side" },
      section("after", allocationSection(vm)),
      section("market", marketSection(vm)),
      section("account", accountSection(vm)))));
  const account = root.querySelector('[data-chart="account"]');
  if (account) page.stop.push(drawChart(account, vm.account.chart, S.chartLabel, { format: money, left: 88 }));
  loadMarket(root);
}
