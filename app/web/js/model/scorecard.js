// The Scorecard page: the account against "the same money all in 0050", every sale and purchase the lists asked
// for and what the user did about each, the four counts of each source, the ideas, and the notification record.
// Pure: no DOM, no clock. Every amount, count and return is the engine's (GET /api/scorecard, docs/本機介面.md
// section 5) shown as given: no difference, ratio or share is made here (ruling R24), with one exception decided
// later (docs/2026-11-28-Mac桌面軟體-design.md section 二十一, ruling 16): the account's gap to 0050, the difference
// of the engine's own two figures of the last day. A null is "not known": a dash, never 0, and a beat or higher
// word is then left out.
//
//   build(data, ctx) -> {none: text} (no scorecard yet) | {
//     none: "",
//     account: {day, from, value, benchmark, gap, asOf, provisional, chart: {points, marks, axis} | null,
//       flows: [{day, kind, code, amount}]},
//       gap: gapOf of the last day's two figures,
//     sources: [{name, bought, boughtBeat, notBought, notBoughtBeat}],
//     sales: [{code, name, named, listedOn, day, close, shares, fills: [text], soldShares, result, stock, core, higher,
//       late}]  fills: day・shares 股・price each; soldShares: 已賣出 <each fill's shares as given, joined by +> 股 for a
//       sale not done that has fills (kept in the result cell once the fill column drops), else "",
//     buys: [{code, name, named, planDate, day, source, result, fillDay, fill, vsOpen, stock, core, beat, late}],
//     heads: {higher},
//     years: {flows, sales, buys, ideas}: whether any day shown in that table carries its year (the page sizes the
//       table's day and fill columns from it, the same for every row),
//     ideas: {bought: [Idea], notBought: [Idea]}  Idea: {code, name, named, day, source, stock, core, ended},
//     (every sale, purchase and idea also carries href: its stock's detail view, model/links.js, or null)
//     record: {problems: [line as received], counts, lines: [text]},
//   }
//   gapOf(value, benchmark) -> null (either figure is not known) | {amount, pct, side}: value − benchmark as a
//     signed amount, that difference over the benchmark as a signed percentage with two decimals (a dash when the
//     benchmark is not above 0), and side "ahead" | "behind" | "even" (even: the amount rounds to 0 元). The pages
//     colour the two texts by side, the Taiwan convention: ahead red, behind green, even none.
//   cut(rows, all) -> {rows, toggle}: the newest TOP rows of a table unless `all` (model/cut.js).
// Every day carries its year unless it is the year of ctx.today (ruling R25). A period of no length (its start day
// is the scorecard's own day) shows the engine's returns and no 優於 / 未優於 / 其後走高 word (ruling R26): only the two
// dates are compared, never the figures.
import { linker } from "./links.js";
import { T } from "../text.js";
import { DASH, money, signedMoney, price, shares, signed, md, hasYear } from "../format.js";
import { TOP, cutRows } from "./cut.js";

// /api/day: its ranking tells which stocks have a detail view to open (model/links.js)
export const endpoints = ["/api/scorecard", "/api/view", "/api/anchor", "/api/day"];

export { TOP };

const S = T.scorecard;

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
  return value === null || value === undefined || value === "" ? DASH : String(value);
}

// A stock's label: its name, or its code alone when it has no name ("" or null).
function label(code, name) {
  const named = typeof name === "string" && name !== "";
  return { code: str(code), name: named ? name : str(code), named };
}

function joined(...parts) {
  return parts.filter((p) => p !== "").join(T.today.joiner);
}

function days(values, today) {
  return list(values).map((d) => md(d, today)).join(T.today.listJoiner);
}

// A count as given; null (not known) is a dash.
function count(n) {
  return isNumber(n) ? String(n) : DASH;
}

function word(table, key) {
  return typeof key === "string" && Object.hasOwn(table, key) ? table[key] : str(key);
}

function yesNo(value, words) {
  return value === true ? words.yes : value === false ? words.no : "";
}

// ---- the account

// The newest list, whose prices the scorecard is of: GET /api/day's latest, else the view's own list.
function newestOf(data) {
  const day = obj(data && data["/api/day"]);
  const latest = obj(day && day.latest);
  if (latest) return latest;
  const view = obj(data && data["/api/view"]);
  return view ? { kind: view.kind, date: view.plan_date } : null;
}

function provisionalOf(sc, newest, today) {
  return newest && newest.kind === "provisional" && newest.date === sc.date ? S.provisional(md(sc.date, today)) : "";
}

