// The Today page, laid out by what matters first: the account and its gap to 0050, the list for the next open and
// what it leads to, the corporate actions waiting to be confirmed, the candidates, the market; and what the
// inspector (the column at the right of a wide window) shows for whatever is selected.
// Pure: no DOM, no clock. Every number is the engine's, only formatted; the one figure made here is the account's
// gap to 0050 (model/scorecard.js gapOf: the difference of the engine's own two figures).
//
//   build(data, ctx) -> null (no list) | {
//     rows: [{id, key, item, verb, side, name, named, code, shares, amount, reason, state, canSkip, canManage, canFill}],
//       key: what selects the row ("list:<id>"); canFill: the row can be recorded (model/fills.js offers it),
//     empty, nothing, count: 「n 筆」 of the rows still open ("" when the list is empty),
//     fill: the label of the button that records every row ("" none can be recorded; fillLabel),
//     summary: null (the list is empty) | {mix: Mix | null, cost}: the money once the list is carried out
//       (allocation.after) and the list's estimated cost,
//     account: {shown, value, gap, hasChart, chart, mix}: the scorecard's account (model/scorecard.js account: its
//       value, its gap to 0050 and its chart) and the money's make-up now (allocation.now); shown false when there
//       is no scorecard yet (the make-up stands alone), hasChart false while it has one day only,
//     slots: model/candidates.js slotsOf (the candidates, the same rows the Candidates page shows),
//     places: 「空位 n・每檔 x 元」, beside the heading of the candidates,
//     market: {index, dd20, line, lastAlert, trend}, alerts: [{text, lead}] (lead: the notice itself, not a figure),
//     actions: [{code, name, named, kind, date, label, action}], actionsCount: 「n 筆」,
//     data,
//   }
//   Mix: {parts: [{key, label, share, pct}], said}: 個股, 0050, 現金 and, only when above 0, 其他, by the engine's own
//     fractions (share: the number for the bar, 0 when not given or not positive; pct: its text); said: the parts in
//     words, for the bar's label. null when no part is above 0 (nothing to draw).
//   fillLabel(n) -> "" | 記錄成交 (one row can be recorded) | 記錄全部成交 (two or more).
//   selectionOf(vm, key) -> key | null: a selection survives a re-read while its row is still on the page.
//   inspect(vm, key, ctx) -> what the inspector shows:
//     {kind: "market", market, alerts} when nothing is selected;
//     {kind: "list" | "candidate", key, name, named, code, href, record, candidate, stock} for a row of the list or
//     a candidate. href: the stock's detail view (model/links.js) or null. record: null unless the row can be
//     recorded, then {row, verb, side, shares: 「100 股」, amount: 「估 19,750 元」} (row: model/fills.js's row of
//     that one trade). candidate: the candidate's own row (its tick is the page's button) or null. stock: null
//     for a stock without a detail view (a pick that is in no list: no series to draw), else {close, closeLabel,
//     held, facts: [[label, value]]}: a holding's sell line, its distance, the breach day and the two returns (0050:
//     the return alone); a candidate's revenue rank, distance to the 60-day line and level; a ranking stock's rank
//     and distance; a sold stock's sell day and buy-back window. held: its line is its sell line.
//   marketChart(series, today) -> {points: [{date, price, line}], marks: [], axis: {first, last}}: GET /api/market
//     (the index and its 200-session mean) in the form ui/chart.js draws; no points when it was not read.
// `item`, `candidate` and `action` are the engine's own rows as received (for the page's buttons); `item` is
// null on a done or skipped row, which the view no longer lists. `data` is what the vm was built from, as read (the
// dialogs build their events from it). `name` is the code when the stock has no name, and
// `named` says which; a buy the view gives without a name (a pick that is not a candidate) takes it from the day
// (model/names.js).
import { T } from "../text.js";
import { DASH, money, shares, price, fixed2, pct, signed, md } from "../format.js";
import { slotsOf } from "./candidates.js";
import { nameOf } from "./names.js";
import { account as accountOf } from "./scorecard.js";
import { build as holdingsOf } from "./holdings.js";
import { linker } from "./links.js";
import { rows as fillRows } from "./fills.js";

export const endpoints = ["/api/view", "/api/day", "/api/actions", "/api/book", "/api/events", "/api/scorecard"];

const W = T.today;
const H = T.holdings;

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function isNumber(n) {
  return typeof n === "number" && Number.isFinite(n);
}

