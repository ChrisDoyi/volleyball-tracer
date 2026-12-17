"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python serve_court_replay.py [--truth serve_truth.json]."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from replay_real import replay
from vbtracer import court
from vbtracer.tracker import Tracker

# Far-left, far-right, centre-right, centre-left on the 640 x 360 saved stills.
# Some lines are partly obscured. These are hand estimates, not surveyed courts.
MARKS = {
    "clip1": (28, [[146, 196], [494, 196], [521, 235], [120, 235]]),
    "clip5": (62, [[181, 216], [458, 216], [507, 234], [138, 234]]),
    "clip14": (140, [[195, 222], [475, 223], [536, 239], [126, 239]]),
}


def run(clip, labels):
    stamp, corners = MARKS[clip]

    class MarkedTracker(Tracker):
        def __init__(self, *args, **kwargs):
            self.checks = {}
            self.origins = {}
            super().__init__(*args, **kwargs)
            cam = court.calibrate((np.array(corners) / [640, 360]).tolist(), self.cfg.aspect, self.net_raw)
            if cam is None:
                raise ValueError(f"{clip} corners don't calibrate")
            self.set_court(cam)

        def _court_serve_check(self, flight, pts):
            result = super()._court_serve_check(flight, pts)
            if result is not None:
                self.checks.setdefault(flight, set()).add(result)
            return result

        def _court_serve_origin(self, t, points):
            side = super()._court_serve_origin(t, points)
            self.origins[t] = side
            return side

    tr, events = replay(clip, tracker_cls=MarkedTracker)
    serves = [e for e in events if e["type"] == "serve_start" and e["confidence"] != "missed serve"]
    counts = Counter()
    print(f"\n{clip}, still {stamp} s, corners {corners}")
    for label in labels:
        t = label["t"]
        alternatives = [e for e in serves if abs(e["t"] - t) <= 0.18]
        serve = min(alternatives, key=lambda e: abs(e["t"] - t), default=None)
        checks = {check for start, values in tr.checks.items() if abs(start - t) <= 0.18 for check in values}
        origin = tr.origins.get(serve["t"]) if serve else None
        category = "real" if label["real"] is True else "false" if label["real"] is False else "unresolved"
        if serve is None:
            result = "rejected by court check" if False in checks and True not in checks else "not emitted"
        elif origin is None or label["side"] is None:
            result = "3D unsure" if origin is None else f"3D {origin}"
        else:
            result = "3D right" if origin == label["side"] else "3D wrong"
        counts[category, result] += 1
        print(f"{t:.3f} {category} {label['side'] or '-'}: {result}")
    print("Counts:", dict(counts))
    extra = [e["t"] for e in serves if not any(abs(e["t"] - l["t"]) <= 0.18 for l in labels)]
    print("New unlabelled starts:", extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, default=Path(__file__).with_name("serve_truth.json"))
    args = parser.parse_args()
    truth = json.loads(args.truth.read_text())
    for clip in MARKS:
        run(clip, truth[clip]["serves"])


if __name__ == "__main__":
    main()
