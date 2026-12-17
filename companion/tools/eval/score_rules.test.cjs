// Usage: node --test companion/tools/eval/score_rules.test.cjs
const assert = require("node:assert/strict");
const { test } = require("node:test");
const score = require("../../../extension/score.js");
const start = (t, side) => ({ type: "serve_start", t, side });

test("the first serve is free and the next server gets the previous point", () => {
  const events = [start(1, "near"), start(10, "far"), start(20, "near")];
  assert.equal(score.display(score.at(1, events, [])), "Near 0 · Far 0");
  assert.equal(score.display(score.at(20, events, [])), "Near 1 · Far 1");
});

test("manual start, swap and corrections replay at their own times", () => {
  const events = [start(1, "near"), start(10, "far")];
  const changes = [{ type: "set", t: 0, near: 4, far: 7 },
    { type: "swap", t: 12 }, { type: "adjust", side: "far", delta: -1, t: 14 }];
  assert.equal(score.display(score.at(15, events, changes)), "Near 8 · Far 3");
  assert.equal(score.display(score.at(5, events, changes)), "Near 4 · Far 7");
});

test("an unclear serve or possible merged point keeps the numbers and adds a ? until fixed", () => {
  const events = [start(1, "near"), start(10, null), start(20, "near"),
    { type: "score_gap", t: 25, why: "lost ball within rally" }, start(30, "far")];
  const changes = [{ type: "set", t: 21, near: 8, far: 7 }];
  assert.equal(score.display(score.at(12, events, changes)), "Near 0 · Far 0"); // still working it out
  assert.equal(score.display(score.at(15, events, changes)), "Near 0 · Far 0 ?");
  assert.equal(score.display(score.at(21, events, changes)), "Near 8 · Far 7");
  assert.equal(score.display(score.at(30, events, changes)), "Near 8 · Far 8 ?");
  assert.equal(score.display(score.at(31, events, [...changes, { type: "ok", t: 31 }])), "Near 8 · Far 8");
  assert.equal(score.display(score.at(31, events, [...changes, { type: "adjust", side: "near", delta: 1, t: 31 }])), "Near 9 · Far 8");
});

test("a point ending keeps the score shown and replays do not double count", () => {
  const events = [start(1, "near"), { type: "rally_end", t: 8 }, start(10, "near")];
  score.add(events, start(10.1, "near"));
  assert.equal(score.display(score.at(9, events, [])), "Near 0 · Far 0");
  assert.equal(score.display(score.at(12, events, [])), "Near 1 · Far 0");
});

test("the verdict after the serve flight wins; disagreeing readings drop the point", () => {
  const side = (t, s, confidence) => ({ type: "serve_side", t, side: s, confidence });
  const filled = [start(1, "near"), start(10, null), side(10, "far", "one reading")];
  assert.equal(score.display(score.at(12, filled, [])), "Near 0 · Far 1");
  const fixed = [start(1, "near"), start(10, "near"), side(10, "far", "most readings agree")];
  assert.equal(score.display(score.at(12, fixed, [])), "Near 0 · Far 1");
  const clash = [start(1, "near"), start(10, "far"), side(10, null, "readings disagree")];
  assert.equal(score.display(score.at(12, clash, [])), "Near 0 · Far 0 ?");
  assert.equal(score.at(12, clash, []).dropped, true);
});

test("before the saved score has loaded nothing is shown", () => {
  assert.equal(score.display({ near: 3, far: 2, unknown: true }), "Near ? · Far ?");
});

test("only a serve corresponding to the scout hit covers an automatic rewind", () => {
  const rewind = { from: 8, last: 9, airborne: 10 };
  assert.equal(score.scoutResult(rewind, 9.2, []), "waiting");
  assert.equal(score.scoutResult(rewind, 9.8, [start(9.3, "far")]), "covered");
  assert.equal(score.scoutResult(rewind, 10.4, [{ ...start(9.3, null), confidence: "missed serve" }]), "gap");
  assert.equal(score.scoutResult({ ...rewind, last: 10.2 }, 10.8, [start(10.6, "far")]), "gap");
  assert.equal(score.scoutResult(rewind, 9.8, [{ type: "rally_resume", t: 9.5 }]), "gap");
  assert.equal(score.scoutResult(rewind, 11, [start(9.3, "far")]), "gap");
  assert.equal(score.scoutResult({ ...rewind, last: 12.5 }, 13.1, []), "gap");
  assert.equal(score.scoutResult(null, 9.8, [start(9.3, "far")]), "gap");
});

test("a serve with no side asks who won, and , or . (adjust) answers it", () => {
  const events = [start(1, "near"), start(10, null)];
  const asked = score.at(15, events, []);
  assert.equal(asked.dropped, true);
  assert.equal(score.display(asked), "Near 0 · Far 0 ?");
  const answered = score.at(17, events, [{ type: "adjust", side: "far", delta: 1, t: 16 }]);
  assert.equal(answered.dropped, false);
  assert.equal(score.display(answered), "Near 0 · Far 1");
});

test("scout status uses the median but score eligibility uses every gap", () => {
  const spacing = { last: null, gaps: [] };
  assert.equal(score.scoutFrame(spacing, 10), true);
  assert.equal(score.scoutSummary(spacing, 14), "");
  assert.equal(score.scoutFrame(spacing, 10.5), true);
  assert.equal(score.scoutFrame(spacing, 10.5), true);
  assert.equal(score.scoutFrame(spacing, 11.1), true);
  assert.equal(score.scoutFrame(spacing, 12.0), false);
  assert.equal(score.scoutFrame(spacing, 12.5), true);
  assert.equal(score.scoutFrame(spacing, 13.0), true);
  assert.equal(score.scoutFrame(spacing, 11.2), false);
  assert.equal(score.scoutSummary(spacing, 14.0), "Skipped 14 s · frames every 0.5 s");
  assert.equal(spacing.gaps.length, 5);
});

test("a serve called void adds no point, unless the rally resumed", () => {
  const events = [start(1, "near"), start(10, "far"), { type: "serve_void", t: 10 }, start(20, "far")];
  assert.equal(score.display(score.at(9, events, [])), "Near 0 · Far 0");
  assert.equal(score.display(score.at(21, events, [])), "Near 0 · Far 1");
  const resumed = [...events, { type: "serve_unvoid", t: 10 }];
  assert.equal(score.display(score.at(21, resumed, [])), "Near 0 · Far 2");
});
