// A small single-level menu anchored to a button (a row's secondary actions on a narrow window). Importing this file
// touches no DOM; nextIndex(), keyOutcome() and placement() are pure.
//
// toggleMenu(button, items: [{label, ariaLabel, run}]): opens the menu under the button (above it when there is no
// room below), focus on the first item; pressed again while its menu is open, it closes it. The menu is named by the
// button's own label and each item by its ariaLabel (the stock it acts on). ArrowDown/ArrowUp move (wrapping),
// Home/End jump; Esc closes and returns focus to the button; Tab closes it, puts focus on the button and lets the Tab
// go on from there; a click outside, a scroll or a resize closes it; choosing an item closes it and then runs it.
// Only one menu is open at a time: opening another closes the first, and closeMenu() closes whichever is open (the
// app calls it before every page render, so no menu outlives the rows it was opened from).
import { h } from "./dom.js";

const GAP = 4;      // between the button and the menu
const MARGIN = 8;   // kept free at the viewport's edges

// The index focus moves to for a key, or null when the key does not move it.
export function nextIndex(key, index, count) {
  if (count <= 0) return null;
  if (key === "ArrowDown") return index < 0 ? 0 : (index + 1) % count;
  if (key === "ArrowUp") return index < 0 ? count - 1 : (index - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

// What a key pressed inside an open menu does: {close, refocus, prevent} or {move: index, prevent}, or null.
export function keyOutcome(key, shift, index, count) {
  if (key === "Escape") return { close: true, refocus: true, prevent: true };
  if (key === "Tab") return { close: true, refocus: true, prevent: false };
  const to = nextIndex(key, index, count);
  return to === null ? null : { move: to, prevent: true };
}

// Where the menu goes: {top, left, above}. `anchor` is the button's rect, `size` the menu's {width, height} and
// `viewport` {width, height}. Below the button when it fits, else above it when that fits better; its right edge
// lines up with the button's and it is kept inside the viewport on both sides.
export function placement(anchor, size, viewport) {
  const below = anchor.bottom + GAP;
  const roomBelow = viewport.height - MARGIN - below;
  const roomAbove = anchor.top - GAP - MARGIN;
  const above = size.height > roomBelow && roomAbove > roomBelow;
  const top = above ? Math.max(MARGIN, anchor.top - GAP - size.height) : below;
  const maxLeft = Math.max(MARGIN, viewport.width - MARGIN - size.width);
  const left = Math.min(Math.max(MARGIN, anchor.right - size.width), maxLeft);
  return { top, left, above };
}

let current = null;   // {close, button}

export function isMenuOpen() {
  return current !== null;
}

// One listener told after the menu has closed, with whether an item was chosen (N6).
let closedListener = null;
export function onMenuClosed(fn) {
  closedListener = fn;
}

export function closeMenu() {
  if (current) current.close(false);
}

export function toggleMenu(button, items) {
  if (current && current.button === button) {
    closeMenu();
    return;
  }
  openMenu(button, items);
}

function openMenu(button, items) {
  closeMenu();
  const buttons = items.map((item, i) => h("button", {
    type: "button", class: "btn-quiet", role: "menuitem", tabindex: "-1", "aria-label": item.ariaLabel || null,
    onclick: () => choose(i),
  }, item.label));
  const menu = h("div", { class: "menu", role: "menu", "aria-label": button.getAttribute("aria-label") }, buttons);
  const entry = { close, button };
  current = entry;

  function close(refocus, chosen = false) {
    if (current !== entry) return;
    current = null;
    menu.remove();
    button.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("keydown", keydown, true);
    window.removeEventListener("scroll", away, true);
    window.removeEventListener("resize", away);
    if (refocus && button.isConnected) button.focus();
    if (closedListener) closedListener(chosen);
  }

  function choose(i) {
    close(false, true);
    items[i].run();
  }

  function outside(event) {
    if (!menu.contains(event.target) && !button.contains(event.target)) close(false);
  }

  function away() {
    close(false);
  }

  function keydown(event) {
    if (!menu.contains(document.activeElement)) return;
    const out = keyOutcome(event.key, event.shiftKey, buttons.indexOf(document.activeElement), buttons.length);
    if (out === null) return;
    if (out.prevent) {
      event.preventDefault();
      event.stopPropagation();
    }
    // Tab: focus is put on the button before the browser moves it, so the Tab goes on from the button
    if (out.close) close(out.refocus);
    else buttons[out.move].focus();
  }

  document.body.append(menu);
  const r = button.getBoundingClientRect();
  const at = placement(r, { width: menu.offsetWidth, height: menu.offsetHeight },
    { width: document.documentElement.clientWidth, height: window.innerHeight });
  menu.style.top = `${at.top}px`;
  menu.style.left = `${at.left}px`;
  button.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  document.addEventListener("keydown", keydown, true);
  window.addEventListener("scroll", away, true);
  window.addEventListener("resize", away);
  if (buttons.length) buttons[0].focus();
}
