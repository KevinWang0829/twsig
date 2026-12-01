// The Settings page, drawn from model/settings.js's view model: the rules (the share of stocks, the trend rule, the
// six registered combinations beside 0050, the rule file's version), the fees, the minimum order and the last update. No primary action: a change is a quiet
// row action with a confirmation (formDialog: one settings event and a re-read; the recalculation runs in the background). DOM only:
// every word and number comes from the model or text.js. No red or green: a higher or lower figure is not coloured.
// Inside the Mac app (shell.js) the 更新 section ends with 每天幾點更新 (model/schedule.js): drawn from the app's last
// answer, then read again from the app after the page is drawn; no answer within the time-out, no rows. A change the
// app did not answer keeps the rows of the last answer. Under them, also only inside the app, the app's own version
// and, when the app knows a newer one, 新版 with 更新 (model/update.js): the app is asked again whenever it says its
// update changed (updateChanged, on the app's twsig:update event).
import { T } from "../text.js";
import { h } from "../ui/dom.js";
import { dialog, guard, problemLine } from "../ui/dialog.js";
import { focusBack } from "../ui/row-actions.js";
import { formDialog } from "./holdings-dialogs.js";
import * as M from "../model/settings.js";
import * as SC from "../model/schedule.js";
import * as UP from "../model/update.js";
import { shell } from "../shell.js";

const S = T.settings;
const C = T.schedule;
const page = { root: null, app: null, vm: null };
// 每天幾點更新: the table its rows are added to, the nodes drawn into it, the reply they were drawn from
const schedule = { table: null, nodes: [], reply: null };
// 版本 and 新版: a table of their own under that one, the nodes drawn into it, the reply they were drawn from
const update = { table: null, nodes: [], reply: null };

function cell(text, cls) {
  return h("div", cls ? { class: cls } : null, text);
}

function head(grid, labels) {
  return h("div", { class: `row head ${grid}`, "aria-hidden": "true" }, labels.map(([text, cls]) => cell(text, cls)));
}

function note(text) {
  return h("p", { class: "note" }, text);
}

// The marks of a row (事後探索, 目前, 登記的主要組合): a cell that never drops; its words wrap, never clip.
function marks(words) {
  return h("div", { class: "st-marks" }, words.map((w) => h("span", null, w)));
}

const open = guard(async (make, key) => {
  await formDialog(page.app, make, page.vm.data);
  focusBack(page.root, key);
});

function action(label, aria, key, make) {
  return h("div", { class: "act" },
    h("button", { type: "button", class: "btn-quiet", "data-key": key, "aria-label": aria, onclick: () => open(make, key) }, label));
}

// The row in force on the Settings page can take focus (after a change, focus goes to the row now marked 目前).
function currentRow(cls, focusable, key) {
  return focusable ? { class: cls, tabindex: "-1", "data-key": key } : { class: cls };
}

// ---- the share and trend tables (the setup page draws them too, with a choice in the first cell)

// lead(row) -> the first cell's content (the share as text, or a radio with it); act(row) -> the action cell or null
export function shareTable(shares, { lead, act }) {
  const Hd = S.head;
  const grid = act ? "st-share" : "st-share pick";
  return h("div", { class: "st-table" },
    note(shares.under),
    head(grid, [[Hd.share], [Hd.cagr, "num"], [Hd.cagrRange, "num"], [Hd.mdd, "num"], [Hd.mddRange, "num"], [""], act ? [""] : null].filter(Boolean)),
    shares.rows.map((r) => h("div", currentRow(`row ${grid}`, r.current && act, `share:${r.value}`),
      cell(lead(r)), cell(r.cagr, "num"), cell(r.cagrRange, "num range small secondary"), cell(r.mdd, "num"),
      cell(r.mddRange, "num range small secondary"), marks(r.marks), act ? act(r) || cell("") : null)),
    h("div", { class: `row ${grid} core` },
      cell(shares.core.share), cell(shares.core.cagr, "num"), cell(""), cell(shares.core.mdd, "num"), cell(""), cell(""), act ? cell("") : null));
}

