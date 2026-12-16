"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python serve_origin_replay.py clip{1..19}."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from replay_real import replay
from vbtracer.tracker import Tracker


def depth_call(line, margin):
    if line is None:
        return None, "too few early sizes"
    q, slope, se = line
    if q <= 0 or abs(q - 1) < margin:
        return None, "origin near net or invalid"
    if abs(q - 1) < margin + 2 * se:
        return None, "noisy size fit"
    if (1 - q) * slope <= 0:
        return None, "no clear motion toward net"
    return ("near" if q < 1 else "far"), "clear"


class ServeAudit(Tracker):
    def __init__(self, *args, **kwargs):
        self.audit = []
        super().__init__(*args, **kwargs)

    def _serve_origin(self, flight, points):
        margin = max(0.18, self.cfg.end_touch_margin)
        early = self._q_line(points, flight, max_age=0.24)
        original, why = depth_call(early, margin)
        extended = {window: depth_call(self._q_line(points, flight, max_age=window), margin)[0]
                    for window in (0.32, 0.40, 0.50, 0.65)}
        result = super()._serve_origin(flight, points)
        sized = [p for p in points if len(p) > 4 and p[4] > 0 and p[0] - flight <= 0.24]
        ratio = median([self.size_at_net * self._size_scale() / p[4] for p in sized]) if sized else None
        self.audit.append((flight, original, why, extended, result[0], len(sized), ratio))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+")
    args = parser.parse_args()
    truth = json.loads(Path(__file__).with_name("serve_stills.json").read_text())
    summaries = {name: Counter() for name in ("0.24 s baseline", "current", 0.32, 0.40, 0.50, 0.65)}
    reasons = Counter()
    for clip in args.clips:
        tracker, _ = replay(clip, tracker_cls=ServeAudit)
        for t, base, reason, variants, actual, n, ratio in tracker.audit:
            ground = next((s["side"] for s in truth.get(clip, {}).get("serves", [])
                           if abs(s["t"] - t) < 0.1), None)
            for name, side in {"0.24 s baseline": base, "current": actual,
                               **{k: base or v for k, v in variants.items()}}.items():
                summaries[name]["unsure" if side is None else "called"] += 1
                if ground:
                    summaries[name]["checked unsure" if side is None else "right" if side == ground else "wrong"] += 1
            if base is None:
                reasons[reason] += 1
                print(clip, round(t, 3), reason, "early sizes", n, "median relative depth",
                      round(ratio, 2) if ratio is not None else None, "current", actual, "checked", ground)
    print("Baseline unsure reasons:", dict(reasons))
    for name, summary in summaries.items():
        print(name, {k: summary[k] for k in ("called", "unsure", "right", "wrong", "checked unsure")})


if __name__ == "__main__":
    main()
