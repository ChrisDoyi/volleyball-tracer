"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python touch_candidates.py clip{1..19} --csv candidates.csv > touch_candidates.md."""
import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass, field
import math
from pathlib import Path
import re
from statistics import median

import numpy as np

from replay_real import COMPANION, DATA, replay


@dataclass
class Flight:
    t: float
    rally: int
    points: dict = field(default_factory=dict)
    end: float | None = None
    kinds: list = field(default_factory=list)
    turn: float | None = None
    joined_rms: float | None = None
    split_rms: float | None = None

    @property
    def duration(self):
        return (self.end if self.end is not None else max(self.points, default=self.t)) - self.t


def read_flights(events):
    dropped = {ev["seg"] for ev in events if ev["type"] == "drop"}
    flights, segments = {}, {}
    for ev in events:
        seg = ev.get("seg")
        if seg in dropped:
            continue
        if ev["type"] == "segment_start":
            key = (ev["rally"], ev["flight"])
            segments[seg] = flights.setdefault(key, Flight(ev["flight"], ev["rally"]))
        elif seg in segments:
            flight = segments[seg]
            if ev["type"] == "point" and not ev.get("pred"):
                flight.points[ev["t"]] = (ev["t"], ev["x"], ev["y"])
            elif ev["type"] == "segment_end":
                flight.end = max(ev["t"], flight.end if flight.end is not None else flight.t)
    return sorted(flights.values(), key=lambda f: f.t)


def touches_shown(events):
    """Reproduce content.js's rally counter during straight-through live playback."""
    rallies, segments = [], {}
    for ev in events:
        kind, seg = ev["type"], ev.get("seg")
        if kind == "reset":
            segments.clear()
        if kind == "segment_start":
            segments[seg] = ev
            if abs(ev["t"] - ev["flight"]) > 0.002:
                continue
        if kind == "drop":
            ev = segments.pop(seg, None)
            if ev is None or abs(ev["t"] - ev["flight"]) >= 0.002:
                continue
        if kind not in {"segment_start", "drop", "floor", "rally_end", "rally_resume"}:
            continue
        t = ev["t"]
        r = next((row for row in reversed(rallies) if row["start"] <= t), None)
        if kind == "segment_start":
            if ev["label"] == "serve" or r is None or (r["closed"] and t > r["last"] + 0.5):
                if not any(abs(row["start"] - t) < 0.5 for row in rallies):
                    rallies.append(dict(start=t, last=t, count=1, floor=math.inf, closed=False))
                    rallies.sort(key=lambda row: row["start"])
            elif not r["closed"] and t > r["last"] + 0.05 and t <= r["floor"] - 0.02:
                r["count"] += 1
                r["last"] = t
        elif r is not None:
            if kind == "floor":
                r["floor"] = min(r["floor"], t)
            elif kind in {"rally_end", "rally_resume"}:
                r["closed"] = kind == "rally_end"
            elif kind == "drop" and r["count"] > 1 and t <= r["floor"] - 0.02:
                r["count"] -= 1
    return sum(r["count"] for r in rallies)


def velocity(points, aspect):
    a, b = points[0], points[-1]
    return complex((b[1] - a[1]) * aspect, b[2] - a[2]) / (b[0] - a[0])


def turn_angle(before, after, aspect):
    if min(len(before), len(after)) < 4 or not 0 <= after[0][0] - before[-1][0] <= 0.10:
        return None
    a, b = velocity(before[-4:], aspect), velocity(after[:4], aspect)
    if min(abs(a), abs(b)) <= 0.15 or not 0.7 < abs(b / a) < 1.3:
        return None
    return abs(math.degrees(math.atan2((b / a).imag, (b / a).real)))


def rmse(points):
    arr = np.asarray(points)
    times = arr[:, 0] - arr[0, 0]
    pos = arr[:, 1:3]
    design = np.column_stack((np.ones(len(times)), times, times**2))
    residuals = pos - design @ np.linalg.lstsq(design, pos, rcond=None)[0]
    return float(np.sqrt(np.mean(np.sum(residuals**2, axis=1))))


def fit_boundary(before, after):
    """Return joined and split RMS in pixels, without duplicating the contact sample."""
    before = [p for p in before if p[0] < after[0][0] - 0.001][-6:]
    after = after[:6]
    if min(len(before), len(after)) < 4:
        return None
    split = math.sqrt((len(before) * rmse(before)**2 + len(after) * rmse(after)**2)
                      / (len(before) + len(after)))
    return rmse(before + after), split


def depth_reversal():
    """A known contact that can appear continuous when projected into the image."""
    import sys

    sys.path.insert(0, str(Path(COMPANION) / "tools"))
    from synthetic import DEFAULT_CAM, G_M, project

    position = np.asarray([0.0, 2.8, 9.0])
    ray = position - DEFAULT_CAM["pos"]
    ray /= np.linalg.norm(ray)
    before, after = [], []
    for frame in range(-5, 7):
        t = frame / 30
        velocity = np.asarray([0.0, 5.0, 0.0]) + (6 if frame < 0 else -6) * ray
        x, y, _ = project(*(position + t * velocity + [0, -0.5 * G_M * t**2, 0]))
        (before if frame < 0 else after).append((t, x * 1280, y * 720))
    return fit_boundary(before, after)


