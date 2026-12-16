"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python scout_skips.py [frame_spacing_s]
Simulate Rallies only (8x scouting after each rally end) on saved detections and
count whole rallies skipped and stops with no rally after them."""
import bisect
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from replay_real import load, replay  # noqa: E402
from vbtracer.server import Session  # noqa: E402
from vbtracer.tracker import Candidate  # noqa: E402


def clip_stats(clip, dt):
    d = load(clip)
    h, rows = d["header"], d["rows"]
    ts = [r[0] for r in rows]
    _, ev = replay(clip)
    dropped = {e["seg"] for e in ev if e["type"] == "drop"}
    flights = sorted({e["flight"] for e in ev if e["type"] == "segment_start" and e["seg"] not in dropped})
    serves = sorted(e["t"] for e in ev if e["type"] == "serve_start")
    ends = sorted(e["t"] for e in ev if e["type"] == "rally_end")
    # A rally here is a serve followed by 4+ flights before the next rally end.
    rallies = [(s, next((x for x in ends if x > s), 1e9)) for s in serves]
    rallies = [(s, e) for s, e in rallies if sum(1 for f in flights if s - 0.01 <= f <= e) >= 4]
    out = {"rallies": len(rallies), "skipped": 0, "stops": 0, "false_stops": 0, "examples": []}
    t = 0.0
    while True:
        end = next((x for x in ends if x > t + 0.5), None)
        if end is None:
            break
        floor = end + 2.5  # the extension waits 2.5 s with no ball first
        s = Session(lambda: (lambda frame: []))
        s.configure({"aspect": h["width"] / h["height"], "net": h["net"]})
        x, hit = floor, None
        while x < ts[-1]:
            i = min(bisect.bisect_left(ts, x), len(rows) - 1)
            if s.scout(rows[i][0], [Candidate(a, b, sc, size=sz) for a, b, sz, sc in rows[i][1]]):
                hit = rows[i][0]
                break
            x += dt
        if hit is None:
            break
        target = max(floor, hit - 2.5)
        out["stops"] += 1
        for rs, re_ in rallies:
            if floor < rs and re_ < target:
                out["skipped"] += 1
                out["examples"].append(round(rs, 1))
        if not any(target - 0.5 <= rs <= hit + 6 for rs, _ in rallies):
            out["false_stops"] += 1
        t = target
    return out


def main():
    dt = float(sys.argv[1]) if len(sys.argv) > 1 else 0.4
    total = {"rallies": 0, "skipped": 0, "stops": 0, "false_stops": 0}
    for n in range(1, 20):
        clip = f"clip{n}"
        o = clip_stats(clip, dt)
        print(clip, {k: o[k] for k in total}, "skipped rallies at", o["examples"] or "-")
        for k in total:
            total[k] += o[k]
    print(f"Frame spacing {dt} s:", total)


if __name__ == "__main__":
    main()
