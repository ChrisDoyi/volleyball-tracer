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
    # Points a tentative track needs before it is accepted as the ball.
    confirm_points: int = 5
    confirm_residual: float = 0.01
    # Minimum travel (frame heights) of a tentative track (rejects still blobs).
    confirm_min_travel: float = 0.03
    # Max candidates considered per frame.
    max_candidates: int = 12
    # A touch this soon after a net crossing, near the net, is a block.
    block_window: float = 0.35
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

    def __init__(self, t: float, x: float, y: float):
        self.points = [(t, x, y)]
        self.misses = 0


class Tracker:
    def __init__(self, config: TrackerConfig | None = None, net: tuple | None = None):
        self.cfg = config or TrackerConfig()
        self.net = None
        self.set_net(net)
        self.reset()

    # ------------------------------------------------------------------ setup
    def set_net(self, net):
        """net = ((x1, y1), (x2, y2)) in normalized coords, or None."""
        if net is None:
            self.net = None
            return
        (x1, y1), (x2, y2) = net
        a = self.cfg.aspect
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

    def _predict(self, pts: list, t: float):
        """Predict (x, y) at time t from recent points using a low-order fit.

        Short or noisy windows use a straight line; curvature (gravity) is only
        fitted once the window is long enough to estimate it reliably.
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
        deg_y = 2 if (n >= 6 and span >= 0.18) else 1
        deg_x = 2 if (n >= 10 and span >= 0.4) else 1
        px = np.polyval(np.polyfit(ts, xs, deg_x), dt)
        py = np.polyval(np.polyfit(ts, ys, deg_y), dt)
        return float(px), float(py)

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
        pts = [(t, c.x * cfg.aspect, c.y) for c in cands]

        # Lost the ball for too long?
        if self.current is not None and self.last_seen_t is not None:
            if t - self.last_seen_t > cfg.lost_after:
                for p in self.pending:  # flush pending deviations into the segment
                    self._add_point(self.current, p, events)
                self.pending = []
                self._end_segment(self.current, self.last_seen_t, "lost", events)
                self.current = None

        if self.current is not None:
            self._update_track(t, pts, events)
        else:
            self._update_tentatives(t, pts, events)
        return events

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
            return

        # Net crossing between the last point and this one.
        if self.net is not None:
            if self._net_side(last[1], last[2]) != self._net_side(best[1], best[2]):
                self._on_net_cross(t, best, events)
                return

        if len(seg.points) < cfg.min_points_for_touch:
            for p in self.pending:
                self._add_point(seg, p, events)
            self.pending = []
            self._add_point(seg, best, events)
            return

        px, py = self._predict(seg.points, t)
        dev = math.hypot(best[1] - px, best[2] - py)
        tol = cfg.deviation + cfg.deviation_speed_factor * self._speed(seg.points)
        if dev <= tol:
            # Back on the fitted flight: earlier deviations were noise.
            self.pending = []
            self._add_point(seg, best, events)
            return

        self.pending.append(best)
        # Deviating points must form a smooth new path from the contact point,
        # otherwise they are false detections.
        while self.pending and not self._smooth(seg.points[-1:] + self.pending, cfg.new_path_residual):
            self.pending.pop(0)
        if len(self.pending) >= 2:
            self.last_seen_t = t
        if len(self.pending) >= cfg.touch_confirm:
            # A real touch sends the ball further and further from the old
            # flight; noise and fit wobble do not.
            devs = []
            for q in self.pending:
                qx, qy = self._predict(seg.points, q[0])
                devs.append(math.hypot(q[1] - qx, q[2] - qy))
            if devs[-1] > 2 * tol and devs[-1] > devs[0] * 1.3:
                self._on_touch(events)
            elif len(self.pending) >= 3 * cfg.touch_confirm:
                # Never diverged: same flight after all.
                for q in self.pending:
                    self._add_point(seg, q, events)
                self.pending = []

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

    def _on_touch(self, events):
        seg = self.current
        contact = seg.points[-1]
        t_contact = contact[0]
        self._end_segment(seg, t_contact, "touch", events)
        label = self._label_for_touch(t_contact, contact[1], contact[2])
        self.prev_label = label
        self.crossed_since_touch = False
        new_points = [contact] + self.pending
        self.pending = []
        self._start_segment(t_contact, label, new_points, t_contact, events)

    def _on_net_cross(self, t, p, events):
        # Deviating points just before the net (e.g. a hit right at the net)
        # are a touch: close it before handling the crossing.
        if len(self.pending) >= 2:
            self._on_touch(events)
        seg = self.current
        for q in self.pending:
            self._add_point(seg, q, events)
        self.pending = []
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
                self.tentatives.append(_Tentative(*p))
        # Keep the list bounded.
        self.tentatives = self.tentatives[-40:]

        for tent in self.tentatives:
            if len(tent.points) < cfg.confirm_points:
                continue
            a, b = tent.points[0], tent.points[-1]
            if math.hypot(b[1] - a[1], b[2] - a[2]) < cfg.confirm_min_travel:
                continue
            if not self._smooth(tent.points, cfg.confirm_residual):
                tent.points.pop(0)  # drop the oldest point and keep trying
                continue
            self._confirm(tent, events)
            break

    def _confirm(self, tent, events):
        t0 = tent.points[0][0]
        if self.last_seen_t is None or t0 - self.last_seen_t > self.cfg.rally_gap:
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
        self.last_seen_t = tent.points[-1][0]
        self._start_segment(t0, label, tent.points, t0, events)

    # ----------------------------------------------------------------- stats
    def flights(self) -> list[dict]:
        """Completed touch-to-touch flights with air time, for stats."""
        out = []
        seen = set()
        for seg in sorted(self.segments.values(), key=lambda s: s.id):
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
