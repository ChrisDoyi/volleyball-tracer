"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python serve_voids.py clip{1..19}
How many detected serves the tracker calls void (no rally after them), against
the labels in serve_truth.json, and how many false serves still add a point."""
from collections import Counter
import json
from pathlib import Path
import sys

from replay_real import replay

TRUTH = json.loads((Path(__file__).resolve().parent / "serve_truth.json").read_text())


def main():
    counts = Counter()
    for clip in sys.argv[1:]:
        _, events = replay(clip)
        voids = {round(e["t"], 3) for e in events if e["type"] == "serve_void"}
        voids -= {round(e["t"], 3) for e in events if e["type"] == "serve_unvoid"}
        sides = {round(e["t"], 3): e["side"] for e in events if e["type"] == "serve_side"}
        for e in events:
            if e["type"] != "serve_start" or e["confidence"] == "missed serve":
                continue
            label = next((o for o in TRUTH.get(clip, {}).get("serves", []) if abs(o["t"] - e["t"]) < 0.1), {})
            real = {True: "real", False: "false", None: "unresolved"}[label.get("real")]
            void = round(e["t"], 3) in voids
            side = sides.get(round(e["t"], 3), e["side"])
            counts[f"{real} {'void' if void else 'kept'}"] += 1
            if real == "false" and not void:
                counts["false kept with a side (adds a point)" if side else "false kept, no side (asks)"] += 1
            if real == "real" and void:
                print("real serve called void:", clip, e["t"], "side", side)
    for key in sorted(counts):
        print(f"{key}: {counts[key]}")


if __name__ == "__main__":
    main()
