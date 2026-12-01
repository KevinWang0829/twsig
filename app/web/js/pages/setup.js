// First-time setup, shown instead of the six pages while GET /api/setup says `needed`. It drives model/setup.js's
// state machine: each state's one effect runs (download, post once, re-read, make the first list) and the page is
// redrawn after every step. What the user typed lives here (`page.form`) and survives every state, so a refusal or an
// answer that wrote nothing returns to the form as it was. DOM only: every word comes from text.js, every check and
// every decision from the model.
//
//   start(root, env): env {today, runAndWait, load, post, busy(on), done(result), reopen()}
//     busy(on): the header shows that a run is going (the download, the first list); done(result): the setup is over
//     (result: the first list's run, or null when the ledger was set up meanwhile); reopen(): the key no longer works.
import { T } from "../text.js";
import { h, clear } from "../ui/dom.js";
import { icon } from "../ui/icon.js";
import { dialog, guard, problemLine } from "../ui/dialog.js";
import { shareTable, trendTable } from "./settings.js";
import * as M from "../model/setup.js";

const U = T.setup;
const S = T.settings;
const BUSY = new Set(["downloading", "listing"]);

const page = { root: null, env: null, state: null, form: null, errors: {}, lines: [], running: false };

function line(text) {
  return h("p", { class: "page-line" }, text);
}

function errorOf(key) {
  const message = page.errors[key];
  return message ? h("span", { class: "field-error", id: `err-${key}` }, message) : null;
}

// One text field bound to page.form: what is typed is kept as it is typed; a mark goes once the field changes.
function input(key, value, label, set, inputmode = "text") {
  const el = h("input", {
    type: "text", value, autocomplete: "off", spellcheck: "false", inputmode, "aria-label": label, "data-key": key,
    "aria-invalid": page.errors[key] ? "true" : null, "aria-describedby": page.errors[key] ? `err-${key}` : null,
    oninput: (event) => {
      set(event.target.value);
      unmarkField(key, event.target);
    },
  });
  el.readOnly = !M.canSubmit(page.state);
  return el;
}

function field(key, value, label, set, inputmode) {
  return h("div", { class: "field" }, input(key, value, label, set, inputmode), errorOf(key));
}

// ---- the two choices, with the Settings page's figures beside each option

// Each option is named with its group (個股占比 20%, 長期趨勢規則 啟用): the radios sit in a table, so a screen reader
// does not always say the group's name.
function radio(group, value, labelText, checked, onchange) {
  const el = h("input", { type: "radio", name: group, value, "data-key": `${group}:${value}`, onchange,
    "aria-label": U.choice(group === "share" ? S.section.shares : S.section.trend, labelText) });
  el.checked = checked;
  el.disabled = !M.canSubmit(page.state);
  return h("label", { class: "field-radio" }, el, h("span", { class: "field-text" }, labelText));
}

function choices(vm) {
  const f = page.form;
  return [
    h("h3", { id: "setup-share" }, S.section.shares),
    h("div", { role: "radiogroup", "aria-labelledby": "setup-share", "aria-invalid": page.errors.share ? "true" : null },
      shareTable(vm.shares, {
        lead: (r) => radio("share", String(r.value), r.share, f.share === String(r.value), () => { f.share = String(r.value); unmark("share"); }),
        act: null,
      })),
    errorOf("share"),
    h("h3", { id: "setup-trend" }, S.section.trend),
    h("div", { role: "radiogroup", "aria-labelledby": "setup-trend", "aria-invalid": page.errors.trend ? "true" : null },
      trendTable(vm.trend, {
        lead: (r) => {
          const value = r.on ? "on" : "off";
          // the share figures follow the trend rule chosen: redraw, focus kept on this option
          return radio("trend", value, r.label, f.trend === value, () => { f.trend = value; unmark("trend"); draw(`trend:${value}`); });
        },
        act: null,
      })),
    errorOf("trend"),
  ];
}

// ---- the rows of holdings and other assets

function removeButton(list, i, label) {
  return h("div", { class: "act" }, h("button", {
    type: "button", class: "icon-button", "aria-label": U.rowLabel(U.removeRow, i + 1), "data-key": `remove:${label}:${i}`,
    disabled: !M.canSubmit(page.state),
    onclick: () => {
      list.splice(i, 1);
      dropMarks(label);
      const next = list.length ? Math.min(i, list.length - 1) : null;
      draw(next === null ? `add:${label}` : `remove:${label}:${next}`);
    },
  }, icon("close")));
}

