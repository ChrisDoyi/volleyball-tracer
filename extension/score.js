// Replay score changes in video time so seeking does not award a point twice.
const VBT_SCORE = (() => {
  // The numbers always show. Anything that might have cost or added a point
  // the tracker didn't see (a serve whose side was unclear, a possible merged
  // point, video that wasn't tracked) adds a "?" after them until the viewer
  // fixes the score with +/−, Set score, or confirms it as it is.
  function at(time, observations, changes) {
    const score = { near: 0, far: 0, unsure: false, pending: false, confidence: "", reason: "", dropped: false, history: [] };
    let previousServe = false;
    // A "serve" the tracker later called void (a ball passed around between
    // points: no rally followed) is skipped, unless the rally resumed after all.
    const known = observations.filter(e => e.t <= time + 1e-6);
    const near = (list, t) => list.some(v => Math.abs(v.t - t) < 0.05);
    const voids = known.filter(e => e.type === "serve_void");
    const unvoids = known.filter(e => e.type === "serve_unvoid");
    const isVoid = (e) => near(voids, e.t) && !near(unvoids, e.t);
    const events = [...observations, ...changes].filter(e => e.t <= time + 1e-6 && e.type !== "serve_side" &&
      e.type !== "serve_void" && e.type !== "serve_unvoid" && !(e.type === "serve_start" && isVoid(e)))
      .sort((a, b) => a.t - b.t);
    // The first touch after a serve names the server too (see the tracker).
    const checks = observations.filter(e => e.type === "serve_side" && e.t <= time + 1e-6);
    const checkFor = (t) => checks.find(c => Math.abs(c.t - t) < 0.05);
    const doubt = (why) => {
      score.unsure = true;
      score.reason ||= why;
    };
    const clear = () => {
      score.unsure = false;
      score.reason = "";
      score.dropped = false;
    };
    for (const e of events) {
      if (e.type === "serve_start") {
        score.confidence = e.confidence || "";
        const check = checkFor(e.t);
        let waiting = false;
        if (previousServe) {
          // The tracker's verdict, once the serve flight is over, wins over the
          // first reading at the serve.
          const side = check ? check.side : e.side;
          if (side === "near" || side === "far") {
            score[side]++;
            score.history.push({ t: e.t, kind: "point", side });
          } else if (!check && time - e.t < 4) {
            waiting = true; // still working out who served
          } else {
            doubt(check && check.confidence === "readings disagree"
              ? "The readings of who served disagree, so the last point wasn't counted"
              : "Couldn't tell which side served, so the last point wasn't counted");
            score.dropped = true;
            score.history.push({ t: e.t, kind: "asked" });
          }
        }
        previousServe = true;
        score.pending = waiting;
      } else if (e.type === "rally_end" && previousServe) {
        score.pending = true;
      } else if (e.type === "score_gap" || e.type === "rally_resume") {
        score.history.push({ t: e.t, kind: "doubt", why: e.why || e.type });
        doubt(e.why === "untracked video" ? "Part of the video wasn't tracked, so a point may be missing"
          : "The ball was lost for a moment, so two points may have run together");
      } else if (e.type === "set") {
        previousServe = previousServe && !score.pending;
        score.near = e.near;
        score.far = e.far;
        score.pending = false;
        clear();
        score.confidence = "set by viewer";
      } else if (e.type === "swap") {
        [score.near, score.far] = [score.far, score.near];
      } else if (e.type === "adjust") {
        score[e.side] = Math.max(0, score[e.side] + e.delta);
        clear();
      } else if (e.type === "ok") {
        clear();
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
    if (score.unknown) return "Near ? · Far ?";
    return `Near ${score.near} · Far ${score.far}${score.unsure ? " ?" : ""}`;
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

  function scoutFrame(spacing, time) {
    if (!Number.isFinite(time)) return false;
    if (spacing.last == null) {
      spacing.last = time;
      return true;
    }
    const gap = time - spacing.last;
    if (gap === 0) return true;
    if (gap < 0) return false;
    spacing.last = time;
    spacing.gaps.push(gap);
    return gap <= 0.6 + 1e-9;
  }

  function scoutSummary(spacing, skipped) {
    if (!spacing?.gaps.length) return "";
    const gaps = [...spacing.gaps].sort((a, b) => a - b);
    const i = Math.floor(gaps.length / 2);
    const median = gaps.length % 2 ? gaps[i] : (gaps[i - 1] + gaps[i]) / 2;
    return `Skipped ${Math.round(skipped)} s · frames every ${median.toFixed(1)} s`;
  }

  return { at, add, display, scoutResult, scoutFrame, scoutSummary };
})();
if (typeof module !== "undefined") module.exports = VBT_SCORE;
