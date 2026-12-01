// The reconciliation tools of the Holdings page, each one description of a form: what it shows, the fields it asks
// for, and the events it builds from what was typed. Pure: no DOM, no clock. Every number and date is read with the
// shared checks (model/actions.js), every stock code with format.parseCode; every event is made by model/events.js;
// sending is actions.send.
//
//   setCash(data, ctx) | cash(data, ctx) | other(data, ctx) | trade(data, ctx) | setShares(data, ctx, lot, label)
//   | voidLine(data, ctx, seq, label) | takeover(data, ctx) -> Form      (label: the stock as the title names it)
//   Form: {id, title, submit, facts: [[label, value]], factsFor?(values) -> facts (facts that follow what is typed:
//          the dialog redraws them as the fields change), takeover: day | null, initial: values,
//          fieldsFor(values) -> [Field], fields (the fields of `initial`), build(values) -> {events} | {errors},
//          verify?(events, data) -> [line]}
//   Field: {name, label, kind: "text" | "area" | "choice" | "check", inputmode?, options?: [{value, label}], group?}
//     "area": a two-row text area (Enter makes a new line; Cmd/Ctrl+Enter sends the form)
//   Form.plainLines: every fact line without a label is drawn alike (a confirmation's facts), not the first one
//     stronger than the rest
//   values: {name: text} for text fields, {name: value} for a choice, {name: boolean} for a check.
//   errors: {name: phrase}; nothing is built while any field has one.
//
// Dates: every tool records a fact of now and is dated the server's today (a trade has its own trade date). Only
// the takeover tool records the account as it was on the takeover day (docs/本機介面.md section 7 step 9): a holding
// (`open`), cash (`cash`, signed) or another asset (`other`), each dated that day, which the form shows and nobody
// types. Correcting an opening lot is: void its line, then enter it again with the takeover tool.
//
// Stock codes are the trade's code and the takeover holding's code. An other asset's key is free text (it may be a
// name), as the ledger allows.
//
//   outcome(events, out) -> {close, lines, keep}: what a dialog does after actions.send answered `out`. All recorded:
//   close. Else the lines to show; what was typed is kept only when nothing was recorded (a plain refusal, or an
//   unknown answer the re-read ledger shows was not written), else the form starts again from the re-read book
//   (nothing recorded can be sent twice; nothing unknown is claimed).
//   sharesShown(events, data) -> [line]: after a recorded share count, one line when the re-read book shows that lot
//   with another count (a later-dated event on the lot still wins); nothing when the book could not be read.
import { T } from "../text.js";
import { money, shares as sharesText, price, parseCode, md } from "../format.js";
import * as E from "./events.js";
import { check, blank } from "./actions.js";
import { takeoverDay } from "./holdings.js";

const R = T.reconcile;

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function bookOf(data) {
  return obj(data && data["/api/book"]) || {};
}

function eventsOf(data) {
  return list(data && data["/api/events"]).filter(obj);
}

// Runs the checks {name: () => {value} | {error}}; -> {values} or {errors}.
function checked(checks) {
  const errors = {};
  const values = {};
  for (const [name, run] of Object.entries(checks)) {
    const c = run();
    if (c.error) errors[name] = c.error;
    else values[name] = c.value;
  }
  return Object.keys(errors).length ? { errors } : { values };
}

function noteOr(text, fallback) {
  return blank(text) ? fallback : text.trim();
}

function codeCheck(text) {
  if (blank(text)) return { error: T.check.code };
  const code = parseCode(text);
  return code === null ? { error: T.check.codeForm } : { value: code };
}

function optionalNumber(text) {
  return blank(text) ? { value: null } : check.nonNegative(text);
}

// An other asset's key as typed: full-width characters as ordinary ones (NFKC) and the spaces around it gone; no
// upper-casing and no code check (a key may be a name).
function keyOf(text) {
  return typeof text === "string" ? text.normalize("NFKC").trim() : "";
}

// The book's other asset a typed key names (keys compared as keyOf reads them), or null.
function otherNamed(book, key) {
  return list(book.others).filter(obj).find((o) => typeof o.key === "string" && keyOf(o.key) === key) || null;
}

// A new other asset typed into fields key, name, shares, value (none typed: nothing) -> {event} | {errors} | {}.
// A key the book already has is that asset (its own key, and its name when none is typed), never a second one.
function newOther(values, date, today, book) {
  const typed = keyOf(values.key);
  const known = typed === "" ? null : otherNamed(book, typed);
  const key = known ? known.key : typed;
  const touched = !blank(values.name) || !blank(values.shares) || !blank(values.value);
  if (key === "" && !touched) return {};
  const errors = {};
  const s = optionalNumber(values.shares);
  const v = optionalNumber(values.value);
  if (key === "") errors.key = T.check.code;
  if (s.error) errors.shares = s.error;
  if (v.error) errors.value = v.error;
  if (!s.error && !v.error && s.value === null && v.value === null) errors.value = T.check.otherValue;
  if (Object.keys(errors).length) return { errors };
  const name = blank(values.name) ? (known && typeof known.name === "string" ? known.name : "") : values.name.trim();
  return { event: E.other({ key, name, shares: s.value, value: v.value, date, today }) };
}

