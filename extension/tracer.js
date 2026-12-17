// How each tracer line is drawn: the curve through a flight's sightings and
// how far along it the line reaches at a given moment. Shared by content.js
// and the offline check companion/tools/eval/tracer_view.cjs, so the check
// measures exactly what the overlay draws.
const VBT_TRACER = (() => {
  const CATCH_UP_MS = 160; // a late-confirmed flight draws in over this long
  const cfg = {
    ahead: 0.04, // s past the last sighting the line may run
    // While the helper's newest frame still saw the ball, the line runs on to
    // the video's current time (the helper answers a little after the frame is
    // shown), up to this far past the sighting.
    // (Longer leads kept up a little better but ran past touches: see
    // companion/tools/eval/tracer_view.py.)
    leadMax: 0.06,
  };

  // Weighted least squares polynomial (coefficients lowest power first).
  function polyfit(ts, vs, deg, ws) {
    const n = deg + 1;
    const A = Array.from({ length: n }, () => new Array(n).fill(0));
    const b = new Array(n).fill(0);
    for (let k = 0; k < ts.length; k++) {
      const pw = [1];
      for (let i = 1; i < n; i++) pw.push(pw[i - 1] * ts[k]);
      const w = ws ? ws[k] : 1;
      for (let i = 0; i < n; i++) {
        b[i] += w * pw[i] * vs[k];
        for (let j = 0; j < n; j++) A[i][j] += w * pw[i] * pw[j];
      }
    }
    // Gaussian elimination with partial pivoting.
    for (let c = 0; c < n; c++) {
      let piv = c;
      for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[piv][c])) piv = r;
      [A[c], A[piv]] = [A[piv], A[c]];
      [b[c], b[piv]] = [b[piv], b[c]];
      if (Math.abs(A[c][c]) < 1e-12) return null;
      for (let r = c + 1; r < n; r++) {
        const f = A[r][c] / A[c][c];
        for (let j = c; j < n; j++) A[r][j] -= f * A[c][j];
        b[r] -= f * b[c];
      }
    }
    const x = new Array(n).fill(0);
    for (let i = n - 1; i >= 0; i--) {
      let v = b[i];
      for (let j = i + 1; j < n; j++) v -= A[i][j] * x[j];
      x[i] = v / A[i][i];
    }
    return x;
  }

  // A ball in flight follows a smooth arc, so each flight is drawn as a
  // least-squares curve through its detections instead of joining the dots.
  // Returns t -> [x, y]; fit.n is the number of sightings behind it.
  function fitFlight(segs, now) {
    const pts = [];
    // Guessed points (ball hidden, kept on its gravity path) don't shape the curve.
    for (const s of segs) for (const p of s.pts) if (p.t <= now + 0.02 && !p.pred) pts.push(p);
    pts.sort((a, b) => a.t - b.t);
    if (pts.length < 2) {
      const p = pts[0] || { x: 0, y: 0 };
      const f = () => [p.x, p.y];
      f.n = pts.length;
      return f;
    }
    const t0 = pts[0].t;
    const ts = pts.map((p) => p.t - t0);
    const span = ts[ts.length - 1];
    const degY = pts.length >= 4 && span >= 0.12 ? 2 : 1;
    const degX = pts.length >= 8 && span >= 0.4 ? 2 : 1;
    // Pin the curve to the contact points so consecutive flights join up.
    const ended = segs.some((s) => s.end != null && s.end <= now) && segs.every((s) => s.end != null);
    const ws = pts.map((_, i) => (i === 0 || (ended && i === pts.length - 1) ? 15 : 1));
    const cx = polyfit(ts, pts.map((p) => p.x), degX, ws);
    const cy = polyfit(ts, pts.map((p) => p.y), degY, ws);
    let f;
    if (!cx || !cy) f = () => [pts[0].x, pts[0].y];
    else {
      const ev = (c, t) => c.reduce((acc, v, i) => acc + v * Math.pow(t, i), 0);
      f = (t) => [ev(cx, t - t0), ev(cy, t - t0)];
    }
    f.n = pts.length;
    return f;
  }

  // A "point" event: a sighting, or a guess (pred) while the ball is hidden.
  function addPoint(s, ev) {
    if (ev.pred) {
      s.pts.push({ t: ev.t, x: ev.x, y: ev.y, pred: true });
      return;
    }
    // A real sighting replaces the guess for the same moment.
    s.pts = s.pts.filter((q) => !(q.pred && Math.abs(q.t - ev.t) < 1e-4));
    s.pts.push({ t: ev.t, x: ev.x, y: ev.y });
    s.realT = Math.max(s.realT ?? -Infinity, ev.t);
  }

  // "segment_end": join means the next flight starts where this line's curve
  // leads (the ball was hidden only briefly, on its path). Without it a line
  // that ended at a touch or a lost ball stops at its last sighting instead
  // of following a guessed path through a player.
  function endSegment(s, ev) {
    s.end = ev.t;
    s.reason = ev.reason;
    s.join = !!ev.join;
  }

  // Video time up to which the segment's line is drawn.
  //   live:       the segment is still being tracked as the video plays
  //   lastFrameT: video time of the helper's newest answered frame
  //   wallMs:     performance.now(), for the sweep-in of late flights
  function lineEnd(s, fit, now, { live = false, lastFrameT = null, wallMs = null } = {}) {
    const last = s.pts[s.pts.length - 1];
    const real = s.realT ?? last.t;
    let t1;
    if (s.end != null) {
      const stopsAtSighting = !s.join && (s.reason === "touch" || s.reason === "lost");
      t1 = Math.min(now, stopsAtSighting ? Math.min(s.end, Math.max(real, s.pts[0].t) + cfg.ahead) : s.end);
    } else if (!live) {
      t1 = Math.min(now, real);
    } else {
      let ahead = cfg.ahead;
      if (lastFrameT != null && real >= lastFrameT - 1e-3) {
        ahead = Math.max(ahead, Math.min(cfg.leadMax, now - real));
      }
      t1 = Math.min(now, real + ahead);
    }
    // A flight the helper confirmed late (after a touch it waits for a few
    // sightings) sweeps in over a moment instead of popping in whole.
    if (live && s.shownAt != null && wallMs != null) {
      const grow = (wallMs - s.shownAt) / CATCH_UP_MS;
      if (grow < 1) t1 = Math.min(t1, s.pts[0].t + Math.max(0, t1 - s.pts[0].t) * grow);
    }
    return t1;
  }

  return { polyfit, fitFlight, addPoint, endSegment, lineEnd, cfg, CATCH_UP_MS };
})();
if (typeof module !== "undefined") module.exports = VBT_TRACER;
