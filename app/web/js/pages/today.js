// The Today page, drawn from model/today.js's view model, and its controls. DOM only: every word and number comes
// from the model or text.js, and every decision about what to send and what to show afterwards is made by
// model/fills.js and model/actions.js. After any write the page is re-read; a row's state comes only from that.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stock, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { fillDialog, manageDialog, ackDialog } from "./today-dialogs.js";
import * as CR from "./candidate-rows.js";
import * as E from "../model/events.js";
import * as fills from "../model/fills.js";
import * as A from "../model/actions.js";

const W = T.today;

// The page's root and app, kept from the last render: a control redrawn by a re-read is found again by its key.
const page = { root: null, app: null };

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
    stock(row),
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
  return h("div", { class: "row pending-action" }, stock(a), cell(a.label), cell(a.date, "secondary"),
    h("button", { type: "button", class: "btn-neutral", "data-key": key, "aria-label": T.act.on(T.act.confirm, stockLabel(a)),
      onclick: () => openAck(a, vm.data, key) }, T.act.confirm));
}

function actionsSection(vm) {
  if (vm.actions.length === 0) return null;
  return [heading(W.section.actions), vm.actions.map((a) => actionRow(a, vm)), problemsPlace("actions")];
}

function allocationRow(r) {
  return h("div", { class: "row alloc" }, cell(r.label), cell(r.now, "num"), cell(r.after, "num"), cell(r.extra, "secondary"));
}

function allocationSection(vm) {
  return [
    heading(W.section.after),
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
  ];
}

export function render(root, vm, app) {
  if (!vm) return;
  page.root = root;
  page.app = app;
  root.append(h("div", { class: "today" },
    listSection(vm),
    actionsSection(vm),
    allocationSection(vm),
    slotsSection(vm),
    marketSection(vm)));
}
