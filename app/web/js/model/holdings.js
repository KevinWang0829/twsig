// The Holdings page: the stocks held with their sell line, 0050, the stocks sold and their buy-back window, other
// assets and cash, and a detail view of one stock. Pure: no DOM, no clock. Every number is an engine figure (the
// list day's state, the book, the rule file), only formatted; the one sum is of the book's own share counts of one
// code's lots. What is held comes from the book; the figures of the list day are found by lot (input.id) and code.
//
//   build(data, ctx: {today, code}) -> null (the book could not be read) | {
//     hasDay, years, stocks: [Row], noStocks, core: Row | null, sold: [Sold], others: [{key, name, shares, value}], cash,
//     takeover, detail: null | Detail, data }
//   Row: {code, name, named, shares, close, closeDay, line, distance, since, core, rank, breach, breachedToday,
//         managed, untested, lots: [lot names]}
//     A return of a lot (since it was bought, and 0050 over the same period) is shown on the row only when every lot
//     of the code has it in the state and they agree; else a dash (the detail view lists each lot's own). The breach
//     date is the list day when any lot broke its line that day (breachedToday), else the earliest breach of its lots.
//   Sold: {code, name, named, sellDate, metOn, left, level}   level: GET /api/rules levels.rebuy
//   Detail: {code, name, named, kind: "stock" | "core" | "sold", lots: [Lot], lines: [Line], years}
//     Lot: {lot, code, buyDate, shares, cost, since, core, onPrice, breach, atEntry, opening, seq, source}
//     Line: {seq, date, kind, shares, price, voided, canVoid, event}: the code's ledger lines (a void is not listed;
//       the line it struck out is marked voided)
//   detail(code, series, data, today) -> {chart: {points: [{date, price, line}], marks: [{date, side}], axis: {first, last}},
//     facts: [Fact]}   axis: the first and last day under the chart's x axis, in the pages' form (R25)
//     Fact: {title, rows: [[label, value]]}; the caveats about them are on the Help page (model/help.js).
//   hrefOf(code) -> the address of a stock's detail view (#/holdings/<code>, the code encoded).
//   takeoverDay(data) -> "YYYY-MM-DD" | null: the first value day (scorecard account.dates[0]); without a scorecard,
//     the earliest date among the ledger's live lines that carry money (cash, open, buy, set_cash, other).
import { T } from "../text.js";
import { DASH, money, shares as sharesText, price, signed, md, month, hasYear } from "../format.js";

export const endpoints = ["/api/day", "/api/book", "/api/events", "/api/rules", "/api/scorecard"];

const H = T.holdings;
const DAY = /^\d{4}-\d{2}-\d{2}$/;

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function isNumber(n) {
  return typeof n === "number" && Number.isFinite(n);
}

function day(value) {
  return typeof value === "string" && DAY.test(value) ? value : null;
}

function label(code, name) {
  const named = typeof name === "string" && name !== "";
  return { name: named ? name : String(code), named };
}

// ---- reading the inputs

function inputs(data) {
  const dayData = obj(data && data["/api/day"]);
  const state = obj(dayData && dayData.state);
  const book = obj(data && data["/api/book"]);
  const rules = obj(data && data["/api/rules"]);
  const stocks = list(state && state.stocks).filter(obj);
  return { dayData, state, book, rules, stocks, events: list(data && data["/api/events"]).filter(obj) };
}

function nameOf(stocks, code) {
  const found = stocks.find((s) => s.code === code && typeof s.name === "string" && s.name !== "");
  return found ? found.name : null;
}

// The state's entry for a code held (any of its lots: the per-code figures are the same in each).
function holdingOf(stocks, code) {
  return stocks.find((s) => s.code === code && s.role === "holding") || null;
}

function lotState(stocks, lot) {
  return stocks.find((s) => s.role === "holding" && obj(s.input) && s.input.id === lot) || null;
}