def point_motion(points, aspect):
    for a, b in zip(points, points[1:]):
        if 0 < b[0] - a[0] <= 0.1:
            yield b, abs(velocity((a, b), aspect))


def classify(flights, events, net, aspect):
    ends = []
    for ev in events:
        if ev["type"] == "rally_end":
            ends.append(ev["t"])
        elif ev["type"] == "rally_resume" and ev["end"] in ends:
            ends.remove(ev["end"])

    groups = defaultdict(list)
    for f in flights:
        groups[f.rally].append(f)
    for group in groups.values():
        prior = []
        motions = [list(point_motion(sorted(f.points.values()), aspect)) for f in group]
        speeds = [speed for motion in motions for _, speed in motion]
        typical = median(speeds) if speeds else None
        end = min((t for t in ends if t >= group[0].t), default=None)
        if end is not None:
            # Guard against borrowing the next rally's end when the clip never
            # emitted an end for this rally.
            next_start = next((f.t for f in flights if f.t > group[0].t and f.rally != group[0].rally), math.inf)
            if end >= next_start:
                end = None
        low_slow = None
        for f, motion in zip(group, motions):
            samples = sorted(f.points.values())
            if f.duration < 0.25 or len(samples) <= 7:
                f.kinds.append("a")
            f.turn = turn_angle(prior, samples, aspect)
            if f.turn is not None and f.turn <= 5:
                f.kinds.append("b")
                def scale(points):
                    return [(t, x * aspect * 720, y * 720) for t, x, y in points]
                fit = fit_boundary(scale(prior), scale(samples))
                if fit:
                    f.joined_rms, f.split_rms = fit
            if end is not None and low_slow is not None and low_slow < f.t <= end:
                f.kinds.append("c")
            if end is not None and typical is not None:
                for (t, x, y), speed in motion:
                    left, right = net
                    tape_y = left[1] + (x - left[0]) * (right[1] - left[1]) / (right[0] - left[0])
                    if end - 2 <= t <= end and y > tape_y and speed < typical - 1e-9:
                        low_slow = t
                        break
            prior = samples
    return len(groups)


def video_location(notes):
    match = re.search(r"YouTube:\s*(\S+).*?\bstretch\s+(\d+(?::\d+)+)", notes)
    if not match:
        raise ValueError("Expected a YouTube URL and stretch start in NOTES.md")
    url, stamp = match.groups()
    seconds = 0
    for part in stamp.split(":"):
        seconds = seconds * 60 + int(part)
    return url, seconds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+")
    parser.add_argument("--csv", type=Path, help="Write every flagged flight and its measurements")
    args = parser.parse_args()
    table, rows = [], []
    for clip in args.clips:
        tracker, events = replay(clip)
        flights = read_flights(events)
        rallies = classify(flights, events, tracker.net_raw, tracker.cfg.aspect)
        flagged = [f for f in flights if f.kinds]
        table.append((clip, rallies, len(flights), touches_shown(events),
                      *(sum(k in f.kinds for f in flagged) for k in "abc"), len(flagged)))
        url, offset = video_location((Path(DATA) / clip / "NOTES.md").read_text())
        for f in flagged:
            rows.append((clip, f.rally, f.t, round(f.duration, 4), len(f.points), "".join(f.kinds),
                         f.turn, f.joined_rms, f.split_rms, f"{url}&t={max(0, math.floor(offset + f.t - 2))}s"))
    if args.csv:
        with args.csv.open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("clip", "rally", "time", "duration", "sightings", "kinds", "turn_degrees",
                             "joined_rms_px", "split_rms_px", "url"))
            writer.writerows(rows)

    print("# Touch candidates\n")
    print("Rallies are tracker groups. Touches shown reproduces the extension's live rally counter.")
    print("A flight can meet several criteria. The total counts each flagged flight once.\n")
    print("| Clip | Rallies | Flights | Touches shown | (a) Short or sparse | (b) Small turn | (c) After low and slow | Total suspects |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for row in table + [("Total", *(sum(row[i] for row in table) for i in range(1, 8)))]:
        print("| " + " | ".join(map(str, row)) + " |")
    print("\n- (a) Under 0.25 s or at most seven non-predicted sightings.")
    print("- (b) At most 5° change over four sightings per side, within 0.10 s and with less than 30% speed change.")
    print("- (c) A flight starts after a below-tape sighting moving slower than the rally's median, within the last two seconds before a retained rally end.")
    print("\n## Examples\n")
    # Spread the examples over clips with both direction changes and low endings.
    ranked = sorted(rows, key=lambda row: (0 if "c" in row[5] else 1 if "b" in row[5] else 2, row[0], row[2]))
    chosen = []
    for category, count in (("c", 3), ("b", 5), ("a", 2)):
        for row in ranked:
            if category in row[5] and all(other[0] != row[0] for other in chosen):
                chosen.append(row)
                count -= 1
                if count == 0:
                    break
    for clip, _, t, _, _, kinds, *rest in chosen:
        print(f"- {clip} at {t:.3f} s, {', '.join(kinds)}. [Watch from two seconds earlier]({rest[-1]}).")
    joined, split = depth_reversal()
    print(f"\nSynthetic depth reversal: joined RMS {joined:.2f} px, split RMS {split:.2f} px. A real contact can still fit one path in the image.")


if __name__ == "__main__":
    main()
