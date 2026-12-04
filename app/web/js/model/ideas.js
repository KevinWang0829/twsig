// The Ideas page: every live idea with the list day's figures for it, the ideas ended, and the three forms of the
// page (registering an idea, buying from one, ending one). Pure: no DOM, no clock. Every figure is the engine's
// (the list day's state row of the idea), only formatted; whether an idea can be bought from is read from the
// list's own fields as docs/操作清單格式.md section 4 states the rule — the server judges the pick itself.
//
//   build(data, ctx: {today}) -> null (the book could not be read) | {hasDay, years, open: [Open], ended: [Ended], empty, data}
//   Open: {id, code, name, named, date, source, reason, wrongIf, since: {stock, core}, rank, crowd, notices,
//          untested, bought, held, waiting, waitingSince, belowLine, lineSettled, noPrice, marks: [word], canBuy,
//          cannotBuyWhy, canUnpick, idea}
//     idea: the book's own row; marks: the state words in the order shown; waitingSince: the list day of the pick
//     the list counts as waiting, or null; belowLine: from the ranking only, lineSettled: the ranking has a figure
//     (when not, the buy confirmation reads the code's series).
//   Ended: {id, code, name, named, date, source, bought: word, since: {stock, core}} — from GET /api/scorecard
//     ideas (as of the last run): the book no longer has an ended idea.
//   unpickEvent(open, ctx) -> the unpick of an idea's waiting pick (canUnpick)
//   registerForm(data, ctx, code?) | buyForm(data, ctx, open, series?) | endForm(data, ctx, open) -> Form
//   belowLine({code, ranking, series, planDate}) -> boolean
//     (the shape of model/reconcile.js, drawn by pages/holdings-dialogs.js formDialog)
import { T } from "../text.js";
import { DASH, money, price, signed, md, hasYear, parseCode } from "../format.js";
import * as E from "./events.js";
import { nameOf } from "./names.js";
import { check, blank } from "./actions.js";

export const endpoints = ["/api/book", "/api/day", "/api/view", "/api/events", "/api/scorecard"];

const I = T.ideas;
const TEXT_MAX = 500;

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
  return typeof value === "string" ? value : "";
}

function label(code, name) {
  const named = typeof name === "string" && name !== "";
  return { name: named ? name : String(code), named };
}

function sinceOf(since) {
  const s = obj(since);
  return { stock: signed(s ? s.stock_return : null), core: signed(s ? s.core_return : null) };
}

function inputs(data) {
  const day = obj(data && data["/api/day"]);
  const state = obj(day && day.state);
  const plan = obj(day && day.plan);
  const card = obj(data && data["/api/scorecard"]);
  return {
    book: obj(data && data["/api/book"]),
    view: obj(data && data["/api/view"]),
    state,
    plan,
    stocks: list(state && state.stocks).filter(obj),
    events: list(data && data["/api/events"]).filter(obj),
    cardIdeas: card ? list(card.ideas).filter(obj) : null,
    ranking: day ? list(day.ranking).filter(obj) : [],
  };
}

// The state's row of an idea: by its id (the row's input), else by its code among the ideas.
function stateOf(stocks, idea) {
  const ideasRows = stocks.filter((s) => s.role === "idea");
  return ideasRows.find((s) => obj(s.input) && s.input.id === idea.id) || ideasRows.find((s) => s.code === idea.code) || null;
}

// Bought: the scorecard's word when it has this idea, else a buy of the ledger (not voided) made from it.
function boughtOf(idea, inp) {
  const card = inp.cardIdeas && inp.cardIdeas.find((c) => c.id === idea.id);
  if (card && typeof card.bought === "boolean") return card.bought;
  const voided = new Set(inp.events.filter((e) => e.type === "void").map((e) => e.target));
  return inp.events.some((e) => e.type === "buy" && !voided.has(e.seq) && obj(e.source) && e.source.idea === idea.id);
}

// The list day of the pick the list counts as waiting for a code (as the server's view does: a pick of this list, a
// buy row, a pick left without a price, a candidate picked), or null when there is none. A pick of the book on an
// older list that no longer appears in the view has expired: it is not waiting.
function waitingOf(code, inp) {
  const v = inp.view;
  if (!v) return null;
  const planDate = typeof v.plan_date === "string" ? v.plan_date : null;
  const item = list(v.items).find((i) => obj(i) && i.id === `buy:${code}`);
  if (item) return typeof item.signal_date === "string" ? item.signal_date : planDate;
  const picks = list(inp.book.picks).filter((p) => obj(p) && p.code === code);
  if (picks.some((p) => p.plan_date === planDate)) return planDate;
  if (list(v.issues).some((i) => obj(i) && i.code === code && i.status === "no_price")) {
    // the pick left without a price: the latest of the book's picks of the code
    const days = picks.map((p) => p.plan_date).filter((d) => typeof d === "string").sort();
    return days.length ? days[days.length - 1] : planDate;
  }
  if (list(v.candidates).some((c) => obj(c) && c.code === code && c.picked === true)) return planDate;
  return null;
}

