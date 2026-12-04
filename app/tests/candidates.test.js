import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as candidates from "../web/js/model/candidates.js";
import * as today from "../web/js/model/today.js";
import { nameOf } from "../web/js/model/names.js";
import * as holdings from "../web/js/model/holdings.js";
import { T } from "../web/js/text.js";

const { build, endpoints, cut, TOP } = candidates;
const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const ctxOf = (f) => ({ today: f.today });
const vmOf = (name) => {
  const f = fixture(name);
  return build(f, ctxOf(f));
};
const copy = (name) => structuredClone(fixture(name));
const SCENARIOS = readdirSync(new URL("./fixtures/", import.meta.url))
  .filter((n) => n.endsWith(".json")).map((n) => n.replace(/\.json$/, "")).sort();

// The engine's own rows are carried as they came; everything else the model made is checked.
const RAW = new Set(["candidate", "data"]);

function scan(value, where = "vm") {
  if (typeof value === "string") {
    assert.doesNotMatch(value, /NaN|null|undefined|Infinity/, where);
  } else if (typeof value === "number") {
    assert.ok(Number.isFinite(value), where);
  } else if (Array.isArray(value)) {
    value.forEach((v, i) => scan(v, `${where}[${i}]`));
  } else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) if (!RAW.has(k)) scan(v, `${where}.${k}`);
  } else if (value === null && /^\w+\.(asked|detail)$/.test(where)) {
    // the code in the address and the detail view of one: null when there is none
  } else {
    assert.ok(typeof value === "boolean", `${where} is ${value}`);
  }
}

function strings(value, out = []) {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => strings(v, out));
  else if (value !== null && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) if (!RAW.has(k)) strings(v, out);
  }
  return out;
}

test("the page reads the view, the day, the book, the events and the rules", () => {
  assert.deepEqual(endpoints, ["/api/view", "/api/day", "/api/book", "/api/events", "/api/rules"]);
});

test("week: the candidates are the very rows the Today page gives, two for one entry place", () => {
  const f = fixture("week");
  const vm = build(f, ctxOf(f));
  const todayVm = today.build(f, ctxOf(f));
  assert.deepEqual(vm.candidates, todayVm.slots.candidates);
  assert.deepEqual(vm.slots, todayVm.slots);
  assert.deepEqual(vm.candidates.map((c) => [c.code, c.name, c.kindLabel, c.close, c.rank, c.distance, c.level, c.state, c.tick]), [
    ["2301", "光寶科", "新候選", "49.02", "87.5", "+5.0%", "回測替代品", "可勾選", "pick"],
    ["2302", "麗正", "新候選", "49.02", "75", "+5.0%", "回測替代品", "可勾選", "pick"],
  ]);
  assert.deepEqual(vm.slots.canDraw, { entry: true, rebuy: false });
  assert.deepEqual(vm.places, ["空位 現在 1 個", "新候選名額 1 個", "買回名額 0 個", "每檔金額 約 51,410 元"]);
  assert.equal(vm.noCandidates, "");
});

test("full: three candidates, none can be ticked, no place left", () => {
  const vm = vmOf("full");
  assert.deepEqual(vm.candidates.map((c) => [c.code, c.kindLabel, c.rank, c.distance, c.level, c.state, c.tick]), [
    ["1102", "買回", "—", "—", "參考", "", ""],
    ["2301", "新候選", "87.5", "+5.0%", "回測替代品", "", ""],
    ["2302", "新候選", "75", "+5.0%", "回測替代品", "", ""],
  ]);
  assert.deepEqual(vm.slots.canDraw, { entry: false, rebuy: false });
  assert.deepEqual(vm.places, ["空位 現在 0 個", "新候選名額 0 個", "買回名額 0 個", "每檔金額 約 87,402 元"]);
});

test("changed: the automatically ticked 2305 is ticked and can be unticked", () => {
  const [c] = vmOf("changed").candidates;
  assert.deepEqual([c.code, c.state, c.picked, c.auto, c.tick, c.distance], ["2305", "已勾選", true, true, "unpick", "+5.0%"]);
});

