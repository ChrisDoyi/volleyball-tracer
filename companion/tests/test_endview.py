"""Camera behind an end line: sides of the net come from the ball's size."""

import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

from synthetic import (  # noqa: E402
    BALL_M, END_FOCAL, END_RALLY, LOW_CAM, LOW_RALLY, LOW_START, end_net, end_schedule, project,
)
from test_tracker import flight_labels  # noqa: E402
from vbtracer.tracker import Candidate, Tracker, TrackerConfig  # noqa: E402

EXPECTED = [r[0] for r in END_RALLY]


def run_end(fps=60.0, sizes=True, size_noise=0.0, bias=1.0, noise=0.0015, seed=1, n_rallies=2, low=False,
            shift=0.0, extra=None, hide=None, court_marked=False, rally=None):
    """shift: move the picture up (camera tilted down), so high balls leave the top.
    extra: function(fps) -> more (t, x, y, size) sightings (e.g. a ball carried around)."""
    rng = np.random.default_rng(seed)
    view = dict(cam=LOW_CAM, rally=LOW_RALLY, start=LOW_START) if low else {}
    if rally:
        view["rally"] = rally
    samples, touches, total = end_schedule(n_rallies, fps, **view)
    if extra:
        samples = samples + extra(fps)
    samples = [(t, x, y - shift, sz) for t, x, y, sz in samples if 0 <= y - shift <= 1]
    if hide:
        samples = [s for s in samples if not hide[0] <= s[0] < hide[1]]
    by_frame = {int(round(t * fps)): (x, y, s) for t, x, y, s in samples}
    (a, b) = end_net(view.get("cam"))
    net = ((a[0], a[1] - shift), (b[0], b[1] - shift))
    tr = Tracker(TrackerConfig(aspect=16 / 9, start_score=0.25), net=net)
    if court_marked:
        from vbtracer import court

        cam = view.get("cam")
        corners = [project(X, 0.0, Z + 9, cam)[:2] for X, Z in court.FAR_HALF]
        corners = [(x, y - shift) for x, y in corners]
        tr.set_court(court.calibrate(corners, 16 / 9, net=net))
    events = []
    for f in range(int(total * fps)):
        t = f / fps
        cands = []
        if f in by_frame:
            x, y, s = by_frame[f]
            size = s * bias * (1 + rng.normal(0, size_noise)) if sizes else 0.0
            cands.append(Candidate(x + rng.normal(0, noise), y + rng.normal(0, noise), 0.8, size=size))
        events += tr.update(t, cands)
    return tr, events


def test_net_width_gives_ball_size_at_net():
    tr = Tracker(TrackerConfig(aspect=16 / 9), net=end_net())
    assert tr.net is None and tr.end_net is not None
    _, _, depth = project(0.0, 2.43, 9.0)
    assert tr.size_at_net == pytest.approx(END_FOCAL * BALL_M / depth, rel=0.03)


def test_end_view_labels_blocks_and_crossings():
    _, events = run_end(size_noise=0.07)
    assert flight_labels(events) == EXPECTED * 2
    # Serve, attack, ball blocked back over, final attack: four crossings a rally.
    assert len([e for e in events if e["type"] == "net_cross"]) == 8
    assert any(e["type"] == "rally_end" for e in events)


def touch_accuracy(events, fps, n_rallies=2, low=False):
    """Share of true touches found (within 0.15 s) with the right label."""
    view = dict(cam=LOW_CAM, rally=LOW_RALLY, start=LOW_START) if low else {}
    _, touches, _ = end_schedule(n_rallies, fps, **view)
    flights = {}
    for e in events:
        if e["type"] == "segment_start" and abs(e["t"] - e["flight"]) < 2e-3:
            flights[e["seg"]] = [e["t"], e["label"]]
        if e["type"] == "label" and e["seg"] in flights:
            flights[e["seg"]][1] = e["label"]
    hit = 0
    for t, label in touches:
        near = [f for f in flights.values() if abs(f[0] - t) <= 0.15]
        hit += bool(near) and near[0][1] == label
    return hit / len(touches)


