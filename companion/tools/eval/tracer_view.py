"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python tracer_view.py [--latency 0.1] [clips]

What the overlay draws, frame by frame: replays each clip's saved detections
through the tracker, plays the events into extension/tracer.js (through node,
exactly as content.js draws them; events reach the page --latency seconds
after their frame) and checks the lines against the ball.

The ball's path is taken from the sightings of the flights the tracker kept,
joined straight across short gaps (at most 0.4 s, e.g. hidden by a player).

Per clip, over frames with the ball in flight:
  on ball   a line's tip is within 0.04 picture heights of the ball
  no line   no line is drawn at all (flight not shown yet, or out of the picture)
  off path  the bright last 0.3 s of some line strays 0.05-0.15 from the path
            (within 0.3 s of the same moment), e.g. through a player at a touch
  tip       median / 90th percentile distance from the nearest tip to the ball
  false     frames (any) with a line more than 0.15 from any ball path
"""
import argparse
import json
import subprocess
from pathlib import Path

from replay_real import Tracker, load, replay

HERE = Path(__file__).resolve().parent


class Timed(Tracker):
    def update(self, t, candidates):
        events = super().update(t, candidates)
        for e in events:
            e["arrival"] = t
        return events + [{"type": "frame", "arrival": t}]


def truth_of(events):
    """Sightings of the flights that were kept: [t, x, y, flight] sorted."""
    dropped = {e["seg"] for e in events if e["type"] == "drop"}
    trims = {round(e["t"], 6) for e in events if e["type"] == "trim"}
    flight, first = {}, {}
    rows = []
    for e in events:
        if e["type"] == "segment_start":
            flight[e["seg"]] = e["flight"]
        elif e["type"] == "point" and not e.get("pred") and e["seg"] not in dropped and e["seg"] in flight:
            seg = e["seg"]
            is_first = seg not in first
            first.setdefault(seg, e["t"])
            if is_first and round(e["t"], 6) in trims:
                continue  # guessed contact of a hidden touch, not a sighting
            rows.append([e["t"], e["x"], e["y"], flight[seg]])
    rows.sort()
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--latency", type=float, default=0.0)
    parser.add_argument("clips", nargs="*")
    args = parser.parse_args()
    clips = args.clips or [f"clip{i}" for i in range(1, 20)]
    feed = {}
    for clip in clips:
        _, events = replay(clip, tracker_cls=Timed)
        d = load(clip)
        h = d["header"]
        feed[clip] = {"events": events, "frames": [r[0] for r in d["rows"]], "truth": truth_of(events),
                      "aspect": h["width"] / h["height"], "latency": args.latency}
    out = subprocess.run(["node", str(HERE / "tracer_view.cjs")], input=json.dumps(feed),
                         capture_output=True, text=True, check=True).stdout
    res = json.loads(out)
    print("| Clip | Flight frames | On ball | No line | Off path | Tip median | Tip p90 | False |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    tot = dict(frames=0, onBall=0, noLine=0, offInk=0, falseInk=0)
    pct = lambda a, b: f"{100 * a / b:.0f}%" if b else "-"
    for clip in clips:
        r = res[clip]
        for k in tot:
            tot[k] += r[k]
        print(f"| {clip} | {r['frames']} | {pct(r['onBall'], r['frames'])} | {pct(r['noLine'], r['frames'])} ({pct(r['notYet'], r['frames'])} not yet) | "
              f"{pct(r['offInk'], r['frames'])} | {r['medianTip'] or 0:.3f} | {r['p90Tip'] or 0:.3f} | {r['falseInk']} |")
    print(f"| Total | {tot['frames']} | {pct(tot['onBall'], tot['frames'])} | {pct(tot['noLine'], tot['frames'])} | "
          f"{pct(tot['offInk'], tot['frames'])} | | | {tot['falseInk']} |")


if __name__ == "__main__":
    main()
