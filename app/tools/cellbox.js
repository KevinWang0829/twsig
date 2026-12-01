// Cell-box check for the render review (a development tool: no page loads it).
//
// Paste the whole file into the page (DevTools console, or a browser tool's JavaScript execution); the value of the
// expression is a list of offenders, empty when every table is clean. For every row (`.row`) on the page and every
// visible cell (`.row > *`), it compares the boxes of the text inside the cell (a Range over each text node,
// getClientRects) with the cell's own box:
//   - "leaves cell": a piece of text extends more than 1px past the cell's left or right edge;
//   - "overlaps cell N": text of two sibling cells overlaps by more than 1px.
// Text that an element inside the cell clips on purpose (overflow other than visible, e.g. a name with an ellipsis)
// is measured as clipped, so an ellipsized name is not an offender. Each offender names the row's text, the cell's
// index among the row's visible cells and the text concerned.
(() => {
  const SLACK = 1;
  const visible = (el) => el.getClientRects().length > 0;
  // The text boxes inside a cell, each cut to the boxes of the clipping elements between it and the cell.
  const textBoxes = (cell) => {
    const out = [];
    const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent.trim()) continue;
      const clips = [];
      for (let el = node.parentElement; el && el !== cell.parentElement; el = el.parentElement) {
        const cs = getComputedStyle(el);
        if (el !== cell && (cs.overflowX !== "visible" || cs.overflowY !== "visible")) clips.push(el.getBoundingClientRect());
        if (cs.visibility === "hidden" || cs.display === "none") return out;
      }
      const range = document.createRange();
      range.selectNodeContents(node);
      for (const r of range.getClientRects()) {
        let { left, right, top, bottom } = r;
        for (const c of clips) {
          left = Math.max(left, c.left);
          right = Math.min(right, c.right);
          top = Math.max(top, c.top);
          bottom = Math.min(bottom, c.bottom);
        }
        if (right - left > 0.5 && bottom - top > 0.5) out.push({ left, right, top, bottom, text: node.textContent.trim().slice(0, 24) });
      }
    }
    return out;
  };
  const overlap = (a, b) => a.left < b.right - SLACK && b.left < a.right - SLACK && a.top < b.bottom - SLACK && b.top < a.bottom - SLACK;
  const offenders = [];
  for (const row of document.querySelectorAll(".row")) {
    if (!visible(row)) continue;
    const rowText = row.innerText.replace(/\s+/g, " ").trim().slice(0, 48);
    const cells = [...row.children].filter(visible).map((el) => ({ el, box: el.getBoundingClientRect(), texts: textBoxes(el) }));
    cells.forEach((c, i) => {
      const out = c.texts.find((t) => t.left < c.box.left - SLACK || t.right > c.box.right + SLACK);
      if (out) offenders.push({ row: rowText, cell: i, issue: "leaves cell", text: out.text, cellBox: [Math.round(c.box.left), Math.round(c.box.right)], textBox: [Math.round(out.left), Math.round(out.right)] });
    });
    for (let i = 0; i < cells.length; i++) {
      for (let j = i + 1; j < cells.length; j++) {
        const hit = cells[i].texts.find((a) => cells[j].texts.some((b) => overlap(a, b)));
        if (hit) offenders.push({ row: rowText, cell: i, issue: `overlaps cell ${j}`, text: hit.text });
      }
    }
  }
  return offenders;
})();
