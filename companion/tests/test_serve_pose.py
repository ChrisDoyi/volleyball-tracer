"""The optional serve check with an action model, using a fake model."""
import numpy as np

from vbtracer.server import Session
from vbtracer.tracker import Tracker, TrackerConfig


class NoBall:
    def __call__(self, frame):
        return []


def test_serve_pose_looks_at_a_few_frames_just_before_the_serve():
    seen = []

    def fake_actions(frame):
        seen.append(int(frame[0, 0, 0]))
        return [{"x": 0.5, "y": 0.6, "w": 0.1, "h": 0.4, "conf": 0.3 + 0.01 * frame[0, 0, 0]}]

    s = Session(NoBall)
    s.actions = fake_actions
    s.recent_frames = [(10 + i / 30, np.full((4, 4, 3), i, np.uint8)) for i in range(45)]
    pose = s.serve_pose(10.8)
    assert pose["seen"] and pose["h"] == 0.4
    assert len(seen) == 4
    assert all(10.8 - 0.7 <= 10 + i / 30 <= 10.8 + 0.15 for i in seen)
    s.actions = lambda frame: []
    assert s.serve_pose(10.8) == {"ran": True, "seen": False}
    assert s.serve_pose(30.0) == {"ran": False}


def test_a_tall_server_is_at_the_near_end_and_a_short_one_far():
    tr = Tracker(TrackerConfig())
    tr.size_at_net = 0.02  # a player at the net: about 0.17 of the frame tall
    for h, side in ((0.4, "near"), (0.08, "far"), (0.17, None)):
        tr.note_serve_pose(5.0, {"ran": True, "seen": True, "h": h})
        assert tr._pose_side(5.0) == side
    tr.note_serve_pose(5.0, {"ran": True, "seen": False})
    assert tr._pose_side(5.0) is None


def test_no_serving_player_and_no_net_crossing_voids_the_serve():
    serve = {"type": "serve_start", "t": 10.0, "side": "near", "confidence": "clear depth"}
    rally = [serve] + [{"type": "segment_start", "seg": i, "t": 10.0 + i, "flight": 10.0 + i, "label": "x"} for i in range(4)]
    rally.append({"type": "rally_end", "t": 15.0, "why": "lost"})
    for pose, void in (({"ran": True, "seen": False}, True), ({"ran": True, "seen": True, "h": 0.3}, False),
                       ({"ran": False}, False), (None, False)):
        tr = Tracker(TrackerConfig())
        if pose is not None:
            tr.note_serve_pose(10.0, pose)
        out = [dict(e) for e in rally]
        tr._check_serves_real(out)
        assert any(e["type"] == "serve_void" for e in out) == void
