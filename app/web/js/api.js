// Calls to the local server. Every call gives a Result and never throws:
//   {ok, status, data, problems, written, unauthorised}
// ok is true for 200 and 202; status is 0 when the server could not be reached; problems are the server's lines as
// written (or one line made from the status); written is the draw's already-written rows (else []).
// Two flags exist only when true: `offline` (the server could not be reached) and `timedOut` (a run was still going
// after ten minutes; status is 0 too), so a page never compares problem lines. A 2xx body that cannot be read is not
// ok. After any answer that is not ok to a write, a page re-reads the ledger before deciding what happened.
import { T } from "./text.js";

const POLL_MS = 1500;
const POLL_LIMIT_MS = 10 * 60 * 1000;

let fetchImpl = null;
let waitImpl = null;

// For tests: replace fetch and/or the pause between polls. configure() with nothing restores the defaults.
export function configure({ fetch, wait } = {}) {
  fetchImpl = fetch || null;
  waitImpl = wait || null;
}

function result(fields) {
  return { ok: false, status: 0, data: null, problems: [], written: [], unauthorised: false, ...fields };
}

async function call(path, init) {
  let response, text;
  try {
    response = await (fetchImpl || globalThis.fetch)(path, { credentials: "same-origin", ...init });
    text = await response.text();
  } catch (error) {
    return result({ problems: [T.offline], offline: true });
  }
  const status = response.status;
  const ok = status === 200 || status === 202;
  let body, readable = true;
  try {
    body = JSON.parse(text);
  } catch (error) {
    readable = false;
  }
  if (ok && readable) return result({ ok, status, data: body });
  const lines = readable && body !== null && typeof body === "object" && Array.isArray(body.problems) ? body.problems : null;
  return result({
    status,
    problems: lines || [T.httpError(status)],
    written: readable && body !== null && Array.isArray(body.written) ? body.written : [],
    unauthorised: status === 403,
  });
}

export function get(path) {
  return call(path, { method: "GET" });
}

export function post(path, body) {
  return call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

// Reads every path in parallel: {[path]: data, problems: {[path]: lines}} (the shape of a fixture). A path that was
// refused (or could not be read) is null with its lines under `problems`. `unauthorised: true` is added when any
// path answered 403: the page must then ask the user to reopen the app instead of drawing. `offline: true` is added
// when any path could not be reached: the page keeps what it last drew.
export async function load(paths) {
  const results = await Promise.all(paths.map(get));
  const out = { problems: {} };
  paths.forEach((path, i) => {
    const r = results[i];
    out[path] = r.ok ? r.data : null;
    if (!r.ok) out.problems[path] = r.problems;
    if (r.unauthorised) out.unauthorised = true;
    if (r.offline) out.offline = true;
  });
  return out;
}

function pause(ms) {
  return waitImpl ? waitImpl(ms) : new Promise((resolve) => setTimeout(resolve, ms));
}

// GET /api/run until nothing is running; the last answer. Stops on a failed answer, or after ten minutes.
async function untilIdle() {
  for (let waited = 0; ; waited += POLL_MS) {
    const r = await get("/api/run");
    if (!r.ok || r.data === null || r.data.running === false) return r;
    if (waited >= POLL_LIMIT_MS) return result({ problems: [T.runTimeout], timedOut: true });
    await pause(POLL_MS);
  }
}

// POST /api/run, then wait for the run (the one just started, or the one already going after a 409).
export async function runAndWait(update) {
  const first = await post("/api/run", { update });
  if (first.status !== 202 && first.status !== 409) return first;
  return untilIdle();
}

// A recalculation (the daily run without downloading). After a 409 the run that was going may have read the ledger
// before the event just recorded, so once it ends the run is requested again and waited for.
export async function recalc() {
  const first = await post("/api/run", { update: false });
  if (first.status !== 409) return first.status === 202 ? untilIdle() : first;
  const earlier = await untilIdle();
  if (!earlier.ok || earlier.data === null || earlier.data.running !== false) return earlier;
  return runAndWait(false);
}
