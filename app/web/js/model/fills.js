// Recording fills: which rows the dialog offers, reading what the user typed into a row, sending the rows in the
// list's order, and what the dialog shows after a batch. Pure: no DOM, no clock.
//
//   rows(data, ctx, only?) -> [{id, item, verb, name, named, code, side, planDate, after, fields: {date, shares, price, fee, tax?}}]
//     one per open buy or sell row of view.items, in the list's order; with `only` (a row's id: recording one trade
//     from its own row) that row alone, or none when the list no longer has it. `after` is the row's own first day (ruling
//     R34): a fill is dated later than it. A stock's row came onto the lists on its signal_date (a buy: the list day
//     it was ticked; a sale: the day it first broke its line), so after is that day (null when it is missing); the
//     0050 row has none. Shares are the list's; the date is the server's today when that is after the list's day, or
//     when today is the list's day and the row was carried from before it (after < today), and empty otherwise; price,
//     fee and tax are empty: an estimate is not a fill. A buy has no tax.
//   read(inputs, row, ctx, must?) -> null | {fill} | {errors: {field: phrase}}
//     null when price, fee and tax are all empty (the row is not sent), unless `must` (a form of that one row: an
//     empty form has nothing to record, so its empty fields are its errors). A touched row needs every field: an empty
//     fee or tax is an error (0 must be typed), never an assumed 0. The date is not later than today and later
//     than the row's `after`.
//   submit(rows, inputs, env) -> {posted, failed, errors, sent, data, reread, lines}
//     env: {data, ctx, post, reload, freshToday?, must?}. must: every row given is read as touched (see read).
//     freshToday() -> route.todayOf's answer: the server's today read
//     again before anything is checked (a dialog left open across midnight checks against the new day; ctx.today
//     takes it); when it cannot be read nothing is sent and its lines are the result's `lines`.
//     Any row with errors: nothing is sent. Else the touched rows are posted one at a time in the list's order,
//     stopping at the first answer that is not ok; once anything was posted the page is re-read (always).
//     failed: null | {id, problems, outcome: "refused" | "unknown", found}.
//   after(rows, inputs, result, ctx, only?) -> {close, lines, errors, rows, inputs}: what the dialog shows next
//     (with `only`, the rows rebuilt from the re-read view are that row alone, as in rows()).
import { T } from "../text.js";
import * as E from "./events.js";
import { check, blank, send, readable } from "./actions.js";

function list(value) {
  return Array.isArray(value) ? value : [];
}

function labelOf(row) {
  return row.named ? `${row.name} ${row.code}` : row.name;
}

// The row's own first day (ruling R34): null for the 0050 row (any reason) and when the list gives none.
function afterOf(item) {
  return item.id !== "core" && typeof item.signal_date === "string" ? item.signal_date : null;
}

function rowOf(item, today, planDate) {
  const side = item.action;
  const named = typeof item.name === "string" && item.name !== "";
  const after = afterOf(item);
  const dated = typeof today === "string" && typeof planDate === "string"
    && (today > planDate || (today === planDate && after !== null && after < today));
  const offered = dated ? today : "";
  const fields = { date: offered, shares: Number.isFinite(item.shares) ? String(item.shares) : "", price: "", fee: "" };
  if (side === "sell") fields.tax = "";
  return {
    id: String(item.id),
    item,
    verb: T.today.verb[side],
    name: named ? item.name : String(item.code),
    named,
    code: String(item.code),
    side,
    planDate,
    after,
    fields,
  };
}

export function rows(data, ctx, only) {
  const view = data && data["/api/view"];
  if (!view || typeof view !== "object") return [];
  return list(view.items)
    .filter((i) => i && typeof i === "object" && (i.action === "buy" || i.action === "sell"))
    .filter((i) => only === undefined || only === null || String(i.id) === only)
    .map((i) => rowOf(i, ctx.today, typeof view.plan_date === "string" ? view.plan_date : null));
}

const MONEY = ["price", "fee", "tax"];

export function read(inputs, row, ctx, must = false) {
  const typed = inputs || {};
  const keys = MONEY.filter((k) => k in row.fields);
  if (!must && keys.every((k) => blank(typed[k]))) return null;
  const checks = {
    date: check.date(typed.date, ctx.today, row.after),
    shares: check.positiveWhole(typed.shares),
    price: check.positive(typed.price),
    fee: check.nonNegativeWhole(typed.fee),
  };
  if ("tax" in row.fields) checks.tax = check.nonNegativeWhole(typed.tax);
  const errors = {};
  const fill = {};
  for (const [k, c] of Object.entries(checks)) {
    if (c.error) errors[k] = c.error;
    else fill[k] = c.value;
  }
  return Object.keys(errors).length ? { errors } : { fill };
}

