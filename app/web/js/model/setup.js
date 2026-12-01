// First-time setup (docs/本機介面.md section 7 step 2): download the data, show the list day, take the user's
// starting account, POST /api/setup once, then make the first list without downloading. Pure: no DOM, no clock; the
// server comes in through `env` ({runAndWait, load, post}).
//
// The flow is a state machine: step(state, event) -> state, and run(state, env) -> the event that state's one effect
// produces (null for a state that waits for the user):
//   downloading --downloaded--> ready | nodata | done (set up meanwhile) | stopped (403)
//   nodata --retry--> downloading
//   ready | refused --submit--> submitting --answered--> listing | refused (4xx: nothing written) | unknown
//   unknown checking --reread--> unknown written (the ledger has lines: 繼續 only) | ready (nothing written) |
//     unknown unread (the ledger could not be read: 再讀一次 only)
//   unknown written --continue--> listing; unknown unread --reread-again--> unknown checking
//   listing --listed--> done
// POST /api/setup is sent only from `submitting`, which only ready and refused reach: once an answer is unknown the
// setup is never posted again (a second post would be refused anyway; what was written is read back instead).
//
//   payload(form, listDay) -> {payload, rows: {holdings: [form row], others: [form row]}} | {errors: {key: phrase}}
//     form: {share, trend, holdings: [{code, shares, cost, buy_date}], cash, others: [{key, name, shares, value}]}, all
//     text as typed (share: a share's value as text, trend: "on" | "off", "" when not chosen). An entirely empty row is
//     dropped; `rows` maps each sent row back to the form's row. Error keys: "share", "trend", "cash",
//     "holdings[i].<field>", "others[i].<field>" (i: the form's row).
//   parsePlace(line) -> {section, index, field, message} | null; refusal(lines, rows) -> {errors, lines}: a server
//     problem whose place is a field of the form marks that field with the rest of the line (as received); the others
//     are listed as received.
import { T } from "../text.js";
import { money, shares as sharesText, price, pct, md, dayTitle, parseCode } from "../format.js";
import { check, blank, linesOf } from "./actions.js";
import { shareRows, trendRows } from "./settings.js";

const U = T.setup;
const S = T.settings;

export const PATHS = ["/api/setup", "/api/status", "/api/rules", "/api/book"];
const REREAD = ["/api/setup", "/api/events"];
const HOLDING = ["code", "shares", "cost", "buy_date"];
const OTHER = ["key", "name", "shares", "value"];

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function list(value) {
  return Array.isArray(value) ? value : [];
}

function lines(value) {
  return list(value).filter((l) => typeof l === "string");
}

// ---- the form

export function blankHolding() {
  return { code: "", shares: "", cost: "", buy_date: "" };
}

export function blankOther() {
  return { key: "", name: "", shares: "", value: "" };
}

export function emptyForm() {
  return { share: "", trend: "", holdings: [blankHolding()], cash: "", others: [] };
}

function empty(row, fields) {
  return fields.every((f) => blank(row && row[f]));
}

function codeCheck(text) {
  if (blank(text)) return { error: T.check.code };
  const code = parseCode(text);
  return code === null ? { error: T.check.codeForm } : { value: code };
}

// A purchase day: optional; a real day not later than the list day (typed full width it is the same day).
function buyDateCheck(text, listDay) {
  if (blank(text)) return { value: null };
  const c = check.date(text, listDay);
  return c.error === T.check.future ? { error: T.check.afterTakeover } : c;
}

function optionalNumber(text) {
  return blank(text) ? { value: null } : check.nonNegative(text);
}

function shareChoice(text) {
  const n = blank(text) ? NaN : Number(text);
  return Number.isFinite(n) && n >= 0 && n <= 1 ? { value: n } : { error: U.choose };
}

function trendChoice(text) {
  return text === "on" ? { value: true } : text === "off" ? { value: false } : { error: U.choose };
}

