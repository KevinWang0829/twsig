import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { build, endpoints, shockSentence } from "../web/js/model/help.js";
import { T } from "../web/js/text.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const copy = (name) => structuredClone(fixture(name));
const vmOf = (f) => build(f, { today: f.today });
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();
const H = T.holdings;
const S = T.settings;
const W = T.today;
const P = T.help.section;
// the lines of each section by key
const linesOf = (f) => Object.fromEntries(vmOf(f).sections.map((s) => [s.key, s.lines]));

test("the page reads the rules, the list (the share of sales that went higher) and the day (the side of the 200-day line)", () => {
  assert.deepEqual(endpoints, ["/api/rules", "/api/view", "/api/day"]);
});

test("the sections in order, each with its title", () => {
  const vm = vmOf(fixture("week"));
  assert.deepEqual(vm.sections.map((s) => [s.key, s.title]), [
    ["exit", H.fact.exit], ["rebuy", H.fact.rebuy], ["revenue", H.fact.revenue], ["notices", H.fact.notices],
    ["crowd", H.fact.crowd], ["market", P.market], ["trend", S.section.trend], ["core", H.section.core],
    ["after", P.after], ["ideas", T.nav.ideas], ["scorecard", T.nav.scorecard], ["levels", P.levels],
    ["differences", P.differences], ["appUpdate", P.appUpdate],
  ]);
  // only the levels carry label and value rows
  for (const s of vm.sections) assert.equal(s.rows.length > 0, s.key === "levels", s.key);
});

test("every moved line with its figures from the rules", () => {
  const lines = linesOf(fixture("week"));
  assert.deepEqual(lines.exit, [
    H.exitHoldout("29.0%", "30%", "32.7%", false),
    H.exitOtc("通過", "35.4%"),
    H.exitCost,
    H.exitTested,
    H.exitBacktest("40%", "−54.2%", "−55.8%", "−37.4%", "−34.0%", true),
    H.exitProceeds,
  ]);
  // the words as the detail view said them
  assert.deepEqual(lines.exit, [
    "上市 2019 年以後的樣本，賣出線讓個股回檔縮小 29.0%，未達到登記的 30% 門檻；2007–2018 年是 32.7%。",
    "「通過」是在上櫃資料上驗證的結果：回檔縮小 35.4%。",
    "它是風險控制，不是獲利來源：代價是大贏家抱不完。",
    "賣出線只在創 120 日新高那天之後買進的交易上檢驗過（上市與上櫃都是）；在別的時候買進、尤其是在線下買進的，沒有檢驗過，在線下買進的持股從第一天起就標成碰線。",
    "完整回測裡選賣出線的情境（個股 40%、跌破季線、不買回、趨勢規則關，多次模擬的中位數）：2007-01-02 起全期最大回檔 −54.2%，0050 是 −55.8%；但 2019 年以後是 −37.4%，0050 是 −34.0%，比 0050 深。",
    "賣出後的錢回到核心部位（0050）。",
  ]);
  assert.deepEqual(lines.notices, ["只是把交易所公告顯示出來，未檢驗；處置規則在 2026 年 8 月改過，舊資料的結論不能直接套用。"]);
  assert.deepEqual(lines.core, ["0050 沒有賣出線、買回條件和擁擠警示。"]);
  assert.deepEqual(lines.rebuy, [S.rebuyLevel("參考"), S.rebuyChosen, S.rebuyFigures("16.9%", "15.2%", "1.76", "0.36", "0.75", "3.52")]);
  assert.deepEqual(lines.revenue, [T.candidates.revenueNote("+2.48%", "+6.95%", "+6.97%")]);
  assert.deepEqual(lines.notices, [H.noticesUntested("未檢驗")]);
  // the OTC clause is always said here
  assert.deepEqual(lines.crowd, [H.crowdNotSell, H.crowdFigures("13.0%", "18.0%", "11.4%", "14.4%", "8.2%", "7.6%"), H.crowdReference]);
  // not a shock day: the whole history only; the rebound's two lines in their general form (no limit-up list needed)
  assert.deepEqual(lines.market, [
    W.shockHistory("38", "12", "4", "32") + W.sentenceEnd,
    W.falseStart("48.6%", "41.2%"),
    W.limitUpEvidence("+1.02%", "+1.73%", "+1.51%"),
  ]);
  assert.deepEqual(lines.trend, [S.trendLevel("參考"), S.trendTrade("13.3%", "−55.8%", "11.9%", "−28.2%", "24") + S.trendTradeEnd]);
  assert.deepEqual(lines.core, [H.coreNone]);
  assert.deepEqual(lines.after, [S.shakenOut("49.8%", "55.3%")]);
  assert.deepEqual(lines.ideas, [T.ideaNotInBacktest]);
  assert.deepEqual(lines.scorecard, [T.scorecard.sourcesNote, T.scorecard.buysNote]);
  assert.deepEqual(lines.differences, S.differences);
  assert.equal(lines.differences.length, 8);
});

