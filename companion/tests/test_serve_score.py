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


def test_the_serve_side_verdict_combines_start_whole_flight_and_receive():
    from vbtracer.tracker import Tracker, TrackerConfig
    tr = Tracker(TrackerConfig())
    cases = [  # serve start, whole flight, receive (1 = near side), verdict
        (None, None, 1, "far", "one reading"),
        ("far", None, 1, "far", "readings agree"),
        ("near", None, 1, None, "readings disagree"),
        ("near", "far", 1, "far", "most readings agree"),
        (None, "near", 0, "near", "one reading"),
        (None, None, 0, None, "no reading"),
    ]
    for served, whole, receive, side, confidence in cases:
        tr.serve_check = {"t": 3.0, "side": served, "whole": whole}
        tr._check_serve_side(receive)
        ev = tr.side_events.pop()
        assert (ev["side"], ev["confidence"]) == (side, confidence)
        assert tr.serve_check is None
    # A court fit at the serve is trusted over the rest.
    tr.serve_check = {"t": 3.0, "side": "near", "whole": "far", "court": True}
    tr._check_serve_side(1)
    assert tr.side_events.pop()["side"] == "near"


def test_whole_serve_flight_size_change_names_the_end():
    from vbtracer.tracker import Segment, Tracker, TrackerConfig
    tr = Tracker(TrackerConfig())
    for sizes, side in (([0.03 - 0.0015 * i for i in range(12)], "near"),
                        ([0.012 + 0.0015 * i for i in range(12)], "far"),
                        ([0.02] * 12, None)):
        seg = Segment(id=1, rally=1, label="serve", start_t=5.0, flight_start_t=5.0)
        seg.points = [(5.0 + 0.06 * i, 0.5, 0.4, 0.9, s) for i, s in enumerate(sizes)]
        tr.segments = {1: seg}
        assert tr._whole_serve_side(5.0) == side


def test_a_serve_with_no_rally_after_it_is_called_void():
    from vbtracer.tracker import Tracker, TrackerConfig
    seg = lambda i, f: {"type": "segment_start", "seg": i, "t": f, "flight": f, "label": "x"}
    serve = {"type": "serve_start", "t": 10.0, "side": "near", "confidence": "clear depth"}
    cases = [
        # one flight that never crossed the net: a ball tossed to the server
        ([serve, seg(1, 10.0), {"type": "rally_end", "t": 13.0, "why": "lost"}], True),
        # one flight over the net (an ace or a serve error) is a real serve
        ([serve, seg(1, 10.0), {"type": "segment_end", "seg": 1, "t": 10.5, "reason": "net"},
          seg(2, 10.0), {"type": "rally_end", "t": 13.0, "why": "floor"}], False),
        # two flights: a pass and a catch
        ([serve, seg(1, 10.0), seg(2, 11.0), {"type": "rally_end", "t": 13.0, "why": "dead"}], True),
        # a rally
        ([serve, seg(1, 10.0), seg(2, 11.0), seg(3, 12.0), {"type": "rally_end", "t": 14.0, "why": "floor"}], False),
    ]
    for events, void in cases:
        tr = Tracker(TrackerConfig())
        out = [dict(e) for e in events]
        tr._check_serves_real(out)
        assert any(e["type"] == "serve_void" and e["t"] == 10.0 for e in out) == void
        if void:  # the rally carried on after all
            more = [{"type": "rally_resume", "t": 13.5}]
            tr._check_serves_real(more)
            assert more[-1] == {"type": "serve_unvoid", "t": 10.0}


def test_a_short_serve_flight_with_a_huge_ball_is_at_the_near_end():
    from vbtracer.tracker import Segment, Tracker, TrackerConfig
    tr = Tracker(TrackerConfig())
    tr.size_at_net = 0.025
    seg = Segment(id=1, rally=1, label="serve", start_t=5.0, flight_start_t=5.0)
    seg.points = [(5.0 + 0.016 * i, 1.7, 0.2, 0.9, 0.08) for i in range(5)]  # a toss right by the camera
    tr.segments = {1: seg}
    assert tr._whole_serve_side(5.0) == "near"
    seg.points = [(5.0 + 0.016 * i, 1.7, 0.2, 0.9, 0.03) for i in range(5)]
    assert tr._whole_serve_side(5.0) is None
