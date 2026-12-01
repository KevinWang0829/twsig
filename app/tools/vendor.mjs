// Vendors the two third-party assets of the web pages. Run once by hand; its output is committed.
// It never downloads anything and never runs at page load. It only READS text files of the two unpacked
// packages (it does not import or execute any code from them).
//
//   Fetch the tarballs (downloads only, runs no package script) and unpack each into its own empty directory:
//     npm pack @fontsource-variable/geist@5.3.0 --pack-destination <scratch>/packs
//     npm pack reicon@1.2.5 --pack-destination <scratch>/packs
//     mkdir <scratch>/geist <scratch>/reicon
//     tar -xzf <scratch>/packs/fontsource-variable-geist-5.3.0.tgz -C <scratch>/geist
//     tar -xzf <scratch>/packs/reicon-1.2.5.tgz -C <scratch>/reicon
//
//   Then:  node app/tools/vendor.mjs <scratch>/geist/package <scratch>/reicon/package
//
// Writes: app/web/vendor/geist/{geist-latin-wght-normal.woff2,LICENSE} (OFL-1.1), app/web/vendor/reicon/LICENSE (MIT)
// and the markup block of app/web/js/ui/icon.js (between its BEGIN ICONS / END ICONS comments).
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const WEB = join(dirname(fileURLToPath(import.meta.url)), "..", "web");

// Our icon name -> the Reicon icon (file name under icons/) that draws it.
// Reicon has no icon called "close"; "Xmark" (two stroked lines) is the closest.
const WANTED = {
  close: "Xmark",
  refresh: "Refresh",
  plus: "Plus",
  check: "Check",
  more: "More",
  "chevron-right": "ChevronRight",
  alert: "Alert",
};

function fail(message) {
  console.error(`vendor.mjs: ${message}`);
  process.exit(1);
}

function readPackage(dir, name, version) {
  if (!dir) fail("usage: node app/tools/vendor.mjs <geist package dir> <reicon package dir>");
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  if (pkg.name !== name || pkg.version !== version) fail(`${dir} is ${pkg.name}@${pkg.version}, expected ${name}@${version}`);
  return pkg;
}

// ---- Geist
const [geistDir, reiconDir] = process.argv.slice(2);
readPackage(geistDir, "@fontsource-variable/geist", "5.3.0");
const fontDir = join(WEB, "vendor", "geist");
mkdirSync(fontDir, { recursive: true });
copyFileSync(join(geistDir, "files", "geist-latin-wght-normal.woff2"), join(fontDir, "geist-latin-wght-normal.woff2"));
copyFileSync(join(geistDir, "LICENSE"), join(fontDir, "LICENSE"));

// ---- Reicon
const reicon = readPackage(reiconDir, "reicon", "1.2.5");
if (reicon.license !== "MIT") fail(`reicon declares licence ${reicon.license}, expected MIT`);

// The package ships no licence file; this is the standard MIT text with the author named in its package.json.
const author = reicon.author && reicon.author.name;
if (!author) fail("reicon package.json names no author");
const licence = `MIT License

Copyright (c) ${author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
`;
mkdirSync(join(WEB, "vendor", "reicon"), { recursive: true });
writeFileSync(join(WEB, "vendor", "reicon", "LICENSE"), licence);

// The outline markup of one icon: the template string after `O:` in icons/<File>.js, read as text.
function outlineMarkup(file) {
  let source;
  try {
    source = readFileSync(join(reiconDir, "icons", `${file}.js`), "utf8");
  } catch {
    fail(`Reicon has no icon file icons/${file}.js`);
  }
  const m = source.match(/^\s*O:\s*`([^`]*)`/m);
  if (!m || !m[1].includes("<")) fail(`icons/${file}.js has no outline markup`);
  return m[1];
}

// 18px glyphs are drawn by the wrapper (icon.js); here: stroke width 1.5, only currentColor or none.
function normalise(name, markup) {
  const out = markup
    .replace(/stroke-width="[^"]*"/g, 'stroke-width="1.5"')
    .replace(/\s+/g, " ")
    .trim();
  for (const [, value] of out.matchAll(/\b(?:fill|stroke)="([^"]*)"/g)) {
    if (value !== "none" && value !== "currentColor") fail(`icon ${name} has a fixed colour: ${value}`);
  }
  if (/['\\]/.test(out)) fail(`icon ${name} has a quote or backslash the string writer does not handle`);
  if (/<(script|style|image|foreignObject)\b|\son[a-z]+=/i.test(out)) fail(`icon ${name} has unexpected content`);
  return out;
}

const lines = Object.entries(WANTED).map(([name, file]) => {
  return `  ${/^[a-z]+$/.test(name) ? name : `"${name}"`}: '${normalise(name, outlineMarkup(file))}',`;
});

const iconFile = join(WEB, "js", "ui", "icon.js");
const current = readFileSync(iconFile, "utf8");
const pattern = /(\/\/ BEGIN ICONS[^\n]*\n)[\s\S]*?(\/\/ END ICONS)/;
if (!pattern.test(current)) fail("icon.js has no BEGIN ICONS / END ICONS block");
writeFileSync(iconFile, current.replace(pattern, (_, begin, end) => `${begin}${lines.join("\n")}\n${end}`));
console.log(`vendored ${Object.keys(WANTED).length} icons and the Geist latin variable font`);
