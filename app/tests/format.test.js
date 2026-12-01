import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { DASH, money, signedMoney, shares, price, fixed2, pct, signed, dayTitle, md, hasYear, parseNumber, parseCode } from "../web/js/format.js";

test("the dash", () => {
  assert.equal(DASH, "—");
});

test("money rounds to the dollar with thousands separators and a real minus sign", () => {
  assert.equal(money(55040), "55,040");
  assert.equal(money(-719), "−719");
  assert.equal(money(1234567.5), "1,234,568");
  assert.equal(money(-2.5), "−3");           // half away from zero
  assert.equal(money(0), "0");
  assert.equal(money(-0.4), "0");                 // rounds to zero: no sign
  assert.equal(money(999.4), "999");
});

test("a signed amount: + above zero, the real minus below, no sign when it rounds to zero", () => {
  assert.equal(signedMoney(50000), "+50,000");
  assert.equal(signedMoney(-11043.1), "−11,043");
  assert.equal(signedMoney(0), "0");
  assert.equal(signedMoney(0.4), "0");
  assert.equal(signedMoney(-0.4), "0");
  assert.equal(signedMoney(0.5), "+1");
  for (const none of [null, undefined, NaN, Infinity, "5"]) assert.equal(signedMoney(none), DASH);
});

test("shares are whole numbers with thousands separators", () => {
  assert.equal(shares(15643), "15,643");
  assert.equal(shares(100), "100");
  assert.equal(shares(0), "0");
});

test("price has at most two decimals and no trailing zeros", () => {
  assert.equal(price(30), "30");
  assert.equal(price(30.0), "30");
  assert.equal(price(344.5), "344.5");
  assert.equal(price(145.3357358851273), "145.34");
  assert.equal(price(1234.5), "1,234.5");
  assert.equal(price(0.1 + 0.2), "0.3");
  assert.equal(price(-12.5), "−12.5");
});

test("pct and signed round half away from zero", () => {
  assert.equal(pct(0.7712), "77%");
  assert.equal(pct(0.775), "78%");
  assert.equal(pct(0.2), "20%");
  assert.equal(pct(0.123, 1), "12.3%");
  assert.equal(pct(0.0004), "0%");
  assert.equal(signed(-0.1253), "−12.5%");
  assert.equal(signed(0.05), "+5.0%");
  assert.equal(signed(0.1253), "+12.5%");
  assert.equal(signed(-0.00004), "0.0%");          // rounds to zero: no sign either way
  assert.equal(signed(0.00004), "0.0%");
  assert.equal(signed(0), "0.0%");
  assert.equal(signed(0.12345, 2), "+12.35%");
  assert.equal(signed(-0.12345, 2), "−12.35%");
});

test("day titles and short dates are cut from the string", () => {
  assert.equal(dayTitle("2026-11-30"), "11月30日 週一");
  assert.equal(dayTitle("2026-11-29"), "11月29日 週日");
  assert.equal(dayTitle("2008-01-05"), "1月5日 週六");
  assert.equal(md("2026-11-27"), "11/27");
  assert.equal(md("2008-01-05"), "1/5");
});

test("a short date carries its year unless it is today's year (ruling R25)", () => {
  assert.equal(md("2026-03-04", "2026-11-30"), "3/4");
  assert.equal(md("2025-03-04", "2026-11-30"), "2025/3/4");
  assert.equal(md("2007-12-24", "2008-01-02"), "2007/12/24");
  assert.equal(md(null, "2026-11-30"), "—");
  assert.equal(md("2026-02-30", "2026-11-30"), "—");
  assert.equal(md("3/4", "2026-11-30"), "—");
  // a today that is not known: the year is shown
  assert.equal(md("2026-03-04", null), "2026/3/4");
  assert.equal(hasYear("2025/3/4"), true);
  assert.equal(hasYear("3/4"), false);
  assert.equal(hasYear("—"), false);
  assert.equal(hasYear(null), false);
});

test("null never becomes a number", () => {
  for (const f of [money, shares, price, pct, signed, md, dayTitle])
    for (const v of [null, undefined, NaN, Infinity, -Infinity]) assert.equal(f(v), "—");
  for (const f of [md, dayTitle])
    for (const v of ["", "abc", "2026-13-01", "2026-02-30", "2026/11/30", 5]) assert.equal(f(v), "—");
});

