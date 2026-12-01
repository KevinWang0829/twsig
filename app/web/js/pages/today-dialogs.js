// The three dialogs of the Today page: recording fills, the self-manage confirmation and confirming a corporate
// action. DOM only: what is sent and what is shown afterwards is decided by model/fills.js and model/actions.js.
// Each returns the dialog's promise; the page puts focus back afterwards. Each reads the server's today before it
// opens (app.ready: it does not open when that read fails) and again before it builds its events (ruling R31).
// fillField is the one field of a fill, shared with the Today page's inspector (its form of one row).
import { T } from "../text.js";
import { h, clear } from "../ui/dom.js";
import { dialog } from "../ui/dialog.js";
import { stock, stockLabel } from "../ui/stock.js";
import * as E from "../model/events.js";
import * as fills from "../model/fills.js";
import * as A from "../model/actions.js";

// ---- recording fills

// One field of a row's fill: its 14px label over its input, the phrase of a mistake under it. ids: {n, prefix} (a
// counter and what the ids start with, so two forms on screen never share an id).
export function fillField(row, name, value, error, ids) {
  const id = `${ids.prefix || "fill"}-${ids.n++}`;
  const input = h("input", {
    type: "text",
    name: `${row.id}.${name}`,
    value,
    autocomplete: "off",
    spellcheck: "false",
    inputmode: name === "date" ? "text" : name === "price" ? "decimal" : "numeric",
    "aria-label": T.act.on(T.fill.field[name], stockLabel(row)),
    "aria-invalid": error ? "true" : null,
    "aria-describedby": error ? `${id}-error` : null,
  });
  return {
    input,
    el: h("label", { class: "field" },
      h("span", { class: "field-label", "aria-hidden": "true" }, T.fill.field[name]),
      input,
      error ? h("span", { class: "field-error", id: `${id}-error` }, error) : null),
  };
}

// options.only: a row's id; the dialog then offers that row alone (recording one trade from its own row).
export async function fillDialog(app, data, options = {}) {
  if (!(await app.ready())) return false;
  const ctx = { today: app.today };
  const only = typeof options.only === "string" ? options.only : undefined;
  let current = data;
  let rows = fills.rows(current, ctx, only);
  let inputs = Object.fromEntries(rows.map((r) => [r.id, { ...r.fields }]));
  let inputEls = {};
  const body = h("div", { class: "fills" });

  function draw(errors) {
    inputEls = {};
    const ids = { n: 0 };
    clear(body).append(...rows.map((row) => {
      inputEls[row.id] = {};
      const fields = Object.keys(row.fields).map((name) => {
        const f = fillField(row, name, inputs[row.id][name], errors[row.id] && errors[row.id][name], ids);
        inputEls[row.id][name] = f.input;
        return f.el;
      });
      return h("div", { class: "fill-row" },
        h("div", { class: "fill-stock" }, h("span", { class: `verb ${row.side}` }, row.verb), stock(row)),
        h("div", { class: "fill-fields" }, fields));
    }));
  }

  function readInputs() {
    for (const [id, els] of Object.entries(inputEls)) {
      for (const [name, input] of Object.entries(els)) inputs[id][name] = input.value;
    }
  }

  function readOnly(value) {
    for (const input of body.querySelectorAll("input")) input.readOnly = value;
  }

  draw({});
  return dialog({
    title: T.fill.title,
    body,
    submit: {
      label: T.fill.submit,
      run: async () => {
        readInputs();
        readOnly(true);
        let result;
        try {
          result = await fills.submit(rows, inputs, { data: current, ctx, post: app.post, reload: app.reload, freshToday: app.freshToday });
        } finally {
          readOnly(false);
        }
        const next = fills.after(rows, inputs, result, ctx, only);
        if (next.close) return null;
        if (result.reread) current = result.data;
        rows = next.rows;
        inputs = next.inputs;
        draw(next.errors || {});
        const invalid = body.querySelector("[aria-invalid='true']");
        if (invalid) invalid.focus();
        return next.lines;
      },
    },
  });
}


