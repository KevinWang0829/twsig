// The candidate rows and their three writes (tick, untick, draw), one definition for the Today and the Candidates
// pages. DOM helpers only; importing this file touches no DOM. Each page passes in how it sends a write and where
// it shows the answer; the events are made only by model/actions.js.
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { stockLink } from "../ui/stock.js";
import { rowActions } from "../ui/row-actions.js";
import * as A from "../model/actions.js";
import { hrefOf } from "../model/candidates.js";

const W = T.today;

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

// The tick of a candidate row (model/candidates.js `tick`): 勾選 or 取消, as a row action whose run sends the event
// through send(event, focusKey); none when the row cannot be ticked.
export function tickActions(c, view, today, send) {
  if (!c.tick) return [];
  return [{
    label: c.tick === "pick" ? T.act.pick : T.act.unpick,
    key: `tick:${c.code}`,
    run: (focusKey) => send(A.tickEvent(c.candidate, view, today), focusKey),
  }];
}

// `wide`: the row has more than the tick among its actions (a wider actions column on a wide window).
function grid(wide) {
  return wide ? "cand wide" : "cand";
}

export function candidateHead(wide = false) {
  const H = W.candidateHead;
  return h("div", { class: `row head ${grid(wide)}`, "aria-hidden": "true" },
    cell(T.col.stock), cell(T.col.kind), cell(H.close, "num clip"), cell(H.rank, "num clip"), cell(H.distance, "num clip c-distance"),
    cell(H.level, "small clip c-level"), cell(""), cell(""));
}

// The name opens the candidate's detail view (#/candidates/<code>); its key is detail:<code>.
export function candidateRow(c, actions, wide = false) {
  return h("div", { class: `row ${grid(wide)}`, "data-code": c.code, "data-row": `cand:${c.code}` },
    stockLink(c, hrefOf(c.code), `detail:${c.code}`),
    cell(c.kindLabel, "kind"),
    // the cells that may ellipsize carry .clip; the kind cell (with 未測) never does (ruling R23)
    cell(c.close, "num clip"),
    cell(c.rank, "num clip"),
    cell(c.distance, "num clip c-distance"),
    cell(c.level, "secondary small clip c-level"),
    cell(c.state, "secondary small clip"),
    rowActions(c, actions, `more:tick:${c.code}`) || cell(""));
}

// The draw buttons of the kinds that have more candidates that can be ticked than places; run(kind, key).
export function drawButtons(canDraw, run) {
  return ["entry", "rebuy"].filter((kind) => canDraw[kind]).map((kind) => h("button", {
    type: "button", class: "btn-neutral", "data-key": `draw:${kind}`, onclick: () => run(kind, `draw:${kind}`),
  }, T.act.draw(W.candidateKind[kind])));
}

// One tick or untick, sent through the shared safe path (model/actions.js send, a one-step sequence; the page is
// re-read whatever the answer, and an unknown answer is settled from the re-read ledger). The lines to show
// afterwards: none when the line is in the ledger; a refusal's lines as received; after an unknown answer the
// re-read could not settle, one line saying so. data: what the page was drawn from.
export async function tickLines(app, event, data) {
  const out = await A.send([event], { data, post: app.post, reload: app.reload, recalc: app.recalc, settled: app.settled });
  if (!out.failed || out.failed.found) return [];
  if (out.failed.outcome === "unknown" && !out.reread) return [T.fill.unread];
  return out.failed.problems;
}

// One draw: POST /api/draw and the re-read (model/actions.js draw); the lines to show afterwards.
export async function drawLines(app, kind) {
  return (await A.draw(kind, { post: app.post, reload: app.reload, settled: app.settled })).lines;
}