test("parse number", () => {
  assert.equal(parseNumber("1,234.5"), 1234.5);
  assert.equal(parseNumber(" ３４４ "), 344);
  assert.equal(parseNumber("３４４．５"), 344.5);
  assert.equal(parseNumber("1,234"), 1234);
  assert.equal(parseNumber("１，２３４"), 1234);
  assert.equal(parseNumber("\u3000５\u3000"), 5);
  assert.equal(parseNumber("1,234,567"), 1234567);
  assert.equal(parseNumber("0.5"), 0.5);
  assert.equal(parseNumber("0"), 0);
  assert.equal(parseNumber("30"), 30);
  for (const bad of ["", "   ", "abc", "1.2.3", "-5", "+5", "1e3", "NaN", "Infinity", "12,34", "1,23", ",123", "1,,234",
    "1 2", "5%", "$5", "٣", "1,234.5.6", ".", ",", "9".repeat(400)]) assert.equal(parseNumber(bad), null, bad);
  for (const notText of [null, undefined, 5, NaN, {}]) assert.equal(parseNumber(notText), null);
});

test("day titles do not depend on the machine's time zone", () => {
  const url = new URL("../web/js/format.js", import.meta.url).href;
  const code = `import(${JSON.stringify(url)}).then(f => console.log(f.dayTitle("2026-11-30") + "|" + f.dayTitle("2008-01-01") + "|" + f.md("2026-11-27")))`;
  const run = (tz) => execFileSync(process.execPath, ["-e", code], { env: { ...process.env, TZ: tz }, encoding: "utf8" }).trim();
  const la = run("America/Los_Angeles");
  const tpe = run("Asia/Taipei");
  assert.equal(la, tpe);
  assert.equal(tpe, "11月30日 週一|1月1日 週二|11/27");
});

test("percentages round on the decimal digits, not on a float product", () => {
  assert.equal(pct(0.285), "29%");
  assert.equal(pct(0.005), "1%");
  assert.equal(signed(0.00005, 1), "0.0%");
  assert.equal(signed(-0.125, 1), "\u221212.5%");
  assert.equal(signed(1.005, 1), "+100.5%");
});

test("shares keeps a fraction when there is one", () => {
  assert.equal(shares(100.5), "100.5");
  assert.equal(shares(1234.5678), "1,234.568");
  assert.equal(shares(1234), "1,234");
  assert.equal(shares(-3), "\u22123");
});

test("a comma group after a leading zero is not a number", () => {
  assert.equal(parseNumber("0,123"), null);
  assert.equal(parseNumber("0.123"), 0.123);
});

test("fixed2 shows exactly two decimals with thousands separators", () => {
  assert.equal(fixed2(124.9), "124.90");
  assert.equal(fixed2(90902.68), "90,902.68");
  assert.equal(fixed2(0), "0.00");
  assert.equal(fixed2(-1.005), "−1.01");
  assert.equal(fixed2(null), DASH);
  assert.equal(fixed2(NaN), DASH);
});

test("a stock code as typed: full-width and lower case are normalised; anything else is no code", () => {
  assert.equal(parseCode("１１０３"), "1103");
  assert.equal(parseCode(" 00679b "), "00679B");
  assert.equal(parseCode("2330"), "2330");
  for (const t of ["11 03", "台積電", "", "   ", "2330.TW", "12345678901", null, undefined, 2330]) assert.equal(parseCode(t), null, String(t));
});

test("a revenue month: the month alone in the year of today, else with its year (ruling R25, D8)", async () => {
  const { month } = await import("../web/js/format.js");
  assert.equal(month("2026-10", "2026-12-01"), "10 月");
  assert.equal(month("2025-12", "2026-01-05"), "2025 年 12 月");
  assert.equal(month("2007-09", undefined), "9 月");
  for (const bad of ["2026-13", "2026-1", "2026-10-01", null, undefined, ""]) assert.equal(month(bad, "2026-12-01"), "—", String(bad));
});
