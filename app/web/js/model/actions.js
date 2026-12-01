// The Today page's writes other than fills: ticking a candidate, cancelling a waiting buy, the draw, confirming a
// corporate action, and the one loop that sends a sequence of events. Pure: no DOM, no clock; the server and the
// re-read come in through `env` ({data, post, reload, recalc, settled}).
//
// What happened is decided only by status codes and by the ledger as re-read afterwards (never by problem lines,
// never by the request alone): an answer that is not ok and not a refusal (a 500, offline, a 2xx body that could
// not be read) is "unknown" until the re-read ledger shows whether the line is there.
import { T } from "../text.js";
import { parseNumber, md, shares as sharesText } from "../format.js";
import * as E from "./events.js";

function list(value) {
  return Array.isArray(value) ? value : [];
}

// ---- reading what the user typed

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

function realDay(text) {
  const m = DAY.exec(text);
  if (!m) return false;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const check = new Date(Date.UTC(y, mo - 1, d));
  return check.getUTCFullYear() === y && check.getUTCMonth() === mo - 1 && check.getUTCDate() === d;
}

function blank(text) {
  return typeof text !== "string" || text.trim() === "";
}

// A number typed with a leading minus sign (parseNumber reads no sign): true when the rest is a number.
// (hyphen-minus, U+2212 and the full-width minus, compared by code point).
const MINUSES = new Set([0x2d, 0x2212, 0xff0d]);
function negativeNumber(text) {
  if (typeof text !== "string") return false;
  const t = text.trim();
  return t !== "" && MINUSES.has(t.codePointAt(0)) && parseNumber(t.slice(1)) !== null;
}

// Each check: the typed text -> {value} or {error: one phrase of T.check}.
export const check = {
  // a day no later than today and, when `after` is given, later than it (a fill of a list row: the day after the
  // row's own first day, ruling R34; the phrase names that day); typed full-width (a Chinese input method) it is the
  // same day (NFKC)
  date(text, today, after) {
    const t = typeof text === "string" ? text.normalize("NFKC").trim() : "";
    if (!realDay(t)) return { error: T.check.date };
    if (t > today) return { error: T.check.future };
    if (typeof after === "string" && t <= after) return { error: T.check.after(md(after, today)) };
    return { value: t };
  },
  positiveWhole(text) {
    if (negativeNumber(text)) return { error: T.check.positiveWhole };
    const n = parseNumber(text);
    if (n === null) return { error: T.check.required };
    if (!Number.isInteger(n) || n <= 0) return { error: T.check.positiveWhole };
    return { value: n };
  },
  positive(text) {
    if (negativeNumber(text)) return { error: T.check.positive };
    const n = parseNumber(text);
    if (n === null) return { error: T.check.required };
    if (n <= 0) return { error: T.check.positive };
    return { value: n };
  },
  nonNegative(text) {
    if (negativeNumber(text)) return { error: T.check.negative };
    const n = parseNumber(text);
    if (n === null) return { error: T.check.required };
    return { value: n };
  },
  nonNegativeWhole(text) {
    if (negativeNumber(text)) return { error: T.check.negative };
    const n = parseNumber(text);
    if (n === null) return { error: T.check.required };
    if (!Number.isInteger(n)) return { error: T.check.whole };
    return { value: n };
  },
};

export { blank };

// ---- the ledger as re-read

export function lastSeq(events) {
  return list(events).reduce((m, e) => (e && Number.isInteger(e.seq) && e.seq > m ? e.seq : m), 0);
}

function same(a, b) {
  if (a === b) return true;
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  const kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => Object.hasOwn(b, k) && same(a[k], b[k]));
}

// Whether the ledger holds `event` as a line written after line `afterSeq` and not voided since.
export function inLedger(event, events, afterSeq) {
  const lines = list(events).filter((e) => e && typeof e === "object");
  const voided = new Set(lines.filter((e) => e.type === "void").map((e) => e.target));
  return lines.some((e) => e.seq > afterSeq && !voided.has(e.seq) && same(event, Object.fromEntries(
    Object.entries(e).filter(([k]) => k !== "seq" && k !== "at"))));
}

// ---- sending

// A refusal (4xx) wrote nothing; anything else that is not ok may have written the line.
export function outcomeOf(result) {
  return result.status >= 400 && result.status < 500 ? "refused" : "unknown";
}

