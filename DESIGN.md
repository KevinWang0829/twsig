# Frontend Interface Design Spec

## 1. Layout and information

* No boxes inside boxes. No nested cards and no extra dividers.
* No taglines, subtitles, secondary labels or explanatory text.
* Separate levels of content with alignment and spacing, not with text that explains the interface.

## 2. Visuals, color and whitespace

* Overall reference: the minimal style of Apple's website.
* Color ratio: 90% of the area in neutral black, white and gray; 10% in one accent color that marks the core action or key data.
* No gradients, saturated colors, neon colors or cards with complex shadows.
* Weight and lightness contrast: headings bolder and darker, body text lighter and paler.
* More whitespace: set component padding and margins to 1.5 times a typical page. Leave space empty rather than filling it.

## 3. Type, grid and icons

* Font: use Geist everywhere.
* Size and weight: headings 18px and bold (weight 600 or 700); body text 16px or 14px at regular (400) or medium (500) weight.
* Text color: primary text #181818, secondary text #6A6A6A.
* Spacing grid: every spacing value is a whole multiple of 4px, with no exceptions.
* Corner radius: between 8px and 40px by component size and level (small radius for small buttons, large radius for large dialogs).
* Icons: use the Reicon icon library (https://reicon.dev/docs). Icon glyph 18px, stroke width 1.5px, inside a transparent 24px × 24px frame.

## 4. Interaction

* Show controls by intent: hide secondary action buttons by default; show them when the user hovers, focuses, scrolls near, or starts working in that area.

## 5. Render acceptance

* The browser's real rendered result is the standard, not the values computed from code. After writing code, check alignment, line wrapping, whitespace and overlap in the real page.

## 6. Adjustments for this project

This app is a dark, black desk. Where this section differs from the sections above, this section wins.

* Colors: background #000000; primary text #EDEDED; secondary text #8C8C8C; hovered row #141414. These replace the light values of section 3.
* The only chromatic colors are red for buying (#FF453A) and green for selling (#32D74B), the Taiwan convention. There is no accent color; the 90/10 split of section 2 does not apply. The primary button is #EDEDED with black text.
* Red is only for buying and green only for selling (including the cell of a holding that broke its line today, and the buy and sell marks of a chart). Positive and negative returns are not colored; they carry a sign, and the minus sign is U+2212.
* Font sizes are only 18px, 16px and 14px. Geist is vendored as a file (latin variable weights, SIL Open Font License 1.1); Chinese falls back to PingFang TC. Nothing is loaded from the network.
* Icons are the seven Reicon glyphs in `js/ui/icon.js` (Reicon 1.2.5, MIT, vendored by `app/tools/vendor.mjs`): 18px, stroke 1.5, in a transparent 24px frame.
* No box inside a box, no dividers, no gradients, no shadows. A dialog floating above the page may have one soft shadow.
* Three kinds of button, defined once in `app/web/css/app.css`: `.btn` is the primary one (#EDEDED with black text), at most one per view: the page's main action, and a dialog's submit button is that dialog's one; `.btn-neutral` (the hovered-row grey #141414 with primary text, the same radius, padding and height as `.btn`) is every other real action; `.btn-quiet` (transparent, secondary text) is a row action revealed by intent and a dialog's cancel.
* Secondary actions appear only on hover or keyboard focus of their row (`:hover` and `:focus-within`, inside `@media (hover: hover)`).
* There is no multi-level menu in this app, so the open delay, close delay and safe triangle of the skill's section 4 are not used.
* Radios and check boxes are drawn by `app/web/css/app.css`, never by the engine (WebKit draws the system control, grey in an inactive window): a 16px circle, empty a 2px secondary-text ring, a checked radio a 5px primary ring around a black centre, a checked box a full primary disc.
* Focus is always visible: a 2px outline in the primary text color with a 2px offset. Outline values are not spacing and are outside the 4px rule.
* Laid out like a desktop window, not a centred web page: the 184px navigation sits at the window's left edge, full height; the content column takes the rest and keeps a 1264px measure at most (running text 1000px), left-aligned, 32px on each side, so a full-screen window on a 1512px screen is filled like any smaller one. From 1440px up the Today page lays its two groups side by side (what is to do | the allocation, the market and the account, a 368px column); below that they are one column. A stock's fact blocks sit side by side, as many as the width holds. The window and the header (`#top`) never scroll: only the page (`#page`) does, with its scrollbar at the window's right edge, so an overscroll bounce moves only the page. Inside the Mac app the top 52px is the window's toolbar band (traffic lights above the navigation, the header's title line centred in it) and the navigation is transparent over the system's sidebar material; no divider and no shadow separates them.
* A desktop app's hand feel: text is not selectable and the pointer stays the arrow everywhere (buttons and links too); only inputs, text areas, the 說明 page's paragraphs and problem lines are selectable. No web context menu (except in a field), nothing can be dragged out of the page, and inside the app the toolbar band and the navigation's empty part drag the window (a double click zooms it).
