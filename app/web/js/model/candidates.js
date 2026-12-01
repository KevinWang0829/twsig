// The Candidates page: the list's candidates (the same rows the Today page shows under its free places, made here
// for both pages), the user's own holdings placed in the day's revenue ranking and the ranking itself. Pure: no DOM, no clock. The ranking's order is the engine's; a place is a row's index in it plus
// one, and the count is its length; nothing is recomputed, re-sorted or compared.
//
//   build(data, ctx) -> null (no list) | {
//     slots: Slots, places: [text], candidates: Slots.candidates, noCandidates: text ("" when there are some),
//     mine: [{code, name, named, place, ratio, rank, ranked}],
//     ranking: [{place, code, name, named, ratio, rank, close, distance, marks, canAddIdea}],
//     liveIdeas: [code] (a code with a live idea is not offered 加到點子 again), data,
//   }
//   slotsOf(view, ranking) -> Slots: {free, amount, count, candidates: [Candidate], entryLeft, rebuyLeft,
//     canDraw: {entry, rebuy}}
//   Candidate: {code, name, named, kind, kindLabel, close, rank, distance, level, state, picked, canPick, auto, tick,
//     candidate} — tick: "pick", "unpick" or "" (model/actions.js tickOf); candidate: the engine's row as received.
//   cut(rows, all) -> {rows, toggle}: the first TOP rows unless `all`; toggle: the button's label, "" when the
//     ranking is not longer than TOP.
//   build also gives asked: the code in the address (#/candidates/<code>) or null, and detail: null unless asked is
//     one of the list's candidates, then {code, name, named, summary: [[label, value]], facts: [Fact]}: summary is
//     the candidate's own row; facts are what model/holdings.js detail gives for the code (the day's state: a 買回
//     candidate is a sold stock and has its blocks, a 新候選 has none). The chart is that detail's chart too.
//   hrefOf(code) -> the address of a candidate's detail view.
import { T } from "../text.js";
import { DASH, money, price, fixed2, signed } from "../format.js";
import { tickOf } from "./actions.js";
import { nameOf } from "./names.js";
import { TOP, cutRows } from "./cut.js";
import { detail as stockDetail } from "./holdings.js";

export const endpoints = ["/api/view", "/api/day", "/api/book", "/api/events", "/api/rules"];

export { TOP };

const W = T.today;
const C = T.candidates;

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

// A stock's label: its name, or its code alone when it has no name.
function label(code, name) {
  const named = typeof name === "string" && name !== "";
  return { name: named ? name : str(code), named };
}

function joined(...parts) {
  return parts.filter((p) => p !== "").join(W.joiner);
}

function rankingOf(day) {
  return list(day && day.ranking);
}

// The ranking's row of a code, or null.
function rankedRow(ranking, code) {
  return ranking.find((r) => obj(r) && r.code === code) || null;
}

function candidateOf(c, view, ranking) {
  const kind = str(c.kind);
  const ranked = rankedRow(ranking, c.code);
  return {
    code: str(c.code),
    ...label(c.code, c.name),
    kind,
    // 未測 goes with the kind, a cell that never drops (ruling R23); the level cell holds the level alone
    kindLabel: joined(Object.hasOwn(W.candidateKind, kind) ? W.candidateKind[kind] : kind, c.tested === false ? W.untested : ""),
    close: price(c.close),
    rank: price(c.rank_pct),
    distance: signed(ranked ? ranked.line_distance : null),
    level: typeof c.level === "string" && c.level !== "" ? c.level : DASH,
    state: c.picked === true ? W.picked : c.can_pick === true ? W.canPick : "",
    picked: c.picked === true,
    canPick: c.can_pick === true,
    auto: c.auto === true,
    tick: tickOf(c, view) || "",
    candidate: c,
  };
}

function count(n) {
  return isNumber(n) ? n : DASH;
}

// The free places and the candidates, shared with the Today page (model/today.js).
export function slotsOf(view, ranking) {
  const slots = obj(view.slots) || {};
  const cands = list(view.candidates).filter(obj);
  const pickable = (kind) => cands.filter((c) => c.kind === kind && c.can_pick === true).length;
  const entryLeft = isNumber(slots.entry_left) ? slots.entry_left : 0;
  const rebuyLeft = isNumber(slots.rebuy_left) ? slots.rebuy_left : 0;
  return {
    free: W.slotsFree(count(slots.free)),
    amount: W.perStock(money(slots.amount)),
    count: W.candidateCount(cands.length),
    candidates: cands.map((c) => candidateOf(c, view, list(ranking))),
    entryLeft,
    rebuyLeft,
    canDraw: { entry: pickable("entry") > entryLeft, rebuy: pickable("rebuy") > rebuyLeft },
  };
}

