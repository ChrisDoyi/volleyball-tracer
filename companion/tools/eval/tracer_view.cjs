// Usage: node tracer_view.cjs < input.json  (called by tracer_view.py)
// Plays each clip's helper events into extension/tracer.js frame by frame,
// the way content.js draws them, and measures how well the drawn lines
// follow the ball.
const path = require("path");
const TR = require(process.env.VB_TRACER_JS || path.join(__dirname, "..", "..", "..", "extension", "tracer.js"));

if (process.env.VB_TRACER_CFG) Object.assign(TR.cfg, JSON.parse(process.env.VB_TRACER_CFG));
const TRAIL = 0.8; // colors.js defaults
const FADE = 1.0;
const NEAR = 0.04; // a line tip this close (picture heights) to the ball is on it
const OFF = 0.05; // ink this far off the ball's path is off it

function truthAt(truth, t) {
  // truth: sorted [t, x, y, flight]; linear between sightings of one flight.
  let lo = 0, hi = truth.length - 1;
  if (!truth.length || t < truth[0][0] - 0.02 || t > truth[hi][0] + 0.02) return null;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (truth[mid][0] <= t) lo = mid; else hi = mid;
  }
  const a = truth[lo], b = truth[hi];
  if (Math.abs(a[0] - t) <= 0.02) return a;
  if (Math.abs(b[0] - t) <= 0.02) return b;
  if (a[3] !== b[3] || b[0] - a[0] > 0.4 || t < a[0] || t > b[0]) return null;
  const f = (t - a[0]) / (b[0] - a[0]);
  return [t, a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]), a[3]];
}

// Distance from p to the ball's path (sightings joined straight) within 0.3 s of t.
function offPath(truth, t, p, aspect) {
  let best = Infinity;
  let lo = 0, hi = truth.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (truth[mid][0] < t - 0.3) lo = mid + 1; else hi = mid; }
  for (let k = lo; k < truth.length && truth[k][0] <= t + 0.3; k++) {
    const a = truth[k], b = truth[k + 1];
    const ax = a[1] * aspect, ay = a[2], px = p[0] * aspect, py = p[1];
    let d = Math.hypot(px - ax, py - ay);
    if (b && b[3] === a[3] && b[0] - a[0] <= 0.4) {
      const bx = b[1] * aspect, by = b[2];
      const L2 = (bx - ax) ** 2 + (by - ay) ** 2;
      const f = L2 > 0 ? Math.max(0, Math.min(1, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / L2)) : 0;
      d = Math.hypot(px - ax - f * (bx - ax), py - ay - f * (by - ay));
    }
    best = Math.min(best, d);
  }
  return best;
}

function run({ events, frames, truth, aspect, latency }) {
  const segs = new Map();
  let lastFrameT = null;
  let i = 0;
  const m = { notYet: 0, frames: 0, onBall: 0, noLine: 0, offInk: 0, falseInk: 0, tipErr: [] };
  const dist = (p, q) => Math.hypot((p[0] - q[0]) * aspect, p[1] - q[1]);
  for (const now of frames) {
    while (i < events.length && events[i].arrival + latency <= now + 1e-9) {
      const ev = events[i++];
      lastFrameT = Math.max(lastFrameT ?? -Infinity, ev.arrival);
      const s = segs.get(ev.seg);
      switch (ev.type) {
        case "segment_start":
          segs.set(ev.seg, { label: ev.label, pts: [], end: null, start: ev.t, flight: ev.flight, piece: ev.part, shownAt: (ev.arrival + latency) * 1000 });
          break;
        case "point": if (s) TR.addPoint(s, ev); break;
        case "segment_end": if (s) TR.endSegment(s, ev); break;
        case "trim": if (s) s.pts = s.pts.filter((p) => p.t <= ev.t); break;
        case "drop": segs.delete(ev.seg); break;
        case "frame": break; // (only moves lastFrameT)
      }
    }
    const groups = new Map();
    for (const s of segs.values()) {
      const k = s.piece != null ? `${s.flight}/${s.piece}` : s.flight;
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(s);
    }
    const fits = new Map();
    const tips = [];
    let off = false, bogus = false;
    for (const [id, s] of segs) {
      if (!s.pts.length || s.pts[0].t > now + 0.02) continue;
      if (s.end != null && now > s.end + FADE) { segs.delete(id); continue; }
      const k = s.piece != null ? `${s.flight}/${s.piece}` : s.flight;
      if (!fits.has(k)) fits.set(k, TR.fitFlight(groups.get(k), now));
      const fit = fits.get(k);
      const t1 = TR.lineEnd(s, fit, now, { live: true, lastFrameT, wallMs: now * 1000 });
      const t0 = Math.max(s.pts[0].t, now - TRAIL);
      if (t1 - t0 < 1 / 120) continue;
      if (s.end == null || t1 >= now - 0.05) tips.push(fit(t1));
      // Ink drawn in the last 0.3 s of the line (the solid, bright part).
      for (let t = Math.max(t0, t1 - 0.3); t <= t1 + 1e-9; t += 1 / 60) {
        const p = fit(t);
        const d = offPath(truth, t, p, aspect);
        if (d > 0.15) bogus = true; // nowhere near any ball path: a line that shouldn't be there
        else if (d > OFF) off = true;
      }
    }
    const ball = truthAt(truth, now);
    if (bogus) m.falseInk++;
    if (!ball) continue;
    m.frames++;
    if (off) m.offInk++;
    if (!tips.length) {
      m.noLine++;
      if (![...segs.values()].some((s) => Math.abs(s.flight - ball[3]) < 2e-3)) m.notYet++;
      continue;
    }
    const err = Math.min(...tips.map((p) => dist(p, [ball[1], ball[2]])));
    m.tipErr.push(err);
    if (err <= NEAR) m.onBall++;
  }
  m.tipErr.sort((a, b) => a - b);
  const q = (f) => (m.tipErr.length ? m.tipErr[Math.floor(f * (m.tipErr.length - 1))] : null);
  return { notYet: m.notYet, frames: m.frames, onBall: m.onBall, noLine: m.noLine, offInk: m.offInk, falseInk: m.falseInk, medianTip: q(0.5), p90Tip: q(0.9) };
}

let input = "";
process.stdin.on("data", (d) => (input += d));
process.stdin.on("end", () => {
  const clips = JSON.parse(input);
  const out = {};
  for (const [clip, data] of Object.entries(clips)) out[clip] = run(data);
  process.stdout.write(JSON.stringify(out));
});
