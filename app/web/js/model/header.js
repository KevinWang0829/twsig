// The header: which list this is, the notes about it, and every problem line. Pure: no DOM, no clock.
//   build(data, ctx) -> {title, sub, problems: string[], notes: string[], canRestart: boolean, running: boolean, stamp}
// `data` is api.load()'s result; `problems` are the server's lines, once each, the common ones in the app's words
// (T.problemText); `stamp` is the time of the run they belong to (status ran_at, "" without one): a line the user
// closed stays closed until a later run writes it again.
import { T } from "../text.js";
import { DASH, dayTitle, md } from "../format.js";

// the book is read too: a refused read of it (a damaged ledger) is what the title says
export const endpoints = ["/api/status", "/api/view", "/api/anchor", "/api/run", "/api/book"];

const MARKETS = ["twse", "tpex"];

function lines(value) {
  return Array.isArray(value) ? value.filter((l) => typeof l === "string") : [];
}

// Markets whose data stop before the list day or before the other market: [[market, day]], twse first.
function behindMarkets(view, status) {
  const through = status && status.data_through ? status.data_through : {};
  const days = MARKETS.map((m) => [m, through[m]]).filter(([, d]) => typeof d === "string");
  const latest = [view.plan_date, ...days.map(([, d]) => d)].filter((d) => typeof d === "string").sort().pop();
  return days.filter(([, d]) => d < latest);
}

// A missing part of an issue row is a dash; an unknown status is shown as received.
function part(value) {
  return value === null || value === undefined || value === "" ? DASH : String(value);
}

function issueNote(issue) {
  const code = part(issue.code);
  // a list's own issues and the stock-state statuses a plan carries (docs/每日狀態格式.md section 2.2) have a line each;
  // a status the page does not know is shown as received
  if (typeof issue.status === "string" && Object.hasOwn(T.issue, issue.status)) return T.issue[issue.status](code);
  return `${code} ${part(issue.status)}`;
}

function hasContent(issue) {
  return issue !== null && typeof issue === "object" && (part(issue.code) !== DASH || part(issue.status) !== DASH);
}

export function build(data, ctx) {
  const status = data["/api/status"] || null;
  const view = data["/api/view"] || null;
  const anchor = data["/api/anchor"] || null;
  const run = data["/api/run"] || null;

  const anchorLines = lines(anchor && anchor.problems);
  const refused = Object.values(data.problems || {}).flatMap(lines);
  const problems = [...new Set([...lines(status && status.problems), ...anchorLines, ...refused].map(T.problemText))];

  // dates carry their year unless it is today's (ruling R25); the title keeps its own form
  const today = ctx ? ctx.today : undefined;
  const notes = [];
  const problemsOf = data.problems || {};
  let title = problemsOf["/api/book"] ? T.ledgerUnread : T.noList;
  let sub = "";
  if (view) {
    const behind = behindMarkets(view, status);
    title = T.forOpen(dayTitle(view.for_open));
    sub = T.planSub(md(view.plan_date, today), T.kind[view.kind] || T.dash)
      + behind.map(([m, d]) => T.behindSub(T.market[m], md(d, today))).join("");
    if (status && status.changed_from_provisional === true) notes.push(T.changed);
    for (const issue of Array.isArray(view.issues) ? view.issues.filter(hasContent) : []) notes.push(issueNote(issue));
  }

  return {
    title,
    sub,
    problems,
    notes,
    canRestart: anchorLines.length > 0,
    running: Boolean(run && run.running === true),
    stamp: status && typeof status.ran_at === "string" ? status.ran_at : "",
  };
}