export function trendTable(rows, { lead, act }) {
  const Hd = S.head;
  const grid = act ? "st-trend" : "st-trend pick";
  return h("div", { class: "st-table" },
    head(grid, [[Hd.trend], [Hd.cagr, "num"], [Hd.mdd, "num"], [Hd.switches, "num"], [""], act ? [""] : null].filter(Boolean)),
    rows.map((r) => h("div", currentRow(`row ${grid}`, r.current && act, `trend:${r.on}`),
      cell(lead(r)), cell(r.cagr, "num"), cell(r.mdd, "num"), cell(r.switches, "num"),
      marks(r.current ? [S.current] : []), act ? act(r) || cell("") : null)));
}

// ---- the sections

function sharesSection(vm) {
  return [
    h("h3", null, S.section.shares),
    shareTable(vm.shares, {
      lead: (r) => r.share,
      act: (r) => (r.current ? null : action(S.change, `${S.change} ${r.share}`, `share:${r.value}`,
        () => M.shareForm(r.value, { today: page.app.today }))),
    }),
  ];
}

function trendSection(vm) {
  return [
    h("h3", null, S.section.trend),
    trendTable(vm.trend.rows, {
      lead: (r) => r.label,
      act: (r) => (r.current ? null : action(S.change, `${S.change} ${r.label}`, `trend:${r.on}`,
        () => M.trendForm(r.on, { today: page.app.today }))),
    }),
  ];
}

function combosSection(c) {
  const Hd = S.head;
  const labels = [[Hd.share], [Hd.trend], [Hd.cagr, "num"], [Hd.mdd, "num"], [Hd.ddRatio, "num"], [Hd.beats, "num"], [""]];
  return [
    h("h3", null, S.section.combos),
    c.rows.length
      ? h("div", { class: "st-table" },
        head("st-combo", labels),
        c.rows.map((r) => h("div", { class: "row st-combo" },
          cell(r.share), cell(r.trend), cell(r.cagr, "num"), cell(r.mdd, "num"), cell(r.ddRatio, "num"), cell(r.beats, "num"),
          marks(r.marks))),
        h("div", { class: "row st-combo core" },
          cell(c.core.share), cell(""), cell(c.core.cagr, "num"), cell(c.core.mdd, "num"), cell(""), cell(""), cell("")),
        h("div", { class: "caveats" }, c.thresholds.map(note)))
      : h("p", { class: "nothing" }, T.dash),
  ];
}

function pairs(rows) {
  return h("div", { class: "st-table narrow" }, rows.map(([label, value]) => h("div", { class: "row st-pair" },
    cell(label, "secondary"), cell(value))));
}

function feeRows(fees) {
  return h("div", { class: "st-table narrow" }, fees.map((f) => h("div", { class: "row st-fee" },
    cell(f.label, "secondary"), cell(f.value, "num"),
    action(S.edit, `${S.edit} ${f.label}`, `fee:${f.key}`, (d) => M.feeForm(f.key, d, { today: page.app.today })))));
}

// ---- 每天幾點更新 (only inside the Mac app)

// The two kinds of change share one guard: only one schedule.set is ever going.
const scheduleChange = guard((row) => (row.key === "auto" ? toggleSchedule() : changeTime(row)));

function scheduleAction(row) {
  const key = `schedule:${row.key}`;
  return h("div", { class: "act" },
    h("button", { type: "button", class: "btn-quiet", "data-key": key, "aria-label": `${row.action} ${row.label}`,
      onclick: () => scheduleChange(row) }, row.action));
}

// The rows (and the app's install lines under them) drawn again from a reply; null takes them away.
function drawSchedule(table, reply) {
  if (table !== schedule.table || !table.isConnected) return;
  for (const node of schedule.nodes) node.remove();
  schedule.nodes = [];
  const r = SC.rows(reply);
  schedule.reply = r ? reply : null;
  if (!r) return;
  schedule.nodes = r.rows.map((row) => h("div", { class: "row st-pair" }, cell(row.label, "secondary"), cell(row.value), scheduleAction(row)));
  table.append(...schedule.nodes);
  if (r.lines.length) {
    const lines = h("div", { class: "caveats" }, r.lines.map(problemLine));
    table.after(lines);
    schedule.nodes.push(lines);
  }
}

