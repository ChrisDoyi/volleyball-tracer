"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python tracer_card.py"""
from collections import defaultdict

import numpy as np
from replay_real import Tracker, replay


class Trace(Tracker):
    def update(self, t, candidates):
        events = super().update(t, candidates)
        for event in events:
            event["arrival"] = t
        return events


def metrics(events):
    segments = {}
    arrivals = defaultdict(list)
    pending = defaultdict(list)
    predicted = trimmed = 0
    for e in events:
        seg = e.get("seg")
        if e["type"] == "segment_start":
            segments[seg] = e["flight"]
        elif e["type"] == "point":
            arrivals[segments[seg]].append(e["arrival"])
            if e.get("pred"):
                predicted += 1
                pending[seg].append(e["t"])
        elif e["type"] == "trim":
            kept = [t for t in pending[seg] if t <= e["t"]]
            trimmed += len(pending[seg]) - len(kept)
            pending[seg] = kept
        elif e["type"] == "drop":
            pending.pop(seg, None)
    delays = [round(times[0]-flight, 6) for flight, times in arrivals.items()]
    gaps = [(flight, a, b) for flight, times in arrivals.items()
            for a, b in zip(times, times[1:]) if round(b-a, 6) > .15]
    percentiles = np.percentile(delays, [50, 90]).round(3) if delays else ("-", "-")
    return (len(delays), *percentiles, sum(d > .3 for d in delays), len(gaps), round(max((b-a for _, a, b in gaps), default=0), 4), predicted, trimmed), gaps


if __name__ == "__main__":
    print("clip flights median p90 late gaps longest predicted trimmed")
    for i in range(1, 20):
        clip = f"clip{i}"
        _, events = replay(clip, tracker_cls=Trace)
        counts, gaps = metrics(events)
        print(clip, *counts)
        for flight, a, b in gaps:
            print("gap", clip, flight, a, b)
