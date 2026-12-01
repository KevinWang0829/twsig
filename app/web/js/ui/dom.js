// Small DOM helpers. Data enters the page only as text nodes made here, never as markup.
// Importing this file touches no DOM.
import { T } from "../text.js";

// h("div", {class: "row", "aria-label": x, onclick: fn}, child, "text", ...) -> Element
// An on<event> attribute must be a function (a string would become an inline handler) or it throws.
// Children are nodes or values; strings and numbers become text nodes; null, undefined and false are skipped.
export function h(tag, attrs, ...children) {
  for (const [name, value] of Object.entries(attrs || {})) {
    if (name.startsWith("on") && value !== null && value !== undefined && value !== false && typeof value !== "function") {
      throw new TypeError(`${name} must be a function, not ${typeof value}`);
    }
  }
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on") && typeof value === "function") {
      el.addEventListener(name.slice(2), value);
    } else if (name === "class") {
      el.className = value;
    } else {
      el.setAttribute(name, value === true ? "" : String(value));
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) append(el, child);
    else el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function clear(el) {
  el.replaceChildren();
  return el;
}

// A value to show: a missing one (null, undefined, NaN, Infinity) is a dash, never "null", "undefined" or "NaN".
export function text(value) {
  if (value === null || value === undefined) return T.dash;
  if (typeof value === "number" && !Number.isFinite(value)) return T.dash;
  return String(value);
}
