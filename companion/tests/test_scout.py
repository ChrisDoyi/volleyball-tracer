"""Fast-forwarding between points: the helper only says when a ball flies."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vbtracer.server import Session  # noqa: E402
from vbtracer.tracker import Candidate  # noqa: E402

NET = [[0.2, 0.4], [0.8, 0.4]]


def session():
    s = Session(lambda: (lambda frame: []))
    s.configure({"aspect": 16 / 9, "net": NET})
    return s


def run(s, frames):
    out = []
    for t, cands in frames:
        out += s.scout(t, [Candidate(x, y, sc, size=0.02) for x, y, sc in cands])
    return out


def test_a_tossed_ball_above_the_net_is_reported():
    s = session()
    frames = [(i * 0.3, [(0.5, 0.35 - 0.04 * i, 0.8)]) for i in range(4)]
    ev = run(s, frames)
    assert ev and ev[0]["type"] == "airborne" and ev[0]["t"] == 0.3


def test_a_ball_held_or_on_the_floor_is_not():
    s = session()
    held = [(i * 0.3, [(0.5, 0.35, 0.8)]) for i in range(6)]  # above the tape but still
    low = [(2 + i * 0.3, [(0.3 + 0.05 * i, 0.7, 0.8)]) for i in range(6)]  # rolling on the floor
    faint = [(4 + i * 0.3, [(0.5, 0.3 - 0.04 * i, 0.1)]) for i in range(6)]  # not sure it's a ball
    assert run(s, held + low + faint) == []


def test_a_ball_seen_above_the_tape_on_only_two_frames_is_reported():
    # At 8x a whole rally can show the ball above the tape on just two frames
    # (low cameras); missing it skips the rally.
    s = session()
    frames = [(0.0, []), (0.4, [(0.4, 0.35, 0.8)]), (0.8, [(0.45, 0.32, 0.8)]), (1.2, [(0.5, 0.6, 0.8)])]
    ev = run(s, frames)
    assert [e["t"] for e in ev] == [0.8]
