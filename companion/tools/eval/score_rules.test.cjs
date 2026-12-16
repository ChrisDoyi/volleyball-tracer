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

test("an unclear serve or possible merged point stays unknown until set manually", () => {
  const events = [start(1, "near"), start(10, null), start(20, "near"),
    { type: "score_gap", t: 25, why: "lost ball within rally" }, start(30, "far")];
  const changes = [{ type: "set", t: 21, near: 8, far: 7 }];
  assert.equal(score.display(score.at(12, events, changes)), "Near ? · Far ?");
  assert.equal(score.display(score.at(21, events, changes)), "Near 8 · Far 7");
  assert.equal(score.display(score.at(30, events, changes)), "Near ? · Far ?");
});

test("a point ending waits for the next serve and replays do not double count", () => {
  const events = [start(1, "near"), { type: "rally_end", t: 8 }, start(10, "near")];
  score.add(events, start(10.1, "near"));
  assert.equal(score.display(score.at(9, events, [])), "Near ? · Far ?");
  assert.equal(score.display(score.at(12, events, [])), "Near 1 · Far 0");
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
