"""Usage: python serve_ties.py serve-review.json serve_truth.json."""
import argparse
from collections import Counter
import json
from pathlib import Path


def majority(readings):
    votes = Counter(side for side in readings if side)
    if not votes:
        return None
    side, count = votes.most_common(1)[0]
    return side if count * 2 > votes.total() else None


def variants(row):
    start, whole, receive = row["readings"]
    ratio = row["ratio"]
    relaxed = whole
    if whole is None and ratio is not None:
        relaxed = "near" if ratio < 0.90 else "far" if ratio > 1.12 else None
    height = None
    if row["receive_y"] is not None:
        y, tape = row["receive_y"]
        delta = y - tape
        height = "far" if delta >= 0.12 else "near" if abs(delta) <= 0.04 else None
    return majority([start, relaxed, receive]), height


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("truth", type=Path)
    args = parser.parse_args()
    data = json.loads(args.review.read_text())
    truth = json.loads(args.truth.read_text())
    counts = Counter()
    print("| Clip | Time | Reviewed | Start | Whole | Receive | Relaxed size verdict | Height reading |")
    print("|---|---:|---|---|---|---|---|---|")
    for clip, rows in data.items():
        labels = {r["t"]: r for r in truth[clip]["serves"]}
        for row in rows:
            if row["confidence"] != "readings disagree":
                continue
            label = labels[row["t"]]
            reviewed = label["side"] or ("false" if label["real"] is False else "unresolved")
            relaxed, height = variants(row)
            counts["ties"] += 1
            counts[reviewed] += 1
            for name, answer in (("relaxed", relaxed), ("height", height)):
                if answer:
                    counts[f"{name} calls"] += 1
                    counts[f"{name} calls {reviewed}"] += 1
            print("| " + " | ".join([clip, f'{row["t"]:.3f}', reviewed,
                                    *(x or "—" for x in row["readings"]), relaxed or "—", height or "—"]) + " |")
    print("\n", dict(counts))


if __name__ == "__main__":
    main()