export function payload(form, listDay) {
  const errors = {};
  const take = (key, c) => {
    if (c.error) errors[key] = c.error;
    return c.value;
  };
  const stockShare = take("share", shareChoice(form.share));
  const trendRule = take("trend", trendChoice(form.trend));
  const cash = take("cash", check.nonNegative(form.cash));
  const holdings = [];
  const rows = { holdings: [], others: [] };
  list(form.holdings).forEach((r, i) => {
    if (empty(r, HOLDING)) return;
    const at = (f) => `holdings[${i}].${f}`;
    const row = {
      code: take(at("code"), codeCheck(r.code)),
      shares: take(at("shares"), check.positiveWhole(r.shares)),
      cost: take(at("cost"), check.positive(r.cost)),
      buy_date: take(at("buy_date"), buyDateCheck(r.buy_date, listDay)),
    };
    holdings.push(row);
    rows.holdings.push(i);
  });
  const others = [];
  list(form.others).forEach((r, i) => {
    if (empty(r, OTHER)) return;
    const at = (f) => `others[${i}].${f}`;
    const key = typeof r.key === "string" ? r.key.trim() : "";
    if (key === "") errors[at("key")] = T.check.code;
    const s = take(at("shares"), optionalNumber(r.shares));
    const v = take(at("value"), optionalNumber(r.value));
    if (s === null && v === null && !errors[at("shares")] && !errors[at("value")]) errors[at("value")] = T.check.otherValue;
    others.push({ key, name: blank(r.name) ? "" : r.name.trim(), shares: s, value: v });
    rows.others.push(i);
  });
  if (Object.keys(errors).length) return { errors };
  return { payload: { settings: { stock_share: stockShare, trend_rule: trendRule }, cash, holdings, others }, rows };
}

// ---- a refusal

const PLACE = /^(?:(settings)\.(\w+)|(cash)|(holdings|others)\[(\d+)\](?:\.(\w+))?): ([\s\S]*)$/;

export function parsePlace(line) {
  const m = typeof line === "string" ? PLACE.exec(line) : null;
  if (!m) return null;
  if (m[1]) return { section: "settings", index: null, field: m[2], message: m[7] };
  if (m[3]) return { section: "cash", index: null, field: null, message: m[7] };
  return { section: m[4], index: Number(m[5]), field: m[6] === undefined ? null : m[6], message: m[7] };
}

// The form's key for a server place, or null when the form has no such field.
function keyOf(place, rows) {
  if (place.section === "cash") return "cash";
  if (place.section === "settings") return { stock_share: "share", trend_rule: "trend" }[place.field] || null;
  const fields = place.section === "holdings" ? HOLDING : OTHER;
  const formRow = list(rows && rows[place.section])[place.index];
  if (formRow === undefined || !fields.includes(place.field)) return null;
  return `${place.section}[${formRow}].${place.field}`;
}

export function refusal(problems, rows) {
  const errors = {};
  const rest = [];
  for (const line of lines(problems)) {
    const place = parsePlace(line);
    const key = place ? keyOf(place, rows) : null;
    if (key === null) rest.push(line);
    else errors[key] = errors[key] ? `${errors[key]}; ${place.message}` : place.message;
  }
  return { errors, lines: rest };
}

// ---- the confirmation

function otherLine(o) {
  const label = o.name ? `${o.key} ${o.name}` : o.key;
  if (o.shares !== null && o.value !== null) return U.otherBoth(label, sharesText(o.shares), money(o.value));
  return o.shares !== null ? U.otherShares(label, sharesText(o.shares)) : U.otherValue(label, money(o.value));
}

// What will be written, as data: [[label, value]] ("" label: a line of its own). Holdings and other assets are
// counted in rows written (two lots of one code are two).
export function confirmLines(p, listDay, today) {
  return [
    [U.listDay, md(listDay, today)],
    [S.section.shares, pct(p.settings.stock_share)],
    [S.section.trend, p.settings.trend_rule ? S.trendWord.on : S.trendWord.off],
    [U.section.holdings, U.rows(p.holdings.length)],
    ...p.holdings.map((x) => ["", U.holding(x.code, sharesText(x.shares), price(x.cost), x.buy_date ? U.bought(md(x.buy_date, today)) : "")]),
    [U.section.cash, S.yuan(money(p.cash))],
    ...(p.others.length ? [[U.section.others, U.rows(p.others.length)], ...p.others.map((o) => ["", otherLine(o)])] : []),
  ];
}

