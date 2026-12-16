"""Offline mode: run the tracer on a video file and write a copy with tracers
drawn in, plus a JSON file of touches and air times. Handy for testing
accuracy on downloaded clips.

    python -m vbtracer.process_video match.mp4 out.mp4 --net 0.5,0.2,0.5,0.8
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

import cv2

from .detectors import make_detector
from .render import Overlay
from .tracker import Tracker, TrackerConfig


def parse_net(s: str | None):
    if not s:
        return None
    v = [float(x) for x in s.split(",")]
    if len(v) != 4:
        raise SystemExit("--net needs x1,y1,x2,y2 (fractions of the frame)")
    return ((v[0], v[1]), (v[2], v[3]))


def run(inp, out, detector="auto", model=None, device=None, net=None, width=None, fade=1.0, max_seconds=None):
    cap = cv2.VideoCapture(inp)
    if not cap.isOpened():
        raise SystemExit(f"Can't open {inp}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    writer = cv2.VideoWriter(out, cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H)) if out else None

    det = make_detector(detector, model, device)
    if width is None:
        from .server import default_width

        width = default_width(det)
    width = min(width, W)  # never blow the picture up
    tracker = Tracker(TrackerConfig(aspect=W / H, start_score=getattr(det, "start_score", 0.0)), net=net)
    overlay = Overlay(fade_seconds=fade)
    all_events = []
    small_h = int(round(width * H / W))
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = i / fps
        if max_seconds is not None and t > max_seconds:
            break
        small = cv2.resize(frame, (width, small_h), interpolation=cv2.INTER_AREA)
        events = tracker.update(t, det(small))
        all_events.extend(events)
        overlay.apply(events)
        if writer:
            writer.write(overlay.draw(frame, t))
        i += 1
    cap.release()
    if writer:
        writer.release()
    flights = tracker.flights()
    return {"fps": fps, "frames": i, "flights": flights, "events": all_events}


def main():
    p = argparse.ArgumentParser(description="Draw ball tracers onto a volleyball video file")
    p.add_argument("input")
    p.add_argument("output", nargs="?", help="output video (.mp4); omit to only print stats")
    p.add_argument("--detector", default="auto", choices=["auto", "yolo", "motion"])
    p.add_argument("--model", default=None)
    p.add_argument("--device", default=None)
    p.add_argument("--net", default=None, help="net line as x1,y1,x2,y2 in 0..1 frame fractions")
    p.add_argument("--width", type=int, default=None, help="detection width in pixels (default: up to 1280 on an NVIDIA GPU, else 960)")
    p.add_argument("--fade", type=float, default=1.0, help="seconds a tracer takes to fade")
    p.add_argument("--json", default=None, help="write touches and events to this JSON file")
    args = p.parse_args()

    res = run(args.input, args.output, args.detector, args.model, args.device, parse_net(args.net), args.width, args.fade)
    counts = Counter(f["label"] for f in res["flights"])
    print(f"Processed {res['frames']} frames at {res['fps']:.1f} fps")
    print(f"Touches with air time: {len(res['flights'])}  {dict(counts)}")
    for f in res["flights"][:30]:
        print(f"  rally {f['rally']:>3}  {f['label']:<8} at {f['start']:7.2f}s  air {f['air_time']:.2f}s")
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(res, fh)


if __name__ == "__main__":
    main()
