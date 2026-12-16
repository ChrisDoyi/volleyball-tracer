import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

from synthetic import NET, RALLY, schedule  # noqa: E402
from vbtracer.tracker import Candidate, Tracker, TrackerConfig  # noqa: E402

EXPECTED = [r[0] for r in RALLY]
FPS = 60.0


def run_points(net, noise=0.0, distractors=0, n_rallies=2, seed=1):
    rng = np.random.default_rng(seed)
    samples, touches, total = schedule(n_rallies, FPS)
    by_frame = {int(round(t * FPS)): (x, y) for t, x, y in samples}
    tr = Tracker(TrackerConfig(aspect=16 / 9), net=net)
    events = []
    for f in range(int(total * FPS)):
        t = f / FPS
        cands = []
        if f in by_frame:
            x, y = by_frame[f]
            cands.append(Candidate(x + rng.normal(0, noise), y + rng.normal(0, noise), 0.9))
        for _ in range(distractors):
            cands.append(Candidate(rng.uniform(0, 1), rng.uniform(0.6, 0.95), 0.5))
        events += tr.update(t, cands)
    return tr, events, touches


def flight_labels(events):
    """Labels of flights in order (net-split continuations collapsed)."""
    out = []
    starts = {}
    for ev in events:
        if ev["type"] == "segment_start":
            starts[ev["seg"]] = ev["label"]
        if ev["type"] == "segment_end" and ev["reason"] in ("touch", "lost"):
            out.append(starts.get(ev["seg"]))
        if ev["type"] == "label":
            starts[ev["seg"]] = ev["label"]
    return out


@pytest.mark.parametrize("net", [NET, None])
def test_clean_rallies_labels(net):
    tr, events, _ = run_points(net)
    assert flight_labels(events) == EXPECTED * 2


def test_noisy_with_distractors():
    tr, events, _ = run_points(NET, noise=0.002, distractors=2)
    assert flight_labels(events) == EXPECTED * 2


def test_air_times_match_truth():
    tr, events, touches = run_points(NET)
    flights = tr.flights()
    truth = [d for _, _, _, d in RALLY][:-1]  # last flight ends by losing the ball, not a touch
    got = [f["air_time"] for f in flights if f["rally"] == 1]
    assert len(got) == len(truth)
    for g, d in zip(got, truth):
        assert abs(g - d) < 0.1


def test_net_crossing_splits_segments():
    _, events, _ = run_points(NET, n_rallies=1)
    crossings = [e for e in events if e["type"] == "net_cross"]
    assert len(crossings) == 3  # serve + two attacks