// ---- the view model of the form

// ctx: {today, trend}: trend is the form's choice ("on", "off" or ""); until one is made the share figures are those
// of the book's own trend setting, and the table's head names which.
export function build(data, ctx) {
  const setup = obj(data["/api/setup"]);
  const listDay = setup && typeof setup.list_day === "string" ? setup.list_day : null;
  const rules = obj(data["/api/rules"]);
  const book = obj(data["/api/book"]);
  const bookTrend = Boolean(book && obj(book.settings) && book.settings.trend_rule === true);
  const trend = ctx.trend === "on" ? true : ctx.trend === "off" ? false : bookTrend;
  return {
    basis: U.basis(dayTitle(listDay)),
    listDay: listDay || "",
    shares: shareRows(rules, trend, null),
    trend: trendRows(rules, null),
    // beside the trend choice, as beside the Settings page's switch
  };
}

// ---- the state machine

function statusLines(loaded) {
  return lines(obj(loaded["/api/status"]) && loaded["/api/status"].problems);
}

function downloaded(event) {
  const run_ = event.run;
  const l = event.loaded || { problems: {} };
  if (run_.unauthorised || l.unauthorised) return { name: "stopped" };
  if (!run_.ok) return { name: "nodata", lines: linesOf(run_) };
  if (l.offline) return { name: "nodata", lines: [T.offline] };
  const setup = obj(l["/api/setup"]);
  if (!setup) return { name: "nodata", lines: lines(l.problems && l.problems["/api/setup"]) };
  if (setup.needed === false) return { name: "done", result: null };
  if (typeof setup.list_day !== "string") {
    const found = statusLines(l);
    return { name: "nodata", lines: found.length ? found : [U.noData] };
  }
  return { name: "ready", data: l, lines: statusLines(l) };
}

function answered(state, result) {
  if (result.unauthorised) return { name: "stopped" };
  if (result.ok) return { name: "listing" };
  const problems = linesOf(result);
  if (result.status >= 400 && result.status < 500) return { name: "refused", data: state.data, problems, rows: state.rows };
  return { name: "unknown", outcome: "checking", data: state.data, problems, rows: state.rows };
}

function reread(state, l) {
  if (l.unauthorised) return { name: "stopped" };
  const setup = obj(l["/api/setup"]);
  const events = l["/api/events"];
  if (setup && Array.isArray(events)) {
    if (setup.needed === false) return { name: "unknown", outcome: "written", count: events.length };
    if (setup.needed === true && events.length === 0) return { name: "ready", data: state.data, lines: state.problems };
  }
  return { ...state, outcome: "unread" };
}

export function canSubmit(state) {
  return state.name === "ready" || state.name === "refused";
}

export function step(state, event) {
  const s = state.name;
  const t = event.type;
  if (s === "downloading" && t === "downloaded") return downloaded(event);
  if (s === "nodata" && t === "retry") return { name: "downloading" };
  if (canSubmit(state) && t === "submit") return { name: "submitting", data: state.data, payload: event.payload, rows: event.rows };
  if (s === "submitting" && t === "answered") return answered(state, event.result);
  if (s === "unknown" && state.outcome === "checking" && t === "reread") return reread(state, event.loaded);
  if (s === "unknown" && state.outcome === "unread" && t === "reread-again") return { ...state, outcome: "checking" };
  if (s === "unknown" && state.outcome === "written" && t === "continue") return { name: "listing" };
  if (s === "listing" && t === "listed") return { name: "done", result: event.result };
  return state;
}

export async function run(state, env) {
  if (state.name === "downloading") {
    const r = await env.runAndWait(true);
    if (!r.ok) return { type: "downloaded", run: r };
    return { type: "downloaded", run: r, loaded: await env.load(PATHS) };
  }
  if (state.name === "submitting") return { type: "answered", result: await env.post("/api/setup", state.payload) };
  if (state.name === "unknown" && state.outcome === "checking") return { type: "reread", loaded: await env.load(REREAD) };
  if (state.name === "listing") return { type: "listed", result: await env.runAndWait(false) };
  return null;
}