// The lines to show for an answer: the server's as received; a not-ok answer without any gets one from its status.
export function linesOf(result) {
  if (result.ok) return [];
  const lines = list(result.problems);
  return lines.length ? lines : [T.httpError(result.status)];
}

// Whether a re-read holds every path a decision relies on (a page load gives null for a path that failed).
export function readable(data, ...paths) {
  return Boolean(data) && typeof data === "object" && paths.every((p) => {
    const v = data[p];
    return p === "/api/events" ? Array.isArray(v) : v !== null && typeof v === "object";
  });
}

// The page re-read; null when it could not be made at all (it answered nothing, or threw).
async function rereadOf(env) {
  try {
    return (await env.reload()) || null;
  } catch (error) {
    return null;
  }
}

// Starts the recalculation without waiting for it (it runs in the background; env.recalc's promise never rejects,
// and the page re-reads itself when it ends).
function startRecalc(env) {
  try {
    const p = env.recalc();
    if (p && typeof p.catch === "function") p.catch(() => {});
  } catch (error) {
    // nothing to wait for
  }
}

// Posts `events` one at a time, in order, and stops at the first answer that is not ok. Then: an unknown answer is
// settled from the re-read ledger, only when the re-read could read the ledger; the page is always re-read; when
// anything recorded needs it the recalculation is started after that re-read and not waited for (the caller's dialog
// closes at once; the page re-reads itself when the recalculation ends). Only when the first re-read could not read
// the ledger and the unknown step needs a recalculation is the recalculation waited for, then the page re-read
// again, and the step settled from that re-read.
// Events the server checks against the current list (events.onList) wait first for env.settled() (the page's own
// recalculation, when one is going), so they are never checked against a list about to be replaced.
// env: {data, post, reload, recalc, settled?}
// -> {accepted: [event], failed: null | {index, event, problems, outcome, found}, data, reread}
// data: the last re-read (or null): the one made BEFORE the recalculation, except on the unsettled path above, where
// it is the one made after it; reread: whether its ledger (/api/events) could be read; found: the unknown line is in
// that ledger.
export async function send(events, env) {
  if (env.settled && events.some((e) => e && E.onList(e.type))) await env.settled();
  const before = lastSeq(env.data && env.data["/api/events"]);
  const accepted = [];
  let failed = null;
  for (const [index, event] of events.entries()) {
    const r = await env.post("/api/event", event);
    if (r.ok) {
      accepted.push(event);
      continue;
    }
    failed = { index, event, problems: linesOf(r), outcome: outcomeOf(r), found: false };
    break;
  }
  const data = await rereadOf(env);
  // an unknown step the re-read could not settle may be in the ledger: when it needs a recalculation, one is made
  // and waited for (a recalculation is always safe), and the re-read after it settles the step
  let unsettled = false;
  if (failed && failed.outcome === "unknown") {
    if (readable(data, "/api/events")) {
      failed.found = inLedger(failed.event, data["/api/events"], before);
      if (failed.found) accepted.push(failed.event);
    } else {
      unsettled = E.needsRecalc(failed.event.type);
    }
  }
  if (env.recalc && unsettled) {
    await env.recalc();
    const after = await rereadOf(env);
    if (readable(after, "/api/events")) {
      failed.found = inLedger(failed.event, after["/api/events"], before);
      if (failed.found) accepted.push(failed.event);
    }
    return { accepted, failed, data: after, reread: readable(after, "/api/events") };
  }
  if (env.recalc && accepted.some((e) => E.needsRecalc(e.type))) startRecalc(env);
  return { accepted, failed, data, reread: readable(data, "/api/events") };
}

// What a dialog builds its next events from after a send: the re-read when it could read both the book and the
// ledger (the next send takes its starting point in the ledger from it), else what it had.
export function nextData(current, out) {
  return readable(out.data, "/api/book", "/api/events") ? out.data : current;
}

// ---- candidates and waiting buys

// "pick", "unpick" or null: what the tick of a candidate row does. A candidate already bought (its buy is done)
// has no tick; an automatic pick can be unticked.
export function tickOf(candidate, view) {
  if (!candidate || (candidate.kind !== "entry" && candidate.kind !== "rebuy")) return null;
  if (candidate.picked === true) return list(view && view.done).includes(`buy:${candidate.code}`) ? null : "unpick";
  return candidate.can_pick === true ? "pick" : null;
}

