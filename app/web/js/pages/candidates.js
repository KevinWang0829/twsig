// The Candidates page, drawn from model/candidates.js's view model: the list's candidates with their tick and the
// draw (pages/candidate-rows.js, the same rows and writes as the Today page), the user's own holdings placed in the
// revenue ranking and the ranking (its first rows, all on request). Any stock can be
// added to the ideas (pages/ideas-dialogs.js, the code filled in). DOM only: every word and number comes from the
// model or text.js. The page has no primary button: it ranks and never recommends. A candidate's name opens its
// detail view (#/candidates/<code>): its chart, its own row as figures and, for a 買回 candidate, the sold stock's facts.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { icon } from "../ui/icon.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stock, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { longList } from "../ui/long-list.js";
import { draw as drawChart } from "../ui/chart.js";
import { factBlock, figures } from "../ui/facts.js";
import { get } from "../api.js";
import * as CR from "./candidate-rows.js";
import { openIdeaDialog } from "./ideas-dialogs.js";
import { cut } from "../model/candidates.js";
import { detail as stockDetail } from "../model/holdings.js";

const C = T.candidates;

// The page's root, app and view model, kept from the last render; `all`: the whole ranking is shown (kept across
// re-reads); the chart's redrawing (stopped before every draw) and the code of the detail drawn last (focus goes back
// to its link when the list is drawn again).
const page = { root: null, app: null, vm: null, all: false, stopChart: null, lastDetail: null };

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" }, labels.map(([text, cls]) => cell(text, cls)));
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

// A tick or an untick (pages/candidate-rows.js tickLines: actions.send and the re-read); its lines afterwards.
const act = guard(async (event, key) => {
  sectionLines("slots", await CR.tickLines(page.app, event, page.vm.data));
  focusBack(key);
});

const runDraw = guard(async (kind, key) => {
  sectionLines("slots", await CR.drawLines(page.app, kind));
  focusBack(key);
});

// After 加到點子 focus stays on the row the user came from (a long ranking keeps the place): the pressed button
// when the re-read drew it again, else the row's first action shown, else the row itself.
function focusRow(rowKey, key) {
  const row = page.root && [...page.root.querySelectorAll("[data-row]")].find((e) => e.dataset.row === rowKey);
  if (!row) return focusBack(key);
  const shown = [...row.querySelectorAll("button")].filter((b) => b.getClientRects().length > 0);
  const target = shown.find((b) => b.dataset.key === key) || shown[0] || row;
  if (target === row) row.setAttribute("tabindex", "-1");
  target.focus();
}

const addIdea = guard(async (code, rowKey, key) => {
  await openIdeaDialog(page.app, { code, data: page.vm.data });
  focusRow(rowKey, key);
});

// where: "cand" or "rank" (a code may be on both lists; each row has its own keys)
function ideaAction(s, where) {
  const rowKey = `${where}:${s.code}`;
  return { label: C.addIdea, key: `idea:${rowKey}`, run: (focusKey) => addIdea(s.code, rowKey, focusKey) };
}

// ---- the candidates

function candidatesSection(vm) {
  const draws = CR.drawButtons(vm.slots.canDraw, runDraw);
  const view = vm.data["/api/view"];
  const live = new Set(vm.liveIdeas);
  return [
    h("div", { class: "bar" },
      h("div", { class: "bar-heading" }, h("h2", null, C.section.candidates), h("span", { class: "places" }, vm.places.join(T.today.joiner))),
      draws.length ? h("div", { class: "bar-buttons" }, draws) : null),
    vm.candidates.length
      ? [CR.candidateHead(true), vm.candidates.map((c) => CR.candidateRow(c, [
        ...CR.tickActions(c, view, page.app.today, act),
        ...(live.has(c.code) ? [] : [ideaAction(c, "cand")]),
      ], true))]
      : h("p", { class: "nothing" }, vm.noCandidates),
    problemsPlace("slots"),
  ];
}

// ---- the user's holdings in the ranking

function mineSection(vm) {
  if (vm.mine.length === 0) return null;
  return [
    h("h2", null, C.section.mine),
    head("mine", [[""], [C.head.place, "num"], [C.head.ratio, "num"], [C.head.rank, "num"]]),
    vm.mine.map((m) => h("div", { class: "row mine" }, stock(m), cell(m.place, "num"), cell(m.ratio, "num"), cell(m.rank, "num"))),
  ];
}

// ---- the ranking

function rankingRow(r) {
  return h("div", { class: "row rank", "data-row": `rank:${r.code}` },
    cell(r.place, "num secondary"),
    h("div", { class: "stock-cell" }, stock(r), r.marks ? h("span", { class: "mark" }, r.marks) : null),
    cell(r.ratio, "num"),
    cell(r.rank, "num"),
    cell(r.close, "num c-close"),
    cell(r.distance, "num c-distance"),
    rowActions(r, r.canAddIdea ? [ideaAction(r, "rank")] : [], `more:idea:${r.code}`) || cell(""));
}

function rankingSection(vm) {
  if (vm.ranking.length === 0) return null;
  const [rows, toggle] = longList({
    rows: vm.ranking, cut, row: rankingRow, isAll: () => page.all, flip: () => { page.all = !page.all; }, key: "toggle", cls: "ranking-rows",
  });
  const H = C.head;
  return [
    h("h2", null, C.section.ranking),
    head("rank", [[H.place, "num"], [""], [H.ratio, "num"], [H.rank, "num"], [H.close, "num c-close"], [H.distance, "num c-distance"], [""]]),
    rows,
    toggle,
  ];
}

// ---- the detail view of a candidate

function back() {
  return h("a", { class: "back", href: "#/candidates", "data-key": "back" }, h("span", { class: "back-icon" }, icon("chevron-right")), C.back);
}

function detailView(vm) {
  const d = vm.detail;
  const title = h("h2", { class: "detail-title", tabindex: "-1", "data-key": "detail-title" }, stockLabel(d));
  const chart = h("div", { class: "chart" });
  page.root.append(h("div", { class: "candidates detail" }, back(), title, chart, figures(d.summary), d.facts.map(factBlock)));
  if (document.activeElement === document.body || !document.activeElement) title.focus();
  page.lastDetail = d.code;
  loadChart(d, chart, vm.data);
}

// The chart as the Holdings page draws it: GET /api/series and model/holdings.js detail.
async function loadChart(d, place, data) {
  const r = await get(`/api/series?code=${encodeURIComponent(d.code)}`);
  if (!place.isConnected) return;
  const chartVm = stockDetail(d.code, r.ok ? r.data : null, data, page.app.today).chart;
  if (page.stopChart) page.stopChart();
  page.stopChart = drawChart(place, chartVm, T.holdings.chartLabel(stockLabel(d)));
}

// Back from a detail view (the back link or the browser's Back): focus goes to that stock's link in the list, or to
// the page heading when it is not shown.
function focusFromDetail(code) {
  if (document.activeElement !== document.body && document.activeElement) return;
  focusBack(`detail:${code}`);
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
  // a detail asked for a code that is not a candidate of this list: the address follows the page
  if (vm.asked !== null) location.replace("#/candidates");
  const from = page.lastDetail;
  page.lastDetail = null;
  root.append(h("div", { class: "candidates" }, candidatesSection(vm), mineSection(vm), rankingSection(vm)));
  if (from) focusFromDetail(from);
}
