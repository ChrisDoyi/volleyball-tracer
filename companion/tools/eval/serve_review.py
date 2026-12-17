"""Usage: python serve_review.py {replay,sheets,report} --help (set VBRES=1280 and VB_TESTDATA for replay)."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

import cv2
import numpy as np

from replay_real import replay
from vbtracer.tracker import Tracker


class ServeReview(Tracker):
    def __init__(self, *args, **kwargs):
        self.receive_y = {}
        self.ratios = {}
        super().__init__(*args, **kwargs)

    def _label_end_view(self, t, before, after):
        if self.prev_label == "serve" and self.serve_check is not None:
            pivot = before[-1] if before else after[0] if after else None
            if pivot:
                self.receive_y[self.serve_check["t"]] = (pivot[2], self._tape_y(pivot[1]))
        return super()._label_end_view(t, before, after)

    def _whole_serve_side(self, flight):
        pts = sorted((p for s in self.segments.values() if s.flight_start_t == flight
                      for p in s.points if len(p) > 4 and p[4] > 0), key=lambda p: p[0])
        if len(pts) >= 6 and pts[-1][0] - pts[0][0] >= 0.3:
            k = max(2, len(pts) // 4)
            self.ratios[flight] = float(np.median([p[4] for p in pts[-k:]]) /
                                        np.median([p[4] for p in pts[:k]]))
        return super()._whole_serve_side(flight)


def collect(clip):
    tr, events = replay(clip, tracker_cls=ServeReview)
    segs = {}
    points = defaultdict(dict)
    crosses = set()
    verdicts = {e["t"]: e for e in events if e["type"] == "serve_side"}
    ends = sorted(e["t"] for e in events if e["type"] == "rally_end")
    for e in events:
        seg = e.get("seg")
        if e["type"] == "segment_start":
            segs[seg] = e["flight"]
        elif e["type"] == "point" and not e.get("pred") and seg in segs:
            points[segs[seg]][e["t"]] = [e["x"], e["y"]]
        elif e["type"] == "segment_end" and e.get("reason") == "net" and seg in segs:
            crosses.add(segs[seg])
    rows = []
    for e in events:
        if e["type"] != "serve_start" or e["confidence"] == "missed serve":
            continue
        t = e["t"]
        v = verdicts.get(t)
        frame = min(176, max(0, math.floor((t - 0.001) / 2) * 2))
        rows.append(dict(t=t, frame=frame, side=v["side"] if v else e["side"],
                         confidence=v["confidence"] if v else "no verdict",
                         readings=v["readings"] if v else [e["side"], None, None],
                         ratio=tr.ratios.get(t), receive_y=tr.receive_y.get(t),
                         crossing=t in crosses, net=tr.net_raw,
                         since_end=next((round(t - end, 3) for end in reversed(ends) if end < t), None),
                         points=[xy for _, xy in sorted(points[t].items())]))
    return rows


def sheets(review, data, output):
    output.mkdir(parents=True, exist_ok=True)
    for clip, rows in review.items():
        pairs = []
        for row in rows:
            tiles = []
            for offset in (0, 2):
                stamp = row["frame"] + offset
                path = data / clip / "frames" / f"t_{stamp:03}.0.jpg"
                pic = cv2.imread(str(path)) if path.exists() else None
                if pic is None:
                    pic = np.zeros((360, 640, 3), dtype=np.uint8)
                    cv2.putText(pic, "STILL MISSING", (32, 80), 0, 1, (220, 220, 220), 2)
                h, w = pic.shape[:2]
                if offset == 0 and row["points"]:
                    pts = np.round(np.array(row["points"]) * [w, h]).astype(np.int32)
                    cv2.polylines(pic, [pts], False, (0, 192, 255), 1, cv2.LINE_AA)
                    cv2.circle(pic, tuple(pts[0]), 5, (60, 255, 60), 2)
                    cv2.circle(pic, tuple(pts[-1]), 4, (255, 210, 0), 2)
                pic = cv2.resize(pic, (480, 270), interpolation=cv2.INTER_AREA)
                pic = cv2.copyMakeBorder(pic, 24, 0, 0, 0, cv2.BORDER_CONSTANT)
                cv2.putText(pic, f'{clip} | {row["t"]:.3f} s | still {stamp} s',
                            (8, 17), 0, 0.51, (255, 255, 255), 1, cv2.LINE_AA)
                tiles.append(pic)
            pairs.append(cv2.hconcat(tiles))
        for i in range(0, len(pairs), 4):
            cv2.imwrite(str(output / f"{clip}-{i // 4 + 1}.jpg"), cv2.vconcat(pairs[i:i + 4]))


def report(review, truth):
    print("| Clip | Real | False | Unresolved | Right | Wrong | Side unknown |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    all_counts, broad, narrow, no_reading = Counter(), Counter(), Counter(), Counter()
    for clip, rows in review.items():
        labels = {label["t"]: label for label in truth[clip]["serves"]}
        counts = Counter()
        for row in rows:
            label = labels[row["t"]]
            kind = "real" if label["real"] is True else "false" if label["real"] is False else "unresolved"
            counts[kind] += 1
            if kind == "real":
                if label["side"] is None or row["side"] is None:
                    counts["side unknown"] += 1
                else:
                    counts["right" if row["side"] == label["side"] else "wrong"] += 1
            ratio = row["ratio"]
            if not row["crossing"] and (ratio is None or 0.8 <= ratio <= 1.25):
                broad[kind] += 1
                if (row["confidence"] == "no reading" and
                        row["since_end"] is not None and row["since_end"] <= 0.15):
                    narrow[kind] += 1
            if row["confidence"] == "no reading":
                no_reading[kind] += 1
        all_counts.update(counts)
        keys = ("real", "false", "unresolved", "right", "wrong", "side unknown")
        print("| " + " | ".join([clip, *(str(counts[k]) for k in keys)]) + " |")
    print("| " + " | ".join(["Total", *(str(all_counts[k]) for k in keys)]) + " |")
    print("\nNo reading:", dict(no_reading))
    print("No crossing and no decisive size change:", dict(broad))
    print("Also no reading and ≤0.15 s since rally end:", dict(narrow))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("replay")
    run.add_argument("output", type=Path)
    run.add_argument("clips", nargs="+")
    sheet = sub.add_parser("sheets")
    sheet.add_argument("review", type=Path)
    sheet.add_argument("data", type=Path)
    sheet.add_argument("output", type=Path)
    summary = sub.add_parser("report")
    summary.add_argument("review", type=Path)
    summary.add_argument("truth", type=Path)
    args = parser.parse_args()
    if args.command == "replay":
        results = {}
        for clip in args.clips:
            results[clip] = collect(clip)
            args.output.write_text(json.dumps(results))
            print(clip, len(results[clip]), flush=True)
    elif args.command == "sheets":
        sheets(json.loads(args.review.read_text()), args.data, args.output)
    else:
        report(json.loads(args.review.read_text()), json.loads(args.truth.read_text()))


if __name__ == "__main__":
    main()