test("each rule's level as a label and value row, in the design's order", () => {
  const levels = vmOf(fixture("week")).sections.find((s) => s.key === "levels");
  assert.deepEqual(levels.lines, []);
  assert.deepEqual(levels.rows, [
    [S.rule.exit, "通過"], [S.rule.rebuy, "參考"], [S.rule.revenue, "通過"], [S.rule.crowd, "參考"], [S.rule.shock, "參考"],
    [S.rule.rebound, "參考"], [S.rule.limit_up, "通過"], [S.rule.trend, "參考"], [S.rule.notices, "未檢驗"],
  ]);
});

test("each line's figures follow a modified copy of the facts", () => {
  const f = copy("week");
  const facts = f["/api/rules"].facts;
  facts.exit_evidence.listed_reduction = [0.35, 0.31];
  facts.exit_evidence.listed_holdout_met = true;
  facts.exit_evidence.otc.reduction = 0.4;
  facts.rebuy_evidence.yes.cagr = 0.2;
  facts.rebuy_evidence.no.cagr = 0.18;
  facts.rebuy_evidence.gain = 0.02;
  facts.rebuy_evidence.deepening = 0.0051;
  facts.rebuy_evidence.segment_gain = { p1: 0.011, p2: 0.0423 };
  facts.revenue_evidence.design.diff = 0.03;
  facts.crowd_evidence.design.top_third_crash = 0.2;
  facts.shock_history.all = { ...facts.shock_history.all, n: 40, median_days_to_low: 10, days_to_low_q1: 3, days_to_low_q3: 30 };
  facts.false_start_share = [0.5, 0.45];
  facts.limit_up_evidence.otc.diff = 0.02;
  f["/api/rules"].levels.notices = "未知";
  f["/api/rules"].trend.on.cagr = 0.2;
  f["/api/view"].shaken_out_share = [0.4, 0.61];
  const lines = linesOf(f);
  assert.equal(lines.exit[0], H.exitHoldout("31.0%", "30%", "35.0%", true));
  assert.equal(lines.exit[1], H.exitOtc("通過", "40.0%"));
  assert.equal(lines.rebuy[2], S.rebuyFigures("20.0%", "18.0%", "2.00", "0.51", "1.10", "4.23"));
  assert.equal(lines.revenue[0], T.candidates.revenueNote("+3.00%", "+6.95%", "+6.97%"));
  assert.equal(lines.crowd[1], H.crowdFigures("20.0%", "18.0%", "11.4%", "14.4%", "8.2%", "7.6%"));
  assert.equal(lines.market[0], W.shockHistory("40", "10", "3", "30") + W.sentenceEnd);
  assert.equal(lines.market[1], W.falseStart("50.0%", "45.0%"));
  assert.equal(lines.market[2], W.limitUpEvidence("+1.02%", "+1.73%", "+2.00%"));
  assert.equal(lines.notices[0], H.noticesUntested("未知"));
  // the trend trade's closing clause stands only while the figures show it
  assert.deepEqual(lines.trend, [S.trendLevel("參考"), S.trendTrade("13.3%", "−55.8%", "20.0%", "−28.2%", "24")]);
  // the list's share first, as the Today page read it
  assert.deepEqual(lines.after, [S.shakenOut("40.0%", "61.0%")]);
  f["/api/view"].shaken_out_share = [0.4, 0.6149];
  assert.deepEqual(linesOf(f).after, ["歷史上大約一半的賣出，股票之後反而更高：2007–2018 年 40.0%、2019\u00a0年以後 61.5%。"]);
});

