// The Mac app around the pages (window.webkit.messageHandlers.shell): the only file that reads window.webkit.
// Importing it touches nothing, so Node can import it.
//
//   shell(timeoutMs = 3000) -> null outside the Mac app, else {call(message) -> Promise<object>}: the app's answer, or a
//     rejection when the app did not answer within the time-out
//   acceptCopy(sh = shell()) -> Promise: after the log was restarted on this page, the app's stored copy of the log's
//     fingerprint follows it ({op: "copy.accept"}); the app's answer, or null outside the app, on a failure or a
//     time-out (the app's own stop screen is then the fallback)
//   moveWindow(kind, sh = shell()) -> the press on the toolbar band or the navigation moves the window: kind "drag"
//     ({op: "window.drag"}) or "zoom" ({op: "window.zoom"}); nothing outside the app or for any other kind; the answer
//     is not waited for and a failure is dropped
const TIMEOUT_MS = 3000;

export function shell(timeoutMs = TIMEOUT_MS) {
  const w = typeof window !== "undefined" ? window : null;
  const handler = w && w.webkit && w.webkit.messageHandlers ? w.webkit.messageHandlers.shell : null;
  if (!handler || typeof handler.postMessage !== "function") return null;
  return {
    call(message) {
      let timer;
      const late = new Promise((resolve, reject) => {
        timer = setTimeout(() => reject(new Error("timeout")), timeoutMs);
      });
      return Promise.race([Promise.resolve().then(() => handler.postMessage(message)), late])
        .finally(() => clearTimeout(timer));
    },
  };
}

export function acceptCopy(sh = shell()) {
  if (!sh) return Promise.resolve(null);
  return sh.call({ op: "copy.accept" }).catch(() => null);
}

const WINDOW_OPS = { drag: "window.drag", zoom: "window.zoom" };

export function moveWindow(kind, sh = shell()) {
  if (!sh || !Object.hasOwn(WINDOW_OPS, kind)) return;
  sh.call({ op: WINDOW_OPS[kind] }).catch(() => null);
}
