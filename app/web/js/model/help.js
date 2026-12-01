// The Help page (說明): every caveat the working pages leave out, gathered by topic, with the figures it carries; then
// each rule's level and the differences from the back-test, and how the downloadable app updates itself. Pure: no DOM, no clock. Every figure is the engine's
// (GET /api/rules; the share of sales the stock went higher after, from the list as the Today page read it; the day's
// side of the 200-day line on a shock day), only formatted. A clause whose figures are missing is left out (or the
// sentence keeps its words without them), as it was where the line stood before; a topic with no line left is not
// listed.
//
//   build(data, ctx) -> {sections: [{key, title, lines: [text], rows: [[label, value]]}]}
//   in this order: exit, rebuy, revenue, notices, crowd, market, trend, core, after, ideas, scorecard, levels,
//   differences, appUpdate (rows only in levels: each rule's name and its level).
import { T } from "../text.js";
import { DASH, money, pct, signed } from "../format.js";

export const endpoints = ["/api/rules", "/api/view", "/api/day"];

const H = T.holdings;
const W = T.today;
const S = T.settings;

function list(value) {
  return Array.isArray(value) ? value : [];
}

function obj(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value : null;
}

function isNumber(n) {
  return typeof n === "number" && Number.isFinite(n);
}

function text(value) {
  return typeof value === "string" && value !== "" ? value : DASH;
}

function pair(values, digits) {
  return Array.isArray(values) && values.length === 2 && values.every(isNumber) ? values.map((v) => pct(v, digits)) : null;
}

// Percentage points with two decimals (0.0176 -> "1.76").
function points(x) {
  return pct(x, 2).replace("%", "");
}

// ---- the sell line, the buy-back, revenue, crowding

export function exitCaveats(rules) {
  const facts = obj(rules && rules.facts);
  const ev = obj(facts && facts.exit_evidence);
  const levels = obj(rules && rules.levels);
  const lines = [];
  const reduction = pair(ev && ev.listed_reduction, 1);
  if (reduction && isNumber(ev.reduction_min) && typeof ev.listed_holdout_met === "boolean") {
    lines.push(H.exitHoldout(reduction[1], pct(ev.reduction_min), reduction[0], ev.listed_holdout_met));
  }
  const otc = obj(ev && ev.otc);
  if (otc && isNumber(otc.reduction) && levels && typeof levels.exit === "string") lines.push(H.exitOtc(levels.exit, pct(otc.reduction, 1)));
  lines.push(H.exitCost, H.exitTested);
  const selection = list(ev && ev.backtest).find((b) => obj(b) && b.role === "selection");
  const core = obj(ev && ev.core);
  const mdd = (block, key) => (obj(block) && obj(block[key]) && isNumber(block[key].mdd) ? block[key].mdd : null);
  const figures = selection && core ? [mdd(selection, "full"), mdd(core, "full"), mdd(selection, "p2"), mdd(core, "p2")] : [];
  // the sentence names the scenario in words, so it is shown only for the scenario those words describe
  if (figures.length && figures.every(isNumber) && isNumber(selection.share) && selection.exit_rule === "MA60"
    && selection.rebuy === false && selection.trend === false) {
    const [full, coreFull, late, coreLate] = figures;
    lines.push(H.exitBacktest(pct(selection.share), pct(full, 1), pct(coreFull, 1), pct(late, 1), pct(coreLate, 1), late < coreLate));
  }
  lines.push(H.exitProceeds);
  return lines;
}

export function rebuyLines(rules) {
  const facts = obj(rules && rules.facts) || {};
  const ev = obj(facts.rebuy_evidence);
  const yes = obj(ev && ev.yes);
  const no = obj(ev && ev.no);
  const seg = obj(ev && ev.segment_gain);
  const figures = yes && no && seg ? [yes.cagr, no.cagr, ev.gain, ev.deepening, seg.p1, seg.p2] : [];
  const lines = [S.rebuyChosen];
  const levels = obj(rules && rules.levels) || {};
  // the buy-back's level is not the sell line's: said only while the rule file's two words differ
  if (typeof levels.rebuy === "string" && typeof levels.exit === "string" && levels.rebuy !== levels.exit) lines.unshift(S.rebuyLevel(levels.rebuy));
  if (figures.length && figures.every(isNumber)) {
    lines.push(S.rebuyFigures(pct(yes.cagr, 1), pct(no.cagr, 1), points(ev.gain), points(ev.deepening), points(seg.p1), points(seg.p2)));
  }
  return lines;
}

// Without all three figures the figures are left out and the words stay.
export function revenueNote(rules) {
  const facts = obj(rules && rules.facts);
  const ev = obj(facts && facts.revenue_evidence);
  const diffs = ev ? ["design", "holdout", "otc"].map((k) => obj(ev[k]) && ev[k].diff) : [];
  if (diffs.length && diffs.every(isNumber)) return T.candidates.revenueNote(...diffs.map((d) => signed(d, 2)));
  return T.candidates.revenueNoteBare;
}

