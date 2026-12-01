// The Settings page: the rules with their back-test figures, the fees, the minimum order and the last update. Pure:
// no DOM, no clock. Every figure is the engine's (GET /api/rules, the book's settings, the last run's status), only
// formatted: no row is ranked, compared or preferred, nothing is computed from two figures. main.passed is never read.
// The caveats, each rule's level and the differences from the back-test are on the Help page (model/help.js).
//
//   build(data, ctx: {today}) -> {
//     rulesMissing, shares: Shares, trend: {rows: [TrendRow], level}, combos: {rows: [Combo], core, thresholds},
//     version: [[label, value]],
//     fees: [Fee], minOrder: Fee, update: [[label, value]], data (what was read: the dialogs send from it) }
//   Shares: {under, rows: [ShareRow], core: {share, cagr, mdd}}       (shareRows; the setup page uses it too)
//   ShareRow: {value, share, cagr, cagrRange, mdd, mddRange, explored, current, marks}
//     the figures of the trend state given; an explored share carries its 10th–90th percentile ranges (the drawdown's
//     mdd_low, the deeper one, first); a share with no entry in the data has dashes
//   TrendRow: {on, label, cagr, mdd, switches, current}                (trendRows; the setup page uses it too)
//   Combo: {share, trend, cagr, mdd, ddRatio, beats, main, marks}
//   Fee: {key, label, value}
//   shareForm(value, ctx) | trendForm(on, ctx) | feeForm(key, data, ctx) -> Form (pages/holdings-dialogs.js formDialog):
//     one settings event carrying only its own key.
import { T } from "../text.js";
import { DASH, money, price, pct, md } from "../format.js";
import * as E from "./events.js";
import { check } from "./actions.js";

// the ledger is read so that an unknown answer to a change is settled from it (actions.send)
export const endpoints = ["/api/rules", "/api/book", "/api/status", "/api/events"];

const S = T.settings;
// the six shares the design names: 0, 20 and 40% registered, 60, 80 and 100% explored afterwards
export const SHARES = [0, 0.2, 0.4, 0.6, 0.8, 1];
const MARKETS = ["twse", "tpex"];
const PERCENT_FEES = new Set(["fee_rate", "tax_stock", "tax_etf"]);
const FEES = ["fee_rate", "fee_discount", "fee_min", "tax_stock", "tax_etf"];

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function isNumber(n) {
  return typeof n === "number" && Number.isFinite(n);
}

function text(value) {
  return typeof value === "string" && value !== "" ? value : DASH;
}

// A rate as a percentage with as many decimals as it needs to be exact, at most six, never rounded further:
// 0.001425 -> "0.1425%", 0.003 -> "0.3%", 0.00001425 -> "0.001425%".
function percentText(x) {
  const p = Number((x * 100).toPrecision(12));
  for (let d = 0; d < 6; d++) if (Number(p.toFixed(d)) === p) return p.toFixed(d);
  return p.toFixed(6);
}

export function rate(x) {
  return isNumber(x) ? `${percentText(x)}%` : DASH;
}

function range(low, high) {
  return isNumber(low) && isNumber(high) ? S.range(pct(low, 1), pct(high, 1)) : "";
}

function trendWord(on) {
  return on ? S.trendWord.on : S.trendWord.off;
}

// ---- the rules

function entries(rules) {
  return [...list(rules && rules.combos), ...list(rules && rules.explored)].filter(obj);
}

function coreRow(rules) {
  const core = obj(rules && rules.core) || {};
  return { share: "0050", cagr: pct(core.cagr, 1), mdd: pct(core.mdd, 1) };
}

