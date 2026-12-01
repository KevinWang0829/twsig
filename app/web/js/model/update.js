// 版本 and 新版: the rows of the Settings page's 更新 section drawn from the Mac app's update reply (shell.js). Pure: no
// DOM, no clock. The app decides everything (whether it checks, what is newer, whether it can replace itself); the
// rows only show its answer.
//
//   rows(reply) -> {state, rows: [Row], lines: [text]} or null when there is no readable reply (outside the Mac app,
//     the bridge failed or answered something else)
//     Row: {key: "version"|"latest", label, value, action: text | null, status: text | null}
//       version: the running version; its action 檢查 only in the downloadable app, 檢查中 while it checks
//       latest: only when a newer version is known; its action 更新 only when the app can replace itself and is not
//         working; 下載中 / 安裝中 while it works
//     lines: the app's "install: " lines without the tag (an install that stopped, or why it cannot install); the
//       "check: " lines of a check that got no answer are never shown
//   started(reply, state) -> the reply as it will read once the app starts working: that state, the install's old
//     lines gone (drawn at once, before the app's own answer)
//   installed(answer) -> whether the app answered that the new version is in place (it then reopens itself)
//   sameReply(a, b) -> whether two replies draw the same rows and lines (the page then does not draw them again)
//   kept(next, last) -> next when it draws rows, else last (an answer that did not come keeps the rows on screen)
//   TIMEOUT: how long the page waits for the app's answer to a check and to an install, in ms
import { T } from "../text.js";

const C = T.appUpdate;
const TAG = "install: ";
const STATES = ["idle", "checking", "downloading", "installing", "failed"];
// the feed has 30 seconds, the download ten minutes, the unpacking five: the page waits a little longer than the app
export const TIMEOUT = { check: 40000, install: 20 * 60 * 1000 };

function readable(reply) {
  return reply !== null && typeof reply === "object"
    && typeof reply.version === "string" && reply.version !== ""
    && typeof reply.standalone === "boolean" && typeof reply.canUpdate === "boolean"
    && (reply.latest === null || (typeof reply.latest === "string" && reply.latest !== ""))
    && STATES.includes(reply.state);
}

export function rows(reply) {
  if (!readable(reply)) return null;
  const working = reply.state === "checking" || reply.state === "downloading" || reply.state === "installing";
  const problems = Array.isArray(reply.problems) ? reply.problems : [];
  const list = [{
    key: "version",
    label: C.version,
    value: reply.version,
    action: reply.standalone && !working ? C.check : null,
    status: reply.state === "checking" ? C.checking : null,
  }];
  if (reply.latest !== null) {
    list.push({
      key: "latest",
      label: C.latest,
      value: reply.latest,
      action: reply.canUpdate && !working ? C.install : null,
      status: reply.state === "downloading" ? C.downloading : reply.state === "installing" ? C.installing : null,
    });
  }
  return {
    state: reply.state,
    rows: list,
    lines: problems.filter((p) => typeof p === "string" && p.startsWith(TAG)).map((p) => p.slice(TAG.length)),
  };
}

export function started(reply, state) {
  const problems = Array.isArray(reply.problems) ? reply.problems : [];
  return { ...reply, state, problems: state === "checking" ? problems : problems.filter((p) => !(typeof p === "string" && p.startsWith(TAG))) };
}

export function installed(answer) {
  return answer !== null && typeof answer === "object" && typeof answer.installed === "string" && answer.installed !== "";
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
