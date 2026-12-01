// Builds every ledger event exactly as POST /api/event accepts it (section 7 of the local interface document).
// Pure. A builder copies the numbers it is given (no rounding, no coercion) and throws a TypeError naming the
// field when a required input is missing or of the wrong kind, so a page bug never becomes a half-built event.

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const SETTING_KEYS = ["trend_rule", "stock_share", "fee_rate", "fee_discount", "fee_min", "tax_stock", "tax_etf", "min_order", "whole_shares"];
const RECALC = new Set(["settings", "cash", "set_cash", "set_shares", "open", "other", "dividend", "idea", "idea_end", "void"]);

function fail(field, why) {
  throw new TypeError(`${field}: ${why}`);
}

function object(field, value) {
  if (value === null || typeof value !== "object") fail(field, "is required");
  return value;
}

function text(field, value) {
  if (typeof value !== "string") fail(field, "must be text");
  return value;
}

function name(field, value) {
  if (typeof value !== "string" || value === "") fail(field, "must be a non-empty text");
  return value;
}

function number(field, value) {
  if (typeof value !== "number" || !Number.isFinite(value)) fail(field, "must be a finite number");
  return value;
}

function numberOrNull(field, value) {
  return value === null ? null : number(field, value);
}

function list(field, value) {
  if (!Array.isArray(value)) fail(field, "must be a list");
  return value;
}

function day(field, value) {
  if (typeof value !== "string" || !DAY.test(value)) fail(field, "must be a date YYYY-MM-DD");
  return value;
}

// The date of an event made today: never later than the page's today.
function today_(value) {
  return day("today", value);
}

function notAfter(field, value, today) {
  day(field, value);
  if (value > today_(today)) fail(field, `${value} is after today (${today})`);
  return value;
}

function usedNames(events, key) {
  return new Set(list("events", events).map((e) => e[key]).filter((v) => typeof v === "string"));
}

function fresh(base, used) {
  let candidate = base;
  for (let n = 2; used.has(candidate); n += 1) candidate = `${base}-${n}`;
  return candidate;
}

// A name for a new lot: b-<date>-<code>, then -2, -3 ... when the ledger (voided lines included) has used it.
export function newLot(events, date, code) {
  return fresh(`b-${day("date", date)}-${name("code", code)}`, usedNames(events, "lot"));
}

// The name of a re-entered opening lot: open-<code> with the same rule.
export function newOpenLot(events, code) {
  return fresh(`open-${name("code", code)}`, usedNames(events, "lot"));
}

export function newIdeaId(events, date, code) {
  return fresh(`idea-${day("date", date)}-${name("code", code)}`, usedNames(events, "id"));
}

export function needsRecalc(type) {
  return RECALC.has(type);
}

// The events the server checks against the current list (its plan day, free places and per-stock amount): built from
// the list on screen, they wait until the page's own recalculation has ended before they are sent.
const ON_LIST = new Set(["pick", "unpick", "skip"]);

export function onList(type) {
  return ON_LIST.has(type);
}

function checkedFill(fill, today, withTax) {
  object("fill", fill);
  const out = {
    date: notAfter("fill.date", fill.date, today),
    shares: number("fill.shares", fill.shares),
    price: number("fill.price", fill.price),
    fee: number("fill.fee", fill.fee),
  };
  if (withTax) out.tax = number("fill.tax", fill.tax);
  return out;
}

function listRow(field, row, action) {
  object(field, row);
  name(`${field}.code`, row.code);
  if (row.action !== action) fail(`${field}.action`, `must be "${action}"`);
  return row;
}

// The "source" of a buy made from a row of the list.
function listSource(item, book, view) {
  if (item.id === "core") return { kind: "core", plan_date: name("view.plan_date", object("view", view).plan_date), idea: null };
  if (!["entry", "rebuy", "idea"].includes(item.reason)) fail("item.reason", "must be entry, rebuy or idea");
  const signalDate = day("item.signal_date", item.signal_date);
  const pick = list("book.picks", object("book", book).picks).find((p) => p.code === item.code && p.plan_date === signalDate);
  const idea = pick && typeof pick.idea === "string" ? pick.idea : null;
  if (item.reason === "idea" && idea === null) fail("book.picks", `has no pick of ${item.code} for ${signalDate}`);
  return { kind: item.reason, plan_date: signalDate, idea };
}

export function buy({ item, fill, book, events, view, today }) {
  listRow("item", item, "buy");
  const f = checkedFill(fill, today, false);
  const source = listSource(item, book, view);
  return { type: "buy", date: f.date, lot: newLot(events, f.date, item.code), code: item.code, shares: f.shares, price: f.price, fee: f.fee, source };
}

export function manualBuy({ code, fill, events, today }) {
  name("code", code);
  const f = checkedFill(fill, today, false);
  return {
    type: "buy", date: f.date, lot: newLot(events, f.date, code), code, shares: f.shares, price: f.price, fee: f.fee,
    source: { kind: "manual", plan_date: null, idea: null },
  };
}

