// A long list drawn by its first rows with a quiet toggle for all of them (the Candidates page's ranking, the
// Scorecard page's items). DOM helpers only; importing this file touches no DOM.
//
//   longList({rows, cut, row, isAll, flip, key, cls}) -> [rowsElement, toggleButton]
//   cut(rows, all) -> {rows, toggle} (model/cut.js); row(r) -> Node; isAll() -> the page's kept choice; flip()
//   changes it. The rows are made in one pass into a fragment and put in place at once; the toggle keeps focus.
import { h, clear } from "./dom.js";

export function longList({ rows, cut, row, isAll, flip, key, cls }) {
  const box = h("div", cls ? { class: cls } : null);
  const toggle = h("button", { type: "button", class: "btn-quiet toggle", "data-key": key });
  function fill() {
    const shown = cut(rows, isAll());
    const fragment = document.createDocumentFragment();
    for (const r of shown.rows) fragment.append(row(r));
    clear(box).append(fragment);
    toggle.textContent = shown.toggle;
    toggle.hidden = shown.toggle === "";
  }
  toggle.addEventListener("click", () => {
    flip();
    fill();
  });
  fill();
  return [box, toggle];
}
