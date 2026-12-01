// The app: start-up, the seven pages, the header and the actions every page shares. This file is the DOM wiring;
// what it decides lives in route.js and model/header.js.
//
// The app object a page's render(root, vm, app) receives:
//   app.act(event) -> Promise<Result>: POST /api/event, then always a reload (after any answer that is not ok the
//     page re-reads before showing anything as recorded or not); when the event needs a recalculation it is started
//     after that reload and not waited for. A refusal's lines are in the Result's problems for the caller to show.
//   app.reload() -> Promise<data | null>: re-reads and redraws the header and the page; answers what was read (the
//     shape of a fixture), or null when nothing was drawn (offline, the key no longer works).
//   app.post(path, body) -> Promise<Result>: a bare POST (a page that sends several events in a row re-reads itself).
//   app.recalc() -> Promise<Result>: starts the recalculation in the background, with the header showing that a run
//     is going (route.background: one at a time, never more than one waiting); when the last one asked for ends, the
//     page re-reads itself by the rule of a run the Mac app finished (never under an open dialog, focus kept), and
//     the lines of one that did not end well go to the header. The promise (which never rejects) ends with the run;
//     a write waits for it only when its answer was lost and the ledger could not be re-read (actions.send).
//   app.settled() -> Promise: ends when the recalculation the page started (and any queued behind it) has ended; a
//     write the server checks against the current list (a tick, a cancel, a skip, the draw) waits for it first.
//   app.today: GET /api/setup's today (the browser clock is never used for dates).
//   app.ready() -> Promise<boolean>: a dialog that prefills or checks a date (or dates an event) reads GET /api/setup
//     again before it opens (app.today then holds the server's today); false when that read failed: the dialog does
//     not open and the header shows the offline or the server's line (a 403: the reopen line).
//   app.freshToday() -> Promise<route.todayOf answer>: the same read, made again in a dialog's submit before it builds
//     its events (a dialog left open across midnight checks against the new day, ruling R31).
// The page re-reads itself when its window comes back (visible again or focused) unless a dialog or a menu is open
// or a write is pending, and when the nav link of the page already shown is pressed (ruling R31). A return while a
// dialog or a menu was open re-reads once when it closes, unless something re-read meanwhile (N6). After a return
// re-read, focus that was in the page goes back to the same control, else to the heading (N2).
// Like a desktop app: no web context menu (except in a field); inside the Mac app a press on the toolbar band or the
// navigation's empty part moves the window (route.dragOf), and the app's menu items (twsig:menu) act as the nav links
// and the update button do (route.menuStep).
import { T } from "./text.js";
import { h, clear } from "./ui/dom.js";
import { icon } from "./ui/icon.js";
import { dialog, guard, closableLine, closeAll, onClosed as onDialogClosed } from "./ui/dialog.js";
import { get, post, load, runAndWait, recalc } from "./api.js";
import { acceptCopy, moveWindow } from "./shell.js";
import { needsRecalc, onList } from "./model/events.js";
import { linesOf } from "./model/actions.js";
import * as header from "./model/header.js";
import { isOpen as dialogOpen } from "./ui/dialog.js";
import { closeMenu, isMenuOpen, onMenuClosed } from "./ui/menu.js";
import { focusBack } from "./ui/row-actions.js";
import {
  ROUTES, route, routeCode, originOf, pageEndpoints, coalesce, background, watchStep, mainOf, windowStep, closedStep, refocusOf, sameLink, todayOf,
  blankOf, dragOf, menuStep,
} from "./route.js";
import * as todayModel from "./model/today.js";
import * as todayView from "./pages/today.js";
import * as holdingsModel from "./model/holdings.js";
import * as holdingsView from "./pages/holdings.js";
import * as candidatesModel from "./model/candidates.js";
import * as candidatesView from "./pages/candidates.js";
import * as ideasModel from "./model/ideas.js";
import * as ideasView from "./pages/ideas.js";
import * as scorecardModel from "./model/scorecard.js";
import * as scorecardView from "./pages/scorecard.js";
import * as settingsModel from "./model/settings.js";
import * as settingsView from "./pages/settings.js";
import * as helpModel from "./model/help.js";
import * as helpView from "./pages/help.js";
import * as setupView from "./pages/setup.js";

