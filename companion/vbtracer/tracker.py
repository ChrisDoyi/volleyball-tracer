"""Online ball tracker.

Feeds on per-frame ball candidates (from any detector), keeps the one that is
the ball, splits the path into flight segments at touches and net crossings,
and labels each segment with a touch type.

Coordinates in and out are normalized to the frame: x and y in 0..1, y down.
Internally x is scaled by the aspect ratio so distances are in "frame heights".
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math

import numpy as np

from . import court

TOUCH_TYPES = ("serve", "receive", "set", "attack", "block", "dig", "free")


@dataclass
class Candidate:
    x: float  # normalized 0..1
    y: float  # normalized 0..1
    score: float = 1.0
    # Ball diameter in frame heights (0 = unknown). With the camera behind an end
    # line this is how near or far the ball is, which tells the side of the net.
    size: float = 0.0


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
    touch_min_score: float = 0.5  # a touch needs one sighting this sure (times start_score)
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
    # ...unless something ball-like was still flying up above the net (in the
    # picture) less than air_gap ago: a high ball the tracker lost (out of the
    # top, against the lights) with the point still going. At most this much longer.
    air_gap: float = 1.0
    air_extend_max: float = 4.0
    air_min_speed: float = 0.3  # picture heights per second
    # A point called over because the ball was lost carries on if, this soon
    # after the ball was last seen, a ball flies with gravity up above the net
    # (in the picture).
    resume_window: float = 3.0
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
    # A hidden touch whose guessed contact lies further than this (picture
    # heights) off the straight way between the sightings around it is drawn
    # as meeting at the last sighting, not dipping through the player.
    touch_draw_detour: float = 0.015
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
    # A tentative track is judged on its most recent stretch only.
    confirm_window: float = 0.3
    # Furthest (frame heights) the ball may reappear from where it was last seen;
    # further than that it starts a new track instead of drawing a jump.
    max_jump: float = 0.4
    # Sightings that stay put (ceiling lights, a ball on the floor, a head) are
    # ignored: seen in this share of frames within this window, in about the same spot.
    static_window: float = 1.5
    static_share: float = 0.4
    static_cell: float = 0.012
    # ...and spots that keep lighting up on and off over a longer time (a logo,
    # a light, a spare ball): anything there for this share of the last few
    # seconds is ignored.
    static_long_tau: float = 6.0
    static_long_share: float = 0.2
    # ...and something parked dead still (a held ball, a ball on a cart): seen in
    # this share of frames over this long, all within this radius and at the same
    # size. Even a ball at the top of a lob moves more than that in 0.3 s.
    parked_window: float = 0.3
    parked_share: float = 0.7
    parked_radius: float = 0.002
    # --- camera behind an end line (net runs across the picture) ---
    ball_diameter_m: float = 0.21
    net_length_m: float = 9.3  # antenna to antenna, about
    # Ball speed after each touch. Across the picture the ball's own size gives
    # the scale; towards or away from the camera it also needs the camera's
    # distance to the net, which isn't known, so a typical one is assumed.
    net_distance_m: float = 13.0
    speed_window: float = 0.45
    # Peak height above the net is only given for flights that peak this close
    # to the net's distance (as a share of it): sets, mostly.
    height_near_net: float = 0.15  # seconds after the touch to measure over
    # Far balls crawl across the picture: accept slower new tracks and serves.
    end_confirm_min_speed: float = 0.1
    end_serve_min_speed: float = 0.2
    serve_shrink: float = 0.8  # whole serve flight: ball size end/start below this = served from the near end
    serve_grow: float = 1.25  # ...above this = from the far end
    serve_close_ball: float = 2.0  # short serve flight: ball this many times its size at the net = near end
    player_balls_tall: float = 8.5  # a serving player's box is about this many ball diameters tall
    # Depth is measured as distance relative to the net (1 = at the net). A side
    # only counts this far from it (wide enough to absorb a detector whose boxes
    # run 10-15% big or small, so a setter at the net isn't put on the wrong side)...
    end_side_margin: float = 0.15
    # ...a crossing must move the ball at least this much in depth...
    end_cross_min_dq: float = 0.15
    end_cross_min_points: int = 8
    # ...and happen above the net tape in the picture (ball can't go under it).
    end_tape_margin: float = 0.05
    # A touch's side is trusted when it is this far from the net.
    end_touch_margin: float = 0.14
    # A possible new flight survives this long without a sighting (missed frames).
    tentative_gap: float = 0.12
    # A suspected touch is no touch if old and new sightings fit one path
    # (over this long) about as well as the old ones alone.
    same_flight_window: float = 1.0
    same_flight_ratio: float = 1.2
    same_flight_ratio_picture: float = 1.15
    same_flight_rms: float = 0.02
    # Sightings this close in time to a touch give the ball's distance there.
    end_touch_window: float = 0.7
    # A touch this near the net, soon after an attack, is a block.
    end_block_margin: float = 0.2
    # A ball that flies out of the top of the picture may stay out this long
    # (high sets and free balls); when it comes back it continues the same
    # flight, drawn as a new piece (no line across the gap, no touch).
    top_margin: float = 0.12
    top_exit_max: float = 2.5
    reentry_tol: float = 0.15
    reentry_min_fall: float = 0.25  # picture heights per second, coming back down
    # Dead ball (rolling, held, carried): no fall with gravity for this long
    # ends the point, even though the ball is still in view.
    dead_after: float = 1.0
    # A ball picked up again mid-point (not from a touch we saw) is only drawn
    # once it has fallen with gravity for this long, so a ball carried around
    # after the point never shows.
    prove_after: float = 0.45
    # Serve missed: this many flights in a row (each starting within rally_like_gap
    # of the last) that rise above the net tape mean a rally is going on.
    rally_like_flights: int = 5
    rally_like_gap: float = 0.8
    # ...and at least this share of their sightings above the net tape (in the picture).
    rally_like_high: float = 0.5
    # End-line view: a ball that stays below the net tape (in the picture) in a
    # small patch for this long, with no big rise, is bouncing on the floor,
    # being dribbled or rolling: the point is over. Flights that started in that
    # time are taken back (they weren't touches).
    settled_window: float = 1.0
    settled_rise: float = 0.10  # biggest up-and-down (picture heights) allowed
    settled_drift: float = 0.25  # biggest sideways speed (picture heights/s)
    settled_below: float = 0.03  # how far below the tape line it must stay
    # End-line view: anything this many times bigger than a ball at the net is
    # nearer than the court (a ball carried past the camera).
    end_max_size_ratio: float = 7.0
    # Gravity measured in ball diameters (9.81 m/s^2 / 0.21 m), for flights seen
    # in depth (end-line view), where picture paths bend with perspective.
    gravity_diameters: float = 46.7
    end_block_window: float = 0.3


@dataclass
class Segment:
    id: int
    rally: int
    label: str
    start_t: float
    flight_start_t: float  # start of the touch that began this flight
    end_t: float | None = None
    end_reason: str | None = None  # "touch" | "net" | "lost"
    points: list = field(default_factory=list)  # (t, x, y, score, size) internal coords
    part: float | None = None  # drawn as a separate piece (ball came back into view)


class _Tentative:
    __slots__ = ("points", "misses", "old")

    def __init__(self, p):
        self.points = [p]
        self.misses = 0
        self.old: list = []  # earlier sightings, trimmed off while confirming


class Tracker:
    def __init__(self, config: TrackerConfig | None = None, net: tuple | None = None):
        self.cfg = config or TrackerConfig()
        self.net = None
        self.end_net = None  # net line when the camera is behind an end line
        self.size_at_net = 0.0  # expected ball diameter (frame heights) at the net
        self.set_net(net)
        self.g_samples: list[float] = []
        self.rms_samples: list[float] = []  # how well flights fit one path (sighting noise)
        self.zn_samples: list[float] = []  # camera-to-net distance (m) worked out from serves
        # Gravity measured in ball diameters on long flights (end-line view).
        # Real gravity is 46.7 diameters/s^2, so this calibrates the detector's
        # box size: boxes 10% too big make gravity look 10% weaker.
        self.gd_samples: list[float] = []
        self.court_cam = None  # court.Camera once the viewer marked the court: speeds in 3D
        self.court_size_logs: list[float] = []
        self.reset()

    def set_court(self, cam):
        """The camera worked out from the court's corners (court.calibrate), or None."""
        self.court_cam = cam
        self.court_size_logs: list[float] = []

    def _court_physics(self, seg, fl, flight, t_end, events):
        """With the court marked, the flight is known in metres, which says more
        about the touch than the order of touches does:
        - a set leaves a hand high and near the net and goes up well above it;
        - an attack leaves a hand high near the net and goes down fast;
        - a ball that came down onto the floor ended the point, whatever the
          tracker saw after it (the bounce, a player catching it)."""
        dur = t_end - flight
        if dur <= 0.1:
            return
        ts = np.linspace(0.0, dur, max(3, int(dur * 60)))
        path = court.simulate(fl.p0, fl.v0, ts)
        x0, y0, z0 = fl.p0
        vx, vy, vz = fl.v0
        flat = math.hypot(vx, vz)
        top = float(path[:, 1].max())
        end_y = float(path[-1, 1])
        end_vy = float((path[-1, 1] - path[-2, 1]) / (ts[-1] - ts[-2]))
        if seg.end_reason == "touch" and end_y < 0.3 and end_vy < -2.0:
            events.append({"type": "floor", "t": round(t_end, 3), "flight": flight})
        if seg.label == "serve":
            return
        crossed = z0 * float(path[-1, 2]) < 0 and abs(float(path[-1, 2])) > 1.0
        net_h = self.court_cam.net_height
        off_block = seg.label == "block" or (self.prev_label == "attack" and abs(z0) < 1.0)
        if y0 >= 1.4 and abs(z0) <= 4.5 and vy >= 3.0 and flat < 9.0 and top >= net_h + 0.8 and not crossed and not off_block:
            label, count = "set", 2
        elif y0 >= 2.0 and abs(z0) <= 4.5 and vy < 1.0 and fl.speed >= 12.0:
            label, count = "attack", 3
        elif seg.label == "set" and y0 < 0.9 and abs(z0) > 3.0:
            label, count = ("receive" if self.prev_label == "serve" else "dig"), 1
        else:
            return
        if label != seg.label:
            for s in self.segments.values():
                if s.flight_start_t == flight:
                    self._relabel(s, label, events)
            if self.prev_label is not None and flight == self.last_touch_t:
                self.prev_label = label
        self.side_count = count

    def _court_size_scale(self) -> float:
        """How much bigger the detector draws the ball than it really looks,
        learned from flights fitted through the marked court's camera (the
        path's shape on screen fixes its distance, so sizes can be checked)."""
        logs = getattr(self, "court_size_logs", [])
        if len(logs) >= 3:
            return float(math.exp(np.median(logs)))
        return self._size_scale()

    # ------------------------------------------------------------------ setup
    def set_net(self, net):
        """net = ((x1, y1), (x2, y2)) in normalized coords, or None."""
        self.net = None
        self.net_raw = net  # as given (picture fractions), for the court camera
        self.end_net = None
        self.size_at_net = 0.0
        self.net_len = 0.0
        if net is None:
            return
        (x1, y1), (x2, y2) = net
        a = self.cfg.aspect
        angle = abs(math.degrees(math.atan2(y2 - y1, (x2 - x1) * a)))
        if min(angle, 180 - angle) < 35:
            # Camera behind the end line: the net runs across the picture, and a
            # high ball on either side sits above it in the image, so crossing it
            # in the picture says nothing. Instead the ball's size tells its
            # distance: at the net it looks as big, relative to the net's width,
            # as it really is (21 cm against about 9.3 m).
            self.end_net = ((x1 * a, y1), (x2 * a, y2))
            length = math.hypot((x2 - x1) * a, y2 - y1)
            self.size_at_net = self.cfg.ball_diameter_m * length / self.cfg.net_length_m
            self.net_len = length
            return
        self.net = ((x1 * a, y1), (x2 * a, y2))

    def reset(self):
        self.segments: dict[int, Segment] = {}
        # The serve whose side the receive can still confirm, and the events
        # that confirm or contradict it (sent with the next frame's output).
        self.serve_check = None
        self.serve_watch = None  # the current serve and what followed it (see _check_serves_real)
        self.voided = None  # time of the last serve called void, until the next serve
        self.serve_poses: dict[float, dict] = {}  # serve time -> what the optional action model saw
        self.side_events: list[dict] = []
        self._serve_fit_cache: dict = {}
        self.current: Segment | None = None
        # Points of the current flight, across segments split at the net: the
        # flight's path doesn't change when it crosses, so fit all of it.
        self.fpts: list[tuple] = []
        self._reentry: list[tuple] = []
        self.tentatives: list[_Tentative] = []
        self.rivals: list[_Tentative] = []  # other sightings while the tracer is on something doubtful
        self.pending: list[tuple] = []
        self.last_seen_t: float | None = None
        self.air_seen_t: float | None = None  # last untracked ball-like sighting flying up high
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
        self.team_side = 0  # end-line view: side of the team playing the ball (+1 near, -1 far, 0 unknown)
        self.ball_side = 0  # end-line view: side the ball is on now
        self.last_touch_t: float | None = None
        self.static_hist: deque = deque()  # (t, cells with a sighting), for the stillness filter
        self.recent: deque = deque()  # (t, x, y, seg id) of tracked sightings, for the settled-ball check
        self.static_long: dict = {}  # cell -> share of recent frames with a sighting there
        self.static_long_t: float | None = None
        self.parked_hist: deque = deque()  # (t, [(x, y, size)]) for the parked-object check
        self.parked: list[list] = []  # [x, y, last seen] of things parked dead still
        self.hidden: set[int] = set()  # segments tracked while the ball is dead
        self.held: dict[int, list] = {}  # their events, released if one turns out to be a serve
        self.speed_done: set[float] = set()  # flights whose speed was worked out
        self.last_fit = None  # (flight start, court.Flight3D) of the latest flight fitted in 3D
        self.height_done: set[float] = set()  # flights whose peak height was sent
        self.zn_seen: set[float] = set()  # serves already used to learn the net's distance
        self.unproven: set[int] = set()  # picked up mid-point, not yet seen falling with gravity
        self.held_unproven: dict[int, list] = {}
        self.dropped: set[int] = set()  # turned out to be a dead ball: never shown
        self.ended: dict | None = None  # the last point's end: when, why, and where the play was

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

    def _has_net(self) -> bool:
        return self.net is not None or self.end_net is not None

    # End-line view: depth from ball size. q = distance relative to the net's
    # (below 1 = near side, above 1 = far side).
    def _q_line(self, pts, t, max_age=None):
        """Relative distance at time t, its change per second, and its uncertainty.

        None if there aren't enough sized sightings.
        """
        pts = [p for p in pts if len(p) > 4 and p[4] > 0 and (max_age is None or abs(t - p[0]) <= max_age)]
        if len(pts) < 4 or not self.size_at_net:
            return None
        ts = np.array([p[0] for p in pts]) - t
        q = self.size_at_net * self._size_scale() / np.array([p[4] for p in pts])
        # Box sizes are never better than a few percent, whatever a few points say.
        floor = 0.04 * float(np.median(q))
        if ts[-1] - ts[0] < 0.05 or len(q) < 5:
            med = float(np.median(q))
            return med, 0.0, max(float(np.std(q)), floor) / math.sqrt(len(q))
        c = np.polyfit(ts, q, 1)
        # One pass of outlier removal (a hand or head merged into the ball's box).
        res = np.abs(q - np.polyval(c, ts))
        keep = res <= 3 * 1.4826 * np.median(res) + 0.03
        if keep.sum() >= 5 and not keep.all():
            ts, q = ts[keep], q[keep]
            c = np.polyfit(ts, q, 1)
        n = len(q)
        sigma = math.sqrt(float(np.sum((q - np.polyval(c, ts)) ** 2)) / max(1, n - 2))
        sigma = max(sigma, floor)
        tm = float(np.mean(ts))
        sxx = float(np.sum((ts - tm) ** 2)) or 1e-9
        se = sigma * math.sqrt(1 / n + tm * tm / sxx)  # of the value at t (ts = 0)
        return float(c[1]), float(c[0]), se

    def _end_crosses(self, seg, best) -> bool:
        """Did the ball just pass through the net plane (end-line view)?"""
        cfg = self.cfg
        if len(best) < 5 or best[4] <= 0:
            return False
        pts = [p for p in seg.points[-60:] if len(p) > 4 and p[4] > 0] + [best]
        if len(pts) < cfg.end_cross_min_points:
            return False
        t = best[0]
        line = self._q_line(pts, t)
        if line is None:
            return False
        q1, slope, se = line
        q0 = q1 + slope * (pts[0][0] - t)
        m = cfg.end_side_margin
        # Which side did this stretch start on? Measured if clear, else the side
        # of the touch it came from (attacks start right next to the net).
        start = (1 if q0 < 1 else -1) if abs(q0 - 1) >= m else self.ball_side
        # Noisy sizes: be sure beyond doubt before calling it the other side.
        now = (1 if q1 < 1 else -1) if abs(q1 - 1) >= m + 2 * se else 0
        if not start or not now or start == now:
            return False
        if abs(q1 - q0) < cfg.end_cross_min_dq:
            return False
        # When was it at the net, and was it above the tape then?
        t_star = t + (1 - q1) / slope
        near = min(pts, key=lambda p: abs(p[0] - t_star))
        return near[2] <= self._tape_y(near[1]) + cfg.end_tape_margin

    def _tape_y(self, x: float) -> float:
        (x1, y1), (x2, y2) = self.end_net
        if abs(x2 - x1) < 1e-9:
            return (y1 + y2) / 2
        return y1 + (y2 - y1) * (x - x1) / (x2 - x1)

    def _touch_q(self, t, before, after):
        """Relative distance of the ball at a touch, from the flights either side.

        Returns (q, uncertainty) or None.
        """
        found = []
        for pts in (before, after):
            line = self._q_line(pts, t, max_age=self.cfg.end_touch_window)
            if line is not None:
                found.append((line[0], max(line[2], 0.01)))
        if not found:
            return None
        w = [1 / (se * se) for _, se in found]
        q = sum(wi * qi for wi, (qi, _) in zip(w, found)) / sum(w)
        return q, 1 / math.sqrt(sum(w))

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
        if self.end_net is not None:
            persp = self._predict_depth(pts, ts, dt, span)
            if persp is not None:
                return persp
        deg_x = 2 if (n >= 10 and span >= 0.4) else 1
        px = np.polyval(np.polyfit(ts, xs, deg_x), dt)
        if n >= 8 and span >= cfg.free_fit_span:
            py = np.polyval(np.polyfit(ts, ys, 2), dt)
        else:
            g = self._gravity()
            c = np.polyfit(ts, ys - 0.5 * g * ts * ts, 1)
            py = np.polyval(c, dt) + 0.5 * g * dt * dt
        return float(px), float(py)

    def _predict_depth(self, pts, ts, dt, span):
        """Prediction for a ball flying towards or away from the camera.

        The ball's picture size gives its distance (w = 1 / size). Picture
        coordinates (from the centre) times w are then its real position, in
        ball diameters, where the path is a plain throw: straight across, gravity
        down. Fit that and project back. None if sizes are missing.
        """
        cfg = self.cfg
        sized = [i for i, p in enumerate(pts) if len(p) > 4 and p[4] > 0]
        n = len(pts)
        if len(sized) < 4 or len(sized) < 0.7 * n:
            return None
        tw = ts[sized]
        w = 1.0 / np.array([pts[i][4] for i in sized])
        if tw[-1] - tw[0] < 0.08:
            cw = np.array([0.0, float(np.median(w))])
        else:
            cw = np.polyfit(tw, w, 1)
            # (One pass of outlier removal, as for side-of-net sizes.)
            res = np.abs(w - np.polyval(cw, tw))
            keep = res <= 3 * 1.4826 * np.median(res) + 1e-9
            if keep.sum() >= 4 and not keep.all():
                cw = np.polyfit(tw[keep], w[keep], 1)
        wf = np.polyval(cw, ts)
        w_t = float(np.polyval(cw, dt))
        if np.any(wf <= 0) or w_t <= 0:
            return None
        cx0 = cfg.aspect / 2
        X = (np.array([p[1] for p in pts]) - cx0) * wf
        Y = (np.array([p[2] for p in pts]) - 0.5) * wf
        deg_x = 2 if (n >= 10 and span >= 0.4) else 1
        px = np.polyval(np.polyfit(ts, X, deg_x), dt)
        if n >= 8 and span >= cfg.free_fit_span:
            py = np.polyval(np.polyfit(ts, Y, 2), dt)
        else:
            g = float(np.median(self.gd_samples)) if len(self.gd_samples) >= 3 else cfg.gravity_diameters
            c = np.polyfit(ts, Y - 0.5 * g * ts * ts, 1)
            py = np.polyval(c, dt) + 0.5 * g * dt * dt
        return float(px / w_t + cx0), float(py / w_t + 0.5)

    def _edge_free_size(self, c) -> float:
        """The ball's size, or 0 (unknown) when its box is cut off by the edge
        of the picture: half a ball looks small, so it would seem far away."""
        if c.size <= 0:
            return c.size
        half_y = 0.5 * c.size
        half_x = half_y / self.cfg.aspect
        m = 0.004
        if c.y - half_y < m or c.y + half_y > 1 - m or c.x - half_x < m or c.x + half_x > 1 - m:
            return 0.0
        return c.size

    def _size_scale(self) -> float:
        """Detector box size / true ball size, learned from gravity (1 until known)."""
        if len(self.gd_samples) < 3:
            return 1.0
        return min(1.4, max(0.7, self.cfg.gravity_diameters / float(np.median(self.gd_samples))))

    def _learn_gravity(self, seg: Segment):
        pts = [p for p in seg.points if len(p) > 4]
        if len(pts) < 12 or pts[-1][0] - pts[0][0] < 0.4:
            return
        r = self._path_rms(pts[-30:], picture=True)
        if r is not None:
            self.rms_samples.append(r)
            self.rms_samples = self.rms_samples[-30:]
        if self.end_net is not None:
            sized = [p for p in pts if len(p) > 4 and p[4] > 0]
            if len(sized) >= 12 and len(sized) >= 0.8 * len(pts):
                ts = np.array([p[0] for p in sized]) - sized[0][0]
                w = 1.0 / np.array([p[4] for p in sized])
                wf = np.polyval(np.polyfit(ts, w, 1), ts)
                if np.all(wf > 0):
                    Y = (np.array([p[2] for p in sized]) - 0.5) * wf
                    gd = 2 * float(np.polyfit(ts, Y, 2)[0])
                    if 15 < gd < 150:
                        self.gd_samples.append(gd)
                        self.gd_samples = self.gd_samples[-30:]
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
        self.team_side = self.ball_side = 0
        return "serve"

    def _label_for_touch(self, t: float, x: float, y: float, before=(), after=()) -> str:
        if self.end_net is not None and self.size_at_net:
            return self._label_end_view(t, before, after)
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
        return self._rally_order()

    def _rally_order(self) -> str:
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

    def _label_end_view(self, t, before, after) -> str:
        """Camera behind an end line: sides come from the ball's size."""
        cfg = self.cfg
        found = self._touch_q(t, before, after)
        if found is None:
            return self._rally_order()  # detector gives no sizes
        q, se = found
        side = 0
        if abs(q - 1) >= cfg.end_touch_margin + 2 * se:
            side = 1 if q < 1 else -1
        if self.prev_label == "serve" and self.serve_check is not None:
            self._check_serve_side(side)
        if (
            self.prev_label == "attack"
            and abs(q - 1) < cfg.end_block_margin + se
            and self.last_touch_t is not None
            and t - self.last_touch_t <= cfg.end_block_window
        ):
            # Met at the net right after an attack: a block (not one of the three touches).
            self.side_count = 0
            self.team_side = -self.team_side
            self.ball_side = self.team_side
            return "block"
        # A clear reading of the side wins over crossings seen (or missed) in flight.
        crossed = (side != self.team_side) if (side and self.team_side) else self.crossed_since_touch
        if crossed:
            self.side_count = 0
        self.side_count += 1
        if self.side_count > 3:
            # Can't be a fourth touch: the ball went over unseen.
            self.side_count = 1
            crossed = True
        self.team_side = side or (-self.team_side if crossed else self.team_side)
        self.ball_side = self.team_side
        if self.side_count == 1:
            return "receive" if self.prev_label == "serve" else "dig"
        return "set" if self.side_count == 2 else "attack"

    # ------------------------------------------------------------- segments
    def _start_segment(self, t, label, first_points, flight_start_t, events, reason_new_rally=False, part=None):
        seg = Segment(
            id=self.next_id,
            rally=self.rally,
            label=label,
            start_t=t,
            flight_start_t=flight_start_t,
            part=part,
        )
        self.next_id += 1
        self.segments[seg.id] = seg
        if self.current is not None and self.current.id in self.unproven:
            self.unproven.add(seg.id)  # same ball, still not proven to be in the air
        if self.current is None or self.current.flight_start_t != flight_start_t:
            self.fpts = []
        self.current = seg
        if not self.in_play:
            self.hidden.add(seg.id)
        ev = {
            "type": "segment_start",
            "seg": seg.id,
            "label": label,
            "t": t,
            "rally": self.rally,
            "flight": round(flight_start_t, 4),
        }
        if part is not None:
            ev["part"] = round(part, 4)  # the overlay fits and draws each piece on its own
        events.append(ev)
        for p in first_points:
            self._add_point(seg, p, events)
        return seg

    def _add_point(self, seg: Segment, p, events):
        seg.points.append(p)
        if seg is self.current:
            self.fpts.append(p)
        self.last_seen_t = p[0] if self.last_seen_t is None else max(self.last_seen_t, p[0])
        self.recent.append((p[0], p[1], p[2], seg.id))
        x, y = self._out(p[1], p[2])
        events.append({"type": "point", "seg": seg.id, "t": p[0], "x": round(x, 5), "y": round(y, 5)})

    def _end_segment(self, seg: Segment, t: float, reason: str, events, join=False):
        if seg.end_t is not None:
            return
        seg.end_t = t
        seg.end_reason = reason
        if self.serve_check is not None and seg.flight_start_t == self.serve_check["t"]:
            self.serve_check["whole"] = self._whole_serve_side(seg.flight_start_t)
        self._learn_gravity(seg)
        if seg.label == "serve" and seg.flight_start_t not in self.zn_seen and seg.id not in self.hidden and seg.id not in self.unproven:
            self.zn_seen.add(seg.flight_start_t)
            self._learn_net_distance(seg.flight_start_t)
        if seg.flight_start_t not in self.speed_done and reason in ("touch", "lost", "dead"):
            self._report_speed(seg, t, events)  # the flight is over: fit all of it
        if seg.flight_start_t not in self.height_done and reason in ("touch", "lost", "out", "dead"):
            self._report_height(seg, events)
        ev = {"type": "segment_end", "seg": seg.id, "t": t, "reason": reason}
        if reason == "touch":
            ev["air_time"] = round(t - seg.flight_start_t, 3)
            ev["label"] = seg.label
        if join:
            ev["join"] = 1  # the overlay draws the line on to t, where the next flight starts
        events.append(ev)

    def _camera_net_distance(self) -> float:
        """Camera-to-net distance (m), learned from serves once a few were seen."""
        if len(self.zn_samples) >= 2:
            return float(np.median(self.zn_samples))
        return self.cfg.net_distance_m

    def _learn_net_distance(self, flight: float):
        """A serve is hit from about 9.5 m in front of or behind the net. How much
        bigger or smaller the ball looks there than at the net says how far away
        the net is (the ball's size halves when its distance doubles)."""
        if self.end_net is None or not self.size_at_net:
            return
        segs = [s for s in self.segments.values() if s.flight_start_t == flight]
        pts = sorted((p for s in segs for p in s.points if len(p) > 4 and p[4] > 0), key=lambda p: p[0])
        early = [p for p in pts if p[0] - flight <= 0.25]
        if len(early) < 6 or early[0][0] - flight > 0.15:
            return
        ts = np.array([p[0] for p in early]) - flight
        a, b = np.polyfit(ts, 1.0 / np.array([p[4] for p in early]), 1)
        if b <= 0:
            return
        r = (1.0 / b) / (self.size_at_net * self._size_scale())  # ball size at the serve / at the net
        if a > 0 and 1.1 < r < 6:  # served from the camera's side, flying away
            zn = 9.5 * r / (r - 1)
        elif a < 0 and 1 / 6 < r < 1 / 1.1:  # served from the far side, coming closer
            zn = 9.5 * r / (1 - r)
        else:
            return
        if 5 < zn < 80:
            self.zn_samples.append(zn)
            self.zn_samples = self.zn_samples[-15:]

    def _report_speed(self, seg: Segment, t_end: float, events):
        """Speed off the hand, from the whole flight fitted in 3D through the
        camera worked out from the court (none until the court is marked)."""
        cam = self.court_cam
        flight = seg.flight_start_t
        self.speed_done.add(flight)
        if cam is None:
            return
        segs = sorted((s for s in self.segments.values() if s.flight_start_t == flight), key=lambda s: s.id)
        pts = sorted((p for s in segs for p in s.points if len(p) > 4), key=lambda p: p[0])
        # A touch: the ball starts where the flight before it ended.
        start = None
        if self.last_fit is not None:
            t_prev, prev, end_prev, why_prev = self.last_fit
            if why_prev == "touch" and abs(end_prev - flight) < 0.05 and 0 < flight - t_prev < 4 and prev.rms_px < 4.0:
                start = court.simulate(prev.p0, prev.v0, [flight - t_prev])[0]
        fl = court.fit_flight(cam, pts, flight, size_scale=self._court_size_scale(), start=start)
        if fl is None:
            self.last_fit = None
            return
        self.last_fit = (flight, fl, t_end, seg.end_reason)
        if fl.n >= 8 and fl.rms_px < 4.0:
            self._court_physics(seg, fl, flight, t_end, events)
        if fl.size_bias is not None and fl.n_sized >= 12 and fl.rms_px < 3.0:
            self.court_size_logs.append(math.log(self._court_size_scale()) + fl.size_bias)
            self.court_size_logs = self.court_size_logs[-21:]
        if not court.trusted(fl, cam):
            return
        if not self._speed_cross_checks(cam, pts, flight, fl):
            return
        events.append({
            "type": "speed", "seg": segs[0].id, "flight": flight, "label": seg.label, "t": round(t_end, 3),
            "kmh": round(fl.speed * 3.6), "sd": round(fl.speed_sd * 3.6, 1),
            "p0": [round(float(v), 2) for v in fl.p0],
        })

    def _speed_cross_checks(self, cam, pts, flight, fl) -> bool:
        """A second, independent fit must agree before a speed is shown.

        The main fit leans on the ball's size for depth. Refit the same
        sightings with no sizes, so depth comes only from how gravity bends
        the path. A wrong corner click, a wrong focal length or a detector
        that boxes the ball too big moves the two fits apart: then hide the
        speed rather than show a wrong one.
        """
        bare = [(p[0], p[1], p[2], p[3], 0.0) for p in pts]
        alt = court.fit_flight(cam, bare, flight)
        if alt is None or alt.rms_px > 4.0:
            return False
        # Too unsure to confirm anything (a short flight bends too little).
        if alt.speed_sd > 0.1 * alt.speed + 0.5:
            return False
        return abs(alt.speed - fl.speed) <= 0.15 * fl.speed + 1.0

    def _report_height(self, seg: Segment, events):
        flight = seg.flight_start_t
        self.height_done.add(flight)
        segs = sorted((s for s in self.segments.values() if s.flight_start_t == flight), key=lambda s: s.id)
        pts = sorted((p for s in segs for p in s.points), key=lambda p: p[0])
        h = self._peak_height(pts)
        if h is not None:
            events.append({"type": "height", "seg": segs[0].id, "flight": flight, "m": round(h, 1)})

    def _peak_height(self, pts) -> float | None:
        """How high (m) above the net tape the ball peaked on this flight.

        Only when the top of the flight was seen (the ball rising and then
        falling). Like the speed, distances come from the ball's size: at the
        peak the ball is w times further than its own diameter from the camera,
        so a picture height maps to metres there; the tape's height comes the
        same way from the net. Best for sets, which peak near the net."""
        cfg = self.cfg
        if self.end_net is None or not self.size_at_net:
            return None
        sized = [p for p in pts if len(p) > 4 and p[4] > 0]
        if len(sized) < 8:
            return None
        i = min(range(len(sized)), key=lambda k: sized[k][2])
        t_top = sized[i][0]
        win = [p for p in sized if abs(p[0] - t_top) <= 0.3]
        before = sum(p[0] < t_top - 0.03 for p in win)
        after = sum(p[0] > t_top + 0.03 for p in win)
        if before < 3 or after < 3:
            return None  # the top wasn't seen (out of the picture, or hidden)
        ts = np.array([p[0] for p in win]) - t_top
        ys = np.array([p[2] for p in win])
        a, b, c = np.polyfit(ts, ys, 2)
        if a <= 0:
            return None
        tt = -b / (2 * a)
        if abs(tt) > 0.15:
            return None
        y_top = c - b * b / (4 * a)
        x_top = float(np.polyval(np.polyfit(ts, [p[1] for p in win], 1), tt))
        inv = 1.0 / (np.array([p[4] for p in win]) / self._size_scale())
        coef = np.polyfit(ts, inv, 1)
        res = inv - np.polyval(coef, ts)
        mad = float(np.median(np.abs(res))) * 1.4826 + 1e-9
        keep = np.abs(res) <= 2.5 * mad
        if keep.sum() >= 5 and not keep.all():
            coef = np.polyfit(ts[keep], inv[keep], 1)
        w = float(np.polyval(coef, tt))
        if w <= 0:
            return None
        d = cfg.ball_diameter_m
        w_net = 1.0 / self.size_at_net
        if abs(w / w_net - 1) > cfg.height_near_net:
            # Peaked well in front of or behind the net: a camera tilted up or
            # down throws the height off there, so don't guess.
            return None
        h = (self._tape_y(x_top) - 0.5) * w_net * d - (y_top - 0.5) * w * d
        return h if -1.0 < h < 10.0 else None

    def _relabel(self, seg: Segment, label: str, events):
        if seg.label != label:
            seg.label = label
            events.append({"type": "label", "seg": seg.id, "label": label})

    # ------------------------------------------------------------------ main
    def update(self, t: float, candidates: list[Candidate]) -> list[dict]:
        out = self._update(t, candidates)
        self._check_serves_real(out)
        return out

    def _check_serves_real(self, out: list[dict]):
        """Was that "serve" a real one? Judged when its rally ends, from what
        followed it: a real serve starts a rally (a receive, a set, ...) or
        flies over the net; a ball tossed or passed around between points
        doesn't. The score skips a void serve, so it adds no point.

        On the 19 test clips (serve_truth.json) a rally of exactly two flights,
        or a lone flight that never crossed the net, marks 19 of the 37 false
        serves and 1 of the 65 real ones (one the score couldn't use anyway:
        no side)."""
        st = self.serve_watch
        for e in out:
            kind = e["type"]
            if kind == "serve_start":
                st = None if e.get("confidence") == "missed serve" else {"t": e["t"], "segs": {}, "cross": 0}
                self.voided = None
            elif st is None:
                if kind == "rally_resume" and self.voided is not None:
                    out.append({"type": "serve_unvoid", "t": self.voided})
                    self.voided = None
                continue
            elif kind == "segment_start" and e.get("flight", e["t"]) >= st["t"] - 0.01:
                st["segs"][e["seg"]] = e.get("flight", e["t"])
            elif kind == "drop":
                st["segs"].pop(e["seg"], None)
            elif kind == "segment_end" and e.get("reason") == "net" and e["seg"] in st["segs"]:
                st["cross"] += 1  # (net_cross itself can come out before the serve_start)
            elif kind == "rally_end":
                n = len(set(st["segs"].values()))
                self.voided = None
                pose = self.serve_poses.get(round(st["t"], 3), {})
                no_server = pose.get("ran") and not pose.get("seen")
                if n == 2 or (n == 1 and st["cross"] == 0) or (no_server and st["cross"] == 0):
                    out.append({"type": "serve_void", "t": st["t"], "flights": n})
                    self.voided = st["t"]
                st = None
        self.serve_watch = st

    def _update(self, t: float, candidates: list[Candidate]) -> list[dict]:
        """Process one frame. Returns a list of events for the overlay."""
        events: list[dict] = []
        cfg = self.cfg

        # Time went backwards or jumped (seek): start over.
        if self.last_t is not None and (t < self.last_t - 1e-6 or t - self.last_t > 1.0):
            self.reset()
            events.append({"type": "reset", "t": t})
        self.last_t = t

        cands = sorted(candidates, key=lambda c: -c.score)[:30]
        if self.end_net is not None and self.size_at_net:
            biggest = cfg.end_max_size_ratio * self.size_at_net * self._size_scale()
            cands = [c for c in cands if c.size <= biggest]
        cands = self._drop_static(t, cands)[: cfg.max_candidates]
        pts = [(t, c.x * cfg.aspect, c.y, c.score, self._edge_free_size(c)) for c in cands]

        # Lost the ball for too long?
        if self.current is not None and self.last_seen_t is not None:
            limit = cfg.top_exit_max if self._out_top() else cfg.lost_after
            if t - self.last_seen_t > limit:
                # Keep unconfirmed sightings that lie near the flight's path or
                # form a path of their own; stray ones were something else
                # (no line out to them).
                fp = self.fpts
                tol = 2 * (cfg.deviation + cfg.deviation_speed_factor * self._speed(fp))
                # A smooth, moving new path (unconfirmed touch): keep it.
                path = len(self.pending) >= 3 and self._speed(self.pending) >= cfg.end_confirm_min_speed
                for p in self.pending:
                    if not path and len(fp) >= 2 and math.dist(p[1:3], self._predict(fp, p[0])) > tol:
                        continue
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
            and self._ball_gone(t)
        ):
            self._end_rally(t, "lost", events)

        if self.in_play and self.end_net is not None and self._settled(t, events):
            pass  # point over (handled inside)
        elif self.current is not None and self._dead_ball(t):
            # Point over: the ball is rolling, held or carried around.
            self.pending = []
            self.coast = []
            self._end_segment(self.current, self.fpts[-1][0], "dead", events)
            self.current = None
            self.tentatives = []
            if self.in_play:
                self._end_rally(t, "dead", events)

        if self.current is not None and self._weak_track():
            if self._rival_check(t, pts, events):
                return self._gate(events)
        else:
            self.rivals = []
        if self.current is not None:
            if self._out_top():
                if not self._wait_reentry(t, pts, events):
                    self._coast_step(t, events)
            elif not self._update_track(t, pts, events) and self.current is not None:
                self._coast_step(t, events)
        else:
            self._update_tentatives(t, pts, events)
        return self._gate(events)

    # ------------------------------------------------- out of the picture
    def _out_top(self) -> bool:
        """Did the ball just fly out of the top of the picture?"""
        fp = self.fpts
        if self.current is None or len(fp) < 3 or self.pending or self.last_t is None:
            return False
        last = fp[-1]
        if last[2] > self.cfg.top_margin or self.last_t - last[0] < 0.07:
            return False
        a = fp[-min(4, len(fp))]
        return last[2] < a[2]  # it was going up

    def _wait_reentry(self, t, pts, events) -> bool:
        """While the ball is out at the top: wait for it to come back down."""
        cfg = self.cfg
        last = self.fpts[-1]
        # While it's out of view the ball can drift sideways.
        reach_x = 0.4 + 0.8 * (t - last[0])
        near = [p for p in pts if p[2] < 0.35 and abs(p[1] - last[1]) < reach_x]
        if not near:
            return False
        chain = self._reentry
        if chain and t - chain[-1][0] > 0.15:
            chain = []
        grown = None
        if chain:
            prev = chain[-1]
            for p in sorted(near, key=lambda q: math.dist(q[1:3], prev[1:3])):
                if math.dist(p[1:3], prev[1:3]) > cfg.max_speed * (t - prev[0]) + 0.02:
                    break
                if self._smooth(chain + [p], 2 * cfg.new_path_residual):
                    grown = chain + [p]
                    break
        # Otherwise start again from the highest sighting (the ball comes in at the top).
        chain = grown or [min(near, key=lambda q: q[2])]
        self._reentry = chain
        span = chain[-1][0] - chain[0][0]
        if len(chain) < 3 or span <= 0 or max(p[3] for p in chain) < cfg.start_score:
            return True
        px, py = self._predict(self.fpts, chain[0][0])
        on_path = math.hypot(chain[0][1] - px, chain[0][2] - py) <= cfg.reentry_tol
        falling = (chain[-1][2] - chain[0][2]) / span >= cfg.reentry_min_fall
        if self._smooth(chain, 2 * cfg.new_path_residual) and chain[-1][2] > chain[0][2] and (on_path or falling):
            # Same flight, back in view (where it was heading, or clearly falling
            # back down, not a still spot): continue it as a new piece.
            seg = self.current
            self._end_segment(seg, last[0], "out", events)
            self.coast = []
            if not on_path:
                self.fpts = []  # not where the flight was heading: fit it afresh
            self._reentry = []
            self._start_segment(chain[0][0], seg.label, chain, seg.flight_start_t, events, part=chain[0][0])
        return True

    def _fall(self, pts):
        """How fast these points accelerate downwards, and what gravity is, in
        the same units (ball diameters when sizes are known, else picture)."""
        ts = np.array([p[0] for p in pts]) - pts[-1][0]
        ys = np.array([p[2] for p in pts]) - 0.5
        sized = [p for p in pts if len(p) > 4 and p[4] > 0]
        if self.end_net is not None and len(sized) >= 0.8 * len(pts):
            # In ball diameters (distance from size), where gravity is known.
            tw = np.array([p[0] for p in sized]) - pts[-1][0]
            w = np.polyval(np.polyfit(tw, 1.0 / np.array([p[4] for p in sized]), 1), ts)
            if np.any(w <= 0):
                return None
            g = 2 * float(np.polyfit(ts, ys * w, 2)[0])
            g_ref = float(np.median(self.gd_samples)) if len(self.gd_samples) >= 3 else self.cfg.gravity_diameters
            return g, g_ref
        return 2 * float(np.polyfit(ts, ys, 2)[0]), self._gravity()

    def _dead_ball(self, t) -> bool:
        """Is the tracked 'flight' really a ball rolling, held or carried around?

        A ball in the air falls with gravity the whole time between touches; a
        dead ball doesn't. Over the last second of one flight, measure how much
        it accelerates downwards.
        """
        cfg = self.cfg
        # (A flight after a touch starts at the contact point, often worked out
        # from the old flight a while before the new one was seen: leave it out.)
        fp = self.fpts[1:]
        if len(fp) < 8 or self.pending or t - fp[0][0] < cfg.dead_after:
            return False
        win = [p for p in fp if t - p[0] <= cfg.dead_after]
        if len(win) < 8 or win[-1][0] - win[0][0] < 0.8 * cfg.dead_after:
            return False
        fall = self._fall(win)
        return fall is not None and fall[0] < 0.3 * fall[1]

    def _settled(self, t, events) -> bool:
        """End-line view: is the ball bouncing on the floor, dribbled or rolling?

        Over the last second, every sighting sits below the net tape in the
        picture, the ball barely rises and falls (after allowing for a steady
        drift towards or away from the camera) and hardly moves sideways. A ball
        in play always goes up again within a second.
        """
        cfg = self.cfg
        rec = self.recent
        while rec and t - rec[0][0] > cfg.settled_window:
            rec.popleft()
        if len(rec) < 8 or rec[-1][0] - rec[0][0] < 0.8 * cfg.settled_window:
            return False
        if any(r[2] < self._tape_y(r[1]) + cfg.settled_below for r in rec):
            return False
        ts = np.array([r[0] for r in rec]) - t
        ys = np.array([r[2] for r in rec])
        res = ys - np.polyval(np.polyfit(ts, ys, 1), ts)
        if res.max() - res.min() > cfg.settled_rise:
            return False
        if abs(np.polyfit(ts, np.array([r[1] for r in rec]), 1)[0]) > cfg.settled_drift:
            return False
        # Point over. Flights that started in this second were bounces, not touches.
        start = rec[0][0] - 0.2  # (a bounce flight starts at the floor, just before the low stretch)
        segs = {r[3] for r in rec}
        drop = sorted(
            sid for sid in segs
            if sid in self.segments and self.segments[sid].flight_start_t > start + 1e-6
        )
        if self.current is not None:
            self.pending = []
            self.coast = []
            self._end_segment(self.current, rec[-1][0], "dead", events)
            self.current = None
        for sid in drop:
            self.dropped.add(sid)
            self.unproven.discard(sid)
            self.held_unproven.pop(sid, None)
            events.append({"type": "drop", "seg": sid})
        self.tentatives = []
        self.recent.clear()
        self._end_rally(t, "floor", events)
        return True

    def _settle_unproven(self, out):
        """Show a ball picked up mid-point once it falls like a ball in the air;
        forget it if it turns out to be dead (rolling, held, carried)."""
        cfg = self.cfg
        cur = self.current
        live = cur is not None and cur.id in self.unproven
        groups: dict[float, list] = {}
        for sid in self.unproven:
            seg = self.segments.get(sid)
            if seg is not None:
                groups.setdefault(seg.flight_start_t, []).extend(seg.points)
        verdict = {}
        for flight, pts in groups.items():
            pts.sort(key=lambda p: p[0])
            verdict[flight] = None
            if len(pts) >= 8 and pts[-1][0] - pts[0][0] >= cfg.prove_after:
                fall = self._fall(pts)
                if fall is not None and fall[0] >= 0.5 * fall[1]:
                    verdict[flight] = True
                elif not (live and flight == cur.flight_start_t):
                    verdict[flight] = False  # ended without ever falling like a ball in the air
        if True in verdict.values():
            show = {f for f, v in verdict.items() if v is not False}
        elif live:
            return  # keep watching
        else:
            dead = any(self.segments[sid].end_reason == "dead" for sid in self.unproven if sid in self.segments)
            show = set() if dead or False in verdict.values() else set(verdict)
        for sid in sorted(self.unproven):
            held = self.held_unproven.pop(sid, [])
            seg = self.segments.get(sid)
            if seg is not None and seg.flight_start_t in show:
                out.extend(held)
            else:
                self.dropped.add(sid)
        self.unproven.clear()
        self.held_unproven.clear()

    def _drop_static(self, t, cands):
        """Leave out sightings that sit in the same spot frame after frame."""
        cfg = self.cfg
        hist = self.static_hist
        while hist and t - hist[0][0] > cfg.static_window:
            hist.popleft()
        now = set()
        keep = []
        occ = self.static_long
        cands = self._drop_parked(t, cands)
        for c in cands:
            cx, cy = int(c.x * cfg.aspect / cfg.static_cell), int(c.y / cfg.static_cell)
            now.add((cx, cy))
            near = [(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
            if len(hist) >= 8:
                seen = sum(1 for _, cells in hist if any(k in cells for k in near))
                if seen >= cfg.static_share * len(hist):
                    continue
            if sum(occ.get(k, 0.0) for k in near) >= cfg.static_long_share:
                continue
            keep.append(c)
        hist.append((t, now))
        # Long-term share of frames with a sighting, per spot (decays over static_long_tau).
        dt = 0.0 if self.static_long_t is None else max(0.0, t - self.static_long_t)
        self.static_long_t = t
        if dt > 1.0:
            occ.clear()  # a seek or a long pause: start over
            dt = 0.0
        a = 1.0 - math.exp(-dt / cfg.static_long_tau) if dt else 1.0 / 60
        for k in list(occ):
            v = occ[k] * (1 - a)
            if v < 0.005:
                del occ[k]
            else:
                occ[k] = v
        for k in now:
            occ[k] = occ.get(k, 0.0) + a
        return keep

    def _drop_parked(self, t, cands):
        """Leave out something parked dead still for a few tenths of a second.

        Catches a ball held on the far side or sitting in a cart soon enough
        that the tracker doesn't follow it (and end the rally when it 'stops').
        """
        cfg = self.cfg
        hist = self.parked_hist
        while hist and t - hist[0][0] > cfg.parked_window:
            hist.popleft()
        a = cfg.aspect
        r = cfg.parked_radius
        self.parked = [p for p in self.parked if t - p[2] < 1.0 and t >= p[2]]
        keep = []
        for c in cands:
            spot = next((p for p in self.parked
                         if abs(c.x - p[0]) * a < 2 * r and abs(c.y - p[1]) < 2 * r), None)
            if spot is not None:
                spot[2] = t
                continue
            if len(hist) >= 8 and t - hist[0][0] >= 0.8 * cfg.parked_window:
                hits = 0
                for _, seen in hist:
                    for x, y, sz in seen:
                        if (abs(x - c.x) * a < r and abs(y - c.y) < r
                                and (not c.size or not sz or abs(sz - c.size) < 0.12 * c.size)):
                            hits += 1
                            break
                if hits >= cfg.parked_share * len(hist):
                    self.parked.append([c.x, c.y, t])
                    continue
            keep.append(c)
        hist.append((t, [(c.x, c.y, c.size) for c in cands]))
        return keep

    # ------------------------------------------------------- ball in play?
    def note_serve_pose(self, t: float, pose: dict):
        """What the optional action model saw around the serve at t (see
        Session.serve_pose): a player in a serving pose, and how tall."""
        self.serve_poses = {k: v for k, v in self.serve_poses.items() if t - k < 120}
        self.serve_poses[round(t, 3)] = pose

    def _pose_side(self, t: float):
        """Near or far end, from how tall the serving player is: about nine
        balls tall, so compare with a player standing at the net."""
        pose = self.serve_poses.get(round(t, 3))
        if not pose or not pose.get("seen") or not self.size_at_net:
            return None
        at_net = self.size_at_net * self._size_scale() * self.cfg.player_balls_tall
        q = pose["h"] / at_net
        if q > self.cfg.serve_grow:
            return "near"
        if q < self.cfg.serve_shrink:
            return "far"
        return None

    def _whole_serve_side(self, flight: float):
        """Which end the serve came from, by how the ball's size changed over
        the whole serve flight (to the receive). A ball served from the near
        end flies away from a camera behind that end line and shrinks (to about
        half); one served from the far end comes towards it and grows (about
        double). Over a whole flight this is much steadier than the first few
        frames: on the 19 test clips it gave a side for 127 serves of 152,
        agreed with the receive 96 times in 99, and was right on all 20 of the
        hand-checked serves it named."""
        pts = sorted((p for s in self.segments.values() if s.flight_start_t == flight
                      for p in s.points if len(p) > 4 and p[4] > 0), key=lambda p: p[0])
        if len(pts) < 6 or pts[-1][0] - pts[0][0] < 0.3:
            return self._close_ball_side(pts)
        k = max(2, len(pts) // 4)
        r = float(np.median([p[4] for p in pts[-k:]]) / np.median([p[4] for p in pts[:k]]))
        if r < self.cfg.serve_shrink:
            return "near"
        if r > self.cfg.serve_grow:
            return "far"
        return None

    def _close_ball_side(self, pts):
        """Too short a flight to see its size change (often just the near
        server's toss, the serve itself read as the "receive"): a ball far
        bigger than one at the net is right by the camera, at the near end."""
        if len(pts) < 3 or not self.size_at_net:
            return None
        q = float(np.median([p[4] for p in pts])) / (self.size_at_net * self._size_scale())
        return "near" if q >= self.cfg.serve_close_ball else None

    def _check_serve_side(self, receive_side: int):
        """Settle who served, once the serve flight is over: from the start of
        the serve (court fit or early size), the size change over the whole
        flight, and the receive (the first touch is on the other side). The
        score uses this verdict; it asks the viewer only when the readings
        disagree or there are none."""
        check, self.serve_check = self.serve_check, None
        if check is None:
            return
        whole = check.get("whole") or self._whole_serve_side(check["t"])
        receive = ("far" if receive_side == 1 else "near") if receive_side else None
        if check.get("court") and check["side"]:
            side, why = check["side"], "court fit"
        else:
            votes = [v for v in (check["side"], whole, receive, self._pose_side(check["t"])) if v]
            if not votes:
                side, why = None, "no reading"
            elif len(set(votes)) == 1:
                side, why = votes[0], "readings agree" if len(votes) > 1 else "one reading"
            else:
                top = max(set(votes), key=votes.count)
                if votes.count(top) * 2 > len(votes):
                    side, why = top, "most readings agree"
                else:
                    side, why = None, "readings disagree"
        self.side_events.append({"type": "serve_side", "t": check["t"], "side": side, "confidence": why,
                                 "readings": [check["side"], whole, receive]})

    def _gate(self, events: list[dict]) -> list[dict]:
        """Hold back events of segments tracked while the ball is dead."""
        out = []
        if self.side_events:
            out.extend(self.side_events)
            self.side_events.clear()
        for ev in events:
            sid = ev.get("seg")
            if sid is not None and sid in self.hidden:
                self.held.setdefault(sid, []).append(ev)
            elif sid is not None and sid in self.unproven:
                self.held_unproven.setdefault(sid, []).append(ev)
            else:
                out.append(ev)
        if self.unproven:
            self._settle_unproven(out)
        cur = self.current
        if not self.in_play and cur is not None and cur.id in self.hidden and self._serve_like(cur.flight_start_t):
            self._start_rally(cur.flight_start_t, out)
        elif not self.in_play and self.hidden and (resumed := self._resumes()):
            self._resume_rally(resumed, out)
        elif not self.in_play and cur is not None and cur.id in self.hidden:
            chain = self._rally_like()
            if chain:
                self._start_rally(chain[0], out, chain)
        return out

    def _rally_like(self):
        """The serve was missed, but is a rally going on anyway?

        Several flights in a row joined by touches, most of them up above the
        net tape (in the picture), the latest one long enough to see it fall
        with gravity. Returns the flights (start times) of that run, or None.
        """
        cfg = self.cfg
        groups: dict[float, list] = {}
        for sid in self.hidden:
            seg = self.segments.get(sid)
            if seg is not None:
                groups.setdefault(seg.flight_start_t, []).extend(p for p in seg.points if len(p) > 4)
        if len(groups) < cfg.rally_like_flights:
            return None
        flights = sorted(groups)
        info = {}
        for f in flights:
            pts = sorted(groups[f], key=lambda p: p[0])
            if not pts:
                return None
            above = any(p[2] < self._tape_y(p[1]) for p in pts) if self.end_net is not None else True
            info[f] = (pts[0][0], pts[-1][0], above, pts)
        # The run of flights ending with the current one, each starting soon after the last.
        run = [flights[-1]]
        for f in reversed(flights[:-1]):
            if info[run[0]][0] - info[f][1] > cfg.rally_like_gap:
                break
            run.insert(0, f)
        if len(run) < cfg.rally_like_flights or sum(info[f][2] for f in run) < cfg.rally_like_flights - 1:
            return None
        # A server's toss (or a bounce or two before it) goes up and comes back
        # down in about the same spot: not part of the rally.
        while len(run) > 2:
            pts = info[run[0]][3]
            if math.dist(pts[0][1:3], pts[-1][1:3]) >= 0.08:
                break
            run.pop(0)
        # Mostly up in the air (or over the net at least once): players knocking
        # a ball about low down between points look like a rally otherwise.
        if self.end_net is not None:
            fs = set(run)
            crossed = any(s.end_reason == "net" for sid, s in self.segments.items()
                          if sid in self.hidden and s.flight_start_t in fs)
            pts = [p for f in run for p in info[f][3]]
            high = sum(p[2] < self._tape_y(p[1]) for p in pts) / max(1, len(pts))
            if not crossed and high < cfg.rally_like_high:
                return None
        # At least one of them seen long enough to fall like a ball in the air.
        for f in run:
            pts = info[f][3]
            if len(pts) >= 8 and pts[-1][0] - pts[0][0] >= cfg.prove_after and info[f][2]:
                fall = self._fall(pts)
                if fall is not None and fall[0] >= 0.5 * fall[1]:
                    return run
        return None

    def _end_rally(self, t, why, events):
        self.in_play = False
        self.ended = {"t": t, "why": why, "seen": self.last_seen_t, "prev": self.prev_label, "side_count": self.side_count,
                      "team_side": self.team_side, "ball_side": self.ball_side}
        events.append({"type": "rally_end", "t": t, "why": why})

    def _resumes(self):
        """Was the point called over too soon? Only when the ball was lost (not
        seen landing or lying dead), and soon after a flight on one side of the
        net (a pass or set; one over the net may be the next serve) was a ball
        in the air: up above the net (in the picture), falling with gravity.
        Returns the flights from that one on, or None."""
        cfg = self.cfg
        end = self.ended
        if end is None or end["why"] != "lost" or end["seen"] is None:
            return None
        cur = self.current.flight_start_t if self.current is not None else None
        groups: dict[float, list] = {}
        for sid in self.hidden:
            seg = self.segments.get(sid)
            if seg is not None:
                groups.setdefault(seg.flight_start_t, []).append(seg)
        for flight in sorted(groups):
            if flight < end["t"] or flight - end["seen"] > cfg.resume_window:
                continue
            segs = groups[flight]
            pts = sorted((p for sg in segs for p in sg.points if len(p) > 4), key=lambda p: p[0])
            # A flight still going, or one over the net, may be the next serve,
            # unless it started near the net (a serve starts behind an end line).
            if (flight == cur or any(sg.end_reason == "net" for sg in segs)) and not self._starts_near_net(pts):
                continue
            if len(pts) < 8 or pts[-1][0] - pts[0][0] < cfg.prove_after:
                continue
            if self.end_net is not None and not any(p[2] < self._tape_y(p[1]) for p in pts):
                continue
            fall = self._fall(pts)
            if fall is not None and 0.5 * fall[1] <= fall[0] <= 2.5 * fall[1]:
                return [f for f in sorted(groups) if f >= flight]
        return None

    def _starts_near_net(self, pts) -> bool:
        """End-line view: did this flight start within a few metres of the net
        (by the ball's size in the picture)?"""
        if self.end_net is None or not self.size_at_net:
            return False
        first = [p for p in pts if p[4] > 0 and p[0] - pts[0][0] <= 0.2][:6]
        if len(first) < 3:
            return False
        q = self.size_at_net * self._size_scale() / float(np.median([p[4] for p in first]))
        return abs(q - 1) * self._camera_net_distance() < 5.0

    def _resume_rally(self, flights: list, out: list[dict]):
        """Carry on with the point: show these flights as its next touches."""
        end = self.ended
        self.in_play = True
        self.ended = None
        self.prev_label = end["prev"]
        self.side_count = end["side_count"]
        self.team_side, self.ball_side = end["team_side"], end["ball_side"]
        labels = {}
        for f in flights:
            self.prev_label = labels[f] = self._rally_order()
        self.last_touch_t = flights[-1]
        out.append({"type": "rally_resume", "t": flights[0], "end": end["t"]})
        for sid in sorted(self.hidden):
            seg = self.segments.get(sid)
            if seg is None or seg.flight_start_t not in labels:
                self.segments.pop(sid, None)
                continue
            seg.label = labels[seg.flight_start_t]
            seg.rally = self.rally
            for ev in self.held.get(sid, []):
                if ev["type"] == "label":
                    continue
                if ev["type"] == "segment_start":
                    ev = {**ev, "label": seg.label, "rally": self.rally}
                out.append(ev)
        self.hidden.clear()
        self.held.clear()

    def _court_serve_check(self, flight: float, pts) -> bool | None:
        """With the court marked, the 3D fit says where a flight started and
        where it went. A serve starts near an end line at hitting height and
        flies toward the net; a ball thrown back to the server from the court
        doesn't. None when there is no court or the fit isn't sure."""
        cam = self.court_cam
        if cam is None or len(pts) < 12:
            return None
        key = (flight, len(pts))
        cache = self._serve_fit_cache
        if cache.get("key") == key:
            return cache["ok"]
        fit = court.fit_flight(cam, pts, flight, size_scale=self._court_size_scale())
        ok = None
        if court.trusted(fit, cam):
            x, y, z = fit.p0
            vz = fit.v0[2]
            ok = bool(abs(z) >= 6.0 and 0.8 <= y <= 4.5 and z * vz < 0 and abs(vz) >= 6.0)
        self._serve_fit_cache = {"key": key, "ok": ok}
        return ok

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
        min_speed = cfg.end_serve_min_speed if self.end_net is not None else cfg.serve_min_speed
        if path / dur < min_speed:
            return False
        court_says = self._court_serve_check(flight, pts)
        if court_says is not None:
            return court_says
        crossed = any(s.end_reason == "net" for s in segs)
        if self.net is not None:
            return crossed
        if self.end_net is not None and not any(p[2] < self._tape_y(p[1]) for p in pts):
            return False  # a serve goes over the net, so somewhere it is above the tape in the picture
        if crossed:
            return True
        # Crossing not seen: a long trip across the picture...
        if math.dist(pts[0][1:3], pts[-1][1:3]) < cfg.serve_min_travel:
            return False
        sized = sum(1 for p in pts if len(p) > 4 and p[4] > 0)
        if self.end_net is None or not self.size_at_net or sized < 0.7 * len(pts):
            return True
        # ...that falls with gravity (not a ball carried past the camera).
        if dur < cfg.prove_after:
            return False
        fall = self._fall(pts)
        return fall is not None and fall[0] >= 0.5 * fall[1]

    def _start_rally(self, flight: float, out: list[dict], chain=None):
        """A serve: show its flight from the start and drop everything else held.

        chain: a run of flights of a rally whose serve was missed; all of them are
        shown, labelled in the usual order from a serve.
        """
        points = sorted({p[0]: p for seg in self.segments.values()
                         if seg.flight_start_t == flight for p in seg.points}.values())
        side, confidence = self._serve_origin(flight, points) if not chain else (None, "missed serve")
        out.append({"type": "serve_start", "t": flight, "side": side, "confidence": confidence})
        if self.serve_check is not None:
            self._check_serve_side(0)  # the last serve's receive wasn't seen: settle it now
        self.serve_check = None if chain else {"t": flight, "side": side, "court": confidence == "clear calibrated flight"}
        self.in_play = True
        self.ended = None
        self.rally += 1
        self.prev_label = "serve"
        self.side_count = 0
        self.team_side = self.ball_side = 0
        self.last_touch_t = flight
        labels = {flight: "serve"}
        for f in (chain or [flight])[1:]:
            self.prev_label = self._rally_order()
            labels[f] = self.prev_label
        if chain:
            # Carry on counting touches on this side.
            self.side_count = {"receive": 1, "dig": 1, "set": 2, "attack": 3}.get(self.prev_label, 0)
            self.last_touch_t = chain[-1]
        for sid in sorted(self.hidden):
            seg = self.segments.get(sid)
            held = self.held.get(sid, [])
            if seg is None or seg.flight_start_t not in labels:
                self.segments.pop(sid, None)  # dead-ball motion: forget it
                continue
            label = labels[seg.flight_start_t]
            seg.label = label
            seg.rally = self.rally
            for ev in held:
                if ev["type"] == "label":
                    continue
                if ev["type"] == "segment_start":
                    ev = {**ev, "label": label, "rally": self.rally}
                out.append(ev)
        self.hidden.clear()
        self.held.clear()

    def _serve_origin(self, flight, points):
        """Estimate the side at the first sighting from the end-line depth fit."""
        # With the court marked the 3D fit knows which end the serve came from:
        # trust it first (the size-based depth below is unsure on 1 serve in 3).
        side = self._court_serve_origin(flight, points)
        if side:
            return side, "clear calibrated flight"
        line = self._q_line(points, flight, max_age=0.24)
        margin = max(0.18, self.cfg.end_touch_margin)

        # Require the origin to be well away from the net and moving toward it.
        # A close-up toss or a first sighting at the net cannot identify a server.
        def clear_side(fit):
            if fit is not None:
                q, slope, se = fit
                if q > 0 and abs(q - 1) >= margin + 2 * se and (1 - q) * slope > 0:
                    return "near" if q < 1 else "far"
            return None

        side = clear_side(line)
        if side:
            return side, "clear depth"

        # A longer window steadies a noisy size fit. The early sizes still
        # have to place the ball on the same side before we credit the serve.
        early_side = None
        if line is not None:
            early = [p[4] for p in points if len(p) > 4 and p[4] > 0 and
                     abs(p[0] - flight) <= 0.24]
            depth = self.size_at_net * self._size_scale() / float(np.median(early))
            if abs(depth - 1) >= margin:
                early_side = "near" if depth < 1 else "far"
            extended = clear_side(self._q_line(points, flight, max_age=0.40))
            if extended and extended == early_side:
                return extended, "clear depth with longer flight"

        side = self._court_serve_origin(flight, points)
        if side and (early_side is None or side == early_side):
            return side, "clear calibrated flight"
        return None, "ambiguous depth" if line is not None else "insufficient depth"

    def _court_serve_origin(self, flight, points):
        cam = self.court_cam
        if cam is None or len(points) < 12 or points[-1][0] - flight < 0.35:
            return None
        if points[0][0] - flight > 0.05 or any(b[0] - a[0] > 0.16 for a, b in zip(points, points[1:])):
            return None
        fit = court.fit_flight(cam, points, flight, size_scale=self._court_size_scale())
        if not court.trusted(fit, cam) or fit.rms_px > 2.5:
            return None
        _, y, z = fit.p0
        # A good throw fit near the net may be a first sighting after the serve.
        # Credit only a start toward an end line, flying toward the net.
        if abs(z) >= 7 and 1 <= y <= 4.5 and z * fit.v0[2] < -3 * abs(z):
            return "near" if z < 0 else "far"
        return None

    def _update_track(self, t, pts, events):
        cfg = self.cfg
        seg = self.current
        fp = self.fpts
        history = fp + self.pending
        last = history[-1]
        dt_last = t - last[0]
        reach = min(cfg.max_speed * dt_last + 0.02, cfg.max_jump)

        best = None
        best_d = 1e9
        if pts:
            preds = []
            if len(fp) >= 2:
                preds.append(self._predict(fp, t))
            else:
                preds.append((last[1], last[2]))
            if self.pending:
                # Also predict along the new direction after a possible touch.
                preds.append(self._predict(fp[-1:] + self.pending, t))
            for p in pts:
                if math.hypot(p[1] - last[1], p[2] - last[2]) > reach:
                    continue
                d = min(math.hypot(p[1] - px, p[2] - py) for px, py in preds)
                if d < best_d:
                    best, best_d = p, d
        if best is None:
            return False

        if self.net is not None:
            crosses = self._net_side(last[1], last[2]) != self._net_side(best[1], best[2])
        else:
            crosses = self.end_net is not None and self._end_crosses(seg, best)

        if len(fp) < cfg.min_points_for_touch:
            if crosses:
                self._on_net_cross(t, best, events)
                return True
            for p in self.pending:
                self._add_point(seg, p, events)
            self.pending = []
            self._add_point(seg, best, events)
            self.coast = []
            return True

        px, py = self._predict(fp, t)
        dev = math.hypot(best[1] - px, best[2] - py)
        tol = cfg.deviation + cfg.deviation_speed_factor * self._speed(fp)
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
        if len(self.pending) >= 3 and self._speed(self.pending) >= cfg.end_confirm_min_speed:
            self.last_seen_t = t  # a smooth, moving new path: the ball is still around
            if len(self.pending) >= cfg.confirm_points and t - fp[-1][0] > cfg.lost_after:
                # ...but not this ball: it was lost long ago and the new path
                # doesn't lead back to it. Start a new flight from the new path.
                end_t = max(fp[-1][0], self.coast[-1][0]) if self.coast else fp[-1][0]
                self.coast = []
                self._end_segment(seg, end_t, "lost", events)
                tent = _Tentative(self.pending[0])
                tent.points = list(self.pending)
                self._confirm(tent, events)
                return True
        if len(self.pending) >= cfg.touch_confirm:
            # A real touch sends the ball further and further from the old
            # flight; noise and fit wobble do not.
            devs = []
            for q in self.pending:
                qx, qy = self._predict(fp, q[0])
                devs.append(math.hypot(q[1] - qx, q[2] - qy))
            if devs[-1] > 2 * tol and devs[-1] > devs[0] * 1.3 and self._same_flight(fp, self.pending):
                # The prediction was off (after a gap), but old and new sightings
                # fit one path as well as the old ones alone: no touch.
                for q in self.pending:
                    self._add_point(seg, q, events)
                self.pending = []
                self.coast = []
            elif devs[-1] > 2 * tol and devs[-1] > devs[0] * 1.3:
                # The new path must start from the old one (traced backwards it
                # meets the ball's path); otherwise these are false sightings.
                _, miss = self._touch_contact()
                # The longer the ball was unseen around the touch, the less exactly
                # we know where it happened, so allow more slack.
                unseen = self.pending[0][0] - fp[-1][0]
                # ...and at least one of them a fairly sure sighting: a few faint
                # ones (a shoe, a light) don't make a touch.
                sure = max(p[3] for p in self.pending) >= cfg.touch_min_score * cfg.start_score
                # ...and moving: a touched ball flies off; something standing still
                # (a ball held on the far side) only drifts away from the old path.
                moving = math.dist(self.pending[0][1:3], self.pending[-1][1:3]) >= (
                    cfg.end_confirm_min_speed * (self.pending[-1][0] - self.pending[0][0]))
                if miss <= cfg.touch_join + 0.3 * unseen and sure and moving:
                    self._on_touch(events)
                else:
                    self.pending.pop(0)
            elif len(self.pending) >= 3 * cfg.touch_confirm:
                if max(devs) <= 3 * tol:
                    # Never really diverged: same flight after all.
                    for q in self.pending:
                        self._add_point(seg, q, events)
                    self.coast = []
                # (Otherwise these were sightings of something else: drop them.)
                self.pending = []
        return True

    def _coast_step(self, t, events):
        """Ball not seen this frame: keep it on its gravity path for a while."""
        cfg = self.cfg
        seg = self.current
        fp = self.fpts
        if self.pending or len(fp) < cfg.min_points_for_touch:
            return
        if t - fp[-1][0] > cfg.coast_max:
            return
        x, y = self._predict(fp, t)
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

    def _path_rms(self, pts, picture=False):
        """How far the points sit from one thrown-ball path (rms, picture units).

        picture: fit curves in the picture itself (good over short stretches,
        whatever the perspective) instead of in real space from ball sizes.
        """
        if len(pts) < 8:
            return None
        ts = np.array([p[0] for p in pts]) - pts[-1][0]
        xs = np.array([p[1] for p in pts])
        ys = np.array([p[2] for p in pts])
        sized = [p for p in pts if len(p) > 4 and p[4] > 0]
        if not picture and self.end_net is not None and len(sized) >= 0.7 * len(pts):
            # In real space (distance from size): straight across, gravity down.
            cx = self.cfg.aspect / 2
            tw = np.array([p[0] for p in sized]) - pts[-1][0]
            w = np.polyval(np.polyfit(tw, 1.0 / np.array([p[4] for p in sized]), 1), ts)
            if np.any(w <= 0):
                return None
            xh = np.polyval(np.polyfit(ts, (xs - cx) * w, 1), ts) / w + cx
            yh = np.polyval(np.polyfit(ts, (ys - 0.5) * w, 2), ts) / w + 0.5
        else:
            xh = np.polyval(np.polyfit(ts, xs, 2), ts)
            yh = np.polyval(np.polyfit(ts, ys, 2), ts)
        return float(np.sqrt(np.mean((xs - xh) ** 2 + (ys - yh) ** 2)))

    def _same_flight(self, fp, pending) -> bool:
        """Do the new sightings continue the old flight (just badly predicted)?

        True if old and new sightings together fit one path about as well as
        the old ones alone, or (with only a few old ones) as well as flights
        usually fit.
        """
        cfg = self.cfg
        old = [p for p in fp if pending[0][0] - p[0] <= cfg.same_flight_window]
        both_pts = old + list(pending)
        for picture in (False, True):
            if picture and self.end_net is None:
                break  # side view: the picture fit is the only one
            both = self._path_rms(both_pts, picture)
            if both is None or both > cfg.same_flight_rms:
                continue
            if picture and not self._same_depth_trend(old, pending):
                continue  # e.g. a block: the picture path goes on, but the ball comes back
            ratio = cfg.same_flight_ratio_picture if picture else cfg.same_flight_ratio
            before = self._path_rms(old, picture)
            if before is not None:
                if both <= ratio * max(before, 1e-4):
                    return True
            elif both <= ratio * self._fit_noise():
                return True
        return False

    def _same_depth_trend(self, old, pending) -> bool:
        """Does the ball keep moving towards or away from the camera as before?
        (From its size; True if sizes are missing.)"""
        def rel_rms(pts):
            sz = [p for p in pts if len(p) > 4 and p[4] > 0]
            if len(sz) < 5:
                return None
            ts = np.array([p[0] for p in sz]) - sz[-1][0]
            w = 1.0 / np.array([p[4] for p in sz])
            res = w - np.polyval(np.polyfit(ts, w, 1), ts)
            return float(np.sqrt(np.mean(res**2)) / np.mean(w))
        a, b = rel_rms(old), rel_rms(list(old) + list(pending))
        if a is None or b is None:
            return True
        return b <= 1.5 * a + 0.01

    def _fit_noise(self) -> float:
        """Typical rms of sightings around a fitted flight (learned)."""
        if len(self.rms_samples) >= 3:
            return float(np.median(self.rms_samples))
        return 0.004

    def _touch_contact(self):
        """Where the new path (pending points traced backwards) meets the old one.

        Without a gap that is the last seen point. If the ball was hidden, the
        touch happened somewhere along the predicted (coasting) path.
        """
        options = self.fpts[-1:] + self.coast
        best, best_d = options[0], 1e9
        for c in options:
            d = math.dist(c[1:3], self._predict(self.pending, c[0]))
            if d < best_d:
                best, best_d = c, d
        return best, best_d

    def _on_touch(self, events):
        seg = self.current
        contact = self.fpts[-1]
        drawn = None  # where the overlay starts the new line, if not at the contact
        join = False
        if self.coast:
            contact, _ = self._touch_contact()
            events.append({"type": "trim", "seg": seg.id, "t": contact[0]})
            self.coast = []
            # The ball was hidden at the touch, so the contact is a guess along
            # the old path. If that guess dips away from the straight way between
            # the last sighting and the first new one (down through the player
            # and back up), the lines meet at the last sighting instead.
            if self._detour(self.fpts[-1], contact, self.pending[0]) > self.cfg.touch_draw_detour:
                drawn = self.fpts[-1]
            else:
                join = True  # the old line runs on to the contact
        t_contact = contact[0]
        self._end_segment(seg, t_contact, "touch", events, join=join)
        label = self._label_for_touch(t_contact, contact[1], contact[2], self.fpts, self.pending)
        self.prev_label = label
        self.last_touch_t = t_contact
        self.crossed_since_touch = False
        new_points = [contact] + self.pending
        self.pending = []
        new = self._start_segment(t_contact, label, new_points, t_contact, events)
        if drawn is not None:
            x, y = self._out(drawn[1], drawn[2])
            for ev in events:
                if ev["type"] == "point" and ev["seg"] == new.id and ev["t"] == t_contact:
                    ev["x"], ev["y"] = round(x, 5), round(y, 5)
                    break
        if self.net is not None:
            for a, b in zip(new_points, new_points[1:]):
                if self._net_side(a[1], a[2]) != self._net_side(b[1], b[2]):
                    self.last_cross_t = b[0]
                    self.crossed_since_touch = True
                    events.append({"type": "net_cross", "t": b[0]})
                    break

    @staticmethod
    def _detour(a, c, b) -> float:
        """How far point c lies off the straight line from sighting a to b."""
        ax, ay, bx, by = a[1], a[2], b[1], b[2]
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-9:
            return math.hypot(c[1] - ax, c[2] - ay)
        return abs((bx - ax) * (ay - c[2]) - (ax - c[1]) * (by - ay)) / length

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
        self.ball_side = -self.ball_side
        # A second or first touch that goes over is really an attack (dump) or an overpass.
        if self._has_net() and seg.label in ("set",):
            self._relabel(seg, "attack", events)
        elif self._has_net() and seg.label in ("receive", "dig"):
            self._relabel(seg, "free", events)
        self._end_segment(seg, t, "net", events)
        # Continue the same flight in a new segment so the first half can fade.
        self._start_segment(t, seg.label, [p], seg.flight_start_t, events, part=seg.part)
        events.append({"type": "net_cross", "t": t})

    def _ball_gone(self, t) -> bool:
        """Has the ball been gone long enough to call the point over?"""
        cfg = self.cfg
        gone = t - self.last_seen_t
        if gone <= cfg.rally_gap:
            return False
        air = self.air_seen_t
        if air is None or air <= self.last_seen_t or gone > cfg.rally_gap + cfg.air_extend_max:
            return True
        return t - air > cfg.air_gap

    def _note_air(self, t):
        """Between tracked flights: is something like the ball flying up high?"""
        cfg = self.cfg
        for tent in self.tentatives:
            pts = tent.points
            if len(pts) < 3 or pts[-1][0] != t or pts[-1][0] - pts[0][0] <= 0:
                continue
            if max(p[3] for p in pts) < cfg.start_score:
                continue
            if math.dist(pts[0][1:3], pts[-1][1:3]) / (pts[-1][0] - pts[0][0]) < cfg.air_min_speed:
                continue
            if self.end_net is not None:
                high = all(p[2] < self._tape_y(p[1]) for p in pts[-3:])
            else:
                high = all(p[2] < cfg.top_margin * 2 for p in pts[-3:])
            if high:
                self.air_seen_t = t
                return

    def _update_tentatives(self, t, pts, events):
        self._associate(t, pts)
        if self.in_play and self.last_seen_t is not None and t - self.last_seen_t > 0.3:
            self._note_air(t)
        for tent in self.tentatives:
            if self._ready(tent):
                self._confirm(tent, events)
                break

    def _associate(self, t, pts):
        """Extend each unconfirmed run of sightings with this frame's nearest one."""
        cfg = self.cfg
        used = set()
        for tent in self.tentatives:
            last = tent.points[-1]
            reach = min(cfg.max_speed * (t - last[0]) + 0.02, cfg.max_jump)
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
        self.tentatives = [tt for tt in self.tentatives if tt.misses <= 2 or t - tt.points[-1][0] <= cfg.tentative_gap]
        for i, p in enumerate(pts):
            if i not in used:
                self.tentatives.append(_Tentative(p))
        # Keep the list bounded.
        self.tentatives = self.tentatives[-40:]

    def _ready(self, tent) -> bool:
        """Do these sightings make a ball flight worth starting a tracer for?"""
        cfg = self.cfg
        min_speed = cfg.end_confirm_min_speed if self.end_net is not None else cfg.confirm_min_speed
        # Only the recent stretch counts (the picture path of a ball flying
        # towards or away from the camera bends with perspective).
        while len(tent.points) > cfg.confirm_points and tent.points[-1][0] - tent.points[0][0] > cfg.confirm_window:
            tent.old.append(tent.points.pop(0))
        if len(tent.points) < cfg.confirm_points:
            return False
        a, b = tent.points[0], tent.points[-1]
        travel = math.hypot(b[1] - a[1], b[2] - a[2])
        if travel < cfg.confirm_min_travel:
            return False
        if b[0] > a[0] and travel / (b[0] - a[0]) < min_speed:
            return False
        scores = [p[3] for p in tent.points]
        if max(scores) < cfg.start_score or sum(scores) / len(scores) < 0.5 * cfg.start_score:
            return False
        if not self._ballistic(tent.points, cfg.confirm_residual):
            tent.old.append(tent.points.pop(0))  # drop the oldest point and keep trying
            return False
        return True

    def _weak_track(self) -> bool:
        """Is the tracer following something that may not be the ball: picked up
        mid-point and not yet seen falling, or barely moving?"""
        seg = self.current
        if seg is None:
            return False
        if seg.id in self.unproven:
            return True
        hist = self.fpts + self.pending
        recent = [p for p in hist if hist[-1][0] - p[0] <= 0.3]
        if len(recent) < 4 or recent[-1][0] - recent[0][0] < 0.15:
            return False
        a, b = recent[0], recent[-1]
        return math.dist(a[1:3], b[1:3]) / (b[0] - a[0]) < self.cfg.end_confirm_min_speed

    def _rival_check(self, t, pts, events) -> bool:
        """While the tracer is on something doubtful, watch the other sightings:
        if they make a clear, fast ball flight, that is the ball. Switch to it."""
        hist = self.fpts + self.pending
        last = hist[-1]
        others = [p for p in pts if math.dist(p[1:3], last[1:3]) > 0.06]
        saved = self.tentatives
        self.tentatives = self.rivals
        self._associate(t, others)
        self.rivals = self.tentatives
        self.tentatives = saved
        cur_speed = self._speed(hist)
        for tent in self.rivals:
            if not self._ready(tent) or self._speed(tent.points) < 2 * cur_speed:
                continue
            seg = self.current
            self.pending = []
            self.coast = []
            self._end_segment(seg, self.fpts[-1][0], "lost", events)
            self.current = None
            self.rivals = []
            if seg.id in self.unproven:
                # Never shown, and not the ball after all: forget it.
                for sid in [s for s in self.unproven if self.segments[s].flight_start_t == seg.flight_start_t]:
                    self.unproven.discard(sid)
                    self.held_unproven.pop(sid, None)
                    self.dropped.add(sid)
            self._confirm(tent, events)
            return True
        return False

    def _backfill(self, tent):
        """The flight was confirmed late (missed frames): take back the earlier
        sightings that lie on its path, so its start is drawn too."""
        cfg = self.cfg
        pts = list(tent.points)
        speed = self._speed(pts)
        for p in reversed(tent.old[-40:]):
            if pts[0][0] - p[0] > 0.25 or pts[0][0] <= p[0]:
                break
            px, py = self._predict(pts[: cfg.confirm_points * 2], p[0])
            if math.hypot(p[1] - px, p[2] - py) > cfg.deviation + cfg.deviation_speed_factor * speed:
                break
            pts.insert(0, p)
        tent.points = pts
        tent.old = []

    def _confirm(self, tent, events):
        self._backfill(tent)
        t0 = tent.points[0][0]
        # (A ball lost for a moment mid-rally used to put a "?" on the score
        # here. A gap shorter than rally_gap can't hide a whole point, and on
        # the 19 test clips none of those 25 "?"s marked a missed point.)
        if not self.in_play:
            # Dead ball: track it quietly; it is only shown if it turns out to be a serve.
            label = "serve"
            self.crossed_since_touch = False
        elif self.last_seen_t is None or self._ball_gone(t0):
            events.append({"type": "score_gap", "t": t0, "why": "rally began without a confirmed serve"})
            self.rally += 1
            self.crossed_since_touch = False
            label = self._label_for_new_rally()
        else:
            p = tent.points[0]
            label = self._label_for_touch(t0, p[1], p[2], (), tent.points)
            self.crossed_since_touch = False
        self.prev_label = label
        self.last_touch_t = t0
        self.tentatives = []
        self.pending = []
        self.coast = []
        self.last_seen_t = tent.points[-1][0]
        seg = self._start_segment(t0, label, tent.points, t0, events)
        if self.in_play:
            self.unproven.add(seg.id)  # shown once it falls like a ball in the air

    # ----------------------------------------------------------------- stats
    def flights(self) -> list[dict]:
        """Completed touch-to-touch flights with air time, for stats."""
        out = []
        seen = set()
        for seg in sorted(self.segments.values(), key=lambda s: s.id):
            if seg.id in self.hidden or seg.id in self.dropped:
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
