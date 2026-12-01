// The Holdings page, drawn from model/holdings.js's view model: the stocks held, 0050, the stocks sold, other
// assets and cash, the reconciliation tools, and the detail view of one stock (#/holdings/<code>) with its chart.
// DOM only: every word and number comes from the model or text.js; every write goes through actions.send (in the
// dialogs) or app.act, and the page is re-read afterwards.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { icon } from "../ui/icon.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stockLink, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { draw as drawChart } from "../ui/chart.js";
import { factGrid } from "../ui/facts.js";
import { get } from "../api.js";
import { manageDialog } from "./today-dialogs.js";
import { formDialog } from "./holdings-dialogs.js";
import { detail as detailOf, hrefOf } from "../model/holdings.js";
import * as R from "../model/reconcile.js";
import * as E from "../model/events.js";
import * as A from "../model/actions.js";

const H = T.holdings;
// The page's root and app, the vm drawn last, the chart's redrawing (stopped before every draw) and the code of the
// detail drawn last (focus goes back to its row when the list is drawn again).
const page = { root: null, app: null, vm: null, stopChart: null, lastDetail: null };

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" }, labels.map(([text, cls]) => cell(text, cls)));
}

function heading(text, level = "h2") {
  return h(level, null, text);
}

function focusBack(key) {
  focusOn(page.root, key);
}

function problemsPlace(name) {
  return h("div", { class: "section-problems", "data-problems": name, role: "status" });
}

function sectionLines(name, lines) {
  const place = page.root && page.root.querySelector(`[data-problems="${name}"]`);
  if (place && lines.length) place.append(...lines.map(problemLine));
}

// A stock with its marks (未測, 自行管理) beside the name, in secondary text. The marks are never cut (ruling R23): when
// the cell is too narrow for them they move to a second line, and only the name gives up room (ellipsis, title).
function stockCell(s, marks) {
  const shown = marks.filter(Boolean);
  return h("div", { class: "stock-cell" }, stockLink(s, hrefOf(s.code), `name:${s.code}`), shown.map((m) => h("span", { class: "mark" }, m)));
}

// ---- writes

const openForm = guard(async (make, key) => {
  await formDialog(page.app, make, page.vm.data);
  focusBack(key);
});

const openManage = guard(async (s, key) => {
  await manageDialog(page.app, { item: { code: s.code }, name: s.name, named: s.named, code: s.code });
  focusBack(key);
});

const toRules = guard(async (s, key) => {
  const r = await page.app.act(E.manage({ code: s.code, mode: "rules", today: page.app.today }));
  sectionLines("stocks", A.linesOf(r));
  focusBack(key);
});

function open(code) {
  location.hash = hrefOf(code);
}

function chartAction(s) {
  return { label: H.act.chart, key: `chart:${s.code}`, run: () => open(s.code) };
}

// ---- the list

const STOCK_HEAD = [[T.col.stock], [H.head.shares, "num"], [H.head.close, "num"], [H.head.line, "num"], [H.head.distance, "num"],
  [H.head.since, "num c-since"], [H.head.core, "num c-core"], [H.head.rank, "num c-rank"], [H.head.breach, "num"], [""]];

// Every section of the list but the stocks sold shares the stock table's grid, its figures in columns 2 to 5 (which
// never drop), so the columns line up down the page; the rest are empty cells of the same kinds. The sold table has
// a grid of its own: its two day columns widen when a day carries its year (R25).
const TAIL = [["", "c-since"], ["", "c-core"], ["", "c-rank"], [""]];

// tracks: how many of the first five columns the cells take (a cell may span two)
function padded(cells, tracks = cells.length) {
  return [...cells, ...TAIL.slice(tracks - 5).map(([text, cls]) => cell(text, cls))];
}

function padHead(labels, tracks = labels.length) {
  return [...labels, ...TAIL.slice(tracks - 5), [""]];
}

// A close from an older day (the stock's market data lag): the day on a second line under it, in secondary text (the
// row grows by that line; nothing leaves the cell).
function closeCell(s) {
  return h("div", { class: "num" }, h("div", null, s.close), s.closeDay ? h("div", { class: "secondary day-under" }, dayParts(s.closeDay)) : null);
}

// A day with its year ("2007/10/23") may wrap after its year on a narrow column, never inside a part.
function dayParts(day) {
  const m = /^(\d{4}\/)(.+)$/.exec(day);
  return m ? [h("span", { class: "part" }, m[1]), h("span", { class: "part" }, m[2])] : day;
}