// rules: GET /api/rules or null; trend: the trend state whose figures are shown; current: the share in force or null.
export function shareRows(rules, trend, current) {
  const all = entries(rules);
  const values = new Set(SHARES);
  for (const e of all) if (isNumber(e.share)) values.add(e.share);
  if (isNumber(current)) values.add(current);
  const rows = [...values].sort((a, b) => a - b).map((value) => {
    const e = all.find((x) => x.share === value && x.trend === trend) || {};
    const explored = e.kind === "explored";
    const isCurrent = value === current;
    return {
      value,
      share: pct(value),
      cagr: pct(e.cagr, 1),
      cagrRange: explored ? range(e.cagr_low, e.cagr_high) : "",
      mdd: pct(e.mdd, 1),
      // mdd_low is the 10th percentile: the deeper drawdown, written first (docs/本機介面.md section 8.2)
      mddRange: explored ? range(e.mdd_low, e.mdd_high) : "",
      explored,
      current: isCurrent,
      marks: [explored && S.explored, isCurrent && S.current].filter(Boolean),
    };
  });
  return { under: S.under(trendWord(trend)), rows, core: coreRow(rules) };
}

export function trendRows(rules, current) {
  const trend = obj(rules && rules.trend) || {};
  return [true, false].map((on) => {
    const t = obj(trend[on ? "on" : "off"]) || {};
    return {
      on,
      label: trendWord(on),
      cagr: pct(t.cagr, 1),
      mdd: pct(t.mdd, 1),
      switches: isNumber(t.switches) ? money(t.switches) : DASH,
      current: current === on,
    };
  });
}

function reached(value) {
  return value === true ? S.reached.yes : value === false ? S.reached.no : DASH;
}

function combosOf(rules) {
  const main = obj(rules && rules.main);
  const rows = list(rules && rules.combos).filter(obj).map((c) => {
    const isMain = Boolean(main) && c.share === main.share && c.trend === main.trend;
    return {
      share: pct(c.share),
      trend: typeof c.trend === "boolean" ? trendWord(c.trend) : DASH,
      cagr: pct(c.cagr, 1),
      mdd: pct(c.mdd, 1),
      ddRatio: pct(c.dd_ratio, 1),
      beats: c.beats === true ? T.holdings.fact.yes : c.beats === false ? T.holdings.fact.no : DASH,
      main: isMain,
      marks: isMain ? [S.main] : [],
    };
  });
  const thresholds = main
    ? [S.threshold(S.thresholdName.return, reached(main.return_ok)), S.threshold(S.thresholdName.drawdown, reached(main.drawdown_ok))]
    : [];
  return { rows, core: coreRow(rules), thresholds };
}

// ---- fees

function feeValue(key, value) {
  if (!isNumber(value)) return DASH;
  if (PERCENT_FEES.has(key)) return rate(value);
  if (key === "fee_min" || key === "min_order") return S.yuan(money(value));
  return price(value);
}

// What the dialog's field starts with: the value in the unit the user types (a rate in percent).
function feeInput(key, value) {
  if (!isNumber(value)) return "";
  if (PERCENT_FEES.has(key)) return rate(value).replace("%", "");
  return String(value);
}

function feeOf(key, book) {
  const s = obj(book && book.settings) || {};
  return { key, label: S.fee[key], value: feeValue(key, s[key]) };
}

// ---- the last update

function updateOf(status, today) {
  const s = obj(status);
  const ran = s && typeof s.ran_at === "string" ? /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(s.ran_at) : null;
  const update = obj(s && s.update);
  const through = obj(s && s.data_through) || {};
  const result = (m) => (update && update[m] === "ok" ? S.result.ok : update && update[m] === "failed" ? S.result.failed : DASH);
  return [
    [S.ranAt, ran ? `${md(ran[1], today)} ${ran[2]}` : DASH],
    ...MARKETS.map((m) => [S.marketUpdate(T.market[m]), result(m)]),
    ...MARKETS.map((m) => [S.through(T.market[m]), md(through[m], today)]),
  ];
}

