// The dialogs of the Ideas page: registering an idea (also opened from the Candidates page with the code, the source
// and the reason filled in), buying from one and ending one. Each is a form of model/ideas.js drawn by the shared form
// dialog, which sends through actions.send (the page is re-read afterwards; a recalculation follows an idea or its end
// in the background). Returns the dialog's promise; the page puts focus back afterwards.
import { get, load } from "../api.js";
import { formDialog } from "./holdings-dialogs.js";
import * as M from "../model/ideas.js";
import * as A from "../model/actions.js";

// data: what the calling page was drawn from; when it lacks the book or the ledger (the id of a new idea is checked
// against the ledger, a second live idea of one code against the book) they are read first. idea: {source, reason}
// filled in when the calling row knows why the stock is there (model/candidates.js), else both fields start empty.
export async function openIdeaDialog(app, { code = "", idea = null, data = null } = {}) {
  const current = A.readable(data, "/api/book", "/api/events") ? data : await load(["/api/book", "/api/events"]);
  const start = { code, source: idea ? idea.source : "", reason: idea ? idea.reason : "" };
  return formDialog(app, (d) => M.registerForm(d, { today: app.today }, start), current);
}

// When the ranking has no line figure for the code, its series is read as the dialog opens (not at page load): the
// confirmation then says whether the list day's close is below the line (model/ideas.js belowLine).
export async function buyDialog(app, row, data) {
  let series = null;
  if (!row.lineSettled) {
    const r = await get(`/api/series?code=${encodeURIComponent(row.code)}`);
    series = r.ok ? r.data : null;
  }
  return formDialog(app, (d) => M.buyForm(d, { today: app.today }, row, series), data);
}

export function endDialog(app, row, data) {
  return formDialog(app, (d) => M.endForm(d, { today: app.today }, row), data);
}