// Each page: {model, view} (model/<page>.js and pages/<page>.js).
const PAGES = {
  today: { model: todayModel, view: todayView },
  holdings: { model: holdingsModel, view: holdingsView },
  candidates: { model: candidatesModel, view: candidatesView },
  ideas: { model: ideasModel, view: ideasView },
  scorecard: { model: scorecardModel, view: scorecardView },
  settings: { model: settingsModel, view: settingsView },
  help: { model: helpModel, view: helpView },
};

const POLL_MS = 1500;

const state = {
  ctx: null,          // {today}
  vm: null,           // the header's last view model
  busy: 0,            // runs this page started and is waiting for
  notice: [],         // lines of this page's last run or recalculation that did not end well
  watching: false,    // polling a run someone else started
  stopped: false,     // the key no longer works: nothing more is drawn
  offlineShown: false, // the header carries the offline line
  dismissed: new Set(), // header lines the user closed: the run they belong to and the line (renderHeader)
  setup: false,       // first-time setup is shown instead of the seven pages
  writing: 0,         // POSTs sent and not answered yet
  away: false,        // the window was left (blurred or hidden) since it last came back
  pending: false,     // a return came while a dialog or a menu was open and nothing has re-read since
  from: null,         // the page a detail view was opened from, when it is another page (route.js originOf)
};
const el = {};

// The links are made once (so a focused link keeps focus); a drawn page only moves aria-current.
function buildNav() {
  el.links = {};
  for (const name of ROUTES) {
    // the link of the page already shown changes no hash: it re-reads the page
    el.links[name] = h("a", { href: `#/${name}`, onclick: () => { if (!state.stopped && sameLink(location.hash, name)) reload(); } }, T.nav[name]);
    el.nav.append(el.links[name]);
  }
}

function markNav(current) {
  for (const name of ROUTES) {
    if (name === current) el.links[name].setAttribute("aria-current", "page");
    else el.links[name].removeAttribute("aria-current");
  }
}

// The header's elements are made once and only updated, so a focused button stays focused. Until the first render
// the header is hidden (no empty title, no lone button); the update button always has its name.
function buildHeader() {
  el.top.hidden = true;
  el.title = h("h1", { tabindex: "-1" });
  el.sub = h("span", { class: "top-sub" });
  el.updateLabel = h("span");
  el.update = h("button", { type: "button", class: "top-update", "aria-label": T.update, onclick: () => update() },
    icon("refresh"), el.updateLabel);
  el.lines = h("div", { class: "top-lines", role: "status" });
  el.restartButton = h("button", { type: "button", class: "btn-neutral", onclick: () => restart() }, T.restart);
  el.restart = h("div", { class: "top-restart", hidden: true }, el.restartButton);
  clear(el.top).append(
    h("div", { class: "top-line" }, h("div", { class: "top-heading" }, el.title, el.sub), el.update),
    el.lines,
    el.restart,
  );
}

function renderHeader(extra = []) {
  // during first-time setup the header is a plain title; the update button shows only while a run is going
  if (state.setup) return renderSetupHeader();
  el.top.hidden = false;
  el.update.hidden = false;
  const vm = state.vm || { title: T.noList, sub: "", problems: [], notes: [], canRestart: false, running: false, stamp: "" };
  el.title.textContent = vm.title;
  el.sub.textContent = vm.sub;
  el.sub.hidden = vm.sub === "";
  const running = isRunning();
  el.update.setAttribute("aria-disabled", running ? "true" : "false");
  el.update.setAttribute("aria-label", running ? T.updating : T.update);
  el.updateLabel.textContent = running ? T.updating : "";
  el.updateLabel.hidden = !running;
  const problems = [...new Set([...vm.problems, ...state.notice, ...extra])];
  state.offlineShown = extra.includes(T.offline);
  // a closed line stays closed for the run it belongs to (vm.stamp); a later run that writes it again shows it again
  const keyOf = (line) => `${vm.stamp}\n${line}`;
  const shown = [...vm.notes, ...problems].filter((line) => !state.dismissed.has(keyOf(line)));
  clear(el.lines).append(...shown.map((line, i) => closableLine(line, () => dismissLine(keyOf(line), shown, i), `line:${i}`)));
  el.restart.hidden = !vm.canRestart || running;
}

// Closing a line: it is remembered (for this session of the app) and the header drawn again; focus goes to the next
// line's close button, else to the title.
function dismissLine(key, shown, i) {
  state.dismissed.add(key);
  renderHeader();
  const next = el.lines.querySelectorAll(".line-close")[Math.min(i, shown.length - 2)];
  (next || el.title).focus();
}

