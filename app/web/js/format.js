// Numbers, dates and what the user types. Pure: no DOM, no clock, no time zone.
import { T } from "./text.js";

export const DASH = T.dash;
const MINUS = "−";

function isNumber(n) {
  return typeof n === "number" && Number.isFinite(n);
}

// Round |value| to `digits` decimals, halves away from zero; returns the rounded magnitude.
function roundAbs(abs, digits) {
  const text = String(abs);
  if (!text.includes("e")) return Number(`${Math.round(Number(`${text}e${digits}`))}e-${digits}`);
  return Math.round(abs * 10 ** digits) / 10 ** digits;
}

function group(intText) {
  return intText.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

// Magnitude of n with `digits` decimals (trailing zeros kept when `fixed`), thousands separators; sign "" when zero.
function plain(n, digits, fixed) {
  const rounded = roundAbs(Math.abs(n), digits);
  const [whole, frac = ""] = (fixed ? rounded.toFixed(digits) : String(rounded)).split(".");
  const body = group(whole) + (frac && (fixed || Number(frac) !== 0) ? `.${frac}` : "");
  return { body, zero: rounded === 0 };
}

export function money(n) {
  if (!isNumber(n)) return DASH;
  const { body, zero } = plain(n, 0, true);
  return (n < 0 && !zero ? MINUS : "") + body;
}

// An amount with its sign: + above zero, the true minus below, none when it rounds to zero.
export function signedMoney(n) {
  if (!isNumber(n)) return DASH;
  const { body, zero } = plain(n, 0, true);
  return (zero ? "" : n < 0 ? MINUS : "+") + body;
}

// Whole shares as an integer; a fraction (the server accepts one) with up to three decimals.
export function shares(n) {
  if (!isNumber(n)) return DASH;
  const { body, zero } = plain(n, 3, false);
  return (n < 0 && !zero ? MINUS : "") + body;
}

export function price(n) {
  if (!isNumber(n)) return DASH;
  const { body, zero } = plain(n, 2, false);
  return (n < 0 && !zero ? MINUS : "") + body;
}

// Exactly two decimals with thousands separators (an index level).
export function fixed2(n) {
  if (!isNumber(n)) return DASH;
  const { body, zero } = plain(n, 2, true);
  return (n < 0 && !zero ? MINUS : "") + body;
}

function percent(x, digits, plus) {
  if (!isNumber(x)) return DASH;
  // round the digits of x itself (a float product such as 0.285 * 100 lands just below the half), then scale
  const { body, zero } = plain(roundAbs(Math.abs(x), digits + 2) * 100, digits, true);
  const sign = zero ? "" : x < 0 ? MINUS : plus ? "+" : "";
  return `${sign}${body}%`;
}

export function pct(x, digits = 0) {
  return percent(x, digits, false);
}

export function signed(x, digits = 1) {
  return percent(x, digits, true);
}

// "YYYY-MM-DD" -> [year, month, day] for a real calendar day, else null.
function parts(day) {
  const m = typeof day === "string" ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(day) : null;
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const check = new Date(Date.UTC(y, mo - 1, d));
  if (check.getUTCFullYear() !== y || check.getUTCMonth() !== mo - 1 || check.getUTCDate() !== d) return null;
  return [y, mo, d, check.getUTCDay()];
}

export function dayTitle(day) {
  const p = parts(day);
  return p ? T.dayTitle(p[1], p[2], T.weekdays[p[3]]) : DASH;
}

// A day as the pages show it (ruling R25): month/day when its year is the year of `today` (GET /api/setup's today),
// else with its year ("2007/12/24"); without `today`, month/day. Not a real day: a dash.
export function md(day, today) {
  const p = parts(day);
  if (!p) return DASH;
  const now = today === undefined ? null : parts(today);
  return now === null && today === undefined || (now !== null && now[0] === p[0]) ? `${p[1]}/${p[2]}` : `${p[0]}/${p[1]}/${p[2]}`;
}

// A month "YYYY-MM" (a revenue month) as the pages show it (ruling R25): "10 月" in the year of `today`, else
// "2026 年 10 月"; without `today`, the month alone. Not a month: a dash.
export function month(text, today) {
  const m = typeof text === "string" ? /^(\d{4})-(\d{2})$/.exec(text) : null;
  const mo = m ? Number(m[2]) : 0;
  if (!m || mo < 1 || mo > 12) return DASH;
  const now = today === undefined ? null : parts(today);
  return today === undefined || (now !== null && now[0] === Number(m[1])) ? T.month(mo) : T.yearMonth(Number(m[1]), mo);
}

// Whether a day as md() wrote it carries its year ("2007/12/24").
export function hasYear(text) {
  return typeof text === "string" && /^\d{4}\//.test(text);
}

// A full-width digit, point, comma or space as its ordinary character; anything else as it is.
function halfWidth(ch) {
  const code = ch.codePointAt(0);
  if (code >= 0xff10 && code <= 0xff19) return String.fromCharCode(code - 0xfee0);
  if (code === 0xff0e) return ".";
  if (code === 0xff0c) return ",";
  if (code === 0x3000) return " ";
  return ch;
}

// What the user typed -> a finite number, or null. Digits and the point may be full-width; commas only as thousands.
export function parseNumber(text) {
  if (typeof text !== "string") return null;
  const ascii = [...text].map(halfWidth).join("").trim();
  if (!/^([1-9]\d{0,2}(,\d{3})+|\d+)(\.\d*)?$|^\.\d+$/.test(ascii)) return null;
  const value = Number(ascii.replace(/,/g, ""));
  return Number.isFinite(value) ? value : null;
}

// A stock code as typed -> the code ("1103", "00679B"), or null. Full-width characters (a Chinese input method)
// become ordinary ones (NFKC), spaces around it go, letters are upper-cased; what is left must be 1 to 10 ASCII
// letters and digits, so a name, a code with a space inside or a suffix such as ".TW" is no code.
export function parseCode(text) {
  if (typeof text !== "string") return null;
  const code = text.normalize("NFKC").trim().toUpperCase();
  return /^[0-9A-Z]{1,10}$/.test(code) ? code : null;
}