function str(value) {
  return value === null || value === undefined ? DASH : String(value);
}

// A stock's label: its name, or its code alone when no database has a name for it.
function label(code, name) {
  const named = typeof name === "string" && name !== "";
  return { name: named ? name : str(code), named };
}

function joined(...parts) {
  return parts.filter((p) => p !== "").join(W.joiner);
}

function reasonOf(item, sale, today, listDay) {
  const base = Object.hasOwn(W.reason, item.reason) ? W.reason[item.reason] : str(item.reason);
  // a stock sale whose breach is older than the list day names that day
  const breach = item.action === "sell" && item.reason === "exit" && typeof item.signal_date === "string"
    && item.signal_date !== listDay ? W.breachOn(md(item.signal_date, today)) : "";
  const source = item.reason === "idea" && typeof item.source === "string" && item.source !== "" ? item.source : "";
  const untested = item.tested === false ? W.untested : "";
  const left = isNumber(item.sessions_left) ? W.sessionsLeft(item.sessions_left) : "";
  const asOf = item.action === "sell" && sale && typeof sale.as_of === "string" ? W.asOfClose(md(sale.as_of, today)) : "";
  return joined(base, breach, source, untested, left, asOf);
}

// "buy" or "sell"; anything else is "none" (its verb is a dash and it has no colour).
function sideOf(action) {
  return action === "sell" || action === "buy" ? action : "none";
}

function verbOf(side) {
  return Object.hasOwn(W.verb, side) ? W.verb[side] : DASH;
}

// A buy's name, when the view or the plan gives none, from the day (model/names.js).
function buyName(code, name, side, data) {
  return side === "buy" && !(typeof name === "string" && name !== "") ? nameOf(code, data) : name;
}

function openRow(item, sale, data, today, listDay) {
  const side = sideOf(item.action);
  const stockSale = side === "sell" && item.id !== "core" && item.reason === "exit";
  return {
    id: str(item.id),
    key: `list:${str(item.id)}`,
    item,
    verb: verbOf(side),
    side,
    ...label(item.code, buyName(item.code, item.name, side, data)),
    code: str(item.code),
    shares: shares(item.shares),
    amount: money(item.amount),
    reason: reasonOf(item, sale, today, listDay),
    state: "open",
    canSkip: stockSale,
    canManage: stockSale,
  };
}

// A done or skipped row: what the list said, from the plan (the view lists only what is still open). A sale's
// shares and amount are the plan's sell row; a buy's numbers are not in the plan, so they are dashes.
function closedRow(id, state, plan, data) {
  const m = /^(sell|buy):(.+)$/.exec(String(id));
  if (!m) return null;
  const [, side, code] = m;
  let name = null;
  let row = null;
  if (side === "sell") {
    row = list(plan && plan.sells).find((s) => s && s.code === code) || null;
    name = row ? row.name : null;
  } else {
    const found = [...list(plan && plan.pending), ...list(plan && plan.candidates)].find((c) => c && c.code === code);
    name = found ? found.name : null;
  }
  return {
    id: String(id),
    key: `list:${String(id)}`,
    item: null,
    verb: W.verb[side],
    side,
    ...label(code, buyName(code, name, side, data)),
    code,
    shares: row ? shares(row.shares) : DASH,
    amount: row ? money(row.amount) : DASH,
    reason: state === "done" ? W.done : W.skipped,
    state,
    canSkip: false,
    canManage: false,
  };
}

function rowsOf(view, plan, data, today) {
  const sells = list(plan && plan.sells);
  const open = list(view.items).filter(obj)
    .map((item) => openRow(item, sells.find((s) => s && s.code === item.code), data, today, view.plan_date));
  const done = list(view.done).map((id) => closedRow(id, "done", plan, data));
  const skipped = list(view.skipped).map((id) => closedRow(id, "skipped", plan, data));
  return [...open, ...done, ...skipped].filter(Boolean);
}

// The money's parts at one moment (allocation.now or allocation.after), for a bar and its key.
function mixOf(fractions) {
  const f = obj(fractions) || {};
  const share = (x) => (isNumber(x) && x > 0 ? x : 0);
  const parts = ["stocks", "core", "cash", "other"]
    .map((key) => ({ key, label: W.allocation[key], share: share(f[key]), pct: pct(f[key]) }))
    .filter((p) => p.key !== "other" || p.share > 0);
  if (!parts.some((p) => p.share > 0)) return null;
  return { parts, said: parts.map((p) => `${p.label} ${p.pct}`).join(W.listJoiner) };
}