function form(spec) {
  const f = { facts: [], takeover: null, ...spec };
  f.fields = f.fieldsFor(f.initial);
  return f;
}

// ---- 對帳現金: the broker's cash, today

export function setCash(data, ctx) {
  return form({
    id: "setCash",
    title: R.setCash.title,
    submit: R.setCash.submit,
    facts: [[R.setCash.book, money(bookOf(data).cash)]],
    initial: { cash: "" },
    fieldsFor: () => [{ name: "cash", label: R.setCash.cash, kind: "text", inputmode: "decimal" }],
    build(values) {
      const c = checked({ cash: () => check.nonNegative(values.cash) });
      if (c.errors) return c;
      return { events: [E.setCash({ cash: c.values.cash, note: R.reconcileNote, date: ctx.today, today: ctx.today })] };
    },
  });
}

// ---- 存入／提出: a deposit or a withdrawal (negative). The page does not hold back a withdrawal larger than the
// cash: the server accepts it and the book's cash goes below zero, as the broker's may.

export function cash(data, ctx) {
  return form({
    id: "cash",
    title: R.cash.title,
    submit: R.cash.submit,
    initial: { amount: "", direction: "in", note: "" },
    fieldsFor: () => [
      { name: "direction", label: R.cash.direction, kind: "choice", options: [{ value: "in", label: R.cash.in }, { value: "out", label: R.cash.out }] },
      { name: "amount", label: R.cash.amount, kind: "text", inputmode: "decimal" },
      { name: "note", label: R.cash.note, kind: "text" },
    ],
    build(values) {
      const c = checked({ amount: () => check.positive(values.amount) });
      if (c.errors) return c;
      const out = values.direction === "out";
      const amount = out ? -c.values.amount : c.values.amount;
      const note = noteOr(values.note, out ? R.cash.out : R.cash.in);
      return { events: [E.cash({ amount, note, date: ctx.today, today: ctx.today })] };
    },
  });
}

// ---- 其他資產: change or remove the ones in the book, add one; today

export function other(data, ctx) {
  const existing = list(bookOf(data).others).filter(obj).filter((o) => typeof o.key === "string" && o.key !== "");
  const initial = { key: "", name: "", shares: "", value: "" };
  for (const o of existing) {
    initial[`shares:${o.key}`] = typeof o.shares === "number" ? String(o.shares) : "";
    initial[`value:${o.key}`] = typeof o.value === "number" ? String(o.value) : "";
    initial[`remove:${o.key}`] = false;
  }
  return form({
    id: "other",
    title: R.other.title,
    submit: R.other.submit,
    initial,
    fieldsFor: () => [
      ...existing.flatMap((o) => {
        const group = typeof o.name === "string" && o.name !== "" ? o.name : o.key;
        return [
          { name: `shares:${o.key}`, label: R.other.shares, kind: "text", inputmode: "decimal", group },
          { name: `value:${o.key}`, label: R.other.value, kind: "text", inputmode: "decimal", group },
          { name: `remove:${o.key}`, label: R.other.remove, kind: "check", group },
        ];
      }),
      { name: "key", label: R.other.key, kind: "text", group: R.other.add },
      { name: "name", label: R.other.name, kind: "text", group: R.other.add },
      { name: "shares", label: R.other.shares, kind: "text", inputmode: "decimal", group: R.other.add },
      { name: "value", label: R.other.value, kind: "text", inputmode: "decimal", group: R.other.add },
    ],
    build(values) {
      const date = ctx.today;
      const errors = {};
      const events = [];
      for (const o of existing) {
        const label = typeof o.name === "string" ? o.name : "";
        if (values[`remove:${o.key}`] === true) {
          events.push(E.other({ key: o.key, name: label, shares: null, value: null, date, today: ctx.today }));
          continue;
        }
        const s = optionalNumber(values[`shares:${o.key}`]);
        const v = optionalNumber(values[`value:${o.key}`]);
        if (s.error) errors[`shares:${o.key}`] = s.error;
        if (v.error) errors[`value:${o.key}`] = v.error;
        if (s.error || v.error) continue;
        if (s.value === null && v.value === null) {
          errors[`value:${o.key}`] = T.check.otherValue;
          continue;
        }
        const same = s.value === (typeof o.shares === "number" ? o.shares : null) && v.value === (typeof o.value === "number" ? o.value : null);
        if (!same) events.push(E.other({ key: o.key, name: label, shares: s.value, value: v.value, date, today: ctx.today }));
      }
      const added = newOther(values, date, ctx.today, bookOf(data));
      if (added.errors) Object.assign(errors, added.errors);
      if (added.event) events.push(added.event);
      return Object.keys(errors).length ? { errors } : { events };
    },
  });
}

