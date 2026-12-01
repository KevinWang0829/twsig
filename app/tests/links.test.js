import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { linker } from "../web/js/model/links.js";
import { originOf } from "../web/js/route.js";
import { shareParts, heightAt } from "../web/js/ui/chart.js";
import * as today from "../web/js/model/today.js";
import * as scorecard from "../web/js/model/scorecard.js";

const fixture = (name) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));

test("a held or sold stock opens the Holdings detail, a candidate or a ranking stock the Candidates detail, any other none", () => {
  const f = fixture("full");
  const href = linker(f);
  const held = f["/api/book"].lots[0].code;
  const sold = f["/api/book"].sold[0].code;
  assert.equal(href(held), `#/holdings/${held}`);
  assert.equal(href(sold), `#/holdings/${sold}`);
  const mine = new Set([...f["/api/book"].lots, ...f["/api/book"].sold].map((x) => x.code));
  const ranked = f["/api/day"].ranking.map((r) => r.code).find((c) => !mine.has(c));
  const cand = f["/api/view"].candidates.map((c) => c.code).find((c) => !mine.has(c));
  assert.equal(href(ranked), `#/candidates/${ranked}`);
  assert.equal(href(cand), `#/candidates/${cand}`);
  // a code that is both held and ranked is the user's own stock first
  const both = f["/api/day"].ranking.map((r) => r.code).find((c) => mine.has(c));
  assert.equal(href(both), `#/holdings/${both}`);
  assert.equal(href("9999"), null);
  assert.equal(href(""), null);
  assert.equal(href(null), null);
});

test("a page that did not read an endpoint gets no link from it; nothing read is no link at all", () => {
  const f = fixture("full");
  const held = f["/api/book"].lots[0].code;
  const mine = new Set([...f["/api/book"].lots, ...f["/api/book"].sold].map((x) => x.code));
  const ranked = f["/api/day"].ranking.map((r) => r.code).find((c) => !mine.has(c));
  const noDay = linker({ "/api/book": f["/api/book"] });
  assert.equal(noDay(held), `#/holdings/${held}`);
  assert.equal(noDay(ranked), null);
  for (const none of [null, undefined, {}, { "/api/book": "x", "/api/view": [], "/api/day": { ranking: "x" } }]) {
    assert.equal(linker(none)(held), null);
  }
  assert.equal(linker({ "/api/book": { lots: [null, { code: 5 }, { code: "A B" }] } })("A B"), "#/holdings/A%20B");
});

test("every stock of the Today list and of the Scorecard that has a detail view carries its address", () => {
  const f = fixture("full");
  const href = linker(f);
  const vm = today.build(f, { today: f.today });
  assert.ok(vm.rows.length > 0 && vm.rows.every((r) => typeof href(r.code) === "string"));
  const sc = scorecard.build(f, { today: f.today });
  const rows = [...sc.sales, ...sc.buys, ...sc.ideas.bought, ...sc.ideas.notBought];
  assert.ok(rows.length > 0);
  for (const r of rows) assert.equal(r.href, href(r.code), r.code);
  assert.ok(rows.some((r) => r.href !== null) && rows.some((r) => r.href === null));
});

test("a detail view opened from another page's list leads back there; any other step does not", () => {
  assert.equal(originOf("#/today", "#/holdings/1101"), "today");
  assert.equal(originOf("#/scorecard", "#/candidates/2304"), "scorecard");
  assert.equal(originOf("", "#/holdings/1101"), "today");            // the default page
  assert.equal(originOf("#/candidates", "#/holdings/2305"), "candidates");
  assert.equal(originOf("#/holdings", "#/holdings/1101"), null);      // its own list
  assert.equal(originOf("#/candidates/2304", "#/holdings/1101"), null); // from another detail
  assert.equal(originOf("#/holdings/1101", "#/holdings"), null);      // not a detail
  assert.equal(originOf("#/today", "#/holdings"), null);
  assert.equal(originOf(undefined, "#/candidates/2304"), "today");
});

test("a share bar's parts: as wide as their share of the sum, in order, nothing for a part without a positive share", () => {
  assert.deepEqual(shareParts([{ key: "a", share: 0.1 }, { key: "b", share: 0 }, { key: "c", share: 0.3 }]),
    [{ key: "a", x: 0, width: 25 }, { key: "c", x: 25, width: 75 }]);
  assert.deepEqual(shareParts([{ key: "a", share: 1 }], 200), [{ key: "a", x: 0, width: 200 }]);
  assert.deepEqual(shareParts([{ key: "a", share: null }, { key: "b", share: -1 }, null, { key: "c", share: NaN }]), []);
  assert.deepEqual(shareParts(null), []);
  const thirds = shareParts([{ key: "a", share: 1 }, { key: "b", share: 1 }, { key: "c", share: 1 }]);
  assert.ok(Math.abs(thirds[2].x + thirds[2].width - 100) < 0.02);
});

test("a chart is 240px high, 160px in a place narrower than 480px", () => {
  assert.deepEqual([240, 368, 479, 480, 1264].map(heightAt), [160, 160, 160, 240, 240]);
});
