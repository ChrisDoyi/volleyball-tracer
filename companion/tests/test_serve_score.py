import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from synthetic import end_net, project
from vbtracer import court
from vbtracer.tracker import Tracker


def sized_points(tracker, origin, slope):
    return [(i / 60, 0.8, 0.35, 0.9, tracker.size_at_net / (origin + slope * i / 60))
            for i in range(12)]


@pytest.mark.parametrize(("origin", "slope", "side"), [
    (0.62, 0.8, "near"), (1.50, -0.7, "far"),
    (1.04, -0.2, None), (0.62, -0.8, None),
])
def test_serve_side_uses_first_sighting_and_motion_toward_net(origin, slope, side):
    tracker = Tracker(net=((0.15, 0.4), (0.85, 0.4)))
    points = sized_points(tracker, origin, slope)
    result, confidence = tracker._serve_origin(0, points)
    assert result == side
    assert (confidence == "clear depth") == (side is not None)


def test_confirmed_rally_announces_the_serve_and_a_recovered_rally_is_unknown():
    for chain, expected in [(None, "near"), ([0], None)]:
        tracker = Tracker(net=((0.15, 0.4), (0.85, 0.4)))
        tracker.in_play = False
        points = sized_points(tracker, 0.62, 0.8)
        held = []
        tracker._start_segment(0, "serve", points, 0, held)
        events = []
        tracker._start_rally(0, events, chain)
        assert events[0]["type"] == "serve_start"
        assert events[0]["side"] == expected
        if chain:
            assert events[0]["confidence"] == "missed serve"


def test_longer_size_fit_can_resolve_a_serve_if_early_sizes_support_that_side():
    tracker = Tracker(net=((0.15, 0.4), (0.85, 0.4)))
    pts = [(i / 30, 0.8, 0.35, 0.9, tracker.size_at_net / depth)
           for i, depth in enumerate([0.62 - j * 0.001 for j in range(8)] + [0.65, 0.69, 0.73, 0.77, 0.81])]
    assert tracker._serve_origin(0, pts[:8]) == (None, "ambiguous depth")
    assert tracker._serve_origin(0, pts) == ("near", "clear depth with longer flight")
    assert tracker._serve_origin(0, pts[6:]) == (None, "insufficient depth")


@pytest.mark.parametrize(("start_z", "motion_z", "expected"), [
    (-9.5, 19, "near"), (9.5, -19, "far"), (-3, 19, None), (-9.5, -19, None),
])
def test_marked_court_uses_a_trusted_flight_from_an_end_line(start_z, motion_z, expected):
    net = end_net()
    cam = court.calibrate([project(x, 0, z + 9)[:2] for x, z in court.FAR_HALF], 16 / 9, net)
    tracker = Tracker(net=net)
    ts = np.arange(0, 0.85, 1 / 60)
    positions = court.simulate([0.6, 2.9, start_z], [1.4, 2.1, motion_z], ts)
    xs, ys, _ = cam.project(positions)
    points = [(t, x * 16 / 9, y, 0.8, 0) for t, x, y in zip(ts, xs, ys)]
    assert tracker._serve_origin(0, points) == (None, "insufficient depth")
    tracker.set_court(cam)
    side, confidence = tracker._serve_origin(0, points)
    assert side == expected
    assert (confidence == "clear calibrated flight") == (expected is not None)


def test_the_receive_confirms_fills_in_or_contradicts_the_serve_side():
    from vbtracer.tracker import Tracker, TrackerConfig
    tr = Tracker(TrackerConfig())
    cases = [(None, 1, "far", "from the receive"), ("far", 1, "far", "serve and receive agree"),
             ("near", 1, None, "serve and receive disagree"), (None, -1, "near", "from the receive")]
    for served, receive, side, confidence in cases:
        tr.serve_check = {"t": 3.0, "side": served}
        tr._check_serve_side(receive)
        assert tr.side_events.pop() == {"type": "serve_side", "t": 3.0, "side": side, "confidence": confidence}
    tr.serve_check = {"t": 3.0, "side": None}
    tr._check_serve_side(0)  # receive side unclear: nothing to say
    assert tr.side_events == [] and tr.serve_check is None