function renderSetupHeader() {
  const running = state.busy > 0;
  el.top.hidden = false;
  el.title.textContent = T.setup.title;
  el.sub.hidden = true;
  el.update.hidden = !running;
  el.update.setAttribute("aria-disabled", "true");
  el.update.setAttribute("aria-label", T.updating);
  el.updateLabel.textContent = T.updating;
  el.updateLabel.hidden = false;
  clear(el.lines);
  el.restart.hidden = true;
  state.offlineShown = false;
}

function isRunning() {
  return Boolean(state.vm && state.vm.running) || state.busy > 0;
}

// After a header action: focus stays on the pressed button while it still applies, else goes to the heading.
function settleFocus(button) {
  if (!button.isConnected || button.closest("[hidden]")) el.title.focus();
}

function line(text) {
  return h("p", { class: "page-line" }, text);
}

// A 403: the key cookie is missing or the server was restarted. One line, nothing else, no retry.
function reopen() {
  state.stopped = true;
  clear(el.nav);
  clear(el.top);
  closeAll();
  clear(document.getElementById("dialog-root"));
  document.body.classList.remove("modal-open");
  clear(el.page).append(line(T.reopen));
}

async function draw() {
  if (state.stopped) return null;
  // any re-read answers a return left pending
  state.pending = false;
  const setup = await get("/api/setup");
  if (setup.unauthorised) return reopen();
  if (setup.offline) return offline();
  const needed = setup.ok && setup.data !== null && setup.data.needed === true;
  if (setup.ok && setup.data !== null) state.ctx = { today: setup.data.today };
  if (needed) return showSetup();
  const name = route(location.hash);
  const page = setup.ok && !needed ? PAGES[name] : null;
  const data = await load(pageEndpoints(page && page.model, header));
  if (data.unauthorised) return reopen();
  if (data.offline) return offline();
  if (!setup.ok) data.problems["/api/setup"] = setup.problems;

  state.vm = header.build(data, state.ctx);
  markNav(name);
  renderHeader();
  // a menu opened from a row of the page drawn before is closed (its items would act on rows no longer there)
  closeMenu();
  clear(el.page);
  // the ledger is written but no list was made (the first list's run did not happen, ruling R28): one line and a
  // button that makes it; while a run is going, the line only (the run watcher reloads when it ends)
  const main = mainOf({
    needed: false, route: name, view: data["/api/view"], viewRefused: Boolean(data.problems["/api/view"]),
    running: isRunning(),
  });
  if (main === "make" || main === "wait") el.page.append(noList(main === "make"));
  else if (page) {
    const vm = page.model.build(data, { ...state.ctx, code: routeCode(location.hash) });
    // a page with nothing to draw for want of a list: the same line, without the button
    if (blankOf({ view: data["/api/view"], viewRefused: Boolean(data.problems["/api/view"]), vm })) el.page.append(noList(false));
    else page.view.render(el.page, vm, app);
  }
  if (state.vm.running && state.busy === 0) watchRun();
  return data;
}

function noList(withButton) {
  return h("div", { class: "make-list" }, h("p", null, T.noListYet),
    withButton ? h("button", { type: "button", class: "btn-neutral", onclick: () => makeList() }, T.makeList) : null);
}

// 產生清單: the run without downloading (docs/本機介面.md section 7 step 2.4), then a re-read. While its run goes the
// button is not drawn (the line stays) and focus is on the heading; it stays there whether a list came or not.
const makeList = guard(async () => {
  if (isRunning()) return;
  const job = whileRunning(() => runAndWait(false));
  for (const button of el.page.querySelectorAll(".make-list button")) button.remove();
  el.title.focus();
  await job;
  await reload();
  if (!document.activeElement || document.activeElement === document.body) el.title.focus();
});

// The server could not be reached: the page on screen (and the nav's mark) stay; a run that was going is watched
// until the server answers.
function offline() {
  renderHeader([T.offline]);
  if (state.vm && state.vm.running && state.busy === 0) watchRun();
}

const reload = coalesce(draw);