function coreCodeOf(stocks, rules) {
  const core = stocks.find((s) => s.core === true);
  if (core) return core.code;
  const fromRules = obj(rules && rules.core);
  return fromRules && typeof fromRules.code === "string" ? fromRules.code : null;
}

// The value every lot gives, when each lot has one in the state and they agree; else null.
function agreed(states, pick) {
  if (states.length === 0 || states.some((s) => s === null)) return null;
  const values = states.map(pick);
  return values.every((v) => v === values[0]) ? values[0] : null;
}

// ---- the table

function rowOf(code, lots, inp) {
  const s = holdingOf(inp.stocks, code);
  const exit = obj(s && s.exit);
  const states = lots.map((l) => lotState(inp.stocks, l.lot));
  const sinceOf = (key) => (x) => (obj(x.since) && isNumber(x.since[key]) ? x.since[key] : null);
  // The list sells a code from the earliest breach of its lots (docs/操作清單格式.md section 3, sells.signal_date);
  // a lot that broke its line on the list day is what the list day's sale is about, so that day is shown first.
  const listDay = day(inp.state && inp.state.date);
  const breaches = states.map((x) => (x && obj(x.exit) ? day(x.exit.breached_on) : null)).filter(Boolean).sort();
  const breachedToday = listDay !== null && breaches.includes(listDay);
  const breach = breachedToday ? listDay : breaches[0] || null;
  const managed = obj(inp.book.managed);
  return {
    code,
    ...label(code, nameOf(inp.stocks, code)),
    shares: sharesText(lots.reduce((n, l) => n + (isNumber(l.shares) ? l.shares : 0), 0)),
    close: price(s ? s.close : null),
    closeDay: s && s.status === "data_behind" && day(s.as_of) ? md(s.as_of, inp.today) : "",
    line: price(exit ? exit.line : null),
    distance: signed(exit ? exit.distance : null),
    since: signed(agreed(states, sinceOf("stock_return"))),
    core: signed(agreed(states, sinceOf("core_return"))),
    rank: price(s && obj(s.revenue) ? s.revenue.rank_pct : null),
    breach: md(breach, inp.today),
    breachedToday,
    managed: Boolean(managed && managed[code] === "self"),
    untested: Boolean(s && s.tested === false),
    lots: lots.map((l) => l.lot),
  };
}

function soldOf(entry, inp) {
  const s = inp.stocks.find((x) => x.code === entry.code && x.role === "sold");
  const rebuy = obj(s && s.rebuy);
  const levels = obj(inp.rules && inp.rules.levels);
  return {
    code: String(entry.code),
    ...label(entry.code, nameOf(inp.stocks, entry.code)),
    sellDate: md(entry.sell_date, inp.today),
    metOn: md(rebuy ? rebuy.met_first_on : null, inp.today),
    left: rebuy && isNumber(rebuy.sessions_left) ? String(rebuy.sessions_left) : DASH,
    level: levels && typeof levels.rebuy === "string" ? levels.rebuy : DASH,
  };
}

// Other assets as the book has them. The list's value of one (plan.others) is not shown: the page cannot tell
// whether it was computed from the book's present shares and value.
function othersOf(book) {
  return list(book.others).filter(obj).map((o) => {
    return {
      key: String(o.key),
      name: typeof o.name === "string" && o.name !== "" ? o.name : String(o.key),
      shares: sharesText(o.shares),
      value: money(o.value),
    };
  });
}

function byCode(lots) {
  const codes = [...new Set(lots.map((l) => l.code))].sort();
  return codes.map((code) => [code, lots.filter((l) => l.code === code)]);
}

// ---- the detail view

