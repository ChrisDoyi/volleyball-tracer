"""Online ball tracker.

Feeds on per-frame ball candidates (from any detector), keeps the one that is
the ball, splits the path into flight segments at touches and net crossings,
and labels each segment with a touch type.

Coordinates in and out are normalized to the frame: x and y in 0..1, y down.
Internally x is scaled by the aspect ratio so distances are in "frame heights".
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np

TOUCH_TYPES = ("serve", "receive", "set", "attack", "block", "dig", "free")


@dataclass
class Candidate:
    x: float  # normalized 0..1
    y: float  # normalized 0..1
    score: float = 1.0


@dataclass
class TrackerConfig:
    aspect: float = 16 / 9
    # Fastest plausible ball motion, in frame heights per second.
    max_speed: float = 3.5
    # Distance (frame heights) a point may sit off the fitted flight before it
    # counts as a deviation; grows a little with speed.
    deviation: float = 0.012
    deviation_speed_factor: float = 0.008
    # Consecutive deviating points needed to declare a touch.
    touch_confirm: int = 3
    # Max distance (frame heights) points of a new path may stray from a smooth fit.
    new_path_residual: float = 0.008
    # A flight needs this many points before touch detection is trusted.
    min_points_for_touch: int = 6
    # How many recent points the flight fit uses.
    fit_window: int = 40
    fit_seconds: float = 0.6
    # Seconds without a detection before the track is dropped.
    lost_after: float = 0.6
    # Gap (seconds) without the ball that starts a new rally.
    rally_gap: float = 2.0
    # Between points nothing is drawn until a flight looks like a serve: fast
    # enough, long enough, and over the net (or far across the picture if no net is set).
    serve_min_speed: float = 0.5
    serve_min_travel: float = 0.3
    serve_min_points: int = 8
    # Points a tentative track needs before it is accepted as the ball.
    confirm_points: int = 6
    confirm_residual: float = 0.01
    # Minimum travel (frame heights) of a tentative track (rejects still blobs).
    confirm_min_travel: float = 0.03
    # Max candidates considered per frame.
    max_candidates: int = 12
    # A touch this soon after a net crossing, near the net, is a block.
    block_window: float = 0.35
    # Typical image-space gravity (frame heights / s^2) until learned from real flights.
    gravity_default: float = 1.2
    # While the ball is hidden, keep drawing it on its gravity path for up to this long.
    coast_max: float = 0.5
    # A new track must include at least one sighting this confident (detector score).
    start_score: float = 0.0
    # ...and move at least this fast (frame heights / s), which rules out heads and lights.
    confirm_min_speed: float = 0.25
    # A free curvature fit needs this much flight time; shorter uses learned gravity.
    free_fit_span: float = 0.35
    # Max distance (frame heights) between a new path traced backwards and the old path.
    touch_join: float = 0.05
    block_net_distance: float = 0.08


@dataclass
class Segment:
    id: int
    rally: int
    label: str
    start_t: float
    flight_start_t: float  # start of the touch that began this flight
    end_t: float | None = None
    end_reason: str | None = None  # "touch" | "net" | "lost"
    points: list = field(default_factory=list)  # (t, x, y) internal coords


class _Tentative:
    __slots__ = ("points", "misses")

    def __init__(self, p):
        self.points = [p]
        self.misses = 0


class Tracker:
    def __init__(self, config: TrackerConfig | None = None, net: tuple | None = None):
        self.cfg = config or TrackerConfig()
        self.net = None
        self.set_net(net)
        self.g_samples: list[float] = []
        self.reset()

    # ------------------------------------------------------------------ setup
    def set_net(self, net):
        """net = ((x1, y1), (x2, y2)) in normalized coords, or None."""
        if net is None:
            self.net = None
            return
        (x1, y1), (x2, y2) = net
        a = self.cfg.aspect
        angle = abs(math.degrees(math.atan2(y2 - y1, (x2 - x1) * a)))
        if min(angle, 180 - angle) < 35:
            # Camera behind the end line: the net runs across the picture, and a
            # high ball on either side sits above it in the image, so crossing it
            # in the picture says nothing. Fall back to rally-order labels.
            self.net = None
            return
        self.net = ((x1 * a, y1), (x2 * a, y2))

    def reset(self):
        self.segments: dict[int, Segment] = {}
        self.current: Segment | None = None
        self.tentatives: list[_Tentative] = []
        self.pending: list[tuple] = []
        self.last_seen_t: float | None = None
        self.last_t: float | None = None
        self.next_id = 1
        self.rally = 0
        self.side_count = 0
        self.last_cross_t: float | None = None
        self.crossed_since_touch = False
        self.prev_label: str | None = None
        self.coast: list[tuple] = []  # predicted points while the ball is hidden
        # Is a rally going on? Unknown right after a start or seek, so show what we see;
        # once a point ends, hide everything until the next serve.
        self.in_play = True
        self.hidden: set[int] = set()  # segments tracked while the ball is dead
        self.held: dict[int, list] = {}  # their events, released if one turns out to be a serve

    # ------------------------------------------------------------- utilities
    def _out(self, x: float, y: float):
        return x / self.cfg.aspect, y

    def _net_side(self, x: float, y: float) -> int:
        (x1, y1), (x2, y2) = self.net
        cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
        return 1 if cross >= 0 else -1

    def _net_distance(self, x: float, y: float) -> float:
        (x1, y1), (x2, y2) = self.net
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1e-9
        return abs(dx * (y - y1) - dy * (x - x1)) / length

    def _gravity(self) -> float:
        if self.g_samples:
            return float(np.median(self.g_samples))
        return self.cfg.gravity_default

    def _predict(self, pts: list, t: float):
        """Predict (x, y) at time t from recent points.

        x is fitted with a line (a curve over long flights, for perspective).
        y follows gravity: over long windows its curvature is fitted freely,
        over short ones the learned gravity is used, which keeps predictions
        sensible from just a few points and while the ball is hidden.
        """
        cfg = self.cfg
        pts = pts[-cfg.fit_window:]
        t_end = pts[-1][0]
        pts = [p for p in pts if t_end - p[0] <= cfg.fit_seconds] or pts[-1:]
        n = len(pts)
        if n == 1:
            return pts[0][1], pts[0][2]
        ts = np.array([p[0] for p in pts]) - t_end
        xs = np.array([p[1] for p in pts])
        ys = np.array([p[2] for p in pts])
        dt = t - t_end
        span = -ts[0]
        deg_x = 2 if (n >= 10 and span >= 0.4) else 1
        px = np.polyval(np.polyfit(ts, xs, deg_x), dt)
        if n >= 8 and span >= cfg.free_fit_span:
            py = np.polyval(np.polyfit(ts, ys, 2), dt)
        else:
            g = self._gravity()
            c = np.polyfit(ts, ys - 0.5 * g * ts * ts, 1)
            py = np.polyval(c, dt) + 0.5 * g * dt * dt
        return float(px), float(py)

    def _learn_gravity(self, seg: Segment):
        pts = seg.points
        if len(pts) < 12 or pts[-1][0] - pts[0][0] < 0.4:
            return
        ts = np.array([p[0] for p in pts]) - pts[0][0]
        ys = np.array([p[2] for p in pts])
        g = 2 * float(np.polyfit(ts, ys, 2)[0])
        if 0.2 < g < 6.0:
            self.g_samples.append(g)
            self.g_samples = self.g_samples[-20:]

    def _speed(self, pts: list) -> float:
        if len(pts) < 2:
            return 0.0
        a, b = pts[-min(4, len(pts))], pts[-1]
        dt = b[0] - a[0]
        return math.hypot(b[1] - a[1], b[2] - a[2]) / dt if dt > 0 else 0.0

    # --------------------------------------------------------------- labeling
    def _label_for_new_rally(self) -> str:
        self.side_count = 0
        return "serve"

    def _label_for_touch(self, t: float, x: float, y: float) -> str:
        if self.net is not None:
            if self.crossed_since_touch:
                self.side_count = 0
            near_net = self._net_distance(x, y) < self.cfg.block_net_distance
            just_crossed = (
                self.last_cross_t is not None and t - self.last_cross_t < self.cfg.block_window
            )
            if just_crossed and near_net and self.side_count == 0:
                return "block"  # a block does not count as one of the three touches
            self.side_count += 1
            if self.side_count == 1:
                return "receive" if self.prev_label == "serve" else "dig"
            if self.side_count == 2:
                return "set"
            if self.side_count == 3:
                return "attack"
            return "free"
        # No net line: follow the usual rally order.
        return {
            "serve": "receive",
            "receive": "set",
            "dig": "set",
            "set": "attack",
            "attack": "dig",
            "block": "dig",
            "free": "set",
            None: "serve",
        }.get(self.prev_label, "dig")

    # ------------------------------------------------------------- segments
    def _start_segment(self, t, label, first_points, flight_start_t, events, reason_new_rally=False):
        seg = Segment(
            id=self.next_id,
            rally=self.rally,
            label=label,
            start_t=t,
            flight_start_t=flight_start_t,
        )
        self.next_id += 1
        self.segments[seg.id] = seg
        self.current = seg
        if not self.in_play:
            self.hidden.add(seg.id)
        events.append(
            {
                "type": "segment_start",
                "seg": seg.id,
                "label": label,
                "t": t,
                "rally": self.rally,
                "flight": round(flight_start_t, 4),
            }
        )
        for p in first_points:
            self._add_point(seg, p, events)
        return seg

    def _add_point(self, seg: Segment, p, events):
        seg.points.append(p)
        self.last_seen_t = p[0] if self.last_seen_t is None else max(self.last_seen_t, p[0])
        x, y = self._out(p[1], p[2])
        events.append({"type": "point", "seg": seg.id, "t": p[0], "x": round(x, 5), "y": round(y, 5)})

    def _end_segment(self, seg: Segment, t: float, reason: str, events):
        if seg.end_t is not None:
            return
        seg.end_t = t
        seg.end_reason = reason
        self._learn_gravity(seg)
        ev = {"type": "segment_end", "seg": seg.id, "t": t, "reason": reason}
        if reason == "touch":
            ev["air_time"] = round(t - seg.flight_start_t, 3)
            ev["label"] = seg.label
        events.append(ev)

    def _relabel(self, seg: Segment, label: str, events):
        if seg.label != label:
            seg.label = label
            events.append({"type": "label", "seg": seg.id, "label": label})

    # ------------------------------------------------------------------ main
    def update(self, t: float, candidates: list[Candidate]) -> list[dict]:
        """Process one frame. Returns a list of events for the overlay."""
        events: list[dict] = []
        cfg = self.cfg

        # Time went backwards or jumped (seek): start over.
        if self.last_t is not None and (t < self.last_t - 1e-6 or t - self.last_t > 1.0):
            self.reset()
            events.append({"type": "reset", "t": t})
        self.last_t = t

        cands = sorted(candidates, key=lambda c: -c.score)[: cfg.max_candidates]
        pts = [(t, c.x * cfg.aspect, c.y, c.score) for c in cands]

        # Lost the ball for too long?
        if self.current is not None and self.last_seen_t is not None:
            if t - self.last_seen_t > cfg.lost_after:
                for p in self.pending:  # flush pending deviations into the segment
                    self._add_point(self.current, p, events)
                self.pending = []
                end_t = max(self.last_seen_t, self.coast[-1][0]) if self.coast else self.last_seen_t
                self.coast = []
                self._end_segment(self.current, end_t, "lost", events)
                self.current = None

        # Point over: no ball for a while.
        if (
            self.in_play
            and self.current is None
            and self.last_seen_t is not None
            and t - self.last_seen_t > cfg.rally_gap
        ):
            self.in_play = False
            events.append({"type": "rally_end", "t": t})

        if self.current is not None:
            if not self._update_track(t, pts, events) and self.current is not None:
                self._coast_step(t, events)
        else:
            self._update_tentatives(t, pts, events)
        return self._gate(events)

    # ------------------------------------------------------- ball in play?
    def _gate(self, events: list[dict]) -> list[dict]:
        """Hold back events of segments tracked while the ball is dead."""
        out = []
        for ev in events:
            sid = ev.get("seg")
            if sid is not None and sid in self.hidden:
                self.held.setdefault(sid, []).append(ev)
            else:
                out.append(ev)
        cur = self.current
        if not self.in_play and cur is not None and cur.id in self.hidden and self._serve_like(cur.flight_start_t):
            self._start_rally(cur.flight_start_t, out)
        return out

    def _serve_like(self, flight: float) -> bool:
        cfg = self.cfg
        segs = [s for s in self.segments.values() if s.flight_start_t == flight]
        pts = sorted((p for s in segs for p in s.points), key=lambda p: p[0])
        if len(pts) < cfg.serve_min_points:
            return False
        dur = pts[-1][0] - pts[0][0]
        if dur <= 0:
            return False
        path = sum(math.dist(a[1:3], b[1:3]) for a, b in zip(pts, pts[1:]))
        if path / dur < cfg.serve_min_speed:
            return False
        if self.net is not None:
            return any(s.end_reason == "net" for s in segs)
        return math.dist(pts[0][1:3], pts[-1][1:3]) >= cfg.serve_min_travel

    def _start_rally(self, flight: float, out: list[dict]):
        """A serve: show its flight from the start and drop everything else held."""
        self.in_play = True
        self.rally += 1
        self.prev_label = "serve"
        self.side_count = 0
        for sid in sorted(self.hidden):
            seg = self.segments.get(sid)
            held = self.held.get(sid, [])
            if seg is None or seg.flight_start_t != flight:
                self.segments.pop(sid, None)  # dead-ball motion: forget it
                continue
            seg.label = "serve"
            seg.rally = self.rally
            for ev in held:
                if ev["type"] == "label":
                    continue
                if ev["type"] == "segment_start":
                    ev = {**ev, "label": "serve", "rally": self.rally}
                out.append(ev)
        self.hidden.clear()
        self.held.clear()

    def _update_track(self, t, pts, events):
        cfg = self.cfg
        seg = self.current
        history = seg.points + self.pending
        last = history[-1]
        dt_last = t - last[0]
        reach = cfg.max_speed * dt_last + 0.02

        best = None
        best_d = 1e9
        if pts:
            preds = []
            if len(seg.points) >= 2:
                preds.append(self._predict(seg.points, t))
            else:
                preds.append((last[1], last[2]))
            if self.pending:
                # Also predict along the new direction after a possible touch.
                preds.append(self._predict(seg.points[-1:] + self.pending, t))
            for p in pts:
                if math.hypot(p[1] - last[1], p[2] - last[2]) > reach:
                    continue
                d = min(math.hypot(p[1] - px, p[2] - py) for px, py in preds)
                if d < best_d:
                    best, best_d = p, d
        if best is None:
            return False

        crosses = self.net is not None and self._net_side(last[1], last[2]) != self._net_side(best[1], best[2])

        if len(seg.points) < cfg.min_points_for_touch:
            if crosses:
                self._on_net_cross(t, best, events)
                return True
            for p in self.pending:
                self._add_point(seg, p, events)
            self.pending = []
            self._add_point(seg, best, events)
            self.coast = []
            return True

        px, py = self._predict(seg.points, t)
        dev = math.hypot(best[1] - px, best[2] - py)
        tol = cfg.deviation + cfg.deviation_speed_factor * self._speed(seg.points)
        if dev <= tol:
            # Back on the fitted flight: earlier deviations were noise.
            self.pending = []
            if crosses:
                self._on_net_cross(t, best, events)
                return True
            self._add_point(seg, best, events)
            self.coast = []
            return True

        self.pending.append(best)
        # Deviating points must form a smooth new path from the contact point,
        # otherwise they are false detections.
        # (The last point before the touch is left out: if the moment of contact
        # wasn't seen, the path bends between it and the new points.)
        while len(self.pending) >= 3 and not self._smooth(self.pending, cfg.new_path_residual):
            self.pending.pop(0)
        if len(self.pending) >= 3:
            self.last_seen_t = t  # a smooth new path: the ball is still around
        if len(self.pending) >= cfg.touch_confirm:
            # A real touch sends the ball further and further from the old
            # flight; noise and fit wobble do not.
            devs = []
            for q in self.pending:
                qx, qy = self._predict(seg.points, q[0])
                devs.append(math.hypot(q[1] - qx, q[2] - qy))
            if devs[-1] > 2 * tol and devs[-1] > devs[0] * 1.3:
                # The new path must start from the old one (traced backwards it
                # meets the ball's path); otherwise these are false sightings.
                _, miss = self._touch_contact()
                # The longer the ball was unseen around the touch, the less exactly
                # we know where it happened, so allow more slack.
                unseen = self.pending[0][0] - seg.points[-1][0]
                if miss <= cfg.touch_join + 0.3 * unseen:
                    self._on_touch(events)
                else:
                    self.pending.pop(0)
            elif len(self.pending) >= 3 * cfg.touch_confirm:
                # Never diverged: same flight after all.
                for q in self.pending:
                    self._add_point(seg, q, events)
                self.pending = []
                self.coast = []
        return True

    def _coast_step(self, t, events):
        """Ball not seen this frame: keep it on its gravity path for a while."""
        cfg = self.cfg
        seg = self.current
        if self.pending or len(seg.points) < cfg.min_points_for_touch:
            return
        if t - seg.points[-1][0] > cfg.coast_max:
            return
        x, y = self._predict(seg.points, t)
        if y > 1.02:
            return  # it has dropped out of the bottom of the picture (floor)
        self.coast.append((t, x, y))
        xo, yo = self._out(x, y)
        events.append({"type": "point", "seg": seg.id, "t": t, "x": round(xo, 5), "y": round(yo, 5), "pred": 1})

    def _ballistic(self, pts, tol) -> bool:
        """Do the points fit a thrown-ball path (straight across, gravity down)?"""
        ts = np.array([p[0] for p in pts]) - pts[0][0]
        xs = np.array([p[1] for p in pts])
        ys = np.array([p[2] for p in pts])
        g = self._gravity()
        rx = xs - np.polyval(np.polyfit(ts, xs, 1), ts)
        yg = ys - 0.5 * g * ts * ts
        ry = yg - np.polyval(np.polyfit(ts, yg, 1), ts)
        return max(np.max(np.abs(rx)), np.max(np.abs(ry))) <= tol

    def _smooth(self, pts, tol) -> bool:
        if len(pts) < 3:
            return True
        ts = np.array([p[0] for p in pts]) - pts[0][0]
        deg = 2 if len(pts) >= 5 else 1
        for k in (1, 2):
            v = np.array([p[k] for p in pts])
            res = v - np.polyval(np.polyfit(ts, v, deg), ts)
            if np.max(np.abs(res)) > tol:
                return False
        return True

    def _touch_contact(self):
        """Where the new path (pending points traced backwards) meets the old one.

        Without a gap that is the last seen point. If the ball was hidden, the
        touch happened somewhere along the predicted (coasting) path.
        """
        options = self.current.points[-1:] + self.coast
        best, best_d = options[0], 1e9
        for c in options:
            d = math.dist(c[1:3], self._predict(self.pending, c[0]))
            if d < best_d:
                best, best_d = c, d
        return best, best_d

    def _on_touch(self, events):
        seg = self.current
        contact = seg.points[-1]
        if self.coast:
            contact, _ = self._touch_contact()
            events.append({"type": "trim", "seg": seg.id, "t": contact[0]})
            self.coast = []
        t_contact = contact[0]
        self._end_segment(seg, t_contact, "touch", events)
        label = self._label_for_touch(t_contact, contact[1], contact[2])
        self.prev_label = label
        self.crossed_since_touch = False
        new_points = [contact] + self.pending
        self.pending = []
        self._start_segment(t_contact, label, new_points, t_contact, events)
        if self.net is not None:
            for a, b in zip(new_points, new_points[1:]):
                if self._net_side(a[1], a[2]) != self._net_side(b[1], b[2]):
                    self.last_cross_t = b[0]
                    self.crossed_since_touch = True
                    events.append({"type": "net_cross", "t": b[0]})
                    break

    def _on_net_cross(self, t, p, events):
        # Deviating points just before the net (e.g. a hit right at the net)
        # are a touch: close it before handling the crossing.
        if len(self.pending) >= 2:
            self._on_touch(events)
        seg = self.current
        for q in self.pending:
            self._add_point(seg, q, events)
        self.pending = []
        self.coast = []
        self._add_point(seg, p, events)
        self.last_cross_t = t
        self.crossed_since_touch = True
        # A second or first touch that goes over is really an attack (dump) or an overpass.
        if self.net is not None and seg.label in ("set",):
            self._relabel(seg, "attack", events)
        elif self.net is not None and seg.label in ("receive", "dig"):
            self._relabel(seg, "free", events)
        self._end_segment(seg, t, "net", events)
        # Continue the same flight in a new segment so the first half can fade.
        self._start_segment(t, seg.label, [p], seg.flight_start_t, events)
        events.append({"type": "net_cross", "t": t})

    def _update_tentatives(self, t, pts, events):
        cfg = self.cfg
        used = set()
        for tent in self.tentatives:
            last = tent.points[-1]
            reach = cfg.max_speed * (t - last[0]) + 0.02
            best_i, best_d = None, 1e9
            for i, p in enumerate(pts):
                if i in used:
                    continue
                if len(tent.points) >= 2:
                    px, py = self._predict(tent.points, t)
                else:
                    px, py = last[1], last[2]
                if math.hypot(p[1] - last[1], p[2] - last[2]) > reach:
                    continue
                d = math.hypot(p[1] - px, p[2] - py)
                if d < best_d:
                    best_i, best_d = i, d
            if best_i is None:
                tent.misses += 1
            else:
                used.add(best_i)
                tent.points.append(pts[best_i])
                tent.misses = 0
        self.tentatives = [tt for tt in self.tentatives if tt.misses <= 2]
        for i, p in enumerate(pts):
            if i not in used:
                self.tentatives.append(_Tentative(p))
        # Keep the list bounded.
        self.tentatives = self.tentatives[-40:]

        for tent in self.tentatives:
            if len(tent.points) < cfg.confirm_points:
                continue
            a, b = tent.points[0], tent.points[-1]
            travel = math.hypot(b[1] - a[1], b[2] - a[2])
            if travel < cfg.confirm_min_travel:
                continue
            if b[0] > a[0] and travel / (b[0] - a[0]) < cfg.confirm_min_speed:
                continue
            scores = [p[3] for p in tent.points]
            if max(scores) < cfg.start_score or sum(scores) / len(scores) < 0.5 * cfg.start_score:
                continue
            if not self._ballistic(tent.points, cfg.confirm_residual):
                tent.points.pop(0)  # drop the oldest point and keep trying
                continue
            self._confirm(tent, events)
            break

    def _confirm(self, tent, events):
        t0 = tent.points[0][0]
        if not self.in_play:
            # Dead ball: track it quietly; it is only shown if it turns out to be a serve.
            label = "serve"
            self.crossed_since_touch = False
        elif self.last_seen_t is None or t0 - self.last_seen_t > self.cfg.rally_gap:
            self.rally += 1
            self.crossed_since_touch = False
            label = self._label_for_new_rally()
        else:
            p = tent.points[0]
            label = self._label_for_touch(t0, p[1], p[2])
            self.crossed_since_touch = False
        self.prev_label = label
        self.tentatives = []
        self.pending = []
        self.coast = []
        self.last_seen_t = tent.points[-1][0]
        self._start_segment(t0, label, tent.points, t0, events)

    # ----------------------------------------------------------------- stats
    def flights(self) -> list[dict]:
        """Completed touch-to-touch flights with air time, for stats."""
        out = []
        seen = set()
        for seg in sorted(self.segments.values(), key=lambda s: s.id):
            if seg.id in self.hidden:
                continue
            if seg.end_reason == "touch" and seg.flight_start_t not in seen:
                seen.add(seg.flight_start_t)
                out.append(
                    {
                        "rally": seg.rally,
                        "label": seg.label,
                        "start": round(seg.flight_start_t, 3),
                        "air_time": round(seg.end_t - seg.flight_start_t, 3),
                    }
                )
        return out