function flowOf(f, today) {
  const kind = f.kind === "open"
    ? S.flowKind.open
    : f.kind === "cash"
      ? (isNumber(f.amount) && f.amount > 0 ? S.flowKind.in : isNumber(f.amount) && f.amount < 0 ? S.flowKind.out : DASH)
      : str(f.kind);
  return { day: md(f.date, today), kind, code: f.kind === "open" ? str(f.code) : "", amount: money(f.amount) };
}

export function gapOf(value, benchmark) {
  if (!isNumber(value) || !isNumber(benchmark)) return null;
  const amount = value - benchmark;
  const side = Math.round(Math.abs(amount)) === 0 ? "even" : amount > 0 ? "ahead" : "behind";
  return { amount: signedMoney(amount), pct: benchmark > 0 ? signed(amount / benchmark, 2) : DASH, side };
}

function accountOf(sc, newest, today) {
  const a = obj(sc.account) || {};
  const dates = list(a.dates);
  const value = list(a.value);
  const benchmark = list(a.benchmark);
  const last = dates.length - 1;
  const at = (series, i) => (isNumber(series[i]) ? series[i] : null);
  return {
    day: dates.length ? md(dates[last], today) : "",
    from: dates.length ? S.from(md(dates[0], today)) : "",
    value: money(at(value, last)),
    benchmark: money(at(benchmark, last)),
    gap: gapOf(at(value, last), at(benchmark, last)),
    asOf: S.asOf(md(sc.date, today)),
    provisional: provisionalOf(sc, newest, today),
    // one day draws no line: the two amounts stand alone
    chart: dates.length < 2 ? null : {
      points: dates.map((date, i) => ({ date, price: at(value, i), line: at(benchmark, i) })),
      marks: [],
      // the days under the x axis, as every day on the pages (R25)
      axis: { first: md(dates[0], today), last: md(dates[last], today) },
    },
    flows: list(a.flows).filter(obj).map((f) => flowOf(f, today)),
  };
}

// The account as the Today page shows it: the scorecard's own account (the same figures, gap and chart), or null
// when there is no scorecard yet.
export function account(data, ctx) {
  const sc = obj(data && data["/api/scorecard"]);
  return sc ? accountOf(sc, newestOf(data), ctx ? ctx.today : undefined) : null;
}

// ---- the sources

function sourceName(source) {
  if (source === "entry" || source === "rebuy") return S.source[source];
  if (typeof source === "string" && source.startsWith("idea:")) {
    const text = source.slice("idea:".length);
    return text === "" ? S.source.idea : S.ideaSource(text);
  }
  return str(source);
}

function sourceOf(s) {
  return {
    name: sourceName(s.source),
    bought: count(s.bought),
    boughtBeat: count(s.bought_beat),
    notBought: count(s.not_bought),
    notBoughtBeat: count(s.not_bought_beat),
  };
}

// ---- the items

function sinceOf(since) {
  const s = obj(since) || {};
  return { stock: signed(s.stock), core: signed(s.core), s };
}

function lateSet(record) {
  return new Set(list(record && record.late).filter((d) => typeof d === "string"));
}

// A sale's fills, one per line. A sale not done (未執行, 自行管理) may still have fills: its 延後 n 天 goes beside the first
// fill's day; a done sale carries it with 已執行 in the result words.
function fillsOf(item, today) {
  const late = item.status !== "done" && isNumber(item.sessions_late) && item.sessions_late > 0 ? item.sessions_late : null;
  return list(item.fills).filter(obj).map((f, i) => S.fillShares(
    i === 0 && late !== null ? S.fillLate(md(f.date, today), late) : md(f.date, today), shares(f.shares), price(f.price)));
}

// What a sale not done has sold so far: each fill's shares as the engine gives them, joined by + (never summed: R24).
function soldOf(item) {
  const fills = list(item.fills).filter(obj);
  return item.status !== "done" && fills.length ? S.sold(fills.map((f) => shares(f.shares)).join("+")) : "";
}

function saleOf(item, late, sc, today) {
  const { stock, core, s } = sinceOf(item.since);
  const fills = fillsOf(item, today);
  const status = word(S.sale, item.status);
  return {
    ...label(item.code, item.name),
    listedOn: typeof item.listed_on === "string" ? item.listed_on : "",
    day: md(item.listed_on, today),
    close: price(item.plan_close),
    shares: shares(item.shares),
    fills: fills.length ? fills : [DASH],
    soldShares: soldOf(item),
    result: joined(
      status,
      item.status === "done" && isNumber(item.sessions_late) && item.sessions_late > 0 ? S.late(item.sessions_late) : "",
      isNumber(item.skips) && item.skips > 0 ? S.skips(item.skips) : "",
    ),
    stock,
    core,
    // measured from the list day's close (R26: none on the scorecard's own day)
    higher: item.listed_on === sc.date ? "" : yesNo(s.higher, S.higher),
    late: late.has(item.listed_on) ? S.lateList : "",
  };
}