// Whether the close of the list day is below the 60-day line (the sell line), from the engine's figures only:
// (1) the code's row of the list day's revenue ranking (line_distance < 0); else (2) the code's series
// (GET /api/series), only when its last point is the list day's and has both a price and a line; else not below,
// and nothing is said. GET /api/rules does not expose which exit rule is in force; the series' `line` is the 60-day
// mean (docs/操作清單格式.md section 1), the sell line of the rule file's MA60.
export function belowLine({ code, ranking, series, planDate }) {
  const ranked = list(ranking).find((r) => obj(r) && r.code === code && isNumber(r.line_distance));
  if (ranked) return ranked.line_distance < 0;
  const sr = obj(series);
  const dates = list(sr && sr.dates);
  const last = dates.length - 1;
  if (last < 0 || typeof planDate !== "string" || dates[last] !== planDate) return false;
  const p = list(sr.price)[last];
  const l = list(sr.line)[last];
  return isNumber(p) && isNumber(l) && p < l;
}

// The idea rule of docs/操作清單格式.md section 4 ("能不能勾選"), in the order the server checks it.
function whyNot({ held, waiting }, inp) {
  if (held) return I.why.held;
  if (waiting) return I.why.waiting;
  if (!inp.view) return I.why.noList;
  // the stock cap is the plan's: without it nothing is offered
  const slots = obj(inp.plan && inp.plan.slots);
  if (!slots) return I.why.noPlan;
  if (slots.cap_reached === true) return I.why.cap;
  const free = obj(inp.view.slots) ? inp.view.slots.free : null;
  if (!isNumber(free) || free <= 0) return I.why.noPlace;
  return "";
}

function openOf(idea, inp, today) {
  const s = stateOf(inp.stocks, idea);
  const card = inp.cardIdeas && inp.cardIdeas.find((c) => c.id === idea.id);
  const code = String(idea.code);
  const held = list(inp.book.lots).some((l) => obj(l) && l.code === code);
  const waitingSince = waitingOf(code, inp);
  const ranked = inp.ranking.some((x) => x.code === code && isNumber(x.line_distance));
  const closes = obj(inp.plan && inp.plan.closes);
  const r = {
    id: String(idea.id),
    code,
    ...label(code, s && s.name ? s.name : card ? card.name : null),
    date: md(idea.date, today),
    source: str(idea.source) || DASH,
    reason: str(idea.reason).trim(),
    wrongIf: str(idea.wrong_if).trim(),
    since: sinceOf(s && s.since),
    rank: price(s && obj(s.revenue) ? s.revenue.rank_pct : null),
    crowd: Boolean(s && obj(s.crowd) && s.crowd.active === true),
    notices: Boolean(s && list(s.notices).length > 0),
    untested: Boolean(s && s.tested === false),
    bought: boughtOf(idea, inp),
    held,
    waiting: waitingSince !== null,
    waitingSince,
    // the row reads the ranking only; the confirmation may read the series too (buyForm)
    belowLine: belowLine({ code, ranking: inp.ranking, series: null, planDate: null }),
    lineSettled: ranked,
    noPrice: closes !== null && !isNumber(closes[code]),
    idea,
  };
  r.marks = [
    r.bought && I.state.bought, r.waiting && I.state.waiting, r.belowLine && I.state.belowLine,
    r.crowd && I.state.crowd, r.notices && I.state.notice, r.untested && I.state.untested,
  ].filter(Boolean);
  r.cannotBuyWhy = whyNot(r, inp);
  r.canBuy = r.cannotBuyWhy === "";
  // a waiting pick takes a place: it can be unticked from here (ruling R33)
  r.canUnpick = r.waitingSince !== null;
  return r;
}

function endedOf(c, liveIds, today, data) {
  if (c.ended !== true || liveIds.has(c.id)) return null;
  return {
    id: String(c.id),
    code: String(c.code),
    // the scorecard may give no name: the shared lookup of the day, as the other pages use
    ...label(c.code, str(c.name) || nameOf(String(c.code), data)),
    date: md(c.date, today),
    source: str(c.source) || DASH,
    bought: c.bought === true ? I.boughtWord.yes : I.boughtWord.no,
    since: sinceOf(c.since),
  };
}

export function build(data, ctx) {
  const inp = inputs(data);
  if (!inp.book) return null;
  const live = list(inp.book.ideas).filter((i) => obj(i) && typeof i.id === "string" && typeof i.code === "string");
  // dates carry their year unless it is today's (ruling R25)
  const today = ctx ? ctx.today : undefined;
  const open = live.map((i) => openOf(i, inp, today));
  const liveIds = new Set(open.map((r) => r.id));
  const ended = list(inp.cardIdeas).map((c) => endedOf(c, liveIds, today, data)).filter(Boolean);
  // years: whether any day shown carries its year (R25): the page then widens the day column for every row
  const years = [...open, ...ended].some((r) => hasYear(r.date));
  return { hasDay: inp.state !== null, years, open, ended, empty: open.length === 0 && ended.length === 0, data };
}