// The re-read of a return to the window: focus that was in the page and was drawn away goes back to the control with
// the same key (data-key), else to the heading, without scrolling the page; focus outside the page is never moved (N2).
async function returnReread() {
  const active = document.activeElement;
  const inPage = Boolean(active) && active !== document.body && el.page.contains(active);
  const key = inPage && active.dataset ? active.dataset.key || null : null;
  await reload();
  const kept = inPage && active.isConnected && document.activeElement === active;
  if (refocusOf({ inPage, kept }) === "back") focusBack(el.page, key, { preventScroll: true });
}

// A window left open goes stale (the day changes, a run makes the final list, the server comes back): it re-reads
// when it comes back, once per return (ruling R31); also when a run ends (the Mac app's, or the page's own
// recalculation in the background).
function windowEvent(signal) {
  if (state.stopped) return;
  const step = windowStep(state.away, signal, dialogOpen() || isMenuOpen() || state.writing > 0);
  state.away = step.away;
  if (step.pending) state.pending = true;
  if (step.reread) returnReread();
}

// A dialog or a menu closed: the re-read a return left pending, once nothing else is open (N6). It runs after the
// closing code has finished (focus is back on the opener, a chosen item has started).
function afterClose() {
  setTimeout(() => {
    if (state.stopped) return;
    const step = closedStep(state.pending, dialogOpen() || isMenuOpen() || state.writing > 0);
    state.pending = step.pending;
    if (step.reread) returnReread();
  }, 0);
}

// First-time setup (pages/setup.js) replaces the seven pages and the nav until it is done; it is started once and
// drives itself (a reload meanwhile leaves it as it is). It ends on the Today page with the first list.
function showSetup() {
  if (state.setup) return null;
  state.setup = true;
  el.nav.hidden = true;
  closeMenu();
  renderHeader();
  setupView.start(clear(el.page), {
    today: state.ctx.today,
    runAndWait,
    load,
    post: send,
    busy: (on) => {
      state.busy += on ? 1 : -1;
      renderHeader();
    },
    done: (result) => {
      state.setup = false;
      el.nav.hidden = false;
      state.notice = result && !result.ok ? result.problems : [];
      if (location.hash !== "#/today") location.hash = "#/today";
      else reload();
    },
    reopen,
  });
  return null;
}

