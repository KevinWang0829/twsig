// A row's secondary actions and putting focus back after one, shared by every page. DOM helpers only; importing
// this file touches no DOM.
import { T } from "../text.js";
import { h } from "./dom.js";
import { icon } from "./icon.js";
import { toggleMenu } from "./menu.js";
import { stockLabel } from "./stock.js";

// A quiet text button acting on a stock: its accessible name says which stock.
export function quiet(label, s, key, onclick) {
  return h("button", { type: "button", class: "btn-quiet", "data-key": key, "aria-label": T.act.on(label, stockLabel(s)), onclick }, label);
}

// A row's secondary actions, from one list [{label, key, run(focusKey)}]: on a wide window quiet text buttons in the
// row's own column; on a narrow one (CSS) a single more button opening a menu of the same actions, each item named
// like its wide button. Focus comes back to the pressed button's key, or to the more button's when the action was
// chosen from its menu.
export function rowActions(s, actions, moreKey) {
  if (actions.length === 0) return null;
  const more = h("button", {
    type: "button", class: "more", "data-key": moreKey, "aria-label": T.act.on(T.act.more, stockLabel(s)),
    "aria-haspopup": "menu", "aria-expanded": "false",
    onclick: () => toggleMenu(more, actions.map((a) => ({
      label: a.label, ariaLabel: T.act.on(a.label, stockLabel(s)), run: () => a.run(moreKey),
    }))),
  }, icon("more"));
  return h("div", { class: "act" },
    h("div", { class: "act-wide" }, actions.map((a) => quiet(a.label, s, a.key, () => a.run(a.key)))),
    more);
}

// Focus goes back to the control with this key under `root` when the re-read drew it again (and it is shown at this
// width), else to the page heading. `options` goes to focus(): a re-read nobody asked for passes preventScroll, so the
// page stays where the reader left it.
export function focusBack(root, key, options) {
  const found = key && root
    ? [...root.querySelectorAll("[data-key]")].find((e) => e.dataset.key === key && e.getClientRects().length > 0)
    : null;
  const target = found || document.querySelector("#top h1");
  if (target) target.focus(options);
}