// The ledger lines that touch a code: its own lines, and the lines naming one of its lots.
function linesOf(code, events, today) {
  const lotsOfCode = new Set(events.filter((e) => e.code === code && typeof e.lot === "string").map((e) => e.lot));
  const voided = new Set(events.filter((e) => e.type === "void").map((e) => e.target));
  return events
    .filter((e) => e.type !== "void" && (e.code === code || (typeof e.lot === "string" && lotsOfCode.has(e.lot))))
    .map((e) => {
      const isVoided = voided.has(e.seq);
      const value = e.type === "open" ? e.cost : e.price;
      return {
        seq: e.seq,
        date: md(e.date, today),
        kind: Object.hasOwn(H.line, e.type) ? H.line[e.type] : String(e.type),
        shares: sharesText(e.shares),
        price: price(value),
        voided: isVoided,
        canVoid: !isVoided && Number.isInteger(e.seq),
        event: e,
      };
    });
}

function lotOf(l, inp) {
  const s = lotState(inp.stocks, l.lot);
  const since = obj(s && s.since);
  const exit = obj(s && s.exit);
  const created = inp.events.find((e) => (e.type === "open" || e.type === "buy") && e.lot === l.lot);
  return {
    lot: String(l.lot),
    code: String(l.code),
    buyDate: md(l.buy_date, inp.today),
    shares: sharesText(l.shares),
    cost: price(l.cost),
    since: signed(since ? since.stock_return : null),
    core: signed(since ? since.core_return : null),
    onPrice: signed(since ? since.return_on_price : null),
    breach: md(exit ? exit.breached_on : null, inp.today),
    atEntry: yesNo(exit ? exit.breached_at_entry : null),
    opening: obj(l.source) !== null && l.source.kind === "open",
    seq: created && Number.isInteger(created.seq) ? created.seq : null,
    source: l,
  };
}

function detailOf(code, inp, coreCode) {
  if (typeof code !== "string" || code === "") return null;
  const lots = list(inp.book.lots).filter(obj).filter((l) => l.code === code);
  const sold = list(inp.book.sold).filter(obj).some((s) => s.code === code);
  if (lots.length === 0 && !sold) return null;
  const kind = lots.length === 0 ? "sold" : code === coreCode ? "core" : "stock";
  const d = {
    code,
    ...label(code, nameOf(inp.stocks, code)),
    kind,
    lots: lots.map((l) => lotOf(l, inp)),
    lines: linesOf(code, inp.events, inp.today),
  };
  d.years = [...d.lots.flatMap((l) => [l.buyDate, l.breach]), ...d.lines.map((l) => l.date)].some(hasYear);
  return d;
}

// ---- the facts of the detail view

function yesNo(value) {
  return value === true ? H.fact.yes : value === false ? H.fact.no : DASH;
}

function text(value) {
  return typeof value === "string" && value !== "" ? value : DASH;
}

function noticeRows(notices, today) {
  const rows = list(notices).filter(obj).map((n) => [
    Object.hasOwn(H.noticeKind, n.kind) ? H.noticeKind[n.kind] : text(n.kind),
    [H.span(md(n.start, today), md(n.end, today)), typeof n.detail === "string" ? n.detail : ""].filter((p) => p !== "").join(T.today.joiner),
  ]);
  return rows.length ? rows : [[H.fact.notices, H.fact.none]];
}

function factsOf(s, today) {
  if (!s) return [];
  const F = H.fact;
  const facts = [];
  const exit = obj(s.exit);
  if (exit) {
    facts.push({
      title: F.exit,
      // the per-code facts; a lot's breach date and whether it was bought under its line are in the lots table
      rows: [[F.line, price(exit.line)], [F.distance, signed(exit.distance)], [F.level, text(exit.level)]],
    });
  }
  const rebuy = obj(s.rebuy);
  if (rebuy) {
    facts.push({
      title: F.rebuy,
      rows: [[F.metOn, md(rebuy.met_first_on, today)], [F.left, isNumber(rebuy.sessions_left) ? String(rebuy.sessions_left) : DASH],
        [F.windowEnds, md(rebuy.window_ends, today)], [F.level, text(rebuy.level)]],
    });
  }
  const revenue = obj(s.revenue);
  if (revenue) {
    facts.push({
      title: F.revenue,
      rows: [[F.month, month(revenue.month, today)], [F.rank, price(revenue.rank_pct)], [F.atHigh, yesNo(revenue.at_high)], [F.level, text(revenue.level)]],
    });
  }
  if (s.status === "ok" || Array.isArray(s.notices) && s.notices.length) {
    facts.push({ title: F.notices, rows: noticeRows(s.notices, today) });
  }
  const crowd = obj(s.crowd);
  if (crowd) {
    facts.push({
      title: F.crowd,
      rows: [[F.event, md(crowd.event_date, today)], [F.score, price(crowd.score_pct)], [F.topThird, yesNo(crowd.top_third)], [F.level, text(crowd.level)]],
    });
  }
  return facts;
}