function pause(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// The page was loaded during a run it did not start: poll until it ends (through spells offline), then reload once.
async function watchRun() {
  if (state.watching) return;
  state.watching = true;
  let step;
  try {
    do {
      await pause(POLL_MS);
      const answer = await get("/api/run");
      step = watchStep(answer);
      // The offline line is drawn on the first unreachable poll and taken away once the server answers again.
      if (Boolean(answer.offline) !== state.offlineShown) renderHeader(answer.offline ? [T.offline] : []);
    } while (step.next === "keep");
  } finally {
    state.watching = false;
  }
  if (step.next === "reopen") return reopen();
  if (step.clearNotice) state.notice = [];
  await reload();
}

// Runs `job` with the update button showing that a run is going. -> the job's Result
async function shown(job) {
  state.busy++;
  renderHeader();
  try {
    return await job();
  } finally {
    state.busy--;
  }
}

// Runs `job` (a run the page waits for) with the update button showing that a run is going; its lines when it did
// not end well go to the header.
async function whileRunning(job) {
  state.notice = [];
  const r = await shown(job);
  if (!r.ok) state.notice = r.problems;
}

// The recalculation a write leaves behind, in the background (route.background): the header shows the run; when the
// last one ends the header is redrawn (its lines, when it did not end well) and the page re-reads itself as after a
// run the Mac app finished (windowEvent "ran": now, or once the open dialog or menu closes).
const recalcLater = background({
  run: () => {
    state.notice = [];
    return shown(recalc);
  },
  lines: (problems) => {
    state.notice = problems;
  },
  reread: () => {
    if (state.stopped) return;
    renderHeader();
    windowEvent("ran");
  },
});

// While any run is going the button is aria-disabled (it keeps focus) and a press does nothing.
const update = guard(async () => {
  if (isRunning()) return;
  await whileRunning(() => runAndWait(true));
  await reload();
});

// Every POST of the page: counted while it is unanswered (the window's return does not re-read meanwhile).
async function send(path, body) {
  state.writing++;
  try {
    return await post(path, body);
  } finally {
    state.writing--;
  }
}

// GET /api/setup read again; the page's today follows it.
async function freshToday() {
  const t = todayOf(await get("/api/setup"));
  if (t.today !== null) state.ctx = { ...(state.ctx || {}), today: t.today };
  else if (t.reopen) reopen();
  return t;
}

async function ready() {
  const t = await freshToday();
  if (t.today !== null) return true;
  if (!t.reopen) renderHeader(t.lines);
  return false;
}

async function act(event) {
  if (onList(event.type)) await recalcLater.idle();
  state.notice = [];
  const r = await send("/api/event", event);
  await reload();
  if (r.ok && needsRecalc(event.type)) recalcLater();
  return r;
}

// Continue the record: ask first; only a confirmed press posts, and then the list is recalculated.
const restart = guard(async () => {
  const submitted = await dialog({
    title: T.restart,
    body: h("p", null, T.restartConfirm),
    submit: {
      label: T.restart,
      run: async () => {
        const r = await send("/api/log/restart", { confirm: true });
        if (r.ok) {
          // inside the Mac app its stored fingerprint copy follows the restarted log (not awaited; a failure is left
          // to the app's own stop screen)
          acceptCopy();
          return null;
        }
        reload();
        return linesOf(r);
      },
    },
  });
  if (!submitted) return settleFocus(el.restartButton);
  const job = whileRunning(recalc);
  settleFocus(el.restartButton);
  await job;
  await reload();
  settleFocus(el.restartButton);
});

// What counts as a control for a press that could move the window: anything that acts or can take focus.
const CONTROL = 'a, button, input, select, textarea, label, summary, [role="button"], [role="menu"], [role="menuitem"], [contenteditable], [tabindex]:not([tabindex="-1"])';

function pressed(event) {
  const target = event.target instanceof Element ? event.target : null;
  const kind = dragOf({
    button: event.button,
    detail: event.detail,
    y: event.clientY,
    inNav: Boolean(target && el.nav.contains(target)),
    control: Boolean(target && target.closest(CONTROL)),
    modal: dialogOpen() || Boolean(target && target.closest("#dialog-root")),
  });
  if (kind === null) return;
  event.preventDefault();
  moveWindow(kind);
}

function menuCommand(event) {
  const step = menuStep(event.detail, {
    stopped: state.stopped, setup: state.setup, modal: dialogOpen(), running: isRunning(), hash: location.hash,
  });
  if (step === null) return;
  if (step.update) update();
  else if (step.reload) reload();
  else location.hash = `#/${step.go}`;
}

const app = {
  act,
  reload,
  post: send,
  ready,
  freshToday,
  recalc: recalcLater,
  settled: () => recalcLater.idle(),
  get today() {
    return state.ctx ? state.ctx.today : null;
  },
  // the page a detail view was opened from, when it is another page (null: its own list)
  get from() {
    return state.from || null;
  },
};

function start() {
  document.title = T.app;
  el.nav = document.getElementById("nav");
  el.top = document.getElementById("top");
  el.page = document.getElementById("page");
  el.nav.setAttribute("aria-label", T.navLabel);
  buildNav();
  buildHeader();
  window.addEventListener("hashchange", (event) => {
    // a detail view opened from another page's list leads back to that page (route.js originOf)
    const hashOf = (url) => { const at = typeof url === "string" ? url.indexOf("#") : -1; return at === -1 ? "" : url.slice(at); };
    state.from = originOf(hashOf(event.oldURL), location.hash);
    if (state.stopped) return;
    el.page.scrollTop = 0; // the page is what scrolls
    reload();
  });
  onDialogClosed(afterClose);
  // a chosen item opens its dialog or makes its write (which re-reads): the pending re-read waits for that
  onMenuClosed((chosen) => { if (!chosen) afterClose(); });
  document.addEventListener("visibilitychange", () => windowEvent(document.visibilityState === "visible" ? "return" : "leave"));
  window.addEventListener("focus", () => windowEvent("return"));
  window.addEventListener("blur", () => windowEvent("leave"));
  // the Mac app finished a run (ruling S9)
  window.addEventListener("twsig:ran", () => windowEvent("ran"));
  // the Mac app's own update changed: the Settings page's 版本 and 新版 rows are read again (nothing on another page)
  window.addEventListener("twsig:update", () => settingsView.updateChanged());
  // the Mac app's menu items
  window.addEventListener("twsig:menu", menuCommand);
  document.addEventListener("contextmenu", (event) => {
    if (!(event.target instanceof Element && event.target.closest("input, textarea"))) event.preventDefault();
  });
  if (document.documentElement.classList.contains("in-app")) document.addEventListener("mousedown", pressed);
  reload();
}

start();