// Under the list: the money once it is carried out, and its estimated cost (a dash when the list gives none).
function summaryOf(view) {
  const alloc = obj(view.allocation) || {};
  return { mix: mixOf(alloc.after), cost: isNumber(view.est_cost) ? W.yuan(money(view.est_cost)) : DASH };
}

const NO_CHART = { points: [], marks: [], axis: { first: "", last: "" } };

function accountFor(data, ctx, view) {
  const a = accountOf(data, ctx);
  const mix = mixOf((obj(view.allocation) || {}).now);
  if (!a) return { shown: false, value: "", gap: null, hasChart: false, chart: NO_CHART, mix };
  return { shown: true, value: a.value, gap: a.gap, hasChart: a.chart !== null, chart: a.chart || NO_CHART, mix };
}

export function fillLabel(n) {
  return n >= 2 ? T.fill.openAll : n === 1 ? T.fill.open : "";
}

// 「空位 n・每檔 x 元」 beside the heading of the candidates.
function placesOf(view) {
  const slots = obj(view.slots) || {};
  return W.places(isNumber(slots.free) ? slots.free : DASH, money(slots.amount));
}

export function marketChart(series, today) {
  const sr = obj(series);
  const dates = list(sr && sr.dates);
  const at = (key, i) => {
    const v = list(sr && sr[key])[i];
    return isNumber(v) ? v : null;
  };
  const points = dates.map((d, i) => ({ date: String(d), price: at("price", i), line: at("line", i) }));
  const axis = points.length ? { first: md(points[0].date, today), last: md(points[points.length - 1].date, today) } : { first: "", last: "" };
  return { points, marks: [], axis };
}

function marketOf(view, market, plan, today) {
  const shock = obj(market && market.shock) || {};
  const settings = obj(plan && plan.settings);
  let trend = DASH;
  if (settings && settings.trend_rule === false) trend = W.trendOff;
  if (settings && settings.trend_rule === true) trend = W.trendOn(view.core_out === true ? W.coreOut : W.coreHeld);
  return {
    index: fixed2(market ? market.index_close : null),
    dd20: signed(market ? market.dd20 : null),
    line: shock.above200 === true ? W.lineAbove : shock.above200 === false ? W.lineBelow : DASH,
    lastAlert: md(shock.last_alert, today),
    trend,
  };
}

// The notice lines name the market day of the list (never "today": the page may be read days later). What the
// history says about such a day is on the Help page (model/help.js).
function alertsOf(market, today) {
  const shock = obj(market && market.shock) || {};
  const rebound = obj(market && market.rebound) || {};
  const lines = [];
  if (shock.alert_today === true) {
    lines.push({ text: W.shockOn(md(market.date, today)), lead: true });
  }
  if (rebound.today === true) {
    lines.push({ text: W.reboundOn(md(market.date, today)), lead: true });
    const names = list(rebound.limit_up).filter(obj).map((s) => {
      const l = label(s.code, s.name);
      return l.named ? `${l.name} ${str(s.code)}` : l.name;
    });
    if (names.length) lines.push({ text: W.limitUp(names.join(W.listJoiner)), lead: false });
  }
  return lines;
}

// A name for a code from the day's state (the actions endpoint carries codes only).
function nameFrom(stocks, code) {
  const found = stocks.find((s) => s && s.code === code && typeof s.name === "string" && s.name !== "");
  return found ? found.name : null;
}

function actionsOf(actions, state, today) {
  const stocks = list(state && state.stocks);
  return list(actions).filter(obj).map((a) => {
    const kind = str(a.kind);
    return {
      code: str(a.code),
      ...label(a.code, nameFrom(stocks, a.code)),
      kind,
      date: md(a.date, today),
      label: Object.hasOwn(T.actionKinds, kind) ? T.actionKinds[kind] : kind,
      action: a,
    };
  });
}