export function sell({ item, fill, view, today }) {
  listRow("item", item, "sell");
  const f = checkedFill(fill, today, true);
  return { type: "sell", date: f.date, code: item.code, shares: f.shares, price: f.price, fee: f.fee, tax: f.tax, plan_date: day("view.plan_date", object("view", view).plan_date) };
}

export function manualSell({ code, fill, today }) {
  name("code", code);
  const f = checkedFill(fill, today, true);
  return { type: "sell", date: f.date, code, shares: f.shares, price: f.price, fee: f.fee, tax: f.tax, plan_date: null };
}

function slotAmount(view) {
  object("view", view);
  return number("view.slots.amount", object("view.slots", view.slots).amount);
}

export function pick({ candidate, view, today }) {
  object("candidate", candidate);
  if (candidate.kind !== "entry" && candidate.kind !== "rebuy") fail("candidate.kind", "must be entry or rebuy");
  return {
    type: "pick", date: today_(today), code: name("candidate.code", candidate.code), plan_date: day("view.plan_date", object("view", view).plan_date),
    kind: candidate.kind, amount: slotAmount(view), by: "user", idea: null,
  };
}

export function pickIdea({ idea, view, today }) {
  object("idea", idea);
  return {
    type: "pick", date: today_(today), code: name("idea.code", idea.code), plan_date: day("view.plan_date", object("view", view).plan_date),
    kind: "idea", amount: slotAmount(view), by: "user", idea: name("idea.id", idea.id),
  };
}

// planDate is the list day of the pick itself: view.plan_date for a candidate, item.signal_date for a waiting buy,
// pick.plan_date for a pick of the book.
export function unpick({ code, planDate, today }) {
  return { type: "unpick", date: today_(today), code: name("code", code), plan_date: day("planDate", planDate) };
}

export function skip({ item, view, today }) {
  listRow("item", item, "sell");
  return { type: "skip", date: today_(today), code: item.code, plan_date: day("view.plan_date", object("view", view).plan_date) };
}

export function manage({ code, mode, today }) {
  if (mode !== "self" && mode !== "rules") fail("mode", 'must be "self" or "rules"');
  return { type: "manage", date: today_(today), code: name("code", code), mode };
}

export function ack({ action, today }) {
  object("action", action);
  return {
    type: "ack", date: today_(today), what: "action", code: name("action.code", action.code),
    on: day("action.date", action.date), kind: name("action.kind", action.kind),
  };
}

export function dividend({ code, amount, note, today }) {
  return { type: "dividend", date: today_(today), code: name("code", code), amount: number("amount", amount), note: text("note", note) };
}

export function setShares({ lot, shares, note, today }) {
  return { type: "set_shares", date: today_(today), lot: name("lot", lot), shares: number("shares", shares), note: text("note", note) };
}

export function cash({ amount, note, date, today }) {
  return { type: "cash", date: notAfter("date", date, today), amount: number("amount", amount), note: text("note", note) };
}

export function setCash({ cash: value, note, date, today }) {
  return { type: "set_cash", date: notAfter("date", date, today), cash: number("cash", value), note: text("note", note) };
}

export function other({ key, name: label, shares, value, date, today }) {
  return {
    type: "other", date: notAfter("date", date, today), key: name("key", key), name: text("name", label),
    shares: numberOrNull("shares", shares), value: numberOrNull("value", value),
  };
}

export function settings({ changes, today }) {
  object("changes", changes);
  const given = Object.keys(changes);
  if (given.length === 0) fail("changes", "needs at least one setting");
  for (const key of given) if (!SETTING_KEYS.includes(key)) fail(`changes.${key}`, "is not a setting");
  return { type: "settings", date: today_(today), ...changes };
}

// date: the day the idea was had (the registration form's own field), today when not given; never after today.
export function idea({ code, source, reason, wrongIf, date: typed, events, today }) {
  const date = typed === undefined ? today_(today) : notAfter("date", typed, today);
  return {
    type: "idea", date, id: newIdeaId(events, date, code), code: name("code", code), source: text("source", source),
    reason: text("reason", reason), wrong_if: text("wrongIf", wrongIf),
  };
}

export function ideaEnd({ id, today }) {
  return { type: "idea_end", date: today_(today), id: name("id", id) };
}

export function voidEvent({ seq, today }) {
  if (!Number.isInteger(seq) || seq < 1) fail("seq", "must be a line number");
  return { type: "void", date: today_(today), target: seq };
}

export function open({ code, shares, cost, buyDate, date, events, today }) {
  notAfter("date", date, today);
  if (buyDate !== null && day("buyDate", buyDate) > date) fail("buyDate", `${buyDate} is after the date ${date}`);
  return {
    type: "open", date, lot: newOpenLot(events, code), code, shares: number("shares", shares),
    cost: number("cost", cost), buy_date: buyDate,
  };
}
