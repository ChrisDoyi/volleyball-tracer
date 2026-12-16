import cv2
import numpy as np
import pytest

from vbtracer import court
from vbtracer.court_snap import MAX_MOVE, snap_corners


def test_snap_recovers_a_painted_synthetic_court_within_twelve_pixels():
    # Project a level court so the correct junctions are known exactly.
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    from synthetic import DEFAULT_CAM, project

    frame = np.full((720, 1280, 3), (40, 70, 110), dtype=np.uint8)
    scale = np.array([1280, 720])
    truth = np.array([project(x, 0, z + 9, DEFAULT_CAM)[:2] for x, z in court.FAR_HALF]) * scale
    for a, b in zip(truth, np.roll(truth, -1, axis=0)):
        cv2.line(frame, tuple(np.rint(a).astype(int)), tuple(np.rint(b).astype(int)), (230, 230, 230), 2, cv2.LINE_AA)
    clicks = truth + [[-6, 4], [5, 4], [6, -5], [-5, -4]]
    snapped = np.asarray(snap_corners(frame, clicks / scale)) * scale
    assert np.max(np.linalg.norm(snapped - clicks, axis=1)) <= MAX_MOVE
    assert np.max(np.linalg.norm(snapped - truth, axis=1)) < 3.0


def test_snap_leaves_an_occluded_corner_and_rejects_invalid_clicks():
    frame = np.full((100, 200, 3), 60, dtype=np.uint8)
    corners = [[0.2, 0.3], [0.8, 0.3], [0.9, 0.7], [0.1, 0.7]]
    cv2.line(frame, (35, 30), (165, 30), (240, 240, 240), 2)
    assert snap_corners(frame, corners) == corners
    assert snap_corners(None, corners) == corners
    with pytest.raises(ValueError):
        snap_corners(frame, [[-0.1, 0.5]] * 4)