function stockRow(s) {
  const actions = [chartAction(s)];
  if (s.managed) actions.push({ label: H.act.rules, key: `rules:${s.code}`, run: (key) => toRules(s, key) });
  else actions.push({ label: H.act.manage, key: `manage:${s.code}`, run: (key) => openManage(s, key) });
  return h("div", { class: "row stocks", "data-code": s.code },
    stockCell(s, [s.untested && H.untested, s.managed && H.managed]),
    cell(s.shares, "num"),
    closeCell(s),
    cell(s.line, "num"),
    cell(s.distance, "num"),
    cell(s.since, "num c-since"),
    cell(s.core, "num c-core"),
    cell(s.rank, "num c-rank"),
    cell(s.breach, s.breachedToday ? "num breach-today" : "num"),
    rowActions(s, actions, `more:${s.code}`));
}

function stocksSection(vm) {
  return [
    heading(H.section.stocks),
    vm.stocks.length ? [head("stocks", STOCK_HEAD), vm.stocks.map(stockRow)] : h("p", { class: "nothing" }, vm.noStocks),
    problemsPlace("stocks"),
  ];
}

function coreSection(vm) {
  const c = vm.core;
  return [
    heading(H.section.core),
    c
      ? [
        head("stocks", padHead([[T.col.stock], [H.head.shares, "num"], [H.head.close, "num"], [H.head.since, "num"], [""]])),
        h("div", { class: "row stocks" },
          padded([stockCell(c, []), cell(c.shares, "num"), closeCell(c), cell(c.since, "num"), cell("")]),
          rowActions(c, [chartAction(c)], `more:${c.code}`)),
      ]
      : h("p", { class: "nothing" }, H.noCore),
  ];
}

function soldSection(vm) {
  if (vm.sold.length === 0) return null;
  return [
    heading(H.section.sold),
    // a grid of its own: its two day columns are as wide as a day with its year when one carries it (R25)
    head("sold-grid", [[T.col.stock], [H.head.sellDate, "num"], [H.head.metOn, "num"], [H.head.left, "num"], [H.head.level, "num"], [""]]),
    vm.sold.map((s) => h("div", { class: "row sold-grid" },
      stockCell(s, []), cell(s.sellDate, "num"), cell(s.metOn, "num"), cell(s.left, "num"), cell(s.level, "num secondary"),
      rowActions(s, [chartAction(s)], `more:${s.code}`))),
  ];
}

function othersSection(vm) {
  return [
    heading(H.section.others),
    // the amounts take columns 3 and 4, so a large one has room at any width
    head("stocks", padHead([[T.col.item], [H.head.shares, "num"], [H.head.value, "num span2"], [""]], 5)),
    vm.others.map((o) => h("div", { class: "row stocks" },
      padded([cell(o.name, "name"), cell(o.shares, "num"), cell(o.value, "num span2"), cell("")], 5), cell(""))),
    h("div", { class: "row stocks" }, padded([cell(H.cash, "name"), cell(""), cell(vm.cash, "num span2"), cell("")], 5), cell("")),
  ];
}

function tools(vm) {
  const ctx = () => ({ today: page.app.today });
  const tool = (key, labelText, make) => h("button", {
    type: "button", class: "btn-neutral", "data-key": key, onclick: () => openForm((d) => make(d, ctx()), key),
  }, labelText);
  return [
    h("div", { class: "tools" },
      tool("tool:setCash", H.tools.setCash, R.setCash),
      tool("tool:cash", H.tools.cash, R.cash),
      tool("tool:other", H.tools.other, R.other),
      tool("tool:trade", H.tools.trade, R.trade),
      vm.takeover ? tool("tool:takeover", H.tools.takeover, R.takeover) : null),
    problemsPlace("tools"),
  ];
}

// ---- the detail view

function back() {
  // opened from another page's list (Today, the Scorecard…): the way back leads there
  const from = page.app && page.app.from;
  return h("a", { class: "back", href: from ? `#/${from}` : "#/holdings", "data-key": "back" },
    h("span", { class: "back-icon" }, icon("chevron-right")), from ? T.nav[from] : H.back);
}