// A candidate is of this list: its pick and unpick carry view.plan_date.
export function tickEvent(candidate, view, today) {
  if (tickOf(candidate, view) === "unpick") return E.unpick({ code: candidate.code, planDate: view.plan_date, today });
  return E.pick({ candidate, view, today });
}

// A buy row that can be cancelled from the list: picked on an earlier list and still waiting to be bought, or picked
// from an idea on this very list (ruling R33; a candidate of this list is unticked from its own row instead).
export function isWaiting(item, view) {
  return Boolean(item) && item.action === "buy" && item.id !== "core" && ["entry", "rebuy", "idea"].includes(item.reason)
    && typeof item.signal_date === "string" && Boolean(view) && typeof view.plan_date === "string"
    && (item.signal_date < view.plan_date || (item.reason === "idea" && item.signal_date === view.plan_date));
}

// Cancelling a waiting buy unpicks it on its own list day (its signal_date).
export function cancelEvent(item, today) {
  return E.unpick({ code: item.code, planDate: item.signal_date, today });
}

// ---- the draw

// POST /api/draw (after env.settled(), when given), then always a re-read. -> {result, lines}: nothing on success (the re-read list shows the picks);
// else the server's lines as received and, when some picks were written before it stopped, how many.
export async function draw(kind, env) {
  // the server draws from the current list: never from one the page's own recalculation is about to replace
  if (env.settled) await env.settled();
  const result = await env.post("/api/draw", { kind });
  await rereadOf(env);
  if (result.ok) return { result, lines: [] };
  const written = list(result.written);
  return { result, lines: [...linesOf(result), ...(written.length ? [T.act.drawn(written.length)] : [])] };
}

// ---- confirming a corporate action

// What the confirm dialog asks: the cash received (an exr only) and the present share count of each lot of the code.
// `today`: GET /api/setup's today (a lot's day carries its year unless it is today's, ruling R25).
export function ackFields(action, book, today) {
  const lots = list(book && book.lots).filter((l) => l && l.code === action.code).map((l) => ({
    lot: l.lot,
    shares: l.shares,
    label: T.ack.lot(md(l.buy_date, today), sharesText(l.shares)),
  }));
  return { amount: action.kind === "exr", lots };
}

// inputs: {amount: text, lots: {lot: text}}. An empty field changes nothing. -> {events} in the order
// set_shares (each lot typed), dividend (when an amount is typed), ack; or {errors: {amount?, lots: {lot: phrase}}}.
export function ackEvents(action, fields, inputs, today) {
  const kindLabel = Object.hasOwn(T.actionKinds, action.kind) ? T.actionKinds[action.kind] : String(action.kind);
  const errors = {};
  const events = [];
  for (const l of fields.lots) {
    const text = inputs.lots ? inputs.lots[l.lot] : "";
    if (blank(text)) continue;
    const c = check.positiveWhole(text);
    if (c.error) (errors.lots ||= {})[l.lot] = c.error;
    else events.push(E.setShares({ lot: l.lot, shares: c.value, note: T.ack.sharesNote(kindLabel), today }));
  }
  if (fields.amount && !blank(inputs.amount)) {
    const c = check.positive(inputs.amount);
    if (c.error) errors.amount = c.error;
    else events.push(E.dividend({ code: action.code, amount: c.value, note: T.ack.dividendNote, today }));
  }
  if (Object.keys(errors).length) return { errors };
  events.push(E.ack({ action, today }));
  return { events };
}

// After the confirm dialog's events were sent (out: send()'s answer). Everything recorded: close. Else the lines to
// show (a refusal's as received; after an unknown answer, how many lines of this batch the re-read ledger holds;
// when the ledger could not be re-read, one line saying so and nothing claimed) and what to drop from the dialog so
// it is never sent twice: the cash once a dividend is recorded, each lot whose share count is recorded, and, when
// the ledger could not be re-read, the step whose answer is unknown.
export function ackAfter(events, out) {
  if (out.accepted.length === events.length) return { close: true, lines: [], dividend: false, lots: [] };
  const drop = [...out.accepted];
  if (!out.reread && out.failed && out.failed.outcome === "unknown") drop.push(out.failed.event);
  let lines;
  if (!out.reread) lines = [T.fill.unread];
  else if (out.failed.outcome === "refused") lines = out.failed.problems;
  else lines = [T.fill.reread(out.accepted.length)];
  return {
    close: false,
    lines,
    dividend: drop.some((e) => e.type === "dividend"),
    lots: drop.filter((e) => e.type === "set_shares").map((e) => e.lot),
  };
}