test("an untested candidate says so beside its kind, which never drops; the level holds the level alone", () => {
  const f = copy("week");
  f["/api/view"].candidates[1].tested = false;
  const c = build(f, ctxOf(f)).candidates[1];
  assert.equal(c.kindLabel, "新候選・未測");
  assert.equal(c.level, "回測替代品");
  const full = copy("full");
  full["/api/view"].candidates[0].tested = false;
  assert.deepEqual([build(full, ctxOf(full)).candidates[0].kindLabel, build(full, ctxOf(full)).candidates[0].level], ["買回・未測", "參考"]);
  assert.equal(vmOf("week").candidates[0].kindLabel, "新候選");
});

test("first: the user's own holdings with their places in the ranking, unranked last", () => {
  const vm = vmOf("first");
  assert.deepEqual(vm.mine.map((m) => [m.code, m.name, m.place, m.ratio, m.rank]), [
    ["2304", "台光", "第 1 名／共 8 檔", "1.06", "100"],
    ["2301", "光寶科", "第 2 名／共 8 檔", "1.05", "87.5"],
    ["2302", "麗正", "第 3 名／共 8 檔", "1.04", "75"],
    ["2303", "聯電", "第 4 名／共 8 檔", "1.03", "62.5"],
    ["2401", "凌陽", "第 6 名／共 8 檔", "1.00", "37.5"],
    ["2403", "友尚", "—", "—", "—"],
  ]);
});

test("week: a holding not in the ranking is a dash, 0050 is not listed, two lots of one code are one line", () => {
  const vm = vmOf("week");
  assert.deepEqual(vm.mine.map((m) => [m.code, m.name, m.place, m.ratio, m.rank, m.ranked]), [
    ["1103", "嘉泥", "—", "—", "—", false],
    ["1104", "環泥", "—", "—", "—", false],
    ["2403", "友尚", "—", "—", "—", false],
  ]);
  const f = copy("first");
  f["/api/book"].lots.push({ ...f["/api/book"].lots.find((l) => l.code === "2301"), lot: "x2" });
  assert.equal(build(f, ctxOf(f)).mine.filter((m) => m.code === "2301").length, 1);
});

test("the ranking keeps the engine's order and marks what the user holds, the candidates and live ideas", () => {
  const vm = vmOf("full");
  assert.deepEqual(vm.ranking.map((r) => [r.place, r.code, r.ratio, r.rank, r.marks, r.canAddIdea]), [
    ["1", "2304", "1.06", "100", "", true],
    ["2", "2301", "1.05", "87.5", "候選", true],
    ["3", "2302", "1.04", "75", "候選", true],
    ["4", "2303", "1.03", "62.5", "點子", false],
    ["5", "2305", "1.02", "50", "持有", true],
    ["6", "2401", "1.00", "37.5", "持有", true],
    ["7", "1101", "0.89", "25", "持有", true],
    ["8", "2402", "0.78", "12.5", "", true],
  ]);
  assert.deepEqual(vm.liveIdeas, ["2303", "2330"]);
  assert.deepEqual(vmOf("first").liveIdeas, []);
  const [top] = vm.ranking;
  assert.deepEqual([top.name, top.named, top.close, top.distance], ["台光", true, "46.25", "−0.9%"]);
});

test("a ranking row with no name or no line shows the code and a dash", () => {
  const f = copy("week");
  Object.assign(f["/api/day"].ranking[0], { name: "", line_distance: null, close: null });
  const [r] = build(f, ctxOf(f)).ranking;
  assert.deepEqual([r.name, r.named, r.distance, r.close], ["2304", false, "—", "—"]);
});

// A ranking longer than the cut, made from the fixture's own rows with changed codes (it tests the cut, not data).
function longRanking(n) {
  const f = copy("week");
  const base = f["/api/day"].ranking;
  f["/api/day"].ranking = Array.from({ length: n }, (_, i) => ({ ...base[i % base.length], code: String(3000 + i) }));
  return f;
}

test("the ranking shows the first 50, and one button shows all and back", () => {
  assert.equal(TOP, 50);
  const f = longRanking(120);
  const vm = build(f, ctxOf(f));
  assert.equal(vm.ranking.length, 120);
  const top = cut(vm.ranking, false);
  assert.equal(top.rows.length, 50);
  assert.deepEqual(top.rows, vm.ranking.slice(0, 50));
  assert.equal(top.toggle, "顯示全部（120 檔）");
  const all = cut(vm.ranking, true);
  assert.equal(all.rows.length, 120);
  assert.equal(all.toggle, "僅顯示前 50 名");
  assert.equal(vm.ranking[119].place, "120");
  assert.equal(cut(vm.ranking.slice(0, 50), false).toggle, "");
  assert.equal(cut(vm.ranking.slice(0, 50), true).toggle, "");
  assert.equal(cut(vmOf("week").ranking, false).rows.length, 8);
});

