"""Usage: python speed_replay.py 2 truth.json court.webm (generate both with make_court_video.py, no gap)."""
import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np

COMPANION = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(COMPANION))
sys.path.insert(0, str(COMPANION / "tools"))
from synthetic import end_net
from whiteball_helper import WhiteBall
from vbtracer import court
from vbtracer.server import Session
from vbtracer.tracker import Tracker


def average_kmh(fit, duration):
    """Endpoint displacement divided by flight time, in km/h."""
    if duration <= 0:
        raise ValueError("Flight duration must be positive")
    end = court.simulate(fit.p0, fit.v0, [duration])[0]
    return float(np.linalg.norm(end - fit.p0) / duration * 3.6)


class SpeedComparisonTracker(Tracker):
    def _report_speed(self, seg, t_end, events):
        start = len(events)
        super()._report_speed(seg, t_end, events)
        for event in events[start:]:
            if event["type"] == "speed" and t_end > event["flight"]:
                _, fit, _, _ = self.last_fit
                event["average_kmh"] = average_kmh(fit, t_end - event["flight"])


def paired_speeds(truth, speeds):
    """Use the same one-to-one set of matched flights for both methods."""
    used = set()
    for flight in truth:
        choices = [(abs(event["flight"] - flight["t"]), i)
                   for i, event in enumerate(speeds) if i not in used
                   and abs(event["flight"] - flight["t"]) < 0.08 and "average_kmh" in event]
        if not choices:
            yield flight, None
            continue
        _, index = min(choices)
        used.add(index)
        yield flight, speeds[index]


def error_stats(errors):
    if not errors:
        return "— | — | —"
    return f"{np.median(np.abs(errors)):.2f}% | {max(map(abs, errors)):.2f}% | {np.std(errors):.2f} pp"


def report(truth, events):
    speeds = [e for e in events if e["type"] == "speed"]
    ends = [e for e in events if e["type"] in {"rally_end", "rally_resume"}]
    print("rally events", [(e["type"], round(e["t"], 2), e.get("why")) for e in ends])
    rows = list(paired_speeds(truth, speeds))
    errors = {}
    print("  time  label       off hand, true / fit     endpoint average, true / fit (km/h)")
    for fl, ev in rows:
        true_average = fl.get("average_kmh")
        truth_text = "—" if true_average is None else f"{true_average:.1f}"
        if ev is None:
            print(f'{fl["t"]:6.2f}  {fl["label"]:8s}    {fl["kmh"]:5.1f} / —          {truth_text} / —')
            continue
        print(f'{fl["t"]:6.2f}  {fl["label"]:8s}    {fl["kmh"]:5.1f} / {ev["kmh"]:4d}       {truth_text} / {ev["average_kmh"]:.1f}')
        by_method = errors.setdefault(fl["label"], ([], [], []))
        by_method[0].append(100 * (ev["kmh"] / fl["kmh"] - 1))
        if true_average:
            by_method[1].append(100 * (ev["average_kmh"] / true_average - 1))
        by_method[2].append(100 * (ev["average_kmh"] / fl["kmh"] - 1))
    matched = sum(ev is not None for _, ev in rows)
    print(f"\nMatched {matched}/{len(rows)} | Extra speed events {len(speeds) - matched}")
    print("\n| Label | Method and truth target | N | Median absolute error | Worst absolute error | SD of signed error |")
    print("|---|---|---:|---:|---:|---:|")
    for label in ("serve", "set", "attack"):
        for method, values in zip(("Arc fit vs off-hand truth", "Endpoint average vs average truth",
                                   "Endpoint average vs off-hand truth"), errors.get(label, ([], [], []))):
            print(f"| {label} | {method} | {len(values)} | {error_stats(values)} |")
    if any("average_kmh" not in fl for fl in truth):
        print("\nAverage truth is absent in this fixture. Regenerate video and truth with make_court_video.py.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", type=int)
    parser.add_argument("truth", type=Path)
    parser.add_argument("video", type=Path)
    args = parser.parse_args()
    if args.step < 1:
        parser.error("step must be at least 1")
    truth = json.loads(args.truth.read_text())
    session = Session(WhiteBall)
    session.tracker = SpeedComparisonTracker(session.tracker.cfg)
    session.configure({"aspect": 16 / 9, "net": [list(p) for p in end_net()]})
    mark = session.configure({"court": truth["corners"]})
    if not mark["ok"]:
        parser.error("synthetic court could not be calibrated")
    print("court", mark["ok"], mark["height_m"], mark["behind_net_m"], mark["net_height"])
    cap = cv2.VideoCapture(str(args.video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or fps <= 0:
        parser.error("could not read the synthetic video and its frame rate")
    frame = 0
    events = []
    try:
        while True:
            ok, img = cap.read()
            if not ok:
                break
            if frame % args.step == 0:
                ok, jpg = cv2.imencode(".jpg", cv2.resize(img, (960, 540)), [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    events.extend(session.process(frame / fps, jpg.tobytes()))
            frame += 1
    finally:
        cap.release()
    report(truth["flights"], events)


if __name__ == "__main__":
    main()
