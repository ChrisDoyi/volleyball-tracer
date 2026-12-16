"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python score_touches.py labels.json clip14."""
import argparse
import json
import math
from pathlib import Path
import re

from replay_real import DATA, RES, load, replay


def clip_location(notes):
    match = re.search(r"YouTube:\s*https?://\S+[?&]v=([\w-]+).*?\bstretch\s+(\d+(?::\d+)+)", notes)
    if not match:
        raise ValueError("Expected the video ID and stretch start in NOTES.md")
    video_id, timestamp = match.groups()
    offset = 0
    for part in timestamp.split(":"):
        offset = offset * 60 + int(part)
    return video_id, offset


def load_labels(path, video_id, offset, duration):
    data = json.loads(Path(path).read_text())
    if data.get("video_id") != video_id:
        raise ValueError("The labels belong to a different video")
    marks = []
    for mark in data["marks"]:
        t, kind = mark["t"], mark["kind"]
        if type(t) not in (int, float) or not math.isfinite(t) or t < 0 or kind not in {"touch", "point_over"}:
            raise ValueError(f"Invalid mark {mark!r}")
        if offset <= t <= offset + duration:
            marks.append((t - offset, kind))
    return sorted(marks, key=lambda mark: mark[0])


def tracker_times(events):
    dropped = {event["seg"] for event in events if event["type"] == "drop"}
    return sorted({event["flight"] for event in events
                   if event["type"] == "segment_start" and event["seg"] not in dropped
                   and abs(event["flight"] - event["t"]) <= 0.002})


def match_touches(labels, tracked, window=0.15):
    """Maximise the number of one-to-one matches, then minimise total timing error."""
    n, m = len(labels), len(tracked)
    best = [[(0, 0.0, ()) for _ in range(m + 1)] for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            choices = [best[i - 1][j], best[i][j - 1]]
            delta = abs(labels[i - 1] - tracked[j - 1])
            if delta <= window + 1e-9:
                count, cost, pairs = best[i - 1][j - 1]
                choices.append((count + 1, cost + delta, (*pairs, (i - 1, j - 1))))
            best[i][j] = max(choices, key=lambda result: (result[0], -result[1]))
    pairs = best[n][m][2]
    matched_labels = {i for i, _ in pairs}
    matched_tracked = {j for _, j in pairs}
    return ([(labels[i], tracked[j]) for i, j in pairs],
            [t for j, t in enumerate(tracked) if j not in matched_tracked],
            [t for i, t in enumerate(labels) if i not in matched_labels])


def score(marks, times):
    """Human point-over marks close the scored windows. Ignore the unfinished tail."""
    rallies, labels = [], []
    remaining = iter(times)
    next_touch = next(remaining, None)
    for t, kind in marks:
        if kind == "touch":
            labels.append(t)
            continue
        touches = []
        while next_touch is not None and next_touch <= t + 1e-9:
            touches.append(next_touch)
            next_touch = next(remaining, None)
        rallies.append((labels, touches, *match_touches(labels, touches)))
        labels = []
    return rallies, len(labels)


def report(rallies, incomplete):
    def format_times(values):
        return ", ".join(f"{t:.3f}" for t in values) or "—"

    lines = ["Times are clip-relative seconds. Windows start at clip start or the previous point-over mark."]
    hits = found = labelled = 0
    for i, (human, tracked, matched, extra, missed) in enumerate(rallies, 1):
        hits += len(matched)
        found += len(tracked)
        labelled += len(human)
        pairs = ", ".join(f"{a:.3f} ↔ {b:.3f}" for a, b in matched) or "—"
        lines.append(f"Rally {i}: labelled {len(human)} [{format_times(human)}], "
                     f"tracker {len(tracked)} [{format_times(tracked)}], matched {len(matched)} [{pairs}], "
                     f"extra {len(extra)} [{format_times(extra)}], missed {len(missed)} [{format_times(missed)}]")
    precision = f"{hits / found:.1%}" if found else "n/a"
    recall = f"{hits / labelled:.1%}" if labelled else "n/a"
    mean_extra = f"{(found - hits) / len(rallies):.2f}" if rallies else "n/a"
    lines.append(f"Unscored trailing labels: {incomplete}.")
    lines.append(f"Precision {precision} | Recall {recall} | Mean extra touches per rally {mean_extra}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", type=Path)
    parser.add_argument("clip")
    args = parser.parse_args()
    try:
        if RES != "1280":
            raise ValueError("Set VBRES=1280 to score detections from test-data")
        video_id, offset = clip_location((Path(DATA) / args.clip / "NOTES.md").read_text())
        duration = load(args.clip)["rows"][-1][0]
        marks = load_labels(args.labels, video_id, offset, duration)
        if not any(kind == "point_over" for _, kind in marks):
            raise ValueError("No point-over marks in this clip. Label complete rallies with Z.")
        _, events = replay(args.clip)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(report(*score(marks, tracker_times(events))))


if __name__ == "__main__":
    main()
