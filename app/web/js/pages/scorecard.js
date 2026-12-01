// The Scorecard page, drawn from model/scorecard.js's view model: the account against the same money all in 0050
// (the two amounts, the chart, the money that came in), the four counts of each source, every sale and purchase the
// lists asked for (newest first, the newest 50 of each table with a toggle for all), the ideas, and the record.
// Read-only: no button writes and none is primary. DOM only: every word and number comes from the model or text.js.
// No red or green here but on the account's gap to 0050 (red ahead, green behind, as on the Today page): gains,
// losses and beating 0050 are signs and words.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { problemLine } from "../ui/dialog.js";
import { stockMaybeLink } from "../ui/stock.js";
import { draw as drawChart } from "../ui/chart.js";
import { longList } from "../ui/long-list.js";
import { money } from "../format.js";
import { cut } from "../model/scorecard.js";

const S = T.scorecard;
// The page's chart redrawing (stopped before every draw) and which tables show all their rows (kept across re-reads).
const page = { stopChart: null, all: { sales: false, buys: false } };

// A stock's name: a link to its detail view when it has one (the row's href: held, sold, a candidate or in the
// ranking).
function stock(r, where) {
  return stockMaybeLink(r, r.href, `detail:${where}:${r.code}`);
}

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" }, labels.map(([text, cls]) => cell(text, cls)));
}

function note(text) {
  return h("p", { class: "note" }, text);
}

function nothing() {
  return h("p", { class: "nothing" }, T.dash);
}

// ---- the account

function figure(labelText, value) {
  return h("div", { class: "figure" }, h("div", { class: "figure-label" }, labelText), h("div", { class: "amount" }, value));
}

function legend() {
  return h("div", { class: "legend", "aria-hidden": "true" },
    h("span", { class: "legend-item value" }, h("span", { class: "swatch" }), S.legend.value),
    h("span", { class: "legend-item benchmark" }, h("span", { class: "swatch" }), S.legend.benchmark));
}

function accountSection(a, years) {
  const chart = a.chart ? h("div", { class: "chart" }) : null;
  const H = S.flowHead;
  const view = [
    h("h2", null, S.section.account),
    a.day ? h("p", { class: "account-day" }, `${a.day}${T.today.joiner}${a.from}`) : null,
    h("div", { class: "market amounts" }, figure(S.value, a.value), figure(S.benchmark, a.benchmark)),
    a.gap ? h("p", { class: "account-gap" }, h("span", { class: "secondary" }, S.gap),
      h("span", { class: `gap ${a.gap.side}` }, a.gap.amount), h("span", { class: `gap ${a.gap.side}` }, a.gap.pct)) : null,
    note(a.asOf),
    a.provisional ? note(a.provisional) : null,
    chart ? [chart, legend()] : null,
    a.flows.length
      ? h("div", { class: years.flows ? "flows sc-table years" : "flows sc-table" },
        head("sc-flow", [[H.date], [H.kind], [H.code], [H.amount, "num"]]),
        a.flows.map((f) => h("div", { class: "row sc-flow" }, cell(f.day), cell(f.kind), cell(f.code, "secondary"), cell(f.amount, "num"))))
      : null,
  ];
  return { view, chart };
}

// ---- the sources

function sourcesSection(vm) {
  const H = S.head;
  return [
    h("h2", null, S.section.sources),
    vm.sources.length
      ? [
        head("sc-src", [[T.col.source], [H.bought, "num"], [H.boughtBeat, "num"], [H.notBought, "num"], [H.notBoughtBeat, "num"]]),
        vm.sources.map((s) => h("div", { class: "row sc-src" },
          cell(s.name, "name"), cell(s.bought, "num"), cell(s.boughtBeat, "num"), cell(s.notBought, "num"), cell(s.notBoughtBeat, "num"))),
      ]
      : nothing(),
  ];
}

// ---- every item

// A text that may wrap only between its ・-joined parts (已執行・ | 延後 1 天・ | 略過 1 次), and before a （ (a fill's day |
// （延後 n 天）・), never inside one; each part is narrower than the narrowest column that holds such a text.
function parts(text) {
  const J = T.today.joiner;
  const list = text.split(J);
  return pieces(list.flatMap((p, i) => {
    const tail = i < list.length - 1 ? J : "";
    const at = p.indexOf(S.breakBefore);
    return at > 0 ? [p.slice(0, at), `${p.slice(at)}${tail}`] : [`${p}${tail}`];
  }));
}

// Unbreakable pieces with a line-break opportunity (<wbr>) between each two, as a line may not otherwise break
// between some characters (after a + before a digit).
function pieces(texts) {
  return texts.flatMap((x, i) => (i ? [h("wbr"), h("span", { class: "part" }, x)] : [h("span", { class: "part" }, x)]));
}

// A trail kept in the result cell (a bought purchase's fill day, or 已賣出 <shares> 股 of a sale not done): it may
// break after its first word and after each + (已賣出 | 12,345+ | 100 股).
function trailParts(trail) {
  const at = trail.indexOf(" ");
  const first = at > 0 ? trail.slice(0, at) : trail;
  const rest = at > 0 ? trail.slice(at + 1).split(/(?<=\+)/) : [];
  return pieces([`${T.today.joiner}${first}${rest.length ? " " : ""}`, ...rest]);
}

// A table: its head and rows in one plain block; `years`: some day in it carries its year (the day and fill columns
// are then wide enough for one, in every row alike).
function block(years, ...children) {
  return h("div", { class: years ? "sc-table years" : "sc-table" }, children);
}

