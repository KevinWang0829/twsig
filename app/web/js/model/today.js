// The Today page: the list for the next open, the allocation now and after, the free places with today's
// candidates, the market strip and its alert lines, and the corporate actions waiting to be confirmed.
// Pure: no DOM, no clock. Every number is the engine's, only formatted; nothing is computed or filled in.
//
//   build(data, ctx) -> null (no list) | {
//     rows: [{id, item, verb, side, name, named, code, shares, amount, reason, state, canSkip, canManage}],
//     empty, nothing, note,
//     allocation: [{key, label, now, after, extra, nowShare, afterShare}] (the shares as numbers, for the two bars:
//       the engine's own fractions, 0 when not given),
//     account: {shown, value, benchmark, hasChart, chart}: the scorecard's account against 0050 (model/scorecard.js
//       account: the same figures and chart); shown false when there is no scorecard yet, hasChart false while it
//       has one day only,
//     slots: model/candidates.js slotsOf (the free places and the candidates, the same rows the Candidates page shows),
//     market: {index, dd20, line, lastAlert, trend}, alerts: [{text, lead}] (lead: the notice itself, not a figure),
//     actions: [{code, name, named, kind, date, label, action}],
//     data,
//   }
//   marketChart(series, today) -> {points: [{date, price, line}], marks: [], axis: {first, last}}: GET /api/market
//     (the index and its 200-session mean) in the form ui/chart.js draws; no points when it was not read.
// `item`, `candidate` and `action` are the engine's own rows as received (for the buttons of Task 6); `item` is
// null on a done or skipped row, which the view no longer lists. `data` is what the vm was built from, as read (the
// dialogs of Task 6 build their events from it). `name` is the code when the stock has no name, and
// `named` says which; a buy the view gives without a name (a pick that is not a candidate) takes it from the day
// (model/names.js).
import { T } from "../text.js";
import { DASH, money, shares, fixed2, pct, signed, md } from "../format.js";
import { slotsOf } from "./candidates.js";
import { nameOf } from "./names.js";
import { account as accountOf } from "./scorecard.js";

export const endpoints = ["/api/view", "/api/day", "/api/actions", "/api/book", "/api/events", "/api/scorecard"];

const W = T.today;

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

// The line under the list: its estimated cost.
function noteOf(view) {
  return list(view.items).length === 0 ? "" : W.estCost(money(view.est_cost));
}

function allocationOf(view, plan) {
  const alloc = obj(view.allocation) || {};
  const now = obj(alloc.now) || {};
  const after = obj(alloc.after) || {};
  const settings = obj(plan && plan.settings);
  const others = list(plan && plan.others).filter(obj)
    .map((o) => (typeof o.name === "string" && o.name !== "" ? o.name : str(o.key)));
  const extra = {
    stocks: W.cap(pct(settings ? settings.stock_share : null)),
    core: "",
    cash: "",
    other: others.length ? W.othersUntouched(others.join(W.listJoiner)) : "",
  };
  const share = (x) => (isNumber(x) && x > 0 ? x : 0);
  return ["stocks", "core", "cash", "other"].map((key) => ({
    key,
    label: W.allocation[key],
    now: pct(now[key]),
    after: pct(after[key]),
    extra: extra[key],
    nowShare: share(now[key]),
    afterShare: share(after[key]),
  }));
}

const NO_CHART = { points: [], marks: [], axis: { first: "", last: "" } };

function accountFor(data, ctx) {
  const a = accountOf(data, ctx);
  if (!a) return { shown: false, value: "", benchmark: "", hasChart: false, chart: NO_CHART };
  return { shown: true, value: a.value, benchmark: a.benchmark, hasChart: a.chart !== null, chart: a.chart || NO_CHART };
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
    line: shock.above200 === true ? W.above : shock.above200 === false ? W.below : DASH,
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
  const rows = rowsOf(view, plan, data, today);
  return {
    rows,
    empty: rows.length === 0,
    nothing: T.nothingToday,
    note: noteOf(view),
    allocation: allocationOf(view, plan),
    account: accountFor(data, ctx),
    slots: slotsOf(view, day && day.ranking),
    market: marketOf(view, market, plan, today),
    alerts: alertsOf(market, today),
    actions: actionsOf(data["/api/actions"], state, today),
    data,
  };
}