test("a shock day adds the day's side of the 200-day line, as the alert did", () => {
  const shock = fixture("shock");
  const h = shock["/api/rules"].facts.shock_history;
  assert.equal(linesOf(shock).market[0],
    `歷史上 ${h.all.n} 次急跌，到最低點的交易日數中位數 12 天，中間一半 4 到 32 天；`
    + `在 200 日線之上的 ${h.above200.n} 次，中位數 9 天，中間一半 5 到 12 天。`);
  const f = copy("shock");
  f["/api/day"].state.market.shock.above200 = false;
  f["/api/rules"].facts.shock_history.below200.median_days_to_low = 21;
  assert.match(linesOf(f).market[0], /在 200 日線之下的 27 次，中位數 21 天，中間一半 4 到 35 天。$/);
  // no day, or not a shock day: the whole history alone
  f["/api/day"] = null;
  assert.equal(linesOf(f).market[0], W.shockHistory("38", "12", "4", "32") + W.sentenceEnd);
  // shock days are whole numbers, rounded from the rules' figures
  const g = copy("shock");
  g["/api/rules"].facts.shock_history.all.days_to_low_q3 = 7.5;
  g["/api/rules"].facts.shock_history.all.median_days_to_low = 11.4;
  assert.match(linesOf(g).market[0], /^歷史上 38 次急跌，到最低點的交易日數中位數 11 天，中間一半 4 到 8 天；/);
  assert.equal(shockSentence(null, true), null);
});

test("a clause whose figures are missing is left out; the fixed words stay", () => {
  const f = copy("week");
  const facts = f["/api/rules"].facts;
  facts.shaken_out_share = null;
  f["/api/view"].shaken_out_share = [null, 0.5];
  facts.rebuy_evidence = null;
  facts.revenue_evidence = null;
  facts.crowd_evidence = null;
  facts.shock_history = null;
  facts.false_start_share = [0.5];
  facts.limit_up_evidence = null;
  facts.exit_evidence = null;
  f["/api/rules"].trend = null;
  const vm = vmOf(f);
  const lines = Object.fromEntries(vm.sections.map((s) => [s.key, s.lines]));
  assert.deepEqual(lines.exit, [H.exitCost, H.exitTested, H.exitProceeds]);
  assert.deepEqual(lines.rebuy, [S.rebuyLevel("參考"), S.rebuyChosen]);
  assert.deepEqual(lines.revenue, [T.candidates.revenueNoteBare]);
  assert.deepEqual(lines.crowd, [H.crowdNotSell, H.crowdReference]);
  assert.deepEqual(lines.trend, [S.trendLevel("參考")]);
  // a topic with no line left is not listed
  assert.ok(!("market" in lines) && !("after" in lines));
  // without the list's share the rule file's is used
  const g = copy("week");
  g["/api/view"] = null;
  g["/api/rules"].facts.shaken_out_share = [0.4, 0.42];
  assert.deepEqual(linesOf(g).after, [S.shakenOut("40.0%", "42.0%")]);
});

const NOTE = (early, late, otc) =>
  "營收創高的這一組，歷史上提高的是勝算，不是保證；組內中間那一檔仍輸大盤；"
  + "也抓不到不靠營收創高而上漲的股票，例如緯創 2023 年漲三倍的期間，營收一直沒有創高。"
  + `營收排名最強 20% 減最弱 20%，之後 60 個交易日的超額報酬：上市 ${early}（2007–2018）、${late}（2019 年以後），上櫃 ${otc}。`;
const BARE = "營收創高的這一組，歷史上提高的是勝算，不是保證；組內中間那一檔仍輸大盤；"
  + "也抓不到不靠營收創高而上漲的股票，例如緯創 2023 年漲三倍的期間，營收一直沒有創高。";

test("the revenue caveat takes its figures from the rules; without all three it keeps its words alone", () => {
  assert.deepEqual(linesOf(fixture("week")).revenue, [NOTE("+2.48%", "+6.95%", "+6.97%")]);
  const f = copy("week");
  f["/api/rules"].facts.revenue_evidence = { design: { diff: 0.031, t: 2 }, holdout: { diff: -0.004, t: 1 }, otc: { diff: 0.05, t: 3 } };
  assert.deepEqual(linesOf(f).revenue, [NOTE("+3.10%", "−0.40%", "+5.00%")]);
  f["/api/rules"].facts.revenue_evidence.otc = null;
  assert.deepEqual(linesOf(f).revenue, [BARE]);
  delete f["/api/rules"].facts.revenue_evidence;
  assert.deepEqual(linesOf(f).revenue, [BARE]);
  f["/api/rules"] = null;
  assert.deepEqual(linesOf(f).revenue, [BARE]);
});

