// A stock as the pages show it. DOM helpers only; importing this file touches no DOM.
import { h } from "./dom.js";

function parts(s) {
  return [h("span", { class: "stock-name", title: s.name }, s.name), s.named ? h("span", { class: "stock-code" }, s.code) : null];
}

// Its name with the code beside it in secondary text, or the code alone when it has no name.
export function stock(s) {
  return h("div", { class: "stock" }, parts(s));
}

// The same as a link to the stock's detail view; key: its data-key, so focus can come back to it.
export function stockLink(s, href, key) {
  return h("a", { class: "stock stock-link", href, "data-key": key }, parts(s));
}

// A link when the stock has a detail view to open (href), else the plain stock.
export function stockMaybeLink(s, href, key) {
  return typeof href === "string" && href !== "" ? stockLink(s, href, key) : stock(s);
}

// The same as one line of text (a label, a dialog title).
export function stockLabel(s) {
  return s.named ? `${s.name} ${s.code}` : s.name;
}