@pytest.mark.parametrize("bias", [0.9, 1.0, 1.1])
def test_end_view_survives_noisy_and_biased_sizes_at_30fps(bias):
    # Detector boxes 10% too small or too big, 10% noise per frame.
    acc = [touch_accuracy(run_end(fps=30.0, size_noise=0.1, bias=bias, seed=s)[1], 30.0) for s in range(1, 5)]
    assert np.mean(acc) >= 0.85


def test_end_view_without_sizes_uses_rally_order():
    _, events = run_end(sizes=False, n_rallies=1)
    labels = flight_labels(events)
    assert labels[:4] == ["serve", "receive", "set", "attack"]
    assert not [e for e in events if e["type"] == "net_cross"]
    # Sizes are what make blocks and per-side counts work.
    assert touch_accuracy(events, 60.0, n_rallies=1) < 0.85


def test_serve_away_from_a_low_camera_stays_one_flight():
    # Tripod at head height, serve from the near side: in the picture the path
    # bends with perspective, which used to look like extra touches.
    _, events = run_end(low=True, size_noise=0.08, seed=2)
    assert touch_accuracy(events, 60.0, low=True) >= 0.9
    first_rally = [e for e in events if e["type"] == "segment_start" and e["t"] < 1.7]
    assert {e["label"] for e in first_rally} == {"serve"}


@pytest.mark.parametrize("bias", [0.85, 1.15])
def test_box_size_bias_is_learned_from_gravity(bias):
    tr, _ = run_end(size_noise=0.1, bias=bias)
    assert tr._size_scale() == pytest.approx(bias, rel=0.05)


@pytest.mark.parametrize("fps", [30.0, 60.0])
def test_ball_leaving_the_top_comes_back_as_the_same_flight(fps):
    # Tilt the camera so high sets and digs fly out of the top and come back.
    _, events = run_end(fps=fps, size_noise=0.07, shift=0.28)
    outs = [i for i, e in enumerate(events) if e["type"] == "segment_end" and e["reason"] == "out"]
    assert len(outs) >= 5
    # Coming back is not a touch...
    assert touch_accuracy(events, fps) >= 0.85
    # ...and it's drawn as a new piece of the same flight (no line across the gap).
    for i in outs:
        back = next(e for e in events[i:] if e["type"] == "segment_start")
        assert back["part"] == round(back["t"], 4)
        assert back["flight"] < back["t"] - 0.3


def _carried(t0, dur):
    """Between the points, someone walks the ball back past the camera (no gravity)."""
    def make(fps):
        out = []
        for k in range(int(dur * fps)):
            tt = k / fps
            X, Y, Z = 3.0 - 1.4 * tt, 1.0, 6.0 - 1.0 * tt
            x, y, depth = project(X, Y, Z)
            out.append((t0 + tt, x, y, END_FOCAL * BALL_M / depth))
        return out
    return make


# The first point ends about 10.5 s (shown as over about 12.4 s); the next serve is at 13.4 s.
@pytest.mark.parametrize("t0,dur", [(11.0, 2.0), (12.6, 0.75)])
def test_ball_carried_between_points_is_not_drawn(t0, dur):
    _, events = run_end(size_noise=0.07, extra=_carried(t0, dur))
    shown = [e for e in events if e["type"] in ("segment_start", "point") and t0 <= e["t"] < t0 + dur]
    assert not shown
    assert flight_labels(events) == EXPECTED * 2


def _bounces(fps):
    """After the first point the ball bounces on the near court, then rolls."""
    out = []
    t, X, Z, h, vy = 10.55, -1.5, 5.0, 0.0, 4.0
    vx, vz = 0.5, -1.2
    dt = 1.0 / fps
    while t < 12.3:
        if vy < 0.6 and h <= 0:
            vy, h = 0.0, 0.0  # rolling
            vx *= 0.995
            vz *= 0.995
        else:
            vy -= 9.81 * dt
            h += vy * dt
            if h < 0:
                h, vy = 0.0, -0.7 * vy
        X += vx * dt
        Z += vz * dt
        x, y, depth = project(X, BALL_M / 2 + h, Z)
        out.append((t, x, y, END_FOCAL * BALL_M / depth))
        t += dt
    return out


