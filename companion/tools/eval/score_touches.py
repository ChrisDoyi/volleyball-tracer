"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python score_touches.py labels.json clip14."""
import argparse
import json
import math
from pathlib import Path
import re
from statistics import median, pstdev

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


def match_touches(labels, tracked, window=0.2, label_shift=0.0):
    """Maximise the number of one-to-one matches, then minimise total timing error."""
    n, m = len(labels), len(tracked)
    best = [[(0, 0.0, ()) for _ in range(m + 1)] for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            choices = [best[i - 1][j], best[i][j - 1]]
            delta = abs(labels[i - 1] + label_shift - tracked[j - 1])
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
    completed, labels = [], []
    for t, kind in marks:
        if kind == "touch":
            labels.append(t)
        elif labels:
            completed.append((labels, t))
            labels = []

    offsets = []
    previous_end = -math.inf
    for human, end in completed:
        nearby = [t for t in times if previous_end < t <= end and t >= human[0] - 0.5]
        pairs, _, _ = match_touches(human, nearby, window=0.5)
        offsets.extend(tracked - labelled for labelled, tracked in pairs if abs(tracked - labelled) < 0.5)
        previous_end = end
    # The offset is tracker minus label. Add it to each label to remove
    # the reaction delay while keeping the original marks in the report.
    offset = median(offsets) if offsets else 0.0

    rallies, between = [], []
    previous_end = -math.inf
    for human, end in completed:
        start = human[0] + offset - 0.5
        if rallies:
            between.extend(t for t in times if previous_end < t < start and t <= end)
        touches = [t for t in times if previous_end < t <= end and t >= start]
        rallies.append((human, touches, *match_touches(human, touches, label_shift=offset)))
        previous_end = end
    return rallies, len(labels), offset, len(offsets), between


def report(rallies, incomplete, offset, pair_count, between):
    def format_times(values):
        return ", ".join(f"{t:.3f}" for t in values) or "—"

    lines = ["Times are original clip-relative seconds. Matching uses a ±0.20 s window after lag correction."]
    hits = found = labelled = 0
    residuals = []
    for i, (human, tracked, matched, extra, missed) in enumerate(rallies, 1):
        hits += len(matched)
        found += len(tracked)
        labelled += len(human)
        residuals.extend(b - (a + offset) for a, b in matched)
        pairs = ", ".join(f"{a:.3f} ↔ {b:.3f}" for a, b in matched) or "—"
        lines.append(f"Rally {i}: labelled {len(human)} [{format_times(human)}], "
                     f"tracker {len(tracked)} [{format_times(tracked)}], matched {len(matched)} [{pairs}], "
                     f"extra {len(extra)} [{format_times(extra)}], missed {len(missed)} [{format_times(missed)}]")
    spread = pstdev(residuals) if len(residuals) >= 2 else None
    spread_text = f"{spread:.3f} s" if spread is not None else "n/a"
    lag_text = f"{-offset:+.3f} s" if pair_count else "n/a"
    lines.insert(1, f"Reaction lag: {lag_text} (positive means labels were late, {pair_count} estimating pairs)"
                 f" | Matched timing spread (SD): {spread_text}")
    precision = f"{hits / found:.1%}" if found else "n/a"
    recall = f"{hits / labelled:.1%}" if labelled else "n/a"
    mean_extra = f"{(found - hits) / len(rallies):.2f}" if rallies else "n/a"
    lines.append(f"Between points: {len(between)} [{format_times(between)}]")
    lines.append(f"Unscored trailing labels: {incomplete}.")
    if spread is not None and spread > 0.12 + 1e-9:
        lines.append("Matched timing spread exceeds 0.12 s. The labels are too loose to score at this window.")
    else:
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
        _, events = replay(args.clip)
        result = score(marks, tracker_times(events))
        if not result[0]:
            raise ValueError("No complete labelled rallies in this clip. Mark touches with X and close each rally with Z.")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(report(*result))


if __name__ == "__main__":
    main()