// The result words, and under them, when the list was written after the fact, that mark: a cell that never drops.
// A narrow cell wraps the words only between their parts (已執行・ | 延後 1 天・ | 略過 1 次), never inside one. A bought
// purchase also carries its fill's day here, shown only once the fill column has dropped (its return starts there).
// A sale not done that has fills, likewise, carries what it has sold (each fill's shares as given).
function resultCell(r) {
  const trail = r.fillDay || r.soldShares || "";
  return h("div", { class: "result" },
    h("div", null, parts(r.result), trail ? h("span", { class: "s-trail" }, h("wbr"), trailParts(trail)) : null),
    r.late ? h("div", { class: "secondary small" }, r.late) : null);
}

function saleRow(r) {
  return h("div", { class: "row sc-sale" },
    cell(r.day, "secondary"),
    stock(r, "sale"),
    cell(r.close, "num s-close"),
    cell(r.shares, "num s-shares"),
    h("div", { class: "num s-fill" }, r.fills.map((f) => h("div", null, parts(f)))),
    resultCell(r),
    cell(r.stock, "num"),
    cell(r.core, "num"),
    cell(r.higher, "higher"));
}

// A purchase's stock, with its source under the name once the source column has dropped (an idea's stays visible).
function buyStock(r) {
  return h("div", { class: "buy-stock" }, stock(r, "buy"), h("div", { class: "secondary small s-source-under" }, r.source));
}

function buyRow(r) {
  return h("div", { class: "row sc-buy" },
    cell(r.day, "secondary"),
    buyStock(r),
    cell(r.source, "source s-source"),
    resultCell(r),
    h("div", { class: "num s-fill" }, parts(r.fill)),
    cell(r.vsOpen, "num s-vsopen"),
    cell(r.stock, "num"),
    cell(r.core, "num"),
    cell(r.beat, "beat"));
}

// The sales' head: the two returns sit under one head saying where they start (the list day's close, not the sale).
function saleHead(vm) {
  const H = S.head;
  return h("div", { class: "row head sc-sale", "aria-hidden": "true" },
    cell(H.day), cell(T.col.stock), cell(H.close, "num s-close"), cell(H.shares, "num s-shares"), cell(H.fill, "num s-fill"), cell(H.result),
    h("div", { class: "since-head" }, h("div", { class: "since-title" }, S.sinceList), cell(H.stock, "num"), cell(H.core, "num")),
    cell(vm.heads.higher));
}

function table(name, rows, rowOf) {
  return longList({
    rows, cut, row: rowOf, isAll: () => page.all[name], flip: () => { page.all[name] = !page.all[name]; }, key: `toggle:${name}`,
  });
}

function itemsSection(vm) {
  const H = S.head;
  if (vm.sales.length === 0 && vm.buys.length === 0) return [h("h2", null, S.section.items), nothing()];
  return [
    h("h2", null, S.section.items),
    vm.sales.length
      ? [
        h("h3", null, S.sales),
        block(vm.years.sales, saleHead(vm), table("sales", vm.sales, saleRow)),
      ]
      : null,
    vm.buys.length
      ? [
        h("h3", null, S.buys),
        block(vm.years.buys,
          head("sc-buy", [[H.day], [T.col.stock], [H.source, "s-source"], [H.result], [H.fill, "num s-fill"], [H.vsOpen, "num s-vsopen"],
            [H.stock, "num"], [H.core, "num"], [H.beat]]),
          table("buys", vm.buys, buyRow)),
      ]
      : null,
  ];
}

// ---- the ideas

function ideaRow(r) {
  return h("div", { class: "row sc-idea" },
    stock(r, "idea"), cell(r.day, "num"), cell(r.source, "source"), cell(r.stock, "num"), cell(r.core, "num"), cell(r.ended, "secondary"));
}

function ideaGroup(title, rows, years) {
  if (rows.length === 0) return null;
  const H = S.ideaHead;
  return [
    h("h3", null, title),
    block(years, head("sc-idea", [[T.col.stock], [H.date, "num"], [H.source], [H.stock, "num"], [H.core, "num"], [""]]), rows.map(ideaRow)),
  ];
}

function ideasSection(vm) {
  const { bought, notBought } = vm.ideas;
  return [
    h("h2", null, S.section.ideas),
    bought.length || notBought.length ? [ideaGroup(S.ideas.bought, bought, vm.years.ideas), ideaGroup(S.ideas.notBought, notBought, vm.years.ideas)] : nothing(),
  ];
}

// ---- the record

function recordSection(vm) {
  const r = vm.record;
  return [
    h("h2", null, S.section.record),
    r.problems.length ? h("div", { class: "record-problems" }, r.problems.map(problemLine)) : null,
    h("p", null, r.counts),
    r.lines.map((l) => h("p", { class: "record-line" }, l)),
  ];
}

export function render(root, vm) {
  if (page.stopChart) page.stopChart();
  page.stopChart = null;
  if (!vm) return;
  if (vm.none) {
    root.append(h("p", { class: "page-line" }, vm.none));
    return;
  }
  const account = accountSection(vm.account, vm.years);
  root.append(h("div", { class: "scorecard" },
    account.view,
    sourcesSection(vm),
    itemsSection(vm),
    ideasSection(vm),
    recordSection(vm)));
  if (account.chart) page.stopChart = drawChart(account.chart, vm.account.chart, S.chartLabel, { format: money, left: 88 });
}