function buySource(item) {
  if (item.kind === "idea") return typeof item.source === "string" && item.source !== "" ? S.ideaSource(item.source) : S.source.idea;
  return word(S.source, item.kind);
}

function buyOf(item, late, sc, today) {
  const { stock, core, s } = sinceOf(item.since);
  const fill = obj(item.fill);
  // a bought purchase is measured from its fill's day, any other from its list day
  const bought = item.status === "bought" && fill !== null;
  const start = bought ? fill.date : item.plan_date;
  return {
    ...label(item.code, item.name),
    planDate: typeof item.plan_date === "string" ? item.plan_date : "",
    day: md(item.plan_date, today),
    source: buySource(item),
    result: joined(word(S.buy, item.status), item.by === "auto" || item.by === "draw" ? S.by[item.by] : ""),
    fillDay: bought ? md(fill.date, today) : "",
    fill: fill ? S.fill(md(fill.date, today), price(fill.price)) : DASH,
    vsOpen: signed(fill ? fill.vs_open : null),
    stock,
    core,
    beat: start === sc.date ? "" : yesNo(s.beat, S.beat),
    late: late.has(item.plan_date) ? S.lateList : "",
  };
}

// The engine's own order is sales then purchases, each by date (signal_date / plan_date) then code; the page shows
// each table newest first by its list day, ties by code. Ordering rows is presentation: no figure changes.
function newestFirst(rows, dayOf) {
  return [...rows].sort((a, b) => {
    const da = dayOf(a);
    const db = dayOf(b);
    if (da !== db) return da < db ? 1 : -1;
    return a.code < b.code ? -1 : a.code > b.code ? 1 : 0;
  });
}

// ---- the ideas

function ideaOf(i, today) {
  const since = obj(i.since) || {};
  return {
    ...label(i.code, i.name),
    day: md(i.date, today),
    source: str(i.source),
    stock: signed(since.stock_return),
    core: signed(since.core_return),
    ended: i.ended === true ? S.ended : "",
  };
}

// ---- the record

function recordOf(record, today) {
  const r = obj(record) || {};
  const problems = list(r.problems).filter((l) => typeof l === "string");
  const lines = [];
  if (problems.length === 0) {
    if (isNumber(r.backfilled) && r.backfilled > 0) lines.push(S.backfilled(r.backfilled));
    if (list(r.late).length) lines.push(S.lateDays(days(r.late, today)));
    if (list(r.missing).length) lines.push(S.missingDays(days(r.missing, today)));
    if (r.restarted === true) lines.push(S.restarted);
  }
  return { problems, counts: S.counts(count(r.days), count(r.lines)), lines };
}

// Whether any of these day texts carries its year (R25 writes it as "2007/12/24").
function anyYear(texts) {
  return texts.some(hasYear);
}

export function cut(rows, all) {
  return cutRows(rows, all, S.showAll, S.onlyTop);
}

export function build(data, ctx) {
  const sc = obj(data["/api/scorecard"]);
  if (!sc) return { none: T.noScorecard };
  const today = ctx ? ctx.today : undefined;
  const view = obj(data["/api/view"]);
  const record = obj(sc.record);
  const late = lateSet(record);
  const items = list(sc.items).filter(obj);
  const ideas = list(sc.ideas).filter(obj);
  const account = accountOf(sc, newestOf(data), today);
  // href: the stock's detail view, when it has one (model/links.js); else null
  const href = linker(data);
  const linked = (r) => ({ ...r, href: href(r.code) });
  const sales = newestFirst(items.filter((i) => i.type === "sell").map((i) => linked(saleOf(i, late, sc, today))), (r) => r.listedOn);
  const buys = newestFirst(items.filter((i) => i.type === "buy").map((i) => linked(buyOf(i, late, sc, today))), (r) => r.planDate);
  const bought = ideas.filter((i) => i.bought === true).map((i) => linked(ideaOf(i, today)));
  const notBought = ideas.filter((i) => i.bought !== true).map((i) => linked(ideaOf(i, today)));
  return {
    none: "",
    account,
    sources: list(sc.sources).filter(obj).map(sourceOf),
    sales,
    buys,
    heads: { higher: S.higherHead(md(sc.date, today)) },
    ideas: { bought, notBought },
    years: {
      flows: anyYear(account.flows.map((f) => f.day)),
      sales: anyYear(sales.flatMap((r) => [r.day, ...r.fills])),
      buys: anyYear(buys.flatMap((r) => [r.day, r.fill])),
      ideas: anyYear([...bought, ...notBought].map((r) => r.day)),
    },
    record: recordOf(record, today),
  };
}