// ---- 記一筆自己買賣: a buy or a sale of my own (a sale only of a code the book holds), on its trade date

export function trade(data, ctx) {
  const held = new Set(list(bookOf(data).lots).filter(obj).map((l) => l.code));
  const T_ = R.trade;
  return form({
    id: "trade",
    title: T_.title,
    submit: T_.submit,
    initial: { side: "buy", code: "", date: ctx.today, shares: "", price: "", fee: "", tax: "" },
    fieldsFor: (values) => [
      { name: "side", label: T_.side, kind: "choice", options: [{ value: "buy", label: T_.buy }, { value: "sell", label: T_.sell }] },
      { name: "code", label: T_.code, kind: "text" },
      { name: "date", label: T_.date, kind: "text" },
      { name: "shares", label: T_.shares, kind: "text", inputmode: "numeric" },
      { name: "price", label: T_.price, kind: "text", inputmode: "decimal" },
      { name: "fee", label: T_.fee, kind: "text", inputmode: "numeric" },
      ...(values.side === "sell" ? [{ name: "tax", label: T_.tax, kind: "text", inputmode: "numeric" }] : []),
    ],
    build(values) {
      const sell = values.side === "sell";
      const checks = {
        code: () => {
          const c = codeCheck(values.code);
          return !c.error && sell && !held.has(c.value) ? { error: T.check.notHeld } : c;
        },
        date: () => check.date(values.date, ctx.today),
        shares: () => check.positiveWhole(values.shares),
        price: () => check.positive(values.price),
        fee: () => check.nonNegativeWhole(values.fee),
      };
      if (sell) checks.tax = () => check.nonNegativeWhole(values.tax);
      const c = checked(checks);
      if (c.errors) return c;
      const v = c.values;
      const fill = { date: v.date, shares: v.shares, price: v.price, fee: v.fee };
      if (sell) return { events: [E.manualSell({ code: v.code, fill: { ...fill, tax: v.tax }, today: ctx.today })] };
      return { events: [E.manualBuy({ code: v.code, fill, events: eventsOf(data), today: ctx.today })] };
    },
  });
}

// ---- 更正股數: one lot's present share count, today

export function setShares(data, ctx, lot, label = String(lot.code)) {
  const S = R.setShares;
  return form({
    id: "setShares",
    title: S.title(label),
    submit: S.submit,
    facts: [["", S.lot(md(lot.buy_date, ctx.today), sharesText(lot.shares))]],
    initial: { shares: "", note: "" },
    fieldsFor: () => [
      { name: "shares", label: S.shares, kind: "text", inputmode: "numeric" },
      { name: "note", label: S.note, kind: "text" },
    ],
    build(values) {
      const c = checked({ shares: () => check.nonNegativeWhole(values.shares) });
      if (c.errors) return c;
      return { events: [E.setShares({ lot: lot.lot, shares: c.values.shares, note: noteOr(values.note, R.reconcileNote), today: ctx.today })] };
    },
    verify: sharesShown,
  });
}

export function sharesShown(events, data) {
  const book = obj(data && data["/api/book"]);
  if (!book || !Array.isArray(book.lots)) return [];
  const lines = [];
  for (const e of events.filter((x) => x.type === "set_shares")) {
    const found = book.lots.find((l) => obj(l) && l.lot === e.lot);
    const shown = found && typeof found.shares === "number" ? found.shares : 0;
    if (shown !== e.shares) lines.push(R.setShares.stillShows(sharesText(shown)));
  }
  return lines;
}

// ---- 作廢: one ledger line, confirmed first

export function voidLine(data, ctx, seq, label = null) {
  const e = eventsOf(data).find((x) => x.seq === seq) || {};
  const kind = Object.hasOwn(T.holdings.line, e.type) ? T.holdings.line[e.type] : String(e.type);
  const V = R.void;
  return form({
    id: "void",
    title: V.title(label || (typeof e.code === "string" ? e.code : String(e.lot))),
    submit: V.submit,
    facts: [["", V.line(md(e.date, ctx.today), kind, sharesText(e.shares), price(e.type === "open" ? e.cost : e.price))], ["", V.confirm]],
    initial: {},
    fieldsFor: () => [],
    build: () => ({ events: [E.voidEvent({ seq, today: ctx.today })] }),
  });
}

// ---- 更正接手時的帳: a holding, cash or another asset as it was on the takeover day, dated that day

