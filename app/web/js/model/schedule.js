// 每天幾點更新: the rows of the Settings page's 更新 section drawn from the Mac app's schedule reply (shell.js), the
// check of a typed time and the message that changes it. Pure: no DOM, no clock. The times are Taipei time.
//
//   rows(reply) -> {enabled, state, rows: [{key: "auto"|"evening"|"morning", label, value, action}], lines: [text]}
//     or null when there is no readable reply (outside the Mac app, the bridge failed or answered something else)
//   timeOf(text, key: "evening"|"morning") -> {value: "HH:MM"} | {error: text}
//   changeOf(reply, key, value) -> the schedule.set message: the stored values with the one changed ("auto" flips it)
//   sameReply(a, b) -> whether two replies draw the same rows and lines (the page then does not draw them again)
//   kept(next, last) -> next when it draws rows, else last (a change the app did not answer keeps the rows on screen)
import { T } from "../text.js";

const C = T.schedule;
// each key's earliest and latest time, inclusive (the shell checks the same ranges)
const RANGE = { evening: ["15:00", "22:00"], morning: ["07:00", "08:30"] };
// the shell's lines of a failed install or remove, shown under the rows without the tag
const TAGS = ["install: ", "remove: "];

function readable(reply) {
  return reply !== null && typeof reply === "object"
    && typeof reply.evening === "string" && typeof reply.morning === "string"
    && typeof reply.enabled === "boolean" && typeof reply.state === "string";
}

export function rows(reply) {
  if (!readable(reply)) return null;
  const W = T.settings.trendWord;
  const installed = reply.state !== "absent" && reply.state !== "stale";
  const auto = !reply.enabled ? W.off : installed ? W.on : C.notInstalled;
  const problems = Array.isArray(reply.problems) ? reply.problems : [];
  return {
    enabled: reply.enabled,
    state: reply.state,
    rows: [
      { key: "auto", label: C.auto, value: auto, action: reply.enabled ? C.turnOff : C.turnOn },
      { key: "evening", label: C.evening, value: reply.evening, action: C.change },
      { key: "morning", label: C.morning, value: reply.morning, action: C.change },
    ],
    lines: problems.filter((p) => typeof p === "string").flatMap((p) => TAGS.filter((t) => p.startsWith(t)).map((t) => p.slice(t.length))),
  };
}

export function timeOf(text, key) {
  const t = typeof text === "string" ? text.normalize("NFKC").trim() : "";
  const m = /^(\d{1,2}):(\d{2})$/.exec(t);
  if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) return { error: C.form };
  const value = `${m[1].padStart(2, "0")}:${m[2]}`;
  const [low, high] = RANGE[key];
  // "HH:MM" strings order as the times do
  if (value < low || value > high) return { error: C.range[key] };
  return { value };
}

export function changeOf(reply, key, value) {
  const message = { op: "schedule.set", evening: reply.evening, morning: reply.morning, enabled: reply.enabled };
  if (key === "auto") message.enabled = !reply.enabled;
  else message[key] = value;
  return message;
}

function shown(reply) {
  const r = rows(reply);
  return r ? JSON.stringify([r.rows, r.lines]) : null;
}

export function sameReply(a, b) {
  return shown(a) === shown(b);
}

export function kept(next, last) {
  return readable(next) ? next : last;
}
