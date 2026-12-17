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


def run_points(net, noise=0.0, distractors=0, n_rallies=2, seed=1, fps=FPS, hide=(), ball=True,
               distractor_score=0.5, start_score=0.0, extra=None, gap=3.0):
    rng = np.random.default_rng(seed)
    samples, touches, total = schedule(n_rallies, fps, gap=gap)
    if extra:
        samples = samples + extra(touches, fps)
    by_frame = {int(round(t * fps)): (x, y) for t, x, y in samples}
    tr = Tracker(TrackerConfig(aspect=16 / 9, start_score=start_score), net=net)
    events = []
    for f in range(int(total * fps)):
        t = f / fps
        cands = []
        hidden = any(a <= t < b for a, b in hide)
        if ball and f in by_frame and not hidden:
            x, y = by_frame[f]
            cands.append(Candidate(x + rng.normal(0, noise), y + rng.normal(0, noise), 0.9))
        for _ in range(distractors):
            cands.append(Candidate(rng.uniform(0, 1), rng.uniform(0.6, 0.95), distractor_score))
        events += tr.update(t, cands)
    return tr, events, touches


def flight_labels(events):
    """Labels of flights in order (net-split continuations collapsed)."""
    out = []
    starts = {}
    dropped = {ev["seg"] for ev in events if ev["type"] == "drop"}  # taken back (floor bounces)
    for ev in events:
        if ev.get("seg") in dropped:
            continue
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
    truth = [round(d * FPS) / FPS for _, _, _, d in RALLY][:-1]  # last flight ends by losing the ball, not a touch
    got = [f["air_time"] for f in flights if f["rally"] == 1]
    assert len(got) == len(truth)
    for g, d in zip(got, truth):
        assert abs(g - d) < 0.1


def test_net_crossing_splits_segments():
    _, events, _ = run_points(NET, n_rallies=1)
    crossings = [e for e in events if e["type"] == "net_cross"]
    assert len(crossings) == 3  # serve + two attacks


def test_works_at_30fps():
    _, events, _ = run_points(NET, fps=30.0)
    assert flight_labels(events) == EXPECTED * 2


def test_coasts_on_gravity_path_while_hidden():
    # Hide the ball for 0.3 s in the middle of the first receive (1.65 s to 2.65 s).
    hide = [(2.0, 2.3)]
    _, events, _ = run_points(NET, n_rallies=1, hide=hide)
    assert flight_labels(events) == EXPECTED
    pred = [e for e in events if e["type"] == "point" and e.get("pred")]
    in_rally = [e for e in pred if e["t"] < 6.0]  # (it also coasts briefly after the rally ends)
    assert in_rally and all(2.0 <= e["t"] < 2.3 for e in in_rally)
    pred = in_rally
    # Predicted points stay close to the true path.
    samples, _, _ = schedule(1, FPS)
    truth = {round(t, 4): (x, y) for t, x, y in samples}
    for e in pred:
        tx, ty = truth[round(e["t"], 4)]
        assert abs(e["x"] - tx) < 0.02 and abs(e["y"] - ty) < 0.02


def test_touch_while_hidden_is_found():
    # Hide the ball around the set contact at 2.65 s.
    _, events, _ = run_points(NET, n_rallies=1, hide=[(2.55, 2.75)])
    assert flight_labels(events) == EXPECTED


def _touch_joins(events):
    """For each touch: (old line's last sighting, new line's first point, its
    first sighting after that, the segment_end event)."""
    pts, ends, starts = {}, {}, {}
    for e in events:
        if e["type"] == "point" and not e.get("pred"):
            pts.setdefault(e["seg"], []).append(e)
        elif e["type"] == "segment_end" and e["reason"] == "touch":
            ends[e["seg"]] = e
        elif e["type"] == "segment_start":
            starts[e["seg"]] = e
    out = []
    for sid, end in ends.items():
        new = next((n for n, st in starts.items() if n > sid and abs(st["flight"] - end["t"]) < 1e-3), None)
        if new is None or len(pts.get(new, [])) < 2:
            continue
        old = [p for p in pts[sid] if p["t"] <= end["t"] + 1e-9]
        out.append((old[-1], pts[new][0], pts[new][1], end))
    return out


@pytest.mark.parametrize("hide", [[(2.55, 2.75)], [(2.6, 2.85)], [(4.1, 4.3)]])
def test_hidden_touch_lines_meet_without_a_dip(hide):
    # Chris: "the tracers will go through their body then back up to the set".
    # With the ball hidden at the touch, the old line must not run on down a
    # guessed path and the new one start from there.
    _, events, _ = run_points(NET, n_rallies=1, hide=hide)
    assert flight_labels(events) == EXPECTED
    joins = _touch_joins(events)
    assert joins
    for a, first, b, end in joins:
        ax, ay, bx, by = a["x"] * 16 / 9, a["y"], b["x"] * 16 / 9, b["y"]
        cx, cy = first["x"] * 16 / 9, first["y"]
        detour = abs((bx - ax) * (ay - cy) - (ax - cx) * (by - ay)) / max(1e-9, ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5)
        assert detour <= 0.02, (end, detour)
        if not end.get("join"):
            # The overlay stops the old line at its last sighting, so the new
            # line must start there (or at a contact that was seen).
            assert abs(first["x"] - a["x"]) < 1e-4 and abs(first["y"] - a["y"]) < 1e-4


def test_no_lines_from_low_confidence_false_sightings():
    _, events, _ = run_points(NET, ball=False, distractors=6, distractor_score=0.1, start_score=0.3)
    assert not [e for e in events if e["type"] == "segment_start"]


def _toss_back(touches, fps):
    """Ball lobbed back to the server between points (doesn't cross the net)."""
    t_serve2 = [t for t, label in touches if label == "serve"][1]
    t0, dur = t_serve2 - 1.2, 0.55
    out = []
    for k in range(int(dur * fps)):
        tt = k / fps
        out.append((t0 + tt, 0.85 - 0.13 * tt / dur, 0.7 - 0.6 * tt + 0.8 * tt * tt))
    return out


@pytest.mark.parametrize("net", [NET, None])
def test_dead_ball_between_points_is_not_drawn(net):
    # Ball comes back to the server about 3 s after the point ends.
    _, events, touches = run_points(net, extra=_toss_back, gap=5.0)
    t_serve2 = [t for t, label in touches if label == "serve"][1]
    shown = [e for e in events if e["type"] in ("segment_start", "point") and t_serve2 - 1.25 < e["t"] < t_serve2 - 0.6]
    assert not shown
    assert flight_labels(events) == EXPECTED * 2
    assert any(e["type"] == "rally_end" for e in events)
