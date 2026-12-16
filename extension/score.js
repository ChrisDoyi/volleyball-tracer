// Replay score changes in video time so seeking does not award a point twice.
const VBT_SCORE = (() => {
  function at(time, observations, changes) {
    const score = { near: 0, far: 0, unsure: false, pending: false, confidence: "", reason: "" };
    let previousServe = false;
    const events = [...observations, ...changes].filter(e => e.t <= time + 1e-6)
      .sort((a, b) => a.t - b.t);
    for (const e of events) {
      if (e.type === "serve_start") {
        score.confidence = e.confidence || "";
        if (previousServe) {
          if (e.side === "near" || e.side === "far") score[e.side]++;
        }
        if (!e.side) {
          score.unsure = true;
          score.reason ||= e.confidence || "unclear serve side";
        }
        previousServe = true;
        score.pending = false;
      } else if (e.type === "rally_end" && previousServe) {
        score.pending = true;
      } else if (e.type === "score_gap" || e.type === "rally_resume") {
        score.unsure = true;
        score.reason ||= e.why || "rally boundary unclear";
      } else if (e.type === "set") {
        previousServe = previousServe && !score.pending;
        score.near = e.near;
        score.far = e.far;
        score.unsure = false;
        score.pending = false;
        score.reason = "";
        score.confidence = "set by viewer";
      } else if (e.type === "swap") {
        [score.near, score.far] = [score.far, score.near];
      } else if (e.type === "adjust") {
        score[e.side] = Math.max(0, score[e.side] + e.delta);
      }
    }
    return score;
  }

  function add(observations, event) {
    const previous = observations.find(e => e.type === event.type && Math.abs(e.t - event.t) < 0.35);
    if (previous && event.type === "serve_start" && previous.side !== event.side) {
      previous.side = null;
      previous.confidence = "serve readings disagree";
    } else if (!previous) {
      observations.push(event);
    }
  }

  function display(score) {
    const unknown = score.unsure || score.pending;
    return `Near ${unknown ? "?" : score.near} · Far ${unknown ? "?" : score.far}`;
  }

  function scoutResult(rewind, time, events) {
    if (!rewind || time > rewind.airborne + 3 || time < rewind.last - 0.1 || time - rewind.last > 1.5) return "gap";
    if (events.some(e => e.type === "score_gap" || e.type === "rally_resume" ||
      (e.type === "rally_end" && e.t >= rewind.from))) return "gap";
    const serve = events.find(e => e.type === "serve_start");
    if (!serve) return "waiting";
    // A serve from a later ball cannot vouch for the skipped time.
    return serve.confidence !== "missed serve" && serve.t >= rewind.from - 0.1 &&
      serve.t <= rewind.airborne + 0.25 ? "covered" : "gap";
  }

  return { at, add, display, scoutResult };
})();
if (typeof module !== "undefined") module.exports = VBT_SCORE;
