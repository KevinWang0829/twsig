// A long list shown by its first rows, all of them on request (the Candidates page's ranking, the Scorecard page's
// items). Pure: no DOM.
//   cutRows(rows, all, showAll(n), onlyTop(n)) -> {rows, toggle}: the first TOP rows unless `all`; toggle: the
//   button's label (showAll with the count, or onlyTop with TOP), "" when the list is not longer than TOP.

export const TOP = 50;

export function cutRows(rows, all, showAll, onlyTop) {
  const longer = rows.length > TOP;
  return {
    rows: all || !longer ? rows : rows.slice(0, TOP),
    toggle: !longer ? "" : all ? onlyTop(TOP) : showAll(rows.length),
  };
}