// The places left, as the list gives them, for the heading of the candidates.
function placesOf(view, s) {
  const slots = obj(view.slots) || {};
  return [
    `${W.slotHead.free} ${s.free}`,
    C.left(W.candidateKind.entry, count(slots.entry_left)),
    C.left(W.candidateKind.rebuy, count(slots.rebuy_left)),
    `${W.slotHead.amount} ${s.amount}`,
  ];
}

// The core ETF is not a stock of the ranking's kind: it is left out of the user's own places.
function coreCodes(data) {
  const rules = obj(data["/api/rules"]);
  const core = obj(rules && rules.core);
  const day = obj(data["/api/day"]);
  const state = obj(day && day.state);
  const codes = new Set(list(state && state.stocks).filter((s) => obj(s) && s.core === true).map((s) => s.code));
  if (core && typeof core.code === "string") codes.add(core.code);
  return codes;
}

function mineOf(data, ranking) {
  const book = obj(data["/api/book"]);
  const core = coreCodes(data);
  const codes = [...new Set(list(book && book.lots).filter(obj).map((l) => l.code).filter((c) => typeof c === "string"))]
    .filter((c) => !core.has(c));
  const rows = codes.map((code) => {
    const at = ranking.findIndex((r) => obj(r) && r.code === code);
    const r = at >= 0 ? ranking[at] : null;
    return {
      code,
      ...label(code, nameOf(code, data)),
      place: r ? C.place(at + 1, ranking.length) : DASH,
      ratio: fixed2(r ? r.ratio : null),
      rank: price(r ? r.rank_pct : null),
      ranked: r !== null,
      at,
    };
  });
  rows.sort((a, b) => {
    if (a.ranked !== b.ranked) return a.ranked ? -1 : 1;
    if (a.ranked) return a.at - b.at;
    return a.code < b.code ? -1 : a.code > b.code ? 1 : 0;
  });
  return rows.map(({ at, ...row }) => row);
}

function liveIdeasOf(data) {
  const book = obj(data["/api/book"]);
  return [...new Set(list(book && book.ideas).filter(obj).map((i) => i.code).filter((c) => typeof c === "string"))];
}

function rankingRows(data, view, ranking) {
  const book = obj(data["/api/book"]);
  const held = new Set(list(book && book.lots).filter(obj).map((l) => l.code));
  const ideas = new Set(liveIdeasOf(data));
  const cands = new Set(list(view.candidates).filter(obj).map((c) => c.code));
  return ranking.map((r, i) => {
    const row = obj(r) || {};
    const code = str(row.code);
    return {
      place: String(i + 1),
      code,
      ...label(row.code, row.name),
      ratio: fixed2(row.ratio),
      rank: price(row.rank_pct),
      close: price(row.close),
      distance: signed(row.line_distance),
      marks: joined(held.has(code) ? C.marks.held : "", cands.has(code) ? C.marks.candidate : "", ideas.has(code) ? C.marks.idea : ""),
      canAddIdea: !ideas.has(code),
    };
  });
}

export function cut(rows, all) {
  return cutRows(rows, all, C.showAll, C.onlyTop);
}

export function hrefOf(code) {
  return `#/candidates/${encodeURIComponent(code)}`;
}

// The detail of a candidate asked for in the address, or null when it is not one of the list's candidates.
function detailOf(code, cands, data, today) {
  const c = typeof code === "string" ? cands.find((x) => x.code === code) : null;
  if (!c) return null;
  const H = W.candidateHead;
  const summary = [[C.summary.kind, c.kindLabel], [H.close, c.close], [H.rank, c.rank], [H.distance, c.distance], [H.level, c.level]];
  if (c.state !== "") summary.push([C.summary.state, c.state]);
  return { code: c.code, name: c.name, named: c.named, summary, facts: stockDetail(c.code, null, data, today).facts };
}

export function build(data, ctx) {
  const view = obj(data["/api/view"]);
  if (!view) return null;
  const day = obj(data["/api/day"]);
  const ranking = rankingOf(day);
  const slots = slotsOf(view, ranking);
  return {
    slots,
    places: placesOf(view, slots),
    candidates: slots.candidates,
    noCandidates: slots.candidates.length ? "" : T.noCandidates,
    mine: mineOf(data, ranking),
    ranking: rankingRows(data, view, ranking),
    liveIdeas: liveIdeasOf(data),
    asked: ctx && typeof ctx.code === "string" ? ctx.code : null,
    detail: detailOf(ctx && ctx.code, slots.candidates, data, ctx ? ctx.today : undefined),
    data,
  };
}
