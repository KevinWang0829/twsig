// A stock's name from what a page already read, for an item or a pick the engine gives without one (the view
// gives name "" for a pick that is not a candidate of the list). Pure: no DOM.

function named(rows, code) {
  const found = Array.isArray(rows)
    ? rows.find((r) => r && typeof r === "object" && r.code === code && typeof r.name === "string" && r.name !== "")
    : null;
  return found ? found.name : "";
}

// The name of `code` in GET /api/day's state.stocks, else in its ranking; "" when neither has one.
export function nameOf(code, data) {
  const day = data && typeof data === "object" ? data["/api/day"] : null;
  if (!day || typeof day !== "object") return "";
  return named(day.state && day.state.stocks, code) || named(day.ranking, code);
}