@pytest.mark.parametrize("fps", [30.0, 60.0])
def test_ball_bouncing_on_the_floor_ends_the_point(fps):
    _, events = run_end(fps=fps, size_noise=0.07, extra=_bounces)
    ends = [e["t"] for e in events if e["type"] == "rally_end"]
    assert ends and ends[0] < 12.0  # without waiting for the ball to disappear
    # The bounces aren't touches: whatever was drawn of them is taken back.
    assert flight_labels(events) == EXPECTED * 2


def test_rally_whose_serve_was_missed_is_still_shown():
    # The second serve isn't seen at all (camera cut, ball hidden): the rally
    # is picked up from the flights that follow.
    tr, events = run_end(size_noise=0.07, extra=None, hide=(13.0, 14.6))
    shown = [e for e in events if e["type"] == "segment_start" and 15.0 <= e["t"] <= 23.5]
    assert len({e["flight"] for e in shown}) >= 6
    assert [e for e in events if e["type"] == "rally_end" and e["t"] > 23.0]


def _true_speeds(rally, start):
    from synthetic import G_M

    out, p0 = [], start
    for label, p1, dur in rally:
        vx, vz = (p1[0] - p0[0]) / dur, (p1[2] - p0[2]) / dur
        vy = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
        out.append(3.6 * float(np.sqrt(vx * vx + vy * vy + vz * vz)))
        p0 = p1
    return out


@pytest.mark.parametrize("low", [False, True])
def test_speed_after_each_touch(low, monkeypatch):
    from synthetic import END_START
    from vbtracer import court

    monkeypatch.setattr(court, "DRAG", 0.0)  # (the synthetic ball flies without air drag)
    view = dict(cam=LOW_CAM, rally=LOW_RALLY, start=LOW_START) if low else {}
    _, touches, _ = end_schedule(3, 60.0, **view)
    truth = _true_speeds(LOW_RALLY if low else END_RALLY, LOW_START if low else END_START) * 3
    tr, events = run_end(n_rallies=3, size_noise=0.08, low=low, court_marked=True)
    measured = {}
    for e in events:
        if e["type"] == "speed":
            i = min(range(len(touches)), key=lambda k: abs(touches[k][0] - e["flight"]))
            if abs(touches[i][0] - e["flight"]) < 0.15:
                measured[i] = e["kmh"]
    shown = sorted(measured)
    assert len(shown) >= 0.75 * len(touches)
    err = [abs(measured[i] - truth[i]) / truth[i] for i in shown]
    detail = [(touches[i][1], measured[i], round(truth[i])) for i in shown]
    assert np.median(err) < 0.05, detail
    assert max(err) < 0.2, detail


def test_no_speeds_until_the_court_is_marked():
    _, events = run_end(size_noise=0.05)
    assert not [e for e in events if e["type"] == "speed"]


def _true_peaks(rally, start):
    """Peak height above the tape of each flight (None if it peaks at an end)."""
    from synthetic import G_M, TAPE_Y_M

    out, p0 = [], start
    for _, p1, dur in rally:
        vy = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
        ta = vy / G_M
        out.append(p0[1] + vy * vy / (2 * G_M) - TAPE_Y_M if 0.1 < ta < dur - 0.1 else None)
        p0 = p1
    return out


