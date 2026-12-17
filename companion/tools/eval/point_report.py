"""Usage: python point_report.py > point_report.md"""
import json
from pathlib import Path


def matches(t, starts):
    return any(abs(t - start) <= 2.5 for start in starts)


def report():
    base = Path(__file__).parent
    data = json.loads((base / "point_truth.json").read_text())
    tracker = json.loads((base / "serve_truth.json").read_text())
    print("Clip | Rows | Near | Far | Winners | Likely | Guess | Missing | Unresolved as real | Unresolved as false")
    print("---|" * 9 + "---")
    for clip, group in data.items():
        rows = group["rallies"]
        starts = tracker[clip]["serves"]
        real = [r["serve_t"] for r in rows if r["server"]]
        missing = sum(not matches(t, [s["t"] for s in starts]) for t in real)
        sides = [r["server"] for r in rows]
        conf = [r["confidence"] for r in rows]
        unresolved = [s["t"] for s in starts if s["real"] is None]
        decisions = [", ".join(str(t) for t in unresolved if matches(t, real) == flag) or "-"
                     for flag in (True, False)]
        print(clip, len(rows), sides.count("near"), sides.count("far"),
              sum(bool(r["winner"]) for r in rows), conf.count("likely"), conf.count("guess"),
              missing, *decisions, sep=" | ")


if __name__ == "__main__":
    report()
