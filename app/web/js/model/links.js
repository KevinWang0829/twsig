// Where a stock's name leads from any page: its detail view. Pure: no DOM, no clock.
//
//   linker(data) -> (code) => href | null
//     A code the book holds or has sold opens the Holdings page's detail (#/holdings/<code>: its chart with the
//     user's own buys and sells, its lots and its ledger lines); else a candidate of the list or a row of the day's
//     revenue ranking opens the Candidates page's detail (#/candidates/<code>); any other code has no detail view
//     (null: the page shows the name as text). `data` is what the page read: /api/book, /api/view and /api/day, each
//     optional (a page that did not read one gets no link from it).
import { hrefOf as holdingHref } from "./holdings.js";
import { hrefOf as candidateHref } from "./candidates.js";

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function codes(rows) {
  return list(rows).filter(obj).map((r) => r.code).filter((c) => typeof c === "string" && c !== "");
}

export function linker(data) {
  const d = obj(data) || {};
  const book = obj(d["/api/book"]);
  const view = obj(d["/api/view"]);
  const day = obj(d["/api/day"]);
  const mine = new Set([...codes(book && book.lots), ...codes(book && book.sold)]);
  const listed = new Set([...codes(view && view.candidates), ...codes(day && day.ranking)]);
  return (code) => (mine.has(code) ? holdingHref(code) : listed.has(code) ? candidateHref(code) : null);
}