test("the revenue caveat is not on the page (it is on the Help page)", () => {
  for (const name of ["week", "full"]) {
    const vm = vmOf(name);
    assert.equal(vm.note, undefined);
    for (const s of strings(vm)) assert.ok(!s.startsWith("營收創高的這一組"), s);
  }
});

test("quiet: no candidates is one line; setup: no list, nothing to draw", () => {
  const vm = vmOf("quiet");
  assert.deepEqual(vm.candidates, []);
  assert.equal(vm.noCandidates, "本清單無候選");
  assert.deepEqual(vm.mine.map((m) => [m.code, m.place]), [["1103", "—"]]);
  assert.equal(vm.ranking.length, 8);
  assert.equal(vmOf("setup"), null);
  assert.equal(vmOf("nodata"), null);
});

test("a missing day still draws the candidates; the ranking and the places in it are empty", () => {
  const f = copy("week");
  f["/api/day"] = null;
  const vm = build(f, ctxOf(f));
  assert.equal(vm.candidates.length, 2);
  assert.equal(vm.candidates[0].distance, "—");
  assert.deepEqual(vm.ranking, []);
  assert.deepEqual(vm.mine.map((m) => [m.code, m.name, m.place]), [["1103", "1103", "—"], ["1104", "1104", "—"], ["2403", "2403", "—"]]);
  scan(vm);
});

test("the page only ranks: no word compares the user's holdings with other rows", () => {
  for (const name of SCENARIOS) {
    const vm = vmOf(name);
    if (vm === null) continue;
    for (const s of strings(vm)) assert.doesNotMatch(s, /換成|更好|應該|建議|落後|今天/, `${name}: ${s}`);
  }
});

test("nameOf: the day's state, else the ranking, else nothing", () => {
  const week = fixture("week");
  assert.equal(nameOf("1103", week), "嘉泥");
  assert.equal(nameOf("2301", week), "光寶科");
  assert.equal(nameOf("9999", week), "");
  const full = fixture("full");
  assert.equal(nameOf("2330", full), "");
  assert.equal(nameOf("1101", full), "台泥");
  assert.equal(nameOf("1101", { "/api/day": null }), "");
  assert.equal(nameOf("1101", null), "");
  const f = copy("week");
  f["/api/day"].state.stocks.find((s) => s.code === "1103").name = "";
  assert.equal(nameOf("1103", f), "");
});

test("Today: the buy row of a pick the view gives without a name takes the name from the day", () => {
  const f = copy("week");
  f["/api/view"].items.splice(2, 0, {
    ...f["/api/view"].items[1], id: "buy:1109", code: "1109", name: "", reason: "idea", source: "朋友", sessions_left: null,
  });
  const row = today.build(f, ctxOf(f)).rows.find((r) => r.id === "buy:1109");
  assert.deepEqual([row.name, row.named, row.code], ["信大", true, "1109"]);
  f["/api/view"].items = f["/api/view"].items.filter((i) => i.id !== "buy:1109");
  f["/api/view"].done = ["buy:1109"];
  const done = today.build(f, ctxOf(f)).rows.find((r) => r.id === "buy:1109");
  assert.deepEqual([done.name, done.named], ["信大", true]);
  f["/api/view"].done = ["buy:2330"];
  const unknown = today.build(f, ctxOf(f)).rows.find((r) => r.id === "buy:2330");
  assert.deepEqual([unknown.name, unknown.named], ["2330", false]);
});

test("no model text is NaN or null", () => {
  for (const name of SCENARIOS) {
    const vm = vmOf(name);
    if (vm !== null) scan(vm, name);
  }
});

