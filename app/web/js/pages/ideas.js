// The Ideas page, drawn from model/ideas.js's view model: the heading with 登記點子, the live ideas with the list
// day's figures and their state words, the user's own reason and wrong-if under each, and the ideas ended. DOM only:
// every word and number comes from the model or text.js; every write goes through the dialogs (actions.send).
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { guard, problemLine } from "../ui/dialog.js";
import { stockMaybeLink } from "../ui/stock.js";
import { rowActions, focusBack as focusOn } from "../ui/row-actions.js";
import { openIdeaDialog, buyDialog, endDialog } from "./ideas-dialogs.js";
import * as M from "../model/ideas.js";
import { linker } from "../model/links.js";
import * as A from "../model/actions.js";
import { outcome } from "../model/reconcile.js";

const I = T.ideas;
const page = { root: null, app: null, vm: null, href: () => null };

// A stock's name: a link to its detail view when it has one (held, sold, a candidate or in the ranking).
function stock(r, where) {
  return stockMaybeLink(r, page.href(r.code), `detail:${where}:${r.id || r.code}`);
}

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

// Focus goes back to the pressed control; when the re-read no longer draws it (a buy made or unticked), to that
// row's 從點子買進 when it is offered, else its 結束.
function focusBack(key) {
  const shown = (k) => [...page.root.querySelectorAll("[data-key]")].some((e) => e.dataset.key === k && e.getClientRects().length > 0);
  const id = key && /^(buy|unpick):/.test(key) ? key.slice(key.indexOf(":") + 1) : null;
  focusOn(page.root, id !== null && !shown(key) ? (shown(`buy:${id}`) ? `buy:${id}` : `end:${id}`) : key);
}

const opened = (open) => guard(async (...args) => {
  const key = args[args.length - 1];
  await open(...args.slice(0, -1));
  focusBack(key);
});

// 取消勾選: the idea's waiting pick unticked through the shared safe path (the page is re-read); a refusal's lines
// (or what the re-read ledger holds after an unknown answer) under the table.
const unpick = guard(async (r, key) => {
  const t = await page.app.freshToday();
  const events = t.today === null ? [] : [M.unpickEvent(r, { today: t.today })];
  const lines = t.today === null ? t.lines
    : outcome(events, await A.send(events, { data: page.vm.data, post: page.app.post, reload: page.app.reload, recalc: page.app.recalc, settled: page.app.settled })).lines;
  const place = page.root && page.root.querySelector("[data-problems='ideas']");
  if (place && lines.length) place.append(...lines.map(problemLine));
  focusBack(key);
});

const register = opened(() => openIdeaDialog(page.app, { data: page.vm.data }));
const buy = opened((r) => buyDialog(page.app, r, page.vm.data));
const end = opened((r) => endDialog(page.app, r, page.vm.data));

const HEAD = [[T.col.stock], [""], [I.head.date, "num"], [I.head.source], [I.head.since, "num"], [I.head.core, "num i-core"],
  [I.head.rank, "num i-rank"], [""]];

function head(labels) {
  return h("div", { class: "row head ideas-grid", "aria-hidden": "true" }, labels.map(([text, cls]) => cell(text, cls)));
}

// The state words, then why the idea cannot be bought from when that is not already one of them.
function words(r) {
  const shown = !r.canBuy && !r.marks.includes(r.cannotBuyWhy) ? [...r.marks, r.cannotBuyWhy] : r.marks;
  return h("div", { class: "marks" }, shown.join(T.today.joiner));
}

function notes(r) {
  const lines = [[I.reason, r.reason], [I.wrongIf, r.wrongIf]].filter(([, text]) => text !== "");
  if (lines.length === 0) return null;
  return h("div", { class: "idea-notes" }, lines.map(([labelText, text]) => h("p", null,
    h("span", { class: "idea-note-label" }, labelText), h("span", null, text))));
}

function openRow(r) {
  const actions = [];
  if (r.canBuy) actions.push({ label: I.act.buy, key: `buy:${r.id}`, run: (key) => buy(r, key) });
  if (r.canUnpick) actions.push({ label: I.act.unpick, key: `unpick:${r.id}`, run: (key) => unpick(r, key) });
  actions.push({ label: I.act.end, key: `end:${r.id}`, run: (key) => end(r, key) });
  return h("div", { class: "row ideas-grid", "data-id": r.id },
    stock(r, "open"),
    words(r),
    cell(r.date, "num"),
    h("div", { class: "source", title: r.source }, r.source),
    cell(r.since.stock, "num"),
    cell(r.since.core, "num i-core"),
    cell(r.rank, "num i-rank"),
    rowActions(r, actions, `more:${r.id}`),
    notes(r));
}

function endedRow(r) {
  return h("div", { class: "row ideas-grid" },
    stock(r, "ended"),
    cell(r.bought, "marks"),
    cell(r.date, "num"),
    h("div", { class: "source", title: r.source }, r.source),
    cell(""), cell("", "i-core"), cell("", "i-rank"), cell(""));
}

export function render(root, vm, app) {
  if (!vm) return;
  page.root = root;
  page.app = app;
  page.vm = vm;
  page.href = linker(vm.data);
  root.append(h("div", { class: vm.years ? "ideas years" : "ideas" },
    h("div", { class: "bar" }, h("h2", null, T.nav.ideas),
      h("button", { type: "button", class: "btn", "data-key": "register", onclick: () => register("register") }, I.register)),
    vm.open.length ? [h("h2", null, I.section.open), head(HEAD), vm.open.map(openRow)] : null,
    h("div", { class: "section-problems", "data-problems": "ideas", role: "status" }),
    vm.ended.length
      ? [h("h2", null, I.section.ended), head([[T.col.stock], [""], [I.head.date, "num"], [I.head.source], [""], ["", "i-core"], ["", "i-rank"], [""]]),
        vm.ended.map(endedRow)]
      : null));
}