function chartOf(code, series, events, today) {
  const sr = obj(series);
  const dates = list(sr && sr.dates);
  const at = (key, i) => {
    const v = list(sr && sr[key])[i];
    return isNumber(v) ? v : null;
  };
  const points = dates.map((d, i) => ({ date: String(d), price: at("price", i), line: at("line", i) }));
  const voided = new Set(events.filter((e) => e.type === "void").map((e) => e.target));
  const marks = events
    .filter((e) => e.code === code && !voided.has(e.seq) && ["open", "buy", "sell"].includes(e.type))
    .map((e) => ({ date: e.type === "open" ? day(e.buy_date) || day(e.date) : day(e.date), side: e.type === "sell" ? "sell" : "buy" }))
    .filter((m) => m.date !== null);
  // the days under the x axis, as every day on the pages (R25)
  const axis = points.length ? { first: md(points[0].date, today), last: md(points[points.length - 1].date, today) } : { first: "", last: "" };
  return { points, marks, axis };
}

export function hrefOf(code) {
  return `#/holdings/${encodeURIComponent(code)}`;
}

export function detail(code, series, data, today) {
  const inp = inputs(data);
  const s = inp.stocks.find((x) => x.code === code && x.role === "holding")
    || inp.stocks.find((x) => x.code === code && x.role === "sold") || null;
  return { chart: chartOf(code, series, inp.events, today), facts: factsOf(s, today) };
}

// ---- the takeover day

export function takeoverDay(data) {
  const card = obj(data && data["/api/scorecard"]);
  const account = obj(card && card.account);
  const first = day(list(account && account.dates)[0]);
  if (first) return first;
  const events = list(data && data["/api/events"]).filter(obj);
  const voided = new Set(events.filter((e) => e.type === "void").map((e) => e.target));
  const money = new Set(["cash", "open", "buy", "set_cash", "other"]);
  const dates = events.filter((e) => money.has(e.type) && !voided.has(e.seq)).map((e) => day(e.date)).filter(Boolean);
  return dates.length ? dates.sort()[0] : null;
}

export function build(data, ctx) {
  const inp = inputs(data);
  if (!inp.book) return null;
  // dates carry their year unless it is today's (ruling R25)
  inp.today = ctx ? ctx.today : undefined;
  const coreCode = coreCodeOf(inp.stocks, inp.rules);
  const lots = list(inp.book.lots).filter(obj).filter((l) => typeof l.code === "string");
  const rows = byCode(lots).map(([code, codeLots]) => rowOf(code, codeLots, inp));
  const stocks = rows.filter((r) => r.code !== coreCode);
  const core = rows.find((r) => r.code === coreCode) || null;
  const sold = list(inp.book.sold).filter(obj).map((x) => soldOf(x, inp));
  return {
    hasDay: inp.state !== null,
    // whether any day in the tables carries its year (R25): the page then widens the day columns for every row
    years: [...rows.map((r) => r.breach), ...sold.flatMap((x) => [x.sellDate, x.metOn])].some(hasYear),
    stocks,
    noStocks: stocks.length ? "" : H.noStocks,
    core,
    sold,
    others: othersOf(inp.book),
    cash: money(inp.book.cash),
    takeover: takeoverDay(data),
    detail: detailOf(ctx && ctx.code, inp, coreCode),
    asked: ctx && typeof ctx.code === "string" ? ctx.code : null,
    data,
  };
}