export function build(data, ctx) {
  const view = obj(data["/api/view"]);
  if (!view) return null;
  const day = obj(data["/api/day"]);
  const plan = obj(day && day.plan);
  const state = obj(day && day.state);
  const market = obj(state && state.market);

  // dates carry their year unless it is today's (ruling R25)
  const today = ctx ? ctx.today : undefined;
  const fillable = new Set(fillRows(data, { today }).map((r) => r.id));
  const rows = rowsOf(view, plan, data, today).map((r) => ({ ...r, canFill: r.state === "open" && fillable.has(r.id) }));
  const empty = rows.length === 0;
  const actions = actionsOf(data["/api/actions"], state, today);
  return {
    rows,
    empty,
    nothing: T.nothingToday,
    count: empty ? "" : W.count(rows.filter((r) => r.state === "open").length),
    fill: fillLabel(rows.filter((r) => r.canFill).length),
    summary: empty ? null : summaryOf(view),
    account: accountFor(data, ctx, view),
    slots: slotsOf(view, day && day.ranking),
    places: placesOf(view),
    market: marketOf(view, market, plan, today),
    alerts: alertsOf(market, today),
    actions,
    actionsCount: W.count(actions.length),
    data,
  };
}

// ---- the inspector

const candidateKey = (code) => `cand:${code}`;

export function selectionOf(vm, key) {
  if (!vm || typeof key !== "string") return null;
  return vm.rows.some((r) => r.key === key) || vm.slots.candidates.some((c) => candidateKey(c.code) === key) ? key : null;
}

// What the inspector says of one stock, by what the page already read; null when it has no detail view (no series).
function stockOf(code, vm, ctx) {
  const data = vm.data;
  if (linker(data)(code) === null) return null;
  const today = ctx ? ctx.today : undefined;
  const view = obj(data["/api/view"]) || {};
  const day = obj(data["/api/day"]);
  const state = obj(day && day.state);
  const listDay = md(view.plan_date, today);
  // the held and sold stocks' closes are the state's, of the newest prices (GET /api/day's latest)
  const stateDay = typeof (state && state.date) === "string" ? md(state.date, today) : listDay;
  const held = holdingsOf(data, { today });
  const row = held && held.stocks.find((s) => s.code === code);
  if (row) {
    return {
      close: row.close,
      closeLabel: W.closeOn(row.closeDay || stateDay),
      held: true,
      facts: [[H.fact.line, row.line], [W.fact.exitDistance, row.distance], [H.head.breach, row.breach],
        [H.head.since, row.since], [H.head.core, row.core]],
    };
  }
  if (held && held.core && held.core.code === code) {
    const c = held.core;
    return { close: c.close, closeLabel: W.closeOn(c.closeDay || stateDay), held: false, facts: [[H.head.since, c.since]] };
  }
  const C = W.candidateHead;
  const cand = vm.slots.candidates.find((c) => c.code === code);
  if (cand) {
    return { close: cand.close, closeLabel: W.closeOn(listDay), held: false,
      facts: [[C.rank, cand.rank], [W.fact.lineDistance, cand.distance], [C.level, cand.level]] };
  }
  const sold = held && held.sold.find((s) => s.code === code);
  if (sold) {
    const s = list(state && state.stocks).find((x) => obj(x) && x.code === code && x.role === "sold");
    return { close: price(s ? s.close : null), closeLabel: W.closeOn(stateDay), held: false,
      facts: [[H.head.sellDate, sold.sellDate], [H.head.metOn, sold.metOn], [H.head.left, sold.left]] };
  }
  const ranked = list(day && day.ranking).find((r) => obj(r) && r.code === code);
  return {
    close: price(ranked ? ranked.close : null),
    closeLabel: W.closeOn(listDay),
    held: false,
    facts: [[C.rank, price(ranked ? ranked.rank_pct : null)], [W.fact.lineDistance, signed(ranked ? ranked.line_distance : null)]],
  };
}

export function inspect(vm, key, ctx) {
  const sel = selectionOf(vm, key);
  if (sel === null) return { kind: "market", market: vm.market, alerts: vm.alerts };
  const href = linker(vm.data);
  const row = vm.rows.find((r) => r.key === sel);
  if (row) {
    const [fill] = row.canFill ? fillRows(vm.data, { today: ctx ? ctx.today : undefined }, row.id) : [];
    return {
      kind: "list", key: sel, name: row.name, named: row.named, code: row.code, href: href(row.code),
      record: fill ? { row: fill, verb: row.verb, side: row.side, shares: W.sharesOf(row.shares), amount: W.estimate(row.amount) } : null,
      candidate: null,
      stock: stockOf(row.code, vm, ctx),
    };
  }
  const c = vm.slots.candidates.find((x) => candidateKey(x.code) === sel);
  return {
    kind: "candidate", key: sel, name: c.name, named: c.named, code: c.code, href: href(c.code),
    record: null, candidate: c, stock: stockOf(c.code, vm, ctx),
  };
}
