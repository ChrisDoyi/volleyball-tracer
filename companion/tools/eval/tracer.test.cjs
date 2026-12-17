// node companion/tools/eval/tracer.test.cjs : how far tracer lines are drawn.
const assert = require("assert");
const TR = require("../../../extension/tracer.js");

function seg(points) {
  const s = { pts: [], end: null, start: points[0][0] };
  for (const [t, x, y, pred] of points) TR.addPoint(s, { t, x, y, pred });
  return s;
}
const fall = (t) => [t, 0.3 + 0.1 * t, 0.2 + 0.3 * t * t];
const pts = [0, 0.033, 0.067, 0.1, 0.133, 0.167, 0.2].map(fall);

// Touch with the ball hidden: the old line stops at its last sighting, not at
// the guessed contact further down its path...
let s = seg([...pts, [0.25, 0.33, 0.22, true]]);
TR.endSegment(s, { t: 0.3, reason: "touch" });
let fit = TR.fitFlight([s], 1);
assert.ok(Math.abs(TR.lineEnd(s, fit, 1, { live: true }) - 0.24) < 1e-9);
// ...unless the helper says the next flight starts on its path (join).
TR.endSegment(s, { t: 0.3, reason: "touch", join: 1 });
assert.strictEqual(TR.lineEnd(s, fit, 1, { live: true }), 0.3);
// A net crossing splits a flight: the line runs to the end of the piece.
TR.endSegment(s, { t: 0.2, reason: "net" });
assert.strictEqual(TR.lineEnd(s, fit, 1, { live: true }), 0.2);

// Open line: 0.04 s past the last sighting while the ball is hidden...
s = seg(pts);
fit = TR.fitFlight([s], 0.5);
assert.ok(Math.abs(TR.lineEnd(s, fit, 0.5, { live: true, lastFrameT: 0.3 }) - 0.24) < 1e-9);
// ...and on to the present (at most 0.06 s) while the newest frame saw the ball.
assert.ok(Math.abs(TR.lineEnd(s, fit, 0.23, { live: true, lastFrameT: 0.2 }) - 0.23) < 1e-9);
assert.ok(Math.abs(TR.lineEnd(s, fit, 0.5, { live: true, lastFrameT: 0.2 }) - 0.26) < 1e-9);
// Never past the video's current time.
assert.strictEqual(TR.lineEnd(s, fit, 0.1, { live: true, lastFrameT: 0.2 }), 0.1);

// A real sighting replaces the guess for the same moment.
s = seg([...pts, [0.233, 0.5, 0.5, true]]);
TR.addPoint(s, { t: 0.233, x: 0.32, y: 0.22 });
assert.strictEqual(s.pts.filter((p) => Math.abs(p.t - 0.233) < 1e-6).length, 1);
assert.strictEqual(s.realT, 0.233);
console.log("tracer ok");