// ---- the forms

function stockLabel(r) {
  return r.named ? `${r.name} ${r.code}` : r.name;
}

function form(spec) {
  const f = { facts: [], takeover: null, ...spec };
  f.fields = f.fieldsFor(f.initial);
  return f;
}

function freeText(text, required) {
  const t = typeof text === "string" ? text.trim() : "";
  if (required && t === "") return { error: I.check.source };
  if ([...t].length > TEXT_MAX) return { error: I.check.tooLong(TEXT_MAX) };
  return { value: t };
}

// start: the code alone, or {code, source, reason} when the form is opened from a row that knows why the stock is
// there (model/candidates.js idea); every field stays editable.
export function registerForm(data, ctx, start = "") {
  const given = obj(start) || { code: start };
  const textOf = (v) => (typeof v === "string" ? v : "");
  const book = obj(data && data["/api/book"]) || {};
  const live = list(book.ideas).filter(obj);
  const events = list(data && data["/api/events"]).filter(obj);
  const F = I.field;
  return form({
    id: "idea",
    title: I.register,
    submit: I.submit,
    initial: { code: textOf(given.code), date: ctx.today, source: textOf(given.source), reason: textOf(given.reason), wrongIf: "" },
    fieldsFor: () => [
      { name: "code", label: F.code, kind: "text" },
      { name: "date", label: F.date, kind: "text" },
      { name: "source", label: F.source, kind: "text" },
      { name: "reason", label: F.reason, kind: "area" },
      { name: "wrongIf", label: F.wrongIf, kind: "area" },
    ],
    build(values) {
      const checks = {
        code: () => {
          if (blank(values.code)) return { error: T.check.code };
          const c = parseCode(values.code);
          if (c === null) return { error: T.check.codeForm };
          // two live ideas of one code would make buying from an idea ambiguous; the server does not refuse it
          const same = live.find((i) => i.code === c);
          return same ? { error: I.check.duplicate(str(same.date) || DASH) } : { value: c };
        },
        date: () => check.date(values.date, ctx.today),
        source: () => freeText(values.source, true),
        reason: () => freeText(values.reason, false),
        wrongIf: () => freeText(values.wrongIf, false),
      };
      const errors = {};
      const v = {};
      for (const [name, run] of Object.entries(checks)) {
        const c = run();
        if (c.error) errors[name] = c.error;
        else v[name] = c.value;
      }
      if (Object.keys(errors).length) return { errors };
      return {
        events: [E.idea({ code: v.code, source: v.source, reason: v.reason, wrongIf: v.wrongIf, date: v.date, events, today: ctx.today })],
      };
    },
  });
}

// The confirmation before buying from an idea: the facts of design section 5.4, then the per-stock amount.
// series: GET /api/series of the code, read when the dialog opens (null when not read or not there).
export function buyForm(data, ctx, r, series = null) {
  const view = obj(data && data["/api/view"]);
  const slots = obj(view && view.slots);
  const day = obj(data && data["/api/day"]);
  const below = belowLine({ code: r.code, ranking: day ? day.ranking : null, series, planDate: view ? view.plan_date : null });
  return form({
    id: "pickIdea",
    plainLines: true,
    title: I.buyTitle(stockLabel(r)),
    submit: I.act.buy,
    facts: [
      ...(below ? [["", T.ideaBelowLine]] : []),
      ...(r.noPrice ? [["", T.ideaNoPrice]] : []),
      [I.amountLabel, I.amount(money(slots ? slots.amount : null))],
    ],
    initial: {},
    fieldsFor: () => [],
    // without a list there is nothing to tick against: nothing is sent
    build: () => (view ? { events: [E.pickIdea({ idea: r.idea, view, today: ctx.today })] } : { errors: {} }),
  });
}

// Unticking the waiting pick of an idea: an unpick on the pick's own list day.
export function unpickEvent(r, ctx) {
  return E.unpick({ code: r.code, planDate: r.waitingSince, today: ctx.today });
}

export function endForm(data, ctx, r) {
  return form({
    id: "ideaEnd",
    plainLines: true,
    title: I.endTitle(stockLabel(r)),
    submit: I.act.end,
    // ending does not cancel a pick made from the idea
    facts: [["", T.ideaEndConfirm], ...(r.waitingSince ? [["", I.endKeepsPick(md(r.waitingSince, ctx.today))]] : [])],
    initial: {},
    fieldsFor: () => [],
    build: () => ({ events: [E.ideaEnd({ id: r.id, today: ctx.today })] }),
  });
}
