// The reconciliation dialogs of the Holdings page, all drawn from one description (model/reconcile.js): its facts,
// its fields and the events it builds. DOM only: what is checked and built is the form's, what is sent goes through
// actions.send (the page is re-read afterwards; a recalculation, when an event needs it, then runs in the background and
// re-reads the page when it ends), and what is shown after an
// answer is reconcile.outcome. Returns the dialog's promise; the page puts focus back afterwards.
import { T } from "../text.js";
import { h, clear } from "../ui/dom.js";
import { dialog } from "../ui/dialog.js";
import * as A from "../model/actions.js";
import * as R from "../model/reconcile.js";

let serial = 0;

function inputOf(field, value, error, id) {
  return h("input", {
    type: "text", name: field.name, value: typeof value === "string" ? value : "", autocomplete: "off", spellcheck: "false",
    inputmode: field.inputmode || "text", "aria-label": field.group ? T.act.on(field.label, field.group) : field.label,
    "aria-invalid": error ? "true" : null, "aria-describedby": error ? `${id}-error` : null,
  });
}

// A two-row text area for a sentence: Enter makes a new line; Cmd/Ctrl+Enter sends the form.
function areaOf(field, value, error, id) {
  const area = h("textarea", {
    name: field.name, rows: "2", spellcheck: "false", "aria-label": field.label,
    "aria-invalid": error ? "true" : null, "aria-describedby": error ? `${id}-error` : null,
    onkeydown: (event) => {
      if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && area.form) {
        event.preventDefault();
        area.form.requestSubmit();
      }
    },
  });
  area.value = typeof value === "string" ? value : "";
  return area;
}

function errorOf(error, id) {
  return error ? h("span", { class: "field-error", id: `${id}-error` }, error) : null;
}

// What a form is drawn from after a send: the events it builds from stay those of `current` (actions.nextData: the
// re-read ledger only when it could be read), while the book it shows is the re-read one whenever that was read.
function shown(current, out) {
  return A.readable(out.data, "/api/book") ? { ...current, "/api/book": out.data["/api/book"] } : current;
}