test("a tick is sent through the shared safe path: an unknown answer is settled from the re-read ledger", async () => {
  const { tickLines } = await import("../web/js/pages/candidate-rows.js");
  const f = fixture("week");
  const event = { type: "pick", date: f.today, code: "2301", plan_date: "2008-01-01", kind: "entry", amount: 1, by: "user", idea: null };
  const app = (answer, reread) => {
    const log = [];
    return {
      log,
      post: async (path, body) => { log.push(["post", path, body]); return answer; },
      reload: async () => { log.push(["reload"]); return reread; },
      recalc: async () => { log.push(["recalc"]); },
    };
  };
  const ok = app({ ok: true, status: 200, problems: [] }, f);
  assert.deepEqual(await tickLines(ok, event, f), []);
  assert.deepEqual(ok.log.map((l) => l[0]), ["post", "reload"]);
  const seq = Math.max(...f["/api/events"].map((e) => e.seq)) + 1;
  const written = { ...f, "/api/events": [...f["/api/events"], { seq, at: "x", ...event }] };
  const found = app({ ok: false, status: 500, problems: [] }, written);
  assert.deepEqual(await tickLines(found, event, f), []);
  assert.equal(found.log.filter((l) => l[0] === "post").length, 1);
  const unread = app({ ok: false, status: 500, problems: [] }, { ...f, "/api/events": null });
  assert.deepEqual(await tickLines(unread, event, f), ["無法重新讀取帳本，本次記錄結果尚未確認"]);
  const refused = app({ ok: false, status: 400, problems: ["no free slot"] }, f);
  assert.deepEqual(await tickLines(refused, event, f), ["no free slot"]);
  const lost = app({ ok: false, status: 500, problems: [] }, f);
  assert.deepEqual(await tickLines(lost, event, f), ["伺服器回應錯誤（500）"]);
});

// ---- the detail view of a candidate (#/candidates/<code>)

const vmAt = (name, code) => {
  const f = fixture(name);
  return build(f, { ...ctxOf(f), code });
};

test("a candidate's address is #/candidates/<code>, the code encoded", () => {
  assert.equal(candidates.hrefOf("2301"), "#/candidates/2301");
  assert.equal(candidates.hrefOf("a/b"), "#/candidates/a%2Fb");
});

test("the detail route: asked is the code in the address; without one, nothing is asked", () => {
  const vm = vmOf("week");
  assert.equal(vm.asked, null);
  assert.equal(vm.detail, null);
  assert.equal(vmAt("week", "2301").asked, "2301");
});

test("detail of a new candidate: its own row as figures, no facts (it is not in the day's state)", () => {
  const d = vmAt("week", "2301").detail;
  assert.deepEqual([d.code, d.name, d.named], ["2301", "光寶科", true]);
  assert.deepEqual(d.summary, [
    ["種類", "新候選"], ["收盤", "49.02"], ["營收百分位", "87.5"], ["距季線", "+5.0%"], ["等級", "回測替代品"], ["勾選", "可勾選"],
  ]);
  assert.deepEqual(d.facts, []);
});

test("detail of a buy-back candidate: no state word when it has none; the sold stock's facts from the day's state", () => {
  const f = fixture("full");
  const d = vmAt("full", "1102").detail;
  assert.deepEqual([d.code, d.name], ["1102", "亞泥"]);
  assert.deepEqual(d.summary, [["種類", "買回"], ["收盤", "145.34"], ["營收百分位", "—"], ["距季線", "—"], ["等級", "參考"]]);
  assert.deepEqual(d.facts, holdings.detail("1102", null, f, f.today).facts);
  assert.deepEqual(d.facts.map((x) => x.title), ["買回", "營收", "注意股與處置股"]);
  scan(d);
});

test("detail: a code neither a candidate nor in the ranking opens nothing, but is still asked", () => {
  for (const code of ["9999", "1103", "1102", "", "__proto__", "constructor"]) {
    const vm = vmAt("week", code);
    assert.equal(vm.detail, null, code);
    assert.equal(vm.asked, code);
  }
  assert.equal(vmAt("nodata", "2301"), null);                     // no list: no page at all
});

test("detail of a ranking stock: its ranking row under the ranking's column heads", () => {
  const d = vmAt("week", "2304").detail;
  assert.deepEqual([d.code, d.name, d.named, d.canAddIdea], ["2304", "台光", true, true]);
  assert.deepEqual(d.summary, [
    ["名次", "第 1 名／共 8 檔"], ["營收÷前12月最高", "1.06"], ["營收百分位", "100"], ["收盤", "46.25"], ["距季線", "−0.9%"],
  ]);
  assert.deepEqual(d.facts, []);
  const last = vmAt("week", "2402").detail;
  assert.deepEqual(last.summary[0], ["名次", "第 8 名／共 8 檔"]);
  const vm = vmAt("week", "2304");
  const row = vm.ranking.find((r) => r.code === "2304");
  assert.deepEqual(d.summary.slice(1).map(([, v]) => v), [row.ratio, row.rank, row.close, row.distance]);
  scan(d);
});