// The app's answer to a message, or null when there is none (rejected, timed out; timeoutMs: shell.js's own when
// not given).
async function ask(message, timeoutMs) {
  const sh = shell(timeoutMs);
  if (!sh) return null;
  try {
    return await sh.call(message);
  } catch (error) {
    return null;
  }
}

// After a draw of the page: the rows of the last reply at once (a re-read keeps them and the focus on them), then the
// app's answer, drawn only when it differs.
function readSchedule(table) {
  if (!shell()) return;
  drawSchedule(table, schedule.reply);
  ask({ op: "schedule.get" }).then((reply) => {
    if (SC.sameReply(reply, schedule.reply)) return;
    // focus on one of the rows' buttons goes to the same button drawn again; any other focus is left alone
    const active = document.activeElement;
    const key = active && active.dataset && (active.dataset.key || "").startsWith("schedule:") ? active.dataset.key : null;
    drawSchedule(table, reply);
    if (key) focusBack(page.root, key, { preventScroll: true });
  });
}

async function toggleSchedule() {
  const table = schedule.table;
  if (!schedule.reply) return;
  drawSchedule(table, SC.kept(await ask(SC.changeOf(schedule.reply, "auto")), schedule.reply));
  focusBack(page.root, "schedule:auto");
}

// 變更: one field (the fee dialogs' pattern); a time out of range or unreadable is said under the field. The message is
// made when 儲存 is pressed, from the reply then on screen.
async function changeTime(row) {
  const table = schedule.table;
  if (!schedule.reply) return;
  const errorId = `schedule-${row.key}-error`;
  const input = h("input", { type: "text", name: "value", value: row.value, autocomplete: "off", spellcheck: "false",
    inputmode: "numeric", "aria-label": `${row.label} ${C.field}` });
  const field = h("label", { class: "field" }, h("span", { class: "field-label", "aria-hidden": "true" }, C.field), input);
  function mark(text) {
    const old = field.querySelector(".field-error");
    if (old) old.remove();
    field.append(h("span", { class: "field-error", id: errorId }, text));
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", errorId);
    input.focus();
    return [];
  }
  let sent = false;
  let next = null;
  const saved = await dialog({
    title: row.label,
    body: h("div", { class: "fields" }, field),
    submit: {
      label: C.save,
      run: async () => {
        const t = SC.timeOf(input.value, row.key);
        if (t.error) return mark(t.error);
        const now = schedule.reply;
        if (!now || t.value === now[row.key]) return null;
        sent = true;
        next = await ask(SC.changeOf(now, row.key, t.value));
        if (next && Array.isArray(next.problems) && next.problems.includes(row.key)) return mark(C.range[row.key]);
        return null;
      },
    },
  });
  if (!saved) return;
  if (sent) drawSchedule(table, SC.kept(next, schedule.reply));
  focusBack(page.root, `schedule:${row.key}`);
}

// ---- 版本 and 新版 (only inside the Mac app)

// One guard for both actions: only one check or install is ever going.
const updateAction = guard((row) => (row.key === "latest" ? installUpdate() : checkUpdate()));

// What ends a row: the word of what the app is doing, or 更新 as a real action that is always in view (the neutral
// button); nothing when the row has neither. 版本's own action (檢查更新) is not at the row's end: it is a button of
// its own under the rows (checkButton), always in view.
function updateEnd(row) {
  if (row.status) return h("div", { class: "st-do secondary", role: "status" }, row.status);
  if (!row.action || row.key !== "latest") return null;
  return h("div", { class: "st-do" },
    h("button", { type: "button", class: "btn-neutral", "data-key": `update:${row.key}`,
      "aria-label": `${row.action} ${row.label}`, onclick: () => updateAction(row) }, row.action));
}