// make(data) -> Form; data: what the page was drawn from (the re-read after a send replaces it). The server's today
// is read before the dialog opens (it does not open when that read fails) and again before each submit builds its
// events: when the day changed meanwhile the form is made again with it (ruling R31).
// A Form with step(values, reviewed) is sent in two steps (model/settings.js feeForm): the first press shows its
// review line in the dialog and renames the submit; the second press sends; typing in between goes back to step one.
export async function formDialog(app, make, data) {
  if (!(await app.ready())) return false;
  let current = data;
  let madeFrom = current;
  let madeOn = app.today;
  let form = make(madeFrom);
  let values = { ...form.initial };
  const els = {};
  const body = h("div", { class: "fields" });
  // the two-step review: the key the user confirmed, and the line that shows the change
  let reviewed = null;
  const review = h("p", { class: "form-line plain", role: "status" });
  const submitButton = () => body.closest("form").querySelector("button[type='submit']");
  function unreview() {
    if (reviewed === null) return;
    reviewed = null;
    review.remove();
    submitButton().textContent = form.submit;
  }
  body.addEventListener("input", unreview);
  // facts that follow what is typed (form.factsFor) are drawn again as a field changes; the fields stay as they are
  const factsEl = h("div", { class: "fields" });
  function drawFacts() {
    const lineClass = form.plainLines ? "form-line plain" : "form-line";
    const facts = form.factsFor ? form.factsFor(values) : form.facts;
    clear(factsEl).append(...facts.map(([label, value]) => h("p", { class: label ? "form-fact" : lineClass },
      label ? h("span", { class: "field-label" }, label) : null, h("span", null, value))));
    factsEl.hidden = facts.length === 0;
  }
  body.addEventListener("input", () => {
    if (!form.factsFor) return;
    read();
    drawFacts();
  });

  function read() {
    for (const [name, el] of Object.entries(els)) {
      if (el.type === "checkbox") values[name] = el.checked;
      else if (el.type === "radio-group") values[name] = el.value;
      else values[name] = el.value;
    }
  }

  // A change of a choice or a box may change the fields (a sale has a tax, a takeover buy no fee): redraw, focus kept.
  function changed(name) {
    read();
    draw({});
    const el = els[name];
    const target = el && el.type === "radio-group" ? el.checkedInput : el;
    if (target) target.focus();
  }

  function fieldEl(field, errors) {
    const id = `form-${++serial}`;
    const error = errors[field.name];
    if (field.kind === "check") {
      const box = h("input", { type: "checkbox", name: field.name, onchange: () => changed(field.name),
        "aria-label": field.group ? T.act.on(field.label, field.group) : null });
      box.checked = values[field.name] === true;
      els[field.name] = box;
      return h("label", { class: "field-check" }, box, h("span", { class: "field-text" }, field.label),
        field.aside ? h("span", { class: "field-aside" }, field.aside) : null);
    }
    if (field.kind === "choice") {
      const group = { type: "radio-group", value: values[field.name], checkedInput: null };
      const radios = field.options.map((o) => {
        const radio = h("input", { type: "radio", name: `${id}-${field.name}`, value: o.value,
          onchange: () => { group.value = o.value; changed(field.name); } });
        radio.checked = values[field.name] === o.value;
        if (radio.checked) group.checkedInput = radio;
        return h("label", { class: "field-radio" }, radio, h("span", { class: "field-text" }, o.label));
      });
      els[field.name] = group;
      return h("div", { class: "field", role: "radiogroup", "aria-labelledby": `${id}-label` },
        h("span", { class: "field-label", id: `${id}-label` }, field.label),
        h("div", { class: "field-radios" }, radios));
    }
    const input = field.kind === "area" ? areaOf(field, values[field.name], error, id) : inputOf(field, values[field.name], error, id);
    els[field.name] = input;
    return h("label", { class: "field" }, h("span", { class: "field-label", "aria-hidden": "true" }, field.label), input, errorOf(error, id));
  }

  function draw(errors) {
    for (const k of Object.keys(els)) delete els[k];
    drawFacts();
    const parts = [factsEl];
    let group = null;
    let box = null;
    for (const field of form.fieldsFor(values)) {
      if (field.group !== group) {
        group = field.group;
        box = group ? h("div", { class: "field-group" }, h("div", { class: "field-group-label" }, group)) : null;
        if (box) parts.push(box);
      }
      const el = fieldEl(field, errors);
      if (box) box.append(el);
      else parts.push(el);
    }
    clear(body).append(...parts);
  }

  // The marks of an earlier attempt go as soon as the form is sent again (in place: focus stays where it is).
  function clearErrors() {
    for (const el of body.querySelectorAll(".field-error")) el.remove();
    for (const el of body.querySelectorAll("[aria-invalid]")) {
      el.removeAttribute("aria-invalid");
      el.removeAttribute("aria-describedby");
    }
  }

  function readOnly(on) {
    for (const el of body.querySelectorAll("input, textarea")) {
      if (el.type === "text" || el.tagName === "TEXTAREA") el.readOnly = on;
      else el.disabled = on;
    }
  }

  draw({});
  return dialog({
    title: form.title,
    body,
    submit: {
      label: form.submit,
      run: async () => {
        read();
        clearErrors();
        const t = await app.freshToday();
        if (t.today === null) return t.lines;
        if (t.today !== madeOn) {
          madeOn = t.today;
          form = make(madeFrom);
        }
        let built;
        if (form.step) {
          const st = form.step(values, reviewed);
          if (st.kind === "review") {
            reviewed = st.key;
            review.textContent = st.line;
            body.append(review);
            submitButton().textContent = st.submit;
            return [];
          }
          unreview();
          built = st.kind === "errors" ? { errors: st.errors } : { events: st.kind === "send" ? st.events : [] };
        } else {
          built = form.build(values);
        }
        if (built.errors) {
          draw(built.errors);
          const invalid = body.querySelector("[aria-invalid='true']");
          if (invalid) invalid.focus();
          return [];
        }
        if (built.events.length === 0) return null;
        readOnly(true);
        let out;
        try {
          out = await A.send(built.events, { data: current, post: app.post, reload: app.reload, recalc: app.recalc, settled: app.settled });
        } finally {
          readOnly(false);
        }
        const next = R.outcome(built.events, out);
        // recorded, but the re-read book may still show something else (a later-dated line wins): say so, stay open
        const lines = next.close && form.verify ? form.verify(built.events, out.data) : next.lines;
        if (next.close && lines.length === 0) return null;
        current = A.nextData(current, out);
        madeFrom = shown(current, out);
        form = make(madeFrom);
        if (next.close || !next.keep) values = { ...form.initial };
        draw({});
        return lines;
      },
    },
  });
}