// ---- self-managing a sale

export async function manageDialog(app, row) {
  if (!(await app.ready())) return false;
  return dialog({
    title: T.act.manageTitle(stockLabel(row)),
    body: h("p", null, T.act.manageConfirm),
    submit: {
      label: T.act.manage,
      run: async () => {
        const t = await app.freshToday();
        if (t.today === null) return t.lines;
        const r = await app.act(E.manage({ code: row.item.code, mode: "self", today: t.today }));
        return r.ok ? null : A.linesOf(r);
      },
    },
  });
}

// ---- confirming a corporate action

export async function ackDialog(app, a, data) {
  if (!(await app.ready())) return false;
  let current = data;
  const gone = { dividend: false, lots: new Set() };
  let fields;
  let amountInput = null;
  let lotInputs = {};
  const typed = { amount: "", lots: {} };
  const body = h("div", { class: "fields" });

  function fieldsNow() {
    const f = A.ackFields(a.action, current && current["/api/book"], app.today);
    return { amount: f.amount && !gone.dividend, lots: f.lots.filter((l) => !gone.lots.has(l.lot)) };
  }

  function input(value, label, error, id) {
    return h("input", {
      type: "text", value, autocomplete: "off", spellcheck: "false", inputmode: "decimal", "aria-label": label,
      "aria-invalid": error ? "true" : null, "aria-describedby": error ? `${id}-error` : null,
    });
  }

  function draw(errors) {
    fields = fieldsNow();
    lotInputs = {};
    amountInput = null;
    const parts = [];
    if (fields.amount) {
      amountInput = input(typed.amount, T.ack.amount, errors.amount, "ack-amount");
      parts.push(h("label", { class: "field" }, h("span", { class: "field-label", "aria-hidden": "true" }, T.ack.amount), amountInput,
        errors.amount ? h("span", { class: "field-error", id: "ack-amount-error" }, errors.amount) : null));
    }
    if (fields.lots.length) {
      parts.push(h("div", { class: "field-label" }, T.ack.newShares));
      fields.lots.forEach((l, i) => {
        const error = errors.lots && errors.lots[l.lot];
        lotInputs[l.lot] = input(typed.lots[l.lot] || "", T.act.on(T.ack.newShares, l.label), error, `ack-lot-${i}`);
        parts.push(h("label", { class: "field field-inline" },
          h("span", { class: "field-text", "aria-hidden": "true" }, l.label), lotInputs[l.lot],
          error ? h("span", { class: "field-error", id: `ack-lot-${i}-error` }, error) : null));
      });
    }
    clear(body).append(...parts);
  }

  function readInputs() {
    if (amountInput) typed.amount = amountInput.value;
    for (const [lot, el] of Object.entries(lotInputs)) typed.lots[lot] = el.value;
  }

  draw({});
  return dialog({
    title: T.ack.title(stockLabel(a), a.label),
    body,
    submit: {
      label: T.act.confirm,
      run: async () => {
        readInputs();
        const t = await app.freshToday();
        if (t.today === null) return t.lines;
        const built = A.ackEvents(a.action, fields, typed, t.today);
        if (built.errors) {
          draw(built.errors);
          const invalid = body.querySelector("[aria-invalid='true']");
          if (invalid) invalid.focus();
          return [];
        }
        for (const el of body.querySelectorAll("input")) el.readOnly = true;
        let out;
        try {
          out = await A.send(built.events, { data: current, post: app.post, reload: app.reload, recalc: app.recalc, settled: app.settled });
        } finally {
          for (const el of body.querySelectorAll("input")) el.readOnly = false;
        }
        const next = A.ackAfter(built.events, out);
        if (next.close) return null;
        current = A.nextData(current, out);
        if (next.dividend) {
          gone.dividend = true;
          typed.amount = "";
        }
        for (const lot of next.lots) gone.lots.add(lot);
        draw({});
        return next.lines;
      },
    },
  });
}