export function build(data, ctx) {
  const rules = obj(data["/api/rules"]);
  const book = obj(data["/api/book"]);
  const s = obj(book && book.settings);
  const today = ctx ? ctx.today : undefined;
  const trendOn = s ? s.trend_rule === true : false;
  return {
    rulesMissing: rules === null,
    shares: shareRows(rules, trendOn, s && isNumber(s.stock_share) ? s.stock_share : null),
    trend: {
      rows: trendRows(rules, s && typeof s.trend_rule === "boolean" ? s.trend_rule : null),
      level: text(obj(rules && rules.levels) && rules.levels.trend),
    },
    combos: combosOf(rules),
    version: [[S.versionLabel, text(rules && rules.rules_version)], [S.decidedOn, md(rules && rules.decided_on, today)]],
    fees: FEES.map((k) => feeOf(k, book)),
    minOrder: feeOf("min_order", book),
    update: updateOf(data["/api/status"], today),
    data,
  };
}

// ---- the forms

function form(spec) {
  const f = { facts: [], takeover: null, plainLines: true, initial: {}, fieldsFor: () => [], ...spec };
  f.fields = f.fieldsFor(f.initial);
  return f;
}

function settingsEvent(changes, ctx) {
  return E.settings({ changes, today: ctx.today });
}

// Changing the share or the trend rule: a confirmation that it applies from the next list on.
export function shareForm(value, ctx) {
  return form({
    id: "share",
    title: S.shareTitle(pct(value)),
    submit: S.change,
    facts: [["", T.settingsConfirm]],
    build: () => ({ events: [settingsEvent({ stock_share: value }, ctx)] }),
  });
}

export function trendForm(on, ctx) {
  return form({
    id: "trend",
    title: S.trendTitle(trendWord(on)),
    submit: S.change,
    facts: [["", T.settingsConfirm]],
    build: () => ({ events: [settingsEvent({ trend_rule: on }, ctx)] }),
  });
}

// A rate typed in percent -> the fraction the ledger keeps (0.1425 -> 0.001425), to 12 significant digits so the
// division leaves no trailing float noise.
function fromPercent(n) {
  return Number((n / 100).toPrecision(12));
}

// One fee (or the minimum order): one field in the unit the user types. The ledger takes any number >= 0 (the server
// stays the judge); the discount must be above 0 and at most 1 (ruling R27: 6 for 六折 would multiply every fee).
// What was typed unchanged (the prefill, which is exact) sends nothing.
//   build(values) -> {events} | {errors}
//   step(values, reviewed) -> {kind: "errors", errors} | {kind: "close"} | {kind: "review", line, key, submit}
//     | {kind: "send", events}: the dialog's two steps (ruling R27). The first press shows the value before and after
//     as data and the submit becomes 確認修改; a second press with the same text (`reviewed` is that key) records;
//     anything typed in between starts again from the first step.
export function feeForm(key, data, ctx) {
  const book = obj(data && data["/api/book"]);
  const current = obj(book && book.settings) ? book.settings[key] : null;
  const initial = { value: feeInput(key, current) };
  const typedOf = (values) => (typeof values.value === "string" ? values.value.trim() : "");
  function build(values) {
    const c = check.nonNegative(values.value);
    if (c.error) return { errors: { value: c.error } };
    if (key === "fee_discount" && !(c.value > 0 && c.value <= 1)) return { errors: { value: T.check.discount } };
    const value = PERCENT_FEES.has(key) ? fromPercent(c.value) : c.value;
    if (typedOf(values) === initial.value || value === current) return { events: [], value };
    return { events: [settingsEvent({ [key]: value }, ctx)], value };
  }
  return form({
    id: key,
    title: S.fee[key],
    submit: S.edit,
    plainLines: false,
    initial,
    fieldsFor: () => [{ name: "value", label: S.feeField[key], kind: "text", inputmode: "decimal" }],
    build: (values) => {
      const b = build(values);
      return b.errors ? { errors: b.errors } : { events: b.events };
    },
    step(values, reviewed) {
      const b = build(values);
      if (b.errors) return { kind: "errors", errors: b.errors };
      if (b.events.length === 0) return { kind: "close" };
      const typed = typedOf(values);
      if (reviewed === typed) return { kind: "send", events: b.events };
      return { kind: "review", line: S.feeChange(S.fee[key], feeValue(key, current), feeValue(key, b.value)), key: typed, submit: S.confirmEdit };
    },
  });
}