function eventOf(row, fill, data, ctx) {
  const view = data["/api/view"];
  if (row.side === "sell") return E.sell({ item: row.item, fill, view, today: ctx.today });
  return E.buy({ item: row.item, fill, book: data["/api/book"], events: list(data["/api/events"]), view, today: ctx.today });
}

export async function submit(rows, inputs, env) {
  if (env.freshToday) {
    const t = await env.freshToday();
    if (t.today === null) return { posted: 0, failed: null, errors: null, sent: [], data: null, reread: false, lines: t.lines };
    env.ctx.today = t.today;
  }
  const errors = {};
  const sends = [];
  for (const row of rows) {
    const r = read(inputs[row.id], row, env.ctx, env.must === true);
    if (r === null) continue;
    if (r.errors) errors[row.id] = r.errors;
    else sends.push({ id: row.id, fill: r.fill });
  }
  if (Object.keys(errors).length) return { posted: 0, failed: null, errors, sent: [], data: null, reread: false };
  if (sends.length === 0) return { posted: 0, failed: null, errors: null, sent: [], data: null, reread: false };
  // every event is built before the first post, so a row that cannot be built stops the batch before anything is sent
  const built = sends.map((s) => ({ id: s.id, event: eventOf(rows.find((r) => r.id === s.id), s.fill, env.data, env.ctx) }));
  const out = await send(built.map((b) => b.event), env);
  const posted = out.failed ? out.failed.index : built.length;
  const failed = out.failed
    ? { id: built[out.failed.index].id, problems: out.failed.problems, outcome: out.failed.outcome, found: out.failed.found }
    : null;
  return {
    posted,
    failed,
    errors: null,
    sent: built.map((b, i) => ({ ...b, recorded: i < posted || (failed !== null && i === posted && failed.found) })),
    data: out.data,
    reread: out.reread && readable(out.data, "/api/view"),
  };
}

// After a batch. Everything sent accepted and re-read: close. A refusal: the server's lines with the stock they
// belong to. An unknown answer: one line with what the re-read ledger now holds of this batch. The rows are rebuilt
// from the re-read view (a recorded row that is done leaves the list); what was typed is kept only in rows that were
// not recorded, so a recorded part sale still listed starts again from the list's numbers and is never sent twice.
// When the re-read could not read the ledger and the view (or threw), one line says so and nothing is claimed; every
// row that was sent, the unknown one included, is cleared, so nothing can be sent again without being typed again.
export function after(rows_, inputs, result, ctx, only) {
  if (result.lines) return { close: false, lines: result.lines, errors: null, rows: rows_, inputs };
  if (result.errors) return { close: false, lines: [], errors: result.errors, rows: rows_, inputs };
  if (result.sent.length === 0) return { close: true, lines: [], errors: null, rows: rows_, inputs };
  if (!result.failed && result.reread) return { close: true, lines: [], errors: null, rows: rows_, inputs };
  const recordedIds = new Set(result.sent.filter((s) => s.recorded).map((s) => s.id));
  const cleared = new Set(recordedIds);
  if (!result.reread && result.failed && result.failed.outcome === "unknown") cleared.add(result.failed.id);
  const nextRows = result.reread ? rows(result.data, ctx, only) : rows_;
  const nextInputs = {};
  for (const r of nextRows) nextInputs[r.id] = !cleared.has(r.id) && inputs[r.id] ? { ...inputs[r.id] } : { ...r.fields };
  const failedLines = result.failed
    ? result.failed.problems.map((p) => T.fill.problemOn(labelOf(rows_.find((r) => r.id === result.failed.id)), p))
    : [];
  const refused = result.failed && result.failed.outcome === "refused" ? failedLines : [];
  let lines;
  if (!result.reread) lines = [...refused, T.fill.unread];
  else if (refused.length) lines = refused;
  // an unknown answer the re-read shows was not written: the server's own line of that step follows
  else lines = [T.fill.reread(recordedIds.size), ...(result.failed && !result.failed.found ? failedLines : [])];
  return { close: false, lines, errors: null, rows: nextRows, inputs: nextInputs };
}
