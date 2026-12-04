// The Candidates page, drawn from model/candidates.js's view model: the list's candidates with their tick and the
// draw (pages/candidate-rows.js, the same rows and writes as the Today page), the user's own holdings placed in the
// revenue ranking and the ranking (its first rows, all on request). Any stock can be
// added to the ideas (pages/ideas-dialogs.js, the code, the source and the reason filled in). DOM only: every word and number comes from the
// model or text.js. The page has no primary button: it ranks and never recommends. A candidate's or a ranking stock's
// name opens its detail view (#/candidates/<code>): its chart, its own row as figures, for a 買回 candidate the sold
// stock's facts, and 加入點子 when its row offers it. A holding's name in 排名內的持股 opens #/holdings/<code>.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { icon } from "../ui/icon.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stockLink, stockLabel } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { longList } from "../ui/long-list.js";
import { draw as drawChart } from "../ui/chart.js";
import { factGrid, figures } from "../ui/facts.js";
import { get } from "../api.js";
import * as CR from "./candidate-rows.js";
import { openIdeaDialog } from "./ideas-dialogs.js";
import { cut, hrefOf } from "../model/candidates.js";
import { detail as stockDetail, hrefOf as holdingHref } from "../model/holdings.js";

const C = T.candidates;

// The page's root, app and view model, kept from the last render; `all`: the whole ranking is shown (kept across
// re-reads); the chart's redrawing (stopped before every draw), the code of the detail drawn last and the key of the
// link that opened it (focus goes back to that link when the list is drawn again).
const page = { root: null, app: null, vm: null, all: false, stopChart: null, lastDetail: null, openedBy: null };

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

// After 加入點子 focus stays on the row the user came from (a long ranking keeps the place): the pressed button
// when the re-read drew it again, else the row's first action shown, else the row itself.
function focusRow(rowKey, key) {
  const row = page.root && [...page.root.querySelectorAll("[data-row]")].find((e) => e.dataset.row === rowKey);
  if (!row) return focusBack(key);
  const shown = [...row.querySelectorAll("button")].filter((b) => b.getClientRects().length > 0);
  const target = shown.find((b) => b.dataset.key === key) || shown[0] || row;
  if (target === row) row.setAttribute("tabindex", "-1");
  target.focus();
}

const addIdea = guard(async (s, rowKey, key) => {
  await openIdeaDialog(page.app, { code: s.code, idea: s.idea, data: page.vm.data });
  focusRow(rowKey, key);
});

// where: "cand" or "rank" (a code may be on both lists; each row has its own keys)
function ideaAction(s, where) {
  const rowKey = `${where}:${s.code}`;
  return { label: C.addIdea, key: `idea:${rowKey}`, run: (focusKey) => addIdea(s, rowKey, focusKey) };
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
    head("mine", [[T.col.stock], [C.head.place, "num"], [C.head.ratio, "num"], [C.head.rank, "num"]]),
    vm.mine.map((m) => h("div", { class: "row mine" },
      stockLink(m, holdingHref(m.code), `holding:${m.code}`), cell(m.place, "num"), cell(m.ratio, "num"), cell(m.rank, "num"))),
  ];
}

// ---- the ranking

function rankingRow(r) {
  return h("div", { class: "row rank", "data-row": `rank:${r.code}` },
    cell(r.place, "num secondary"),
    h("div", { class: "stock-cell" }, stockLink(r, hrefOf(r.code), `detail:rank:${r.code}`), r.marks ? h("span", { class: "mark" }, r.marks) : null),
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
    head("rank", [[H.place, "num"], [T.col.stock], [H.ratio, "num"], [H.rank, "num"], [H.close, "num c-close"], [H.distance, "num c-distance"], [""]]),
    rows,
    toggle,
  ];
}

// ---- the detail view of a candidate or a ranking stock

function back() {
  // opened from another page's list (Today, the Scorecard…): the way back leads there
  const from = page.app && page.app.from;
  return h("a", { class: "back", href: from ? `#/${from}` : "#/candidates", "data-key": "back" },
    h("span", { class: "back-icon" }, icon("chevron-right")), from ? T.nav[from] : C.back);
}

// 加入點子 on the detail view: the row's dialog; afterwards focus goes back to the button, or to the title when the
// re-read no longer offers it.
const detailIdea = guard(async (d) => {
  await openIdeaDialog(page.app, { code: d.code, idea: d.idea, data: page.vm.data });
  const shown = (key) => page.root && [...page.root.querySelectorAll("[data-key]")]
    .find((e) => e.dataset.key === key && e.getClientRects().length > 0);
  const target = shown("detail-idea") || shown("detail-title");
  if (target) target.focus();
});

function detailView(vm) {
  const d = vm.detail;
  const title = h("h2", { class: "detail-title", tabindex: "-1", "data-key": "detail-title" }, stockLabel(d));
  const idea = d.canAddIdea
    ? h("div", { class: "detail-actions" }, h("button", {
      type: "button", class: "btn-neutral", "data-key": "detail-idea", "aria-label": T.act.on(C.addIdea, stockLabel(d)),
      onclick: () => detailIdea(d),
    }, C.addIdea))
    : null;
  const chart = h("div", { class: "chart" });
  page.root.append(h("div", { class: "candidates detail" }, back(), title, idea, chart, figures(d.summary), factGrid(d.facts)));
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

// Back from a detail view (the back link or the browser's Back): focus goes to the link that opened it (the ranking
// keeps the whole list when it was shown, page.all), else that stock's first link, or the page heading when none is
// shown.
function focusFromDetail(code, openedBy) {
  if (document.activeElement !== document.body && document.activeElement) return;
  const shown = (key) => [...page.root.querySelectorAll("[data-key]")].some((e) => e.dataset.key === key && e.getClientRects().length > 0);
  const keys = [`detail:${code}`, `detail:rank:${code}`];
  focusBack(keys.includes(openedBy) && shown(openedBy) ? openedBy : keys.find(shown) || null);
}

// The key of the stock link last followed, so focus can come back to that very link (a code may be on both lists).
function noteLink(event) {
  const link = event.target instanceof Element ? event.target.closest("a.stock-link") : null;
  if (link) page.openedBy = link.dataset.key;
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
  const openedBy = page.openedBy;
  page.lastDetail = null;
  page.openedBy = null;
  const list = h("div", { class: "candidates" }, candidatesSection(vm), mineSection(vm), rankingSection(vm));
  list.addEventListener("click", noteLink);
  root.append(list);
  if (from) focusFromDetail(from, openedBy);
}