test("the exit back-test sentence follows the rule file's figures and stands only for the scenario it names", () => {
  const f = copy("week");
  const bt = f["/api/rules"].facts.exit_evidence.backtest.find((b) => b.role === "selection");
  bt.p2.mdd = -0.3;
  assert.ok(linesOf(f).exit.includes("完整回測裡選賣出線的情境（個股 40%、跌破季線、不買回、趨勢規則關，多次模擬的中位數）：2007-01-02 起全期最大回檔 −54.2%，0050 是 −55.8%；2019 年以後是 −30.0%，0050 是 −34.0%。"));
  bt.rebuy = true;
  const lines = linesOf(f).exit;
  assert.ok(!lines.some((c) => c.startsWith("完整回測")));
  assert.equal(lines.at(-1), H.exitProceeds);
});

test("the limit-up sentence says 平均較強 only while all three figures are positive (D4)", () => {
  for (const [key, diff] of [["holdout", -0.004], ["otc", 0], ["design", -0.01]]) {
    const f = copy("week");
    f["/api/rules"].facts.limit_up_evidence[key].diff = diff;
    assert.ok(!linesOf(f).market.some((l) => l.startsWith("起漲日收漲停")), key);
  }
});

test("the buy-back's level clause stands only while its level differs from the sell line's", () => {
  const f = copy("week");
  f["/api/rules"].levels.rebuy = "通過";
  assert.equal(linesOf(f).rebuy[0], S.rebuyChosen);
});

test("no rules: the fixed words, dashes for the levels, the differences", () => {
  const f = copy("week");
  f["/api/rules"] = null;
  const vm = vmOf(f);
  const lines = Object.fromEntries(vm.sections.map((s) => [s.key, s.lines]));
  assert.deepEqual(lines.exit, [H.exitCost, H.exitTested, H.exitProceeds]);
  assert.ok(!("notices" in lines));
  assert.deepEqual(lines.trend, [S.trendLevel("—")]);
  assert.deepEqual(lines.after, [S.shakenOut("49.8%", "55.3%")]);
  assert.ok(vm.sections.find((s) => s.key === "levels").rows.every(([, v]) => v === "—"));
  assert.equal(lines.differences.length, 8);
});

test("how the app updates itself: one paragraph, last, the same with or without the rules", () => {
  const f = copy("week");
  f["/api/rules"] = null;
  for (const vm of [vmOf(fixture("week")), vmOf(f)]) {
    const last = vm.sections[vm.sections.length - 1];
    assert.deepEqual([last.key, last.title, last.lines, last.rows], ["appUpdate", P.appUpdate, [T.help.appUpdate], []]);
  }
  // the words the Settings rows use
  for (const word of [T.settings.section.update, T.appUpdate.latest, T.appUpdate.install]) assert.ok(T.help.appUpdate.includes(`「${word}」`), word);
  assert.ok(T.help.appUpdate.length < 200);
});

test("every scenario: no empty, NaN or undefined text, and never a verdict on the whole method", () => {
  for (const name of SCENARIOS) {
    const vm = vmOf(fixture(name));
    for (const s of vm.sections) {
      for (const t of [s.title, ...s.lines, ...s.rows.flat()]) {
        assert.equal(typeof t, "string", name);
        assert.notEqual(t, "", name);
        assert.doesNotMatch(t, /NaN|null|undefined|Infinity|未通過|沒有通過|回測未通過|不是投資建議/, `${name}: ${t}`);
      }
    }
  }
});

test("the eight differences from the back-test, in the document's order, without a command name or a file path", () => {
  const d = linesOf(fixture("week")).differences;
  assert.deepEqual(d, S.differences);
  const starts = ["買哪一檔：", "成交價：", "整股與最低手續費：", "接手的持股：", "從點子買進的股票：", "「本次略過」與「自行管理」：", "賣出線只在", "回測本身的限制"];
  d.forEach((x, i) => assert.ok(x.startsWith(starts[i]), x));
  assert.ok(d[0].endsWith("（使用者勾選，或抽一次）。"), d[0]);
  assert.ok(d[7].endsWith("照回測報告。"), d[7]);
  // ruling R29
  assert.ok(d.every((x) => !/twsig|reports\/|\.md/.test(x)));
});
