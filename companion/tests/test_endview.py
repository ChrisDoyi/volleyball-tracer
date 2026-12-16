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


def run_end(fps=60.0, sizes=True, size_noise=0.0, bias=1.0, noise=0.0015, seed=1, n_rallies=2, low=False):
    rng = np.random.default_rng(seed)
    view = dict(cam=LOW_CAM, rally=LOW_RALLY, start=LOW_START) if low else {}
    samples, touches, total = end_schedule(n_rallies, fps, **view)
    by_frame = {int(round(t * fps)): (x, y, s) for t, x, y, s in samples}
    tr = Tracker(TrackerConfig(aspect=16 / 9, start_score=0.25), net=end_net(view.get("cam")))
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
