"""Court calibration from four clicked corners, and 3D flight fits for speed."""

import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

from synthetic import DEFAULT_CAM, G_M, LOW_CAM, LOW_RALLY, LOW_START, end_net, project  # noqa: E402
from vbtracer import court  # noqa: E402

A = 16 / 9


def corners(cam):
    # (synthetic court: net at Z = 9; here the net is Z = 0)
    return [project(X, 0.0, Z + 9, cam)[:2] for X, Z in court.FAR_HALF]


@pytest.mark.parametrize("cam", [DEFAULT_CAM, LOW_CAM])
def test_camera_from_four_corners(cam):
    c = court.calibrate(corners(cam), A, net=end_net(cam))
    assert c.f == pytest.approx(cam["focal"], rel=1e-3)
    px, py, pz = cam["pos"]
    assert np.allclose(c.C, [px, py, pz - 9], atol=0.02)
    assert c.net_height == 2.43
    x, y, _ = c.project(np.array([[1.0, 2.0, -3.0]]))
    tx, ty, _ = project(1.0, 2.0, 6.0, cam)
    assert abs(x[0] - tx) < 1e-4 and abs(y[0] - ty) < 1e-4


def test_corners_no_camera_could_see_are_refused():
    assert court.calibrate([(0.2, 0.5), (0.8, 0.5), (0.8, 0.5), (0.2, 0.5)], A) is None


def test_speeds_from_a_club_camera():
    """Low camera behind the end line, 30 fps, 1.5 px and 10 % size noise:
    each flight's speed off the hand, chaining each touch to the flight before."""
    c = court.calibrate(corners(LOW_CAM), A)
    rng = np.random.default_rng(3)
    p0 = np.array([LOW_START[0], LOW_START[1], LOW_START[2] - 9])
    prev = None
    for label, p1, dur in LOW_RALLY:
        p1 = np.array([p1[0], p1[1], p1[2] - 9])
        vy = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
        v0 = np.array([(p1[0] - p0[0]) / dur, vy, (p1[2] - p0[2]) / dur])
        ts = np.arange(0, dur, 1 / 30)
        x, y, z = c.project(court.simulate(p0, v0, ts))
        pts = [(t, xx * A + rng.normal(0, 1.5 / 720), yy + rng.normal(0, 1.5 / 720), 0.8,
                c.f * court.BALL_M / zz * math.exp(rng.normal(0, 0.1)))
               for t, xx, yy, zz in zip(ts, x, y, z) if 0 < xx < 1 and 0 < yy < 1]
        start = court.simulate(prev.p0, prev.v0, [prev_dur])[0] if prev is not None else None
        fl = court.fit_flight(c, pts, 0.0, start=start)
        true = float(np.linalg.norm(v0))
        assert court.trusted(fl, c), label
        assert fl.speed == pytest.approx(true, rel=0.08 if label == "attack" else 0.03), label
        prev, prev_dur = fl, dur
        p0 = court.simulate(p0, v0, [dur])[0]


def test_summary_draws_the_court_back_where_it_was_clicked():
    c = court.calibrate(corners(DEFAULT_CAM), A, net=end_net(DEFAULT_CAM))
    s = court.summary(c)
    assert s["behind_net_m"] == pytest.approx(9 - DEFAULT_CAM["pos"][2], abs=0.05)
    assert s["height_m"] == pytest.approx(DEFAULT_CAM["pos"][1], abs=0.05)
    far_end = s["lines"][0]
    fl, fr = corners(DEFAULT_CAM)[:2]
    assert far_end[0] == pytest.approx(list(fl), abs=1e-3)
    assert far_end[-1] == pytest.approx(list(fr), abs=1e-3)
    assert len(s["net_lines"]) == 3


def test_helper_answers_a_court_message():
    from vbtracer.server import Session

    s = Session(lambda: (lambda frame: []))
    s.configure({"aspect": A, "net": end_net(DEFAULT_CAM)})
    r = s.configure({"court": corners(DEFAULT_CAM), "court_req": 7})
    assert r["type"] == "court_result" and r["ok"] and r["req"] == 7
    assert s.tracker.court_cam is not None
    r = s.configure({"court": [(0.2, 0.5), (0.8, 0.5), (0.8, 0.5), (0.2, 0.5)]})
    assert not r["ok"] and "error" in r and s.tracker.court_cam is None
    r = s.configure({"court": None})
    assert not r["ok"] and "error" not in r
