"""Usage: python court_snap_replay.py stills /path/to/testdata/data; or python court_snap_replay.py synthetic court.webm truth.json output-prefix."""
import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np

COMPANION = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(COMPANION))
from vbtracer import court
from vbtracer.court_snap import snap_corners

# Manual clicks on the saved 640 px stills. The far half's corners in the
# crowded gym are estimates, so compare changes without treating them as truth.
STILLS = {
    1: (28, [[146, 196], [494, 196], [521, 235], [120, 235]]),
    5: (62, [[181, 216], [458, 216], [507, 234], [138, 234]]),
    14: (140, [[195, 222], [475, 223], [536, 239], [126, 239]]),
}


def fmt(values):
    return ", ".join(f"{v:.2f}" for v in values)


def compare(frame, clicked):
    scale = np.array(frame.shape[:2][::-1])
    after = np.asarray(snap_corners(frame, clicked))
    move = np.linalg.norm((after - clicked) * scale, axis=1)
    return after, move, scale


def stills(data):
    for clip, (t, clicks) in STILLS.items():
        path = data / f"clip{clip}" / "frames" / f"t_{t:03}.0.jpg"
        frame = cv2.imread(str(path))
        if frame is None:
            raise ValueError(f"Could not open {path}")
        clicked = np.asarray(clicks) / np.array(frame.shape[:2][::-1])
        after, movement, scale = compare(frame, clicked)
        a, b = (court.calibrate(points, scale[0] / scale[1]) for points in (clicked, after))
        if np.allclose(clicked, after):
            fit = "unchanged" if a is not None else "both calibrations unavailable"
        elif a is None or b is None:
            fit = "one calibration unavailable"
        else:
            near = [[-4.5, 0, -9], [4.5, 0, -9], [-4.5, 0, -3], [4.5, 0, -3]]
            old, new = (np.column_stack(cam.project(near)[:2]) * scale for cam in (a, b))
            fit = f"near-half overlay moved {np.linalg.norm(new - old, axis=1).mean():.2f} px on average"
        print(f"clip{clip} {t} s: corner moves {fmt(movement)} px; line fit {fit}")


def synthetic(video, truth_file, prefix):
    truth = json.loads(truth_file.read_text())
    cap = cv2.VideoCapture(str(video))
    try:
        ok, frame = cap.read()
    finally:
        cap.release()
    if not ok:
        raise ValueError(f"Could not open {video}")
    scale = np.array(frame.shape[:2][::-1])
    known = np.array(truth["corners"])
    clicked = known + np.array([[-6, 4], [5, 4], [6, -5], [-5, -4]]) / scale
    after, move, _ = compare(frame, clicked)
    near = [[-4.5, 0, -9], [4.5, 0, -9], [-4.5, 0, -3], [4.5, 0, -3]]
    cameras = [court.calibrate(p, scale[0] / scale[1]) for p in (known, clicked, after)]
    if any(cam is None for cam in cameras):
        raise ValueError("Could not calibrate the synthetic court")
    reference, before_fit, after_fit = (np.column_stack(cam.project(near)[:2]) * scale for cam in cameras)
    print(f"Synthetic corner moves: {fmt(move)} px")
    print(f"Corner error before: {fmt(np.linalg.norm((clicked - known) * scale, axis=1))} px")
    print(f"Corner error after: {fmt(np.linalg.norm((after - known) * scale, axis=1))} px")
    print(f"Mean near-half endpoint projection error: {np.linalg.norm(before_fit - reference, axis=1).mean():.2f}"
          f" → {np.linalg.norm(after_fit - reference, axis=1).mean():.2f} px")
    for name, points in (("before", clicked), ("after", after)):
        path = prefix.parent / f"{prefix.name}-{name}.json"
        path.write_text(json.dumps({**truth, "corners": points.tolist()}) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    real = sub.add_parser("stills")
    real.add_argument("data", type=Path)
    sim = sub.add_parser("synthetic")
    sim.add_argument("video", type=Path)
    sim.add_argument("truth", type=Path)
    sim.add_argument("prefix", type=Path)
    args = parser.parse_args()
    if args.command == "stills":
        stills(args.data)
    else:
        synthetic(args.video, args.truth, args.prefix)


if __name__ == "__main__":
    main()
