// What app.js decides, kept apart from the DOM so Node can test it: which page a hash names, which endpoints a page
// load reads, and how overlapping reloads are run one after another.

import { T } from "./text.js";

export const ROUTES = ["today", "holdings", "candidates", "ideas", "scorecard", "settings", "help"];
export const DEFAULT_ROUTE = "today";

// A hash's path segments: "#/holdings/1103" -> ["holdings", "1103"].
function segments(hash) {
  return typeof hash === "string" ? hash.replace(/^#\//, "").split("/") : [""];
}

// "#/holdings" -> "holdings"; "#/holdings/1103" -> "holdings" (a second segment is the page's code, see routeCode);
// an empty or unknown hash, or more than two segments -> "today".
export function route(hash) {
  const parts = segments(hash);
  return parts.length <= 2 && ROUTES.includes(parts[0]) ? parts[0] : DEFAULT_ROUTE;
}

// The code a page opens on (the detail of one stock): the second segment of a known page's hash, else null.
export function routeCode(hash) {
  const parts = segments(hash);
  if (parts.length !== 2 || route(hash) !== parts[0] || parts[1] === "") return null;
  try {
    return decodeURIComponent(parts[1]);
  } catch (error) {
    return null;
  }
}

// The page a detail view was opened from, when that is another page's list ("#/today" -> "#/holdings/1101": "today"),
// so the detail's way back leads there; null for any other step (the detail's own list is then the way back).
export function originOf(oldHash, newHash) {
  if (routeCode(newHash) === null || routeCode(oldHash) !== null) return null;
  const from = route(oldHash);
  return from !== route(newHash) ? from : null;
}

// The page model's endpoints, then the header's, each path once.
export function pageEndpoints(pageModule, headerModule) {
  const page = pageModule && Array.isArray(pageModule.endpoints) ? pageModule.endpoints : [];
  return [...new Set([...page, ...headerModule.endpoints])];
}

// coalesce(fn) -> run(): run() starts fn when nothing is running; while fn runs, every further run() shares one
// follow-up call of fn that starts after the running one ends. So fn never runs twice at once, and the last
// call's answer always comes from a run that started after it was made.
export function coalesce(fn) {
  let current = null;
  let queued = null;
  function run() {
    if (!current) {
      let started;
      try {
        started = Promise.resolve(fn());
      } catch (error) {
        started = Promise.reject(error);
      }
      current = started.finally(() => { current = null; });
      return current;
    }
    if (!queued) {
      queued = current.catch(() => {}).then(() => {
        queued = null;
        return run();
      });
    }
    return queued;
  }
  return run;
}

// background({run, lines, reread}) -> start(): the recalculation a write leaves behind, run while nobody waits for
// it. One at a time (coalesce): while one runs, every further start() shares one run that starts after it ends, so a
// line written before a start() is always read by a run that started after it, and never more than one run waits.
// A run whose Result is not ok hands its lines to lines(problems); reread() follows the last run asked for (not a run
// another is queued behind). start() -> a promise of the run's Result that never rejects; start.idle() -> the
// promise of the last run asked for (already resolved when none was).
export function background({ run, lines, reread }) {
  const job = coalesce(async () => {
    let r = null;
    try {
      r = await run();
    } catch (error) {
      r = null;
    }
    try {
      if (!r || !r.ok) lines(r && Array.isArray(r.problems) ? r.problems : []);
    } catch (error) {
      // the lines are the app's to show; a failure there does not stop the re-read
    }
    return r;
  });
  let latest = Promise.resolve(null);
  function start() {
    const p = job();
    // the calls that share one queued run share its one re-read
    if (p === latest) return p;
    latest = p;
    p.then(() => {
      if (latest !== p) return;
      try {
        reread();
      } catch (error) {
        // the re-read is the app's; nothing is left waiting on it
      }
    });
    return p;
  }
  start.idle = () => latest;
  return start;
}

// One poll of GET /api/run while watching a run this page did not start: keep polling while it runs or while the
// server cannot be reached; a 403 means the app must be reopened; any other answer ends the watch with a reload,
// and the lines of this page's own earlier run (a time-out, say) are cleared then.
export function watchStep(result) {
  if (result.unauthorised) return { next: "reopen", clearNotice: false };
  if (result.offline) return { next: "keep", clearNotice: false };
  if (result.ok && result.data !== null && result.data.running === true) return { next: "keep", clearNotice: false };
  return { next: "reload", clearNotice: true };
}

// What the main area shows: "setup" while first-time setup is to do; on the Today page, when the ledger is written
// but no list exists (GET /api/view answered null, not a refusal), "wait" while a run is going and "make" otherwise
// (one line and a button that makes the list); else "page". Other pages draw themselves without a list (the Holdings
// page is where the ledger is corrected).
export function mainOf({ needed, route: name, view, viewRefused, running }) {
  if (needed) return "setup";
  if (name !== "today" || view !== null || viewRefused) return "page";
  return running ? "wait" : "make";
}

// A window left open re-reads itself (ruling R31): `away` is whether the window was left (blurred or hidden) since
// the last return; signal "leave" or "return" (focused or visible again); blocked: a dialog or a menu is open or a
// write is pending. -> {away, reread, pending}. One return (it fires both visibilitychange and focus) re-reads at
// most once; a return while something is open is used up as a return and leaves one re-read pending (N6).
// Signal "ran" (the Mac app finished a run, ruling S9): a re-read now, or one pending while something is open;
// whether the window was left stays as it was.
export function windowStep(away, signal, blocked) {
  if (signal === "leave") return { away: true, reread: false, pending: false };
  if (signal === "ran") return { away, reread: !blocked, pending: blocked };
  return { away: false, reread: away && !blocked, pending: away && blocked };
}

// A dialog or a menu closed while a re-read is pending (any re-read meanwhile clears it): the one re-read now, unless
// something is still open (a menu closed into a dialog, a write going). -> {pending, reread}
export function closedStep(pending, blocked) {
  return { pending: pending && blocked, reread: pending && !blocked };
}

// Where focus goes after a return re-read (N2): "none" when it was outside the page area (the nav, the header,
// nothing) or the focused control is still on screen; else "back": the control with the same key, or the heading.
export function refocusOf({ inPage, kept }) {
  return inPage && !kept ? "back" : "none";
}

// Whether a press of the nav link of `name` leaves the hash as it is (no hashchange): the page then re-reads itself.
export function sameLink(hash, name) {
  return hash === `#/${name}`;
}

// GET /api/setup's answer, read by a dialog before it prefills or checks a date (and again before it sends):
// {today} when the server gave its date; else today null with reopen (the key no longer works) or the lines to show.
export function todayOf(result) {
  if (result.ok && result.data && typeof result.data.today === "string") return { today: result.data.today };
  if (result.unauthorised) return { today: null, reopen: true, lines: [] };
  const lines = Array.isArray(result.problems) && result.problems.length ? result.problems : [T.httpError(result.status)];
  return { today: null, reopen: false, lines };
}

// A page whose model has nothing to draw because there is no list (GET /api/view answered null, not a refusal):
// "noList" (one line, ruling R28's words); else null.
export function blankOf({ view, viewRefused, vm }) {
  return vm === null && view === null && !viewRefused ? "noList" : null;
}

// The Mac app's toolbar band: the top 52px of the window (app.css, html.in-app).
export const BAND = 52;

// A press in the Mac app's window -> "drag" (the window follows the pointer), "zoom" (a double click) or null.
// Only the primary button, on the toolbar band (y < BAND) or the navigation's empty part, never on a control (a link,
// a button, a field, anything focusable) and never while a dialog is open. detail is the event's click count.
export function dragOf({ button, detail, y, inNav, control, modal }) {
  if (button !== 0 || control || modal) return null;
  if (!inNav && !(y < BAND)) return null;
  if (detail === 2) return "zoom";
  return detail === 1 ? "drag" : null;
}

// The Mac app's menu items send one event (twsig:menu) with one of these details.
export const MENU = [...ROUTES.map((name) => `go:${name}`), "update"];

// What a menu item does, with the guards of a press of the nav link or the update button: nothing while the page is
// stopped, during first-time setup or under a dialog; "update" nothing while a run is going. A page already shown is
// re-read (as its nav link does). -> {go: name} | {reload: true} | {update: true} | null
export function menuStep(detail, { stopped, setup, modal, running, hash }) {
  if (!MENU.includes(detail) || stopped || setup || modal) return null;
  if (detail === "update") return running ? null : { update: true };
  const name = detail.slice(3);
  return sameLink(hash, name) ? { reload: true } : { go: name };
}