// 檢查更新 under the rows: shown whenever the app can check now (the 版本 row has the action); while it checks, the
// row says so and the button is gone.
function checkButton(rows) {
  const version = rows.find((row) => row.key === "version" && row.action);
  if (!version) return null;
  return h("div", { class: "st-check" },
    h("button", { type: "button", class: "btn-neutral", "data-key": "update:version",
      onclick: () => updateAction(version) }, T.appUpdate.checkNow));
}

// The rows (and the lines of an install that stopped under them) drawn again from a reply; null takes them away.
function drawUpdate(table, reply) {
  if (table !== update.table || !table.isConnected) return;
  for (const node of update.nodes) node.remove();
  update.nodes = [];
  const r = UP.rows(reply);
  update.reply = r ? reply : null;
  if (!r) return;
  update.nodes = r.rows.map((row) => h("div", { class: "row st-pair" }, cell(row.label, "secondary"), cell(row.value), updateEnd(row)));
  table.append(...update.nodes);
  const check = checkButton(r.rows);
  if (check) {
    table.after(check);
    update.nodes.push(check);
  }
  if (r.lines.length) {
    const lines = h("div", { class: "caveats" }, r.lines.map(problemLine));
    (check || table).after(lines);
    update.nodes.push(lines);
  }
}

// Drawn only when it differs; focus on one of the rows' buttons goes to the same button drawn again (to the page
// heading when the button is gone: an install took its place), any other focus is left alone.
function redrawUpdate(table, reply) {
  if (UP.sameReply(reply, update.reply)) return;
  const active = document.activeElement;
  const key = active && active.dataset && (active.dataset.key || "").startsWith("update:") ? active.dataset.key : null;
  drawUpdate(table, reply);
  if (key) focusBack(page.root, key, { preventScroll: true });
}

// After a draw of the page: the rows of the last reply at once, then the app's answer.
function readUpdate(table) {
  if (!shell()) return;
  drawUpdate(table, update.reply);
  ask({ op: "update.get" }).then((reply) => redrawUpdate(table, reply));
}

// The app said its update changed (a newer version became known, an install moved on or stopped): the rows on screen
// are read again; an answer that does not come keeps them.
export function updateChanged() {
  const table = update.table;
  if (!table || !table.isConnected || !shell()) return;
  ask({ op: "update.get" }).then((reply) => redrawUpdate(table, UP.kept(reply, update.reply)));
}

async function checkUpdate() {
  const before = update.reply;
  if (!before) return;
  redrawUpdate(update.table, UP.started(before, "checking"));
  const answer = await ask({ op: "update.check" }, UP.TIMEOUT.check);
  // no answer: what the app says now (it may still be checking), else the rows as they were
  redrawUpdate(update.table, UP.kept(answer || await ask({ op: "update.get" }), before));
}

// 更新: the app downloads, checks and swaps, then reopens itself (this page goes with it). Until then the row says
// what the app is doing; an install that stopped comes back with its lines.
async function installUpdate() {
  const before = update.reply;
  if (!before) return;
  redrawUpdate(update.table, UP.started(before, "downloading"));
  const answer = await ask({ op: "update.install" }, UP.TIMEOUT.install);
  if (UP.installed(answer)) return;
  redrawUpdate(update.table, UP.kept(answer || await ask({ op: "update.get" }), before));
}

export function render(root, vm, app) {
  page.root = root;
  page.app = app;
  page.vm = vm;
  // the last reply is kept across draws (readSchedule draws it at once)
  schedule.table = pairs(vm.update);
  schedule.nodes = [];
  update.table = pairs([]);
  update.nodes = [];
  root.append(h("div", { class: "settings" },
    h("h2", null, S.section.rules),
    sharesSection(vm),
    trendSection(vm),
    combosSection(vm.combos),
    h("h3", null, S.section.version),
    pairs(vm.version),
    h("h2", null, S.section.fees),
    feeRows(vm.fees),
    h("h2", null, S.section.minOrder),
    feeRows([vm.minOrder]),
    h("h2", null, S.section.update),
    schedule.table,
    update.table));
  readSchedule(schedule.table);
  readUpdate(update.table);
}