@pytest.mark.parametrize("low", [False, True])
def test_set_height_above_the_net(low):
    from synthetic import END_START

    view = dict(cam=LOW_CAM, rally=LOW_RALLY, start=LOW_START) if low else {}
    _, touches, _ = end_schedule(3, 60.0, **view)
    truth = _true_peaks(LOW_RALLY if low else END_RALLY, LOW_START if low else END_START) * 3
    tr, events = run_end(n_rallies=3, size_noise=0.05, low=low)
    got = {}
    for e in events:
        if e["type"] == "height":
            i = min(range(len(touches)), key=lambda k: abs(touches[k][0] - e["flight"]))
            if abs(touches[i][0] - e["flight"]) < 0.15:
                got[i] = e["m"]
    sets = [i for i, tc in enumerate(touches) if tc[1] == "set" and truth[i] is not None]
    measured = [i for i in sets if i in got]
    assert len(measured) >= 0.8 * len(sets)
    for i in measured:
        assert abs(got[i] - truth[i]) < 0.4, (i, got[i], truth[i])


@pytest.mark.parametrize("hide", [(4.5, 6.9), (2.95, 5.3), (5.8, 8.2)])
def test_point_carries_on_after_the_ball_was_lost_a_while(hide):
    # Ball out of sight for over 2 s mid-point (out of the top, against the
    # lights): the point is called over, then carries on when the ball is back.
    _, events = run_end(size_noise=0.07, hide=hide)
    kinds = [(e["type"], e["t"]) for e in events if e["type"] in ("rally_end", "rally_resume")]
    assert kinds[0][0] == "rally_end" and kinds[1][0] == "rally_resume"
    assert hide[1] - 0.05 <= kinds[1][1] < hide[1] + 1.0
    labels = [(e["t"], e["label"]) for e in events if e["type"] == "segment_start" and abs(e["t"] - e["flight"]) < 2e-3]
    # Still the first point: no new serve until the second one.
    serves = [t for t, label in labels if label == "serve"]
    assert len(serves) == 2 and serves[1] > 12
    assert len([t for t, _ in labels if hide[1] <= t < 11]) >= 3


def test_marked_court_sees_the_ball_hit_the_floor(monkeypatch):
    """A kill: the bounce and the player catching the ball after it aren't
    touches of the point. With the court marked the helper says where the ball
    met the floor, and the overlay stops counting there."""
    from synthetic import END_RALLY
    from vbtracer import court

    monkeypatch.setattr(court, "DRAG", 0.0)
    rally = END_RALLY[:3] + [("attack", (-1.5, 0.11, 15.0), 0.45), ("dig", (-1.3, 1.3, 16.0), 0.75),
                             ("dig", (-1.2, 1.0, 16.6), 0.45)]
    _, touches, _ = end_schedule(1, 60.0, rally=rally)
    _, events = run_end(n_rallies=1, rally=rally, court_marked=True)
    floors = [e["t"] for e in events if e["type"] == "floor"]
    kill_lands = touches[4][0]
    assert floors and abs(floors[0] - kill_lands) < 0.1, (floors, kill_lands)
    assert all(abs(f - kill_lands) < 0.1 for f in floors)


def _toss_back(fps):
    """Between points a player lobs the ball from just past the net back to
    the far server: away from the net, high above the tape in the picture.
    Without the court marked this is taken as the next serve."""
    from synthetic import G_M

    out = []
    p0, p1, dur = np.array([0.0, 1.5, 10.0]), np.array([1.5, 2.2, 19.0]), 1.1
    v = (p1 - p0) / dur
    v[1] = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
    t0 = 12.1
    for k in range(int(dur * fps)):
        t = k / fps
        X, Y, Z = p0 + v * t + np.array([0, -0.5 * G_M * t * t, 0])
        x, y, depth = project(X, Y, Z)
        out.append((t0 + t, x, y, END_FOCAL * BALL_M / depth))
    return out


def test_marked_court_does_not_take_a_toss_back_to_the_server_as_a_serve(monkeypatch):
    from vbtracer import court

    monkeypatch.setattr(court, "DRAG", 0.0)
    # The point ends on the floor (seen with the court marked), then the toss.
    _, events = run_end(size_noise=0.05, extra=lambda fps: _bounces(fps) + _toss_back(fps), court_marked=True)
    serves = [e["t"] for e in events if e["type"] == "serve_start"]
    assert not [t for t in serves if t < 12.9], serves
    assert [t for t in serves if 12.9 <= t <= 13.6], serves  # the real serve still counts