function addButton(list, label, blank) {
  return h("button", {
    type: "button", class: "btn-neutral setup-add", "data-key": `add:${label}`, disabled: !M.canSubmit(page.state),
    onclick: () => {
      list.push(blank());
      draw(`${label}[${list.length - 1}].${label === "holdings" ? "code" : "key"}`);
    },
    // two buttons read 新增一列: each says what it adds
    "aria-label": U.addRowOf(label === "holdings" ? U.section.holdings : U.section.others),
  }, icon("plus"), U.addRow);
}

function rowsOf(label, fields, blank) {
  const list = page.form[label];
  return h("div", { class: "setup-table" },
    list.length ? h("div", { class: `row head setup-${label}`, "aria-hidden": "true" }, fields.map(([, title]) => h("div", null, title)), h("div")) : null,
    list.map((r, i) => h("div", { class: `row setup-${label}` },
      fields.map(([name, title, mode]) => field(`${label}[${i}].${name}`, r[name], U.rowLabel(title, i + 1), (v) => { r[name] = v; }, mode)),
      removeButton(list, i, label))),
    addButton(list, label, blank));
}

const HOLDING_FIELDS = [["code", U.head.code], ["shares", U.head.shares, "numeric"], ["cost", U.head.cost, "decimal"], ["buy_date", U.head.buyDate]];
const OTHER_FIELDS = [["key", U.head.key], ["name", U.head.name], ["shares", U.head.shares, "decimal"], ["value", U.head.value, "decimal"]];

// A field's mark goes as soon as its value changes (in place: focus and caret stay).
function unmarkField(key, el) {
  if (!page.errors[key]) return;
  delete page.errors[key];
  el.removeAttribute("aria-invalid");
  el.removeAttribute("aria-describedby");
  const message = el.parentElement && el.parentElement.querySelector(".field-error");
  if (message) message.remove();
}

// A choice made: its group's mark goes (in place).
function unmark(key) {
  if (!page.errors[key]) return;
  delete page.errors[key];
  const message = [...page.root.querySelectorAll(".field-error")].find((e) => e.id === `err-${key}`);
  if (message) message.remove();
  const group = page.root.querySelector(`[aria-labelledby='setup-${key}']`);
  if (group) group.removeAttribute("aria-invalid");
}

// Rows of a list moved: their marks no longer belong to them.
function dropMarks(label) {
  for (const key of Object.keys(page.errors)) if (key.startsWith(`${label}[`)) delete page.errors[key];
}

// ---- the form and the confirmation

function confirmBody(rows) {
  return h("div", { class: "fields" },
    rows.map(([label, value]) => (label
      ? h("p", { class: "form-fact" }, h("span", { class: "field-label" }, label), h("span", null, value))
      : h("p", { class: "form-line" }, value))),
    h("p", { class: "form-line plain" }, T.setupConfirm));
}

const submit = guard(async () => {
  if (!M.canSubmit(page.state)) return;
  const listDay = page.state.data["/api/setup"].list_day;
  const out = M.payload(page.form, listDay);
  if (out.errors) {
    page.errors = out.errors;
    draw(null);
    const first = page.root.querySelector("[aria-invalid='true'] input, input[aria-invalid='true']");
    if (first) first.focus();
    return;
  }
  page.errors = {};
  draw();
  const confirmed = await dialog({
    title: U.confirmTitle,
    body: confirmBody(M.confirmLines(out.payload, listDay, page.env.today)),
    submit: { label: U.confirmSubmit, run: async () => null },
  });
  if (confirmed) dispatch({ type: "submit", payload: out.payload, rows: out.rows });
});

