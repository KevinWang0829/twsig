// The figures of a stock's detail view, shared by the Holdings and the Candidates pages (and the Help page's levels). DOM helpers only; importing
// this file touches no DOM.
import { h } from "./dom.js";

// One row of figures, a label over each value: [[label, value]].
export function figures(rows) {
  return h("div", { class: "market" }, rows.map(([labelText, value]) => h("div", { class: "figure" },
    h("div", { class: "figure-label" }, labelText), h("div", null, value))));
}

// A fact block (model/holdings.js Fact): its title and its figures.
export function factBlock(f) {
  return [h("h3", null, f.title), figures(f.rows)];
}