// The newest live entry dated after `day` that sets the figure a takeover-day entry of `values` would change (a later
// 對帳現金 for cash, a later 其他資產 of the same key): it decides the present figure, so the dialog says so.
function laterEntry(data, day, values) {
  if (!day) return null;
  const events = eventsOf(data);
  const voided = new Set(events.filter((e) => e.type === "void").map((e) => e.target));
  const live = events.filter((e) => !voided.has(e.seq) && typeof e.date === "string" && e.date > day);
  const newest = (rows) => rows.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.seq - b.seq)).pop() || null;
  if (values.kind === "cash") {
    return newest(live.filter((x) => x.type === "set_cash"));
  }
  if (values.kind === "other") {
    const key = keyOf(values.key);
    if (key === "") return null;
    return newest(live.filter((x) => x.type === "other" && keyOf(x.key) === key));
  }
  return null;
}

export function takeover(data, ctx) {
  const day = takeoverDay(data);
  const K = R.takeover;
  const dayFacts = day ? [[K.day, md(day, ctx.today)]] : [];
  const factsFor = (values) => {
    const e = laterEntry(data, day, values);
    if (!e) return dayFacts;
    const when = md(e.date, ctx.today);
    const label = typeof e.name === "string" && e.name !== "" ? e.name : String(e.key);
    return [...dayFacts, ["", e.type === "set_cash" ? K.laterCash(when) : K.laterOther(label, when)]];
  };
  return form({
    id: "takeover",
    title: K.title,
    submit: K.submit,
    facts: dayFacts,
    factsFor,
    takeover: day,
    initial: { kind: "holding", code: "", shares: "", cost: "", buyDate: "", direction: "add", amount: "", note: "", key: "", name: "", value: "" },
    fieldsFor(values) {
      const kind = { name: "kind", label: K.kind, kind: "choice",
        options: [{ value: "holding", label: K.holding }, { value: "cash", label: K.cash }, { value: "other", label: K.other }] };
      if (values.kind === "cash") {
        return [kind,
          { name: "direction", label: K.direction, kind: "choice", options: [{ value: "add", label: K.add }, { value: "remove", label: K.remove }] },
          { name: "amount", label: K.amount, kind: "text", inputmode: "decimal" },
          { name: "note", label: K.note, kind: "text" }];
      }
      if (values.kind === "other") {
        return [kind,
          { name: "key", label: K.key, kind: "text" },
          { name: "name", label: K.name, kind: "text" },
          { name: "shares", label: K.otherShares, kind: "text", inputmode: "decimal" },
          { name: "value", label: K.value, kind: "text", inputmode: "decimal" }];
      }
      return [kind,
        { name: "code", label: K.code, kind: "text" },
        { name: "shares", label: K.shares, kind: "text", inputmode: "numeric" },
        { name: "cost", label: K.cost, kind: "text", inputmode: "decimal" },
        { name: "buyDate", label: K.buyDate, kind: "text" }];
    },
    build(values) {
      if (!day) return { errors: {} };
      if (values.kind === "cash") {
        const c = checked({ amount: () => check.positive(values.amount) });
        if (c.errors) return c;
        const remove = values.direction === "remove";
        return { events: [E.cash({ amount: remove ? -c.values.amount : c.values.amount,
          note: noteOr(values.note, remove ? K.removeNote : K.addNote), date: day, today: ctx.today })] };
      }
      if (values.kind === "other") {
        const added = newOther(values, day, ctx.today, bookOf(data));
        if (added.errors) return added;
        return added.event ? { events: [added.event] } : { errors: { key: T.check.code } };
      }
      const c = checked({
        code: () => codeCheck(values.code),
        shares: () => check.positiveWhole(values.shares),
        cost: () => check.positive(values.cost),
        buyDate: () => {
          if (blank(values.buyDate)) return { value: null };
          const d = check.date(values.buyDate, ctx.today);
          if (d.error) return d;
          return d.value > day ? { error: T.check.afterTakeover } : d;
        },
      });
      if (c.errors) return c;
      const v = c.values;
      return { events: [E.open({ code: v.code, shares: v.shares, cost: v.cost, buyDate: v.buyDate, date: day, events: eventsOf(data), today: ctx.today })] };
    },
  });
}

// ---- after a send

export function outcome(events, out) {
  if (out.accepted.length === events.length) return { close: true, lines: [], keep: false };
  if (!out.reread) return { close: false, lines: [T.fill.unread], keep: false };
  if (out.failed.outcome === "refused") return { close: false, lines: out.failed.problems, keep: out.accepted.length === 0 };
  // the re-read ledger shows what was recorded; when that is nothing, what was typed is kept to be sent again
  return { close: false, lines: [T.fill.reread(out.accepted.length)], keep: out.accepted.length === 0 };
}