function formView() {
  const s = page.state;
  const vm = M.build(s.data, { today: page.env.today, trend: page.form.trend });
  const open = M.canSubmit(s);
  let status = null;
  if (s.name === "submitting") status = h("p", { class: "setup-status" }, U.submitting);
  else if (s.name === "unknown" && s.outcome === "checking") status = h("p", { class: "setup-status" }, U.checking);
  else if (s.name === "unknown" && s.outcome === "unread") {
    status = h("div", { class: "setup-status" }, problemLine(U.unread),
      h("button", { type: "button", class: "btn-neutral", "data-key": "reread", onclick: () => dispatch({ type: "reread-again" }) }, U.reread));
  }
  return h("form", { class: "setup", novalidate: true, onsubmit: (event) => { event.preventDefault(); submit(); } },
    h("h2", { class: "setup-basis" }, vm.basis),
    choices(vm),
    h("h3", null, U.section.holdings),
    rowsOf("holdings", HOLDING_FIELDS, M.blankHolding),
    h("h3", null, U.section.cash),
    h("div", { class: "setup-cash" }, field("cash", page.form.cash, U.cash, (v) => { page.form.cash = v; }, "decimal")),
    h("h3", null, U.section.others),
    rowsOf("others", OTHER_FIELDS, M.blankOther),
    h("div", { class: "setup-lines", role: "status" }, page.lines.map(problemLine)),
    status,
    h("div", { class: "setup-submit" },
      h("button", { type: "submit", class: "btn", "data-key": "submit", disabled: !open }, U.submit)));
}

function view() {
  const s = page.state;
  if (s.name === "downloading") return line(T.downloading);
  if (s.name === "listing") return line(U.listing);
  if (s.name === "nodata") {
    return h("div", { class: "setup-nodata" }, h("div", { class: "setup-lines" }, s.lines.map(problemLine)),
      h("button", { type: "button", class: "btn-neutral", "data-key": "retry", onclick: () => dispatch({ type: "retry" }) }, U.retry));
  }
  if (s.name === "unknown" && s.outcome === "written") {
    return h("div", { class: "setup-nodata" }, h("p", null, U.written(s.count)),
      h("button", { type: "button", class: "btn-neutral", "data-key": "continue", onclick: () => dispatch({ type: "continue" }) }, U.continue));
  }
  if (s.name === "done" || s.name === "stopped") return null;
  return formView();
}

// Redraws the page; focus goes to the element with `key` (or stays on the one that had it, by its key).
function draw(key) {
  const active = document.activeElement;
  const keep = key === undefined && active && page.root.contains(active) ? active.dataset.key : key;
  const v = view();
  clear(page.root);
  if (v) page.root.append(v);
  const target = keep ? [...page.root.querySelectorAll("[data-key]")].find((e) => e.dataset.key === keep) : null;
  if (target && !target.disabled) target.focus();
}

// ---- the flow

// The state just entered: what it carries for the form (marks and lines of a refusal or of an answer that wrote
// nothing), and the focus it starts with.
function entered(s) {
  if (s.name === "refused") {
    const r = M.refusal(s.problems, s.rows);
    page.errors = r.errors;
    page.lines = r.lines;
    return Object.keys(r.errors).length ? null : "submit";
  }
  if (s.name === "ready") {
    page.lines = s.lines;
    return undefined;
  }
  if (s.name === "nodata") return "retry";
  if (s.name === "unknown" && s.outcome === "written") return "continue";
  if (s.name === "unknown" && s.outcome === "unread") return "reread";
  return undefined;
}

async function advance() {
  if (page.running) return;
  page.running = true;
  try {
    for (;;) {
      const s = page.state;
      const focus = entered(s);
      draw(focus);
      if (s.name === "refused" && focus === null) {
        const first = page.root.querySelector("input[aria-invalid='true']");
        if (first) first.focus();
      }
      if (s.name === "done") return page.env.done(s.result);
      if (s.name === "stopped") return page.env.reopen();
      const busy = BUSY.has(s.name);
      if (busy) page.env.busy(true);
      let event;
      try {
        event = await M.run(s, page.env);
      } finally {
        if (busy) page.env.busy(false);
      }
      if (!event) return;
      page.state = M.step(s, event);
    }
  } finally {
    page.running = false;
  }
}

function dispatch(event) {
  const next = M.step(page.state, event);
  if (next === page.state) return;
  page.state = next;
  advance();
}

export function start(root, env) {
  page.root = root;
  page.env = env;
  page.state = { name: "downloading" };
  page.form = M.emptyForm();
  page.errors = {};
  page.lines = [];
  advance();
}
