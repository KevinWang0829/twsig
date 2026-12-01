// The one dialog every page uses, and guard() for every button that writes. Importing this file touches no DOM.
//
// dialog({title, body, submit: {label, run}, cancel}) -> Promise<boolean>
//   title: the heading (it also names the dialog); body: an Element; cancel: the cancel button's label (optional).
//   run() -> Promise<string[] | null>: lines keep the dialog open and are shown above the buttons as received
//   (focus goes to the submit button); an empty list keeps it open with no lines and leaves focus where run() put
//   it (a field marked invalid, say); null closes it. The promise answers true when it closed after a submit, false
//   when it was cancelled.
// While run() is going the buttons are disabled and Esc does nothing. Focus moves into the dialog on open (the
// first field, else the submit button), Tab stays inside, and focus returns to the opener on close. The page
// behind does not scroll. Only one dialog is open at a time: opening a second one throws.
import { T } from "../text.js";
import { h, clear } from "./dom.js";
import { icon } from "./icon.js";

// guard(fn) -> fn': while a call of fn' is still pending, calling fn' again gives that same promise and fn does
// not run again.
export function guard(fn) {
  let pending = null;
  return function guarded(...args) {
    if (pending) return pending;
    let started;
    try {
      started = Promise.resolve(fn.apply(this, args));
    } catch (error) {
      started = Promise.reject(error);
    }
    pending = started.finally(() => { pending = null; });
    return pending;
  };
}

// Where Tab should send focus, or null to let the browser move it: past the last element back to the first (and
// the reverse with Shift), and back inside when focus is outside the list.
export function nextFocus(list, current, backwards) {
  if (list.length === 0) return null;
  const at = list.indexOf(current);
  if (at === -1) return backwards ? list[list.length - 1] : list[0];
  if (!backwards && at === list.length - 1) return list[0];
  if (backwards && at === 0) return list[list.length - 1];
  return null;
}

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), "
  + "textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";
const FIELDS = "input:not([disabled]), select:not([disabled]), textarea:not([disabled])";

let serial = 0;

// The one open dialog: {dismiss}. claim() throws when one is open; release() frees the slot only for its own entry.
let current = null;
export const slot = {
  claim(entry) {
    if (current) throw new Error("a dialog is already open");
    current = entry;
  },
  release(entry) {
    if (current === entry) current = null;
  },
};

export function isOpen() {
  return current !== null;
}

// One listener told after any dialog has closed (the app does a re-read a return left pending, N6).
let closedListener = null;
export function onClosed(fn) {
  closedListener = fn;
}

// Takes away whatever dialog is open (the app must be reopened, say), at once, even while it is sending: the slot
// and the page agree afterwards.
export function closeAll() {
  const entry = current;
  current = null;
  if (entry) entry.dismiss();
}

export function problemLine(line) {
  return h("p", { class: "alert-line" }, icon("alert"), h("span", null, line));
}

// The same line with a close button at its end (the header's lines): onClose takes it away.
export function closableLine(line, onClose, key) {
  return h("div", { class: "alert-line closable" }, icon("alert"), h("span", null, line),
    h("button", { type: "button", class: "line-close", "data-key": key, "aria-label": T.dismissLine(line), title: T.dismiss,
      onclick: onClose }, icon("close")));
}

export function dialog({ title, body, submit, cancel }) {
  const entry = { dismiss: () => teardown(false) };
  slot.claim(entry);
  const root = document.getElementById("dialog-root");
  const opener = document.activeElement;
  const titleId = `dialog-title-${++serial}`;
  let busy = false;
  let finish;
  const closed = new Promise((resolve) => { finish = resolve; });

  const problems = h("div", { class: "dialog-problems", role: "status" });
  const cancelButton = h("button", { type: "button", class: "btn-quiet", onclick: () => close(false) },
    cancel || T.cancel);
  const submitButton = h("button", { type: "submit", class: "btn" }, submit.label);
  const form = h("form", { class: "dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": titleId,
    novalidate: true, onsubmit: (event) => { event.preventDefault(); send(); } },
  h("h2", { id: titleId }, title),
  body,
  problems,
  h("div", { class: "dialog-buttons" }, cancelButton, submitButton));
  const backdrop = h("div", { class: "dialog-backdrop" }, form);

  function setBusy(value) {
    busy = value;
    submitButton.disabled = value;
    cancelButton.disabled = value;
    form.setAttribute("aria-busy", value ? "true" : "false");
  }

  const send = guard(async () => {
    setBusy(true);
    let lines;
    try {
      lines = await submit.run();
    } finally {
      setBusy(false);
    }
    if (Array.isArray(lines)) {
      clear(problems);
      problems.append(...lines.map(problemLine));
      if (lines.length > 0) submitButton.focus();
      return;
    }
    close(true);
  });

  function keydown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      if (!busy) close(false);
    } else if (event.key === "Tab") {
      const target = nextFocus([...form.querySelectorAll(FOCUSABLE)], document.activeElement, event.shiftKey);
      if (target) {
        event.preventDefault();
        target.focus();
      }
    }
  }

  let gone = false;
  function teardown(submitted) {
    if (gone) return;
    gone = true;
    slot.release(entry);
    document.removeEventListener("keydown", keydown, true);
    backdrop.remove();
    document.body.classList.remove("modal-open");
    finish(submitted);
    if (closedListener) closedListener();
  }

  function close(submitted) {
    if (busy || gone) return;
    teardown(submitted);
    if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus();
  }

  root.append(backdrop);
  document.addEventListener("keydown", keydown, true);
  document.body.classList.add("modal-open");
  (form.querySelector(FIELDS) || submitButton).focus();
  return closed;
}