function lotRow(l, d) {
  const label = stockLabel(d);
  const actions = [{
    label: H.act.setShares, key: `shares:${l.lot}`,
    run: (key) => openForm((data) => R.setShares(data, { today: page.app.today }, l.source, label), key),
  }];
  const line = d.lines.find((x) => x.seq === l.seq);
  if (line && line.canVoid) {
    actions.push({ label: H.act.voidLot, key: `voidlot:${l.lot}`,
      run: (key) => openForm((data) => R.voidLine(data, { today: page.app.today }, l.seq, label), key) });
  }
  const who = { name: `${label} ${l.buyDate}`, named: false, code: l.lot };
  return h("div", { class: "row lots" },
    cell(l.buyDate),
    cell(l.shares, "num"),
    cell(l.cost, "num"),
    cell(l.since, "num"),
    cell(l.core, "num l-core"),
    cell(l.onPrice, "num c-onprice"),
    cell(l.breach, "num"),
    cell(l.atEntry, "num c-atentry"),
    rowActions(who, actions, `more:lot:${l.lot}`));
}

function lineRow(l, d) {
  const label = stockLabel(d);
  const actions = l.canVoid
    ? [{ label: H.act.void, key: `void:${l.seq}`, run: (key) => openForm((data) => R.voidLine(data, { today: page.app.today }, l.seq, label), key) }]
    : [];
  const who = { name: `${label} ${l.date} ${l.kind}`, named: false, code: String(l.seq) };
  return h("div", { class: `row lines${l.voided ? " voided" : ""}` },
    cell(l.date), cell(l.kind), cell(l.shares, "num"), cell(l.price, "num"), cell(l.voided ? H.voided : "", "secondary"),
    rowActions(who, actions, `more:line:${l.seq}`));
}

function detailView(vm) {
  const d = vm.detail;
  const title = h("h2", { class: "detail-title", tabindex: "-1", "data-key": "detail-title" }, stockLabel(d));
  const chart = h("div", { class: "chart" });
  const facts = detailOf(d.code, null, vm.data, page.app.today).facts;
  const view = h("div", { class: d.years ? "holdings detail years" : "holdings detail" },
    back(),
    title,
    chart,
    d.lots.length
      ? [heading(H.section.lots, "h3"),
        head("lots", [[H.head.buyDate], [H.head.shares, "num"], [H.head.cost, "num"], [H.head.since, "num"], [H.head.core, "num l-core"],
          [H.head.onPrice, "num c-onprice"], [H.head.breach, "num"], [H.head.atEntry, "num c-atentry"], [""]]),
        d.lots.map((l) => lotRow(l, d))]
      : null,
    factGrid(facts),
    d.lines.length
      ? [heading(H.section.lines, "h3"),
        head("lines", [[H.head.date], [H.head.kind], [H.head.shares, "num"], [H.head.price, "num"], [""], [""]]),
        d.lines.map((l) => lineRow(l, d))]
      : null,
    problemsPlace("detail"));
  page.root.append(view);
  if (document.activeElement === document.body || !document.activeElement) title.focus();
  page.lastDetail = d.code;
  loadChart(d, chart, vm.data);
}

async function loadChart(d, place, data) {
  const r = await get(`/api/series?code=${encodeURIComponent(d.code)}`);
  if (!place.isConnected) return;
  const chartVm = detailOf(d.code, r.ok ? r.data : null, data, page.app.today).chart;
  if (page.stopChart) page.stopChart();
  page.stopChart = drawChart(place, chartVm, H.chartLabel(stockLabel(d)));
}

// Back from a detail view (the back link or the browser's Back): focus goes to that stock's row action (走勢, or its
// more button on a narrow window), or to the page heading when the row is gone.
function focusFromDetail(code) {
  if (document.activeElement !== document.body && document.activeElement) return;
  const shownKey = [`chart:${code}`, `more:${code}`].find((key) =>
    [...page.root.querySelectorAll("[data-key]")].some((e) => e.dataset.key === key && e.getClientRects().length > 0));
  focusBack(shownKey || null);
}

export function render(root, vm, app) {
  if (page.stopChart) page.stopChart();
  page.stopChart = null;
  if (!vm) return;
  page.root = root;
  page.app = app;
  page.vm = vm;
  if (vm.detail) {
    detailView(vm);
    return;
  }
  // a detail asked for a code the book no longer has (its last lot was voided, say): the address follows the page
  if (vm.asked !== null) location.replace("#/holdings");
  const from = page.lastDetail;
  page.lastDetail = null;
  root.append(h("div", { class: vm.years ? "holdings years" : "holdings" },
    stocksSection(vm),
    coreSection(vm),
    soldSection(vm),
    othersSection(vm),
    tools(vm)));
  if (from) focusFromDetail(from);
}
