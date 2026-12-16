"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python score_replay.py clip{1..19} [--truth serve_stills.json]."""
import argparse
from collections import Counter
import json
from pathlib import Path

from replay_real import replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+")
    parser.add_argument("--truth", type=Path)
    args = parser.parse_args()
    truth = json.loads(args.truth.read_text()) if args.truth else {}
    print("| Clip | Serves found | Right | Wrong | Side unknown | Clear side unverified | Visually supported missed boundaries |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    details = []
    for clip in args.clips:
        _, events = replay(clip)
        serves = [e for e in events if e["type"] == "serve_start" and e["confidence"] != "missed serve"]
        missed = [e for e in events if e["type"] == "serve_start" and e["confidence"] == "missed serve"]
        review = truth.get(clip, {})
        observations = review.get("serves", [])
        counts = Counter()
        for ev in serves:
            side = ev["side"]
            observed = next((o["side"] for o in observations if abs(o["t"] - ev["t"]) < 0.10), None)
            result = "unknown" if side is None else "unverified" if observed is None else "right" if side == observed else "wrong"
            counts[result] += 1
            details.append(f"{clip} {ev['t']:.3f} {side or '?'} ({ev['confidence']}) {result}")
        gaps = [e for e in events if e["type"] in {"rally_resume", "score_gap"}]
        details.append(f"{clip} missed-serve groups: {[round(e['t'], 2) for e in missed]}; uncertain breaks: {[round(e['t'], 2) for e in gaps]}")
        stops = review.get("missed_boundaries")
        print(f"| {clip} | {len(serves)} | {counts['right']} | {counts['wrong']} | "
              f"{counts['unknown']} | {counts['unverified']} | {stops if stops is not None else 'unverified'} |")
    print("\n" + "\n".join(details))


if __name__ == "__main__":
    main()