// The whole caveat, the OTC clause included (it was said under an OTC stock's crowd warning and always on Settings).
export function crowdCaveats(rules) {
  const facts = obj(rules && rules.facts);
  const ev = obj(facts && facts.crowd_evidence);
  const design = obj(ev && ev.design);
  const holdout = obj(ev && ev.holdout);
  const lines = [H.crowdNotSell];
  const keys = ["top_third_crash", "all_crash", "bottom_third_crash"];
  if (design && holdout && keys.every((k) => isNumber(design[k]) && isNumber(holdout[k]))) {
    lines.push(H.crowdFigures(...keys.flatMap((k) => [pct(design[k], 1), pct(holdout[k], 1)])));
  }
  lines.push(H.crowdReference);
  return lines;
}

// ---- the market's alerts

// The count and the days as whole numbers (a quartile of trading days may be a fraction in the rules; money()
// rounds to a whole number, halves away from zero); null when a figure is missing.
function days(group) {
  const g = obj(group);
  if (!g) return null;
  const figures = [g.n, g.median_days_to_low, g.days_to_low_q1, g.days_to_low_q3];
  return figures.every(isNumber) ? figures.map(money) : null;
}

// above200: true / false adds that side of the 200-day line; anything else gives the whole history only.
export function shockSentence(history, above200) {
  const all = days(history && history.all);
  if (!all) return null;
  const sideKey = above200 === true ? "above200" : above200 === false ? "below200" : null;
  const side = sideKey ? days(history[sideKey]) : null;
  return W.shockHistory(...all) + (side ? W.shockSide(above200 ? W.above : W.below, ...side) : "") + W.sentenceEnd;
}

// The shock history (with the day's side of the 200-day line only on a shock day: the side is what the alert was
// sent on), the rebound's false starts, and the limit-up evidence while all three figures are positive (D4).
function marketLines(rules, market) {
  const facts = obj(rules && rules.facts) || {};
  const shock = obj(market && market.shock) || {};
  const lines = [];
  const sentence = shockSentence(obj(facts.shock_history), shock.alert_today === true ? shock.above200 : null);
  if (sentence) lines.push(sentence);
  const share = pair(facts.false_start_share, 1);
  if (share) lines.push(W.falseStart(...share));
  const ev = obj(facts.limit_up_evidence);
  const diffs = ev ? ["design", "holdout", "otc"].map((k) => obj(ev[k]) && ev[k].diff) : [];
  // 平均較強 is fixed words: true only while all three figures are positive
  if (diffs.length && diffs.every((d) => isNumber(d) && d > 0)) lines.push(W.limitUpEvidence(...diffs.map((d) => signed(d, 2))));
  return lines;
}

// ---- the trend rule

export function trendNotes(rules) {
  const levels = obj(rules && rules.levels);
  const trend = obj(rules && rules.trend) || {};
  const on = obj(trend.on);
  const off = obj(trend.off);
  const lines = [S.trendLevel(text(levels && levels.trend))];
  if (on && off && [on.cagr, on.mdd, off.cagr, off.mdd, on.switches].every(isNumber)) {
    const sentence = S.trendTrade(pct(off.cagr, 1), pct(off.mdd, 1), pct(on.cagr, 1), pct(on.mdd, 1), money(on.switches));
    // the closing clause states what the figures show, so it stands only while they show it
    lines.push(on.mdd > off.mdd && on.cagr < off.cagr ? sentence + S.trendTradeEnd : sentence);
  }
  return lines;
}

// ---- after a sale

// The list's figures (as the Today page read them), else the rule file's.
function shakenOutLines(view, rules) {
  const facts = obj(rules && rules.facts);
  const share = pair(view && view.shaken_out_share, 1) || pair(facts && facts.shaken_out_share, 1);
  return share ? [S.shakenOut(...share)] : [];
}

// ---- the levels

function levelRows(rules) {
  const levels = obj(rules && rules.levels) || {};
  return Object.keys(S.rule).map((key) => [S.rule[key], text(levels[key])]);
}

export function build(data) {
  const rules = obj(data["/api/rules"]);
  const view = obj(data["/api/view"]);
  const day = obj(data["/api/day"]);
  const market = obj(obj(day && day.state) && day.state.market);
  const levels = obj(rules && rules.levels);
  const F = H.fact;
  const P = T.help.section;
  const sections = [
    ["exit", F.exit, exitCaveats(rules)],
    ["rebuy", F.rebuy, rebuyLines(rules)],
    ["revenue", F.revenue, [revenueNote(rules)]],
    ["notices", F.notices, levels && typeof levels.notices === "string" ? [H.noticesUntested(levels.notices)] : []],
    ["crowd", F.crowd, crowdCaveats(rules)],
    ["market", P.market, marketLines(rules, market)],
    ["trend", S.section.trend, trendNotes(rules)],
    ["core", H.section.core, [H.coreNone]],
    ["after", P.after, shakenOutLines(view, rules)],
    ["ideas", T.nav.ideas, [T.ideaNotInBacktest]],
    ["scorecard", T.nav.scorecard, [T.scorecard.sourcesNote, T.scorecard.buysNote]],
    ["levels", P.levels, [], levelRows(rules)],
    ["differences", P.differences, S.differences],
    ["appUpdate", P.appUpdate, [T.help.appUpdate]],
  ].map(([key, title, lines, rows = []]) => ({ key, title, lines, rows }));
  return { sections: sections.filter((s) => s.lines.length || s.rows.length) };
}