test("detail: the label of each ranking figure is the ranking's own column head", () => {
  const H = vmAt("week", "2304").detail.summary.map(([k]) => k);
  const C = T.candidates.head;
  assert.deepEqual(H, [C.place, C.ratio, C.rank, C.close, C.distance]);
});

test("detail: a candidate that is also in the ranking keeps the candidate's summary", () => {
  const vm = vmAt("week", "2301");
  assert.ok(vm.ranking.some((r) => r.code === "2301") && vm.candidates.some((c) => c.code === "2301"));
  assert.equal(vm.detail.summary[0][0], "種類");
  assert.ok(vm.detail.canAddIdea);
  const quiet = vmAt("quiet", "2301");                            // in the ranking only on that list
  assert.ok(!quiet.candidates.some((c) => c.code === "2301"));
  assert.equal(quiet.detail.summary[0][0], "名次");
});

test("detail: 加入點子 only when the code has no live idea, as the rows offer it", () => {
  const vm = vmAt("full", "2303");
  assert.ok(vm.liveIdeas.includes("2303"));
  assert.equal(vm.detail.canAddIdea, false);
  assert.equal(vm.ranking.find((r) => r.code === "2303").canAddIdea, false);
  assert.equal(vmAt("full", "2304").detail.canAddIdea, true);
});

test("detail: a held ranking stock has the holdings detail's facts", () => {
  const f = fixture("full");
  const d = vmAt("full", "1101").detail;
  assert.equal(d.summary[0][0], "名次");
  assert.deepEqual(d.facts, holdings.detail("1101", null, f, f.today).facts);
  assert.ok(d.facts.length > 0);
});

test("a holding's address is #/holdings/<code>, the code encoded", () => {
  assert.equal(holdings.hrefOf("1101"), "#/holdings/1101");
  assert.equal(holdings.hrefOf("a/b"), "#/holdings/a%2Fb");
});

test("the chart of a candidate is the holdings detail's chart of its series", () => {
  const f = fixture("week");
  const chart = holdings.detail("2301", f.series["2301"], f, f.today).chart;
  assert.ok(chart.points.length > 0);
  assert.ok(chart.points.some((p) => p.line !== null));
});

// ---- what 加入點子 fills in

test("加入點子 on a new candidate: the list's name as the source, the rule and its rank as the reason", () => {
  const [c] = vmOf("week").candidates;
  assert.deepEqual(c.idea, { source: "新候選", reason: "股價創 120 日新高，營收創 12 個月新高；營收百分位 87.5" });
});

test("加入點子 on a buy-back candidate: 買回候選 and the buy-back rule; no rank when it has none", () => {
  const c = vmOf("full").candidates.find((x) => x.code === "1102");
  assert.deepEqual(c.idea, { source: "買回候選", reason: "賣出後收盤站上季線、創 60 日新高" });
});

test("加入點子 on a ranking row: 營收排名 and its place and figures", () => {
  const r = vmOf("full").ranking.find((x) => x.code === "2304");
  assert.deepEqual(r.idea, { source: "營收排名", reason: "營收排名第 1 名／共 8 檔，營收÷前12月最高 1.06；營收百分位 100" });
});

test("加入點子 on a detail view fills in what its summary's row does: the candidate's, else the ranking's", () => {
  const cand = vmAt("week", "2301");
  assert.deepEqual(cand.detail.idea, cand.candidates.find((c) => c.code === "2301").idea);
  const ranked = vmAt("week", "2304");
  assert.deepEqual(ranked.detail.idea, ranked.ranking.find((r) => r.code === "2304").idea);
  assert.deepEqual(vmAt("full", "1102").detail.idea.source, "買回候選");
});

test("a candidate of a kind the page does not know keeps its kind as the source and no reason", () => {
  const f = copy("week");
  f["/api/view"].candidates[0].kind = "other";
  assert.deepEqual(build(f, ctxOf(f)).candidates[0].idea, { source: "other", reason: "" });
});
