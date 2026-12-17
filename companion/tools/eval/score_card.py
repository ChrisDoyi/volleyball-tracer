"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python score_card.py [--truth point_truth.json ...] [--details] [clips]

Game scorecard: does the score on screen end right? Replays each clip's saved
detections through the tracker, feeds the score events to extension/score.js
(through node, exactly as the extension does) and compares every point it
counted with who really won each rally.

Truth, per clip: {"rallies": [{"serve_t", "end_t", "server", "winner", "note"}]}
in serve order. A rally's point is due when the next rally is served, so a
rally is scored only if a later serve is in the clip and its winner is known.

Per point:
  right    the score gave the point to the winner
  wrong    it gave the point to the loser (silently wrong)
  asked    it didn't count the point and asked the viewer who won
  lost     it didn't count the point and didn't ask (silently missing)
Per clip:
  phantom  a point counted with no real point behind it (a false serve)
  extra ask  the viewer was asked about a point that never happened
  doubt    a "?" for a possible merged point or untracked video
"""
import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from replay_real import replay

HERE = Path(__file__).resolve().parent
MATCH = 2.5  # s between a truth serve (from 2 s stills) and the tracker's serve


def score_clip(clips):
    """Clip -> (events in the order the helper sent them, last frame time)."""
    feed = {}
    for clip in clips:
        _, events = replay(clip)
        kept = [e for e in events if e["type"] in
                ("serve_start", "serve_side", "serve_void", "serve_unvoid", "rally_end", "rally_resume", "score_gap")]
        from replay_real import load
        end = load(clip)["rows"][-1][0]
        feed[clip] = {"events": kept, "end": end}
    out = subprocess.run(["node", str(HERE / "score_card.cjs")], input=json.dumps(feed),
                         capture_output=True, text=True, check=True).stdout
    return feed, json.loads(out)


def due_points(rallies):
    """(time the point is due, winner) for each rally with a later serve."""
    points = []
    for a, b in zip(rallies, rallies[1:]):
        if b.get("serve_t") is None:
            continue  # the next serve wasn't seen in the clip
        points.append({"t": b["serve_t"], "winner": a.get("winner"), "rally_t": a["serve_t"]})
    return points


def match(points, history):
    """One-to-one by time, nearest first."""
    pairs = sorted(((abs(p["t"] - h["t"]), i, j) for i, p in enumerate(points)
                    for j, h in enumerate(history) if abs(p["t"] - h["t"]) <= MATCH))
    used_p, used_h, got = set(), set(), {}
    for _, i, j in pairs:
        if i not in used_p and j not in used_h:
            used_p.add(i)
            used_h.add(j)
            got[i] = j
    return got, used_h


def card(clip, truth, result):
    rallies = truth["rallies"]
    points = due_points(rallies)
    hist = [h for h in result["history"] if h["kind"] in ("point", "asked")]
    got, used = match(points, hist)
    counts = Counter()
    lines = []
    first = result.get("first")
    for i, p in enumerate(points):
        h = hist[got[i]] if i in got else None
        if h is None and (first is None or p["rally_t"] is None or p["rally_t"] < first - MATCH):
            verdict = "before first serve"  # the clip starts mid-game: nothing to score yet
        elif p["winner"] not in ("near", "far"):
            verdict = "winner unknown"
        elif h is None:
            verdict = "lost"
        elif h["kind"] == "asked":
            verdict = "asked"
        else:
            verdict = "right" if h["side"] == p["winner"] else "wrong"
        counts[verdict] += 1
        lines.append(f"  point due {p['t']:6.1f} s (rally served {p['rally_t'] if p['rally_t'] is None else round(p['rally_t'], 1)} s, won by {p['winner']}): "
                     f"{verdict}" + (f" [score {h['kind']} {h.get('side', '')} at {h['t']:.2f}]" if h else ""))
    for j, h in enumerate(hist):
        if j in used:
            continue
        kind = "phantom" if h["kind"] == "point" else "extra ask"
        counts[kind] += 1
        lines.append(f"  {kind}: score {h['kind']} {h.get('side', '')} at {h['t']:.2f} s with no real point due")
    counts["doubt"] = sum(h["kind"] == "doubt" for h in result["history"])
    true_near = sum(p["winner"] == "near" for p in points)
    true_far = sum(p["winner"] == "far" for p in points)
    return counts, lines, (true_near, true_far)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("clips", nargs="*")
    parser.add_argument("--truth", type=Path, action="append", default=[])
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    truth = {}
    for f in args.truth or [HERE / "point_truth.json"]:
        truth.update(json.loads(f.read_text()))
    clips = args.clips or sorted(truth, key=lambda c: int(c.replace("clip", "")))
    _, results = score_clip(clips)
    print("| Clip | Points | Right | Wrong | Asked | Lost | Phantom | Extra asks | Doubts | Score (true) |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    total = Counter()
    details = []
    for clip in clips:
        counts, lines, (tn, tf) = card(clip, truth[clip], results[clip])
        known = counts["right"] + counts["wrong"] + counts["asked"] + counts["lost"]
        total.update(counts)
        total["points"] += known
        r = results[clip]
        print(f"| {clip} | {known} | {counts['right']} | {counts['wrong']} | {counts['asked']} | {counts['lost']} | "
              f"{counts['phantom']} | {counts['extra ask']} | {counts['doubt']} | "
              f"{r['near']}-{r['far']}{' ?' if r['unsure'] else ''} ({tn}-{tf}) |")
        details.append(f"{clip}\n" + "\n".join(lines))
    t = total
    print(f"| Total | {t['points']} | {t['right']} | {t['wrong']} | {t['asked']} | {t['lost']} | "
          f"{t['phantom']} | {t['extra ask']} | {t['doubt']} | |")
    if t["points"]:
        silent = t["wrong"] + t["lost"] + t["phantom"]
        print(f"\nRight without asking: {t['right']}/{t['points']} ({100 * t['right'] / t['points']:.0f}%). "
              f"Silently wrong (wrong + lost + phantom): {silent}. Asked: {t['asked'] + t['extra ask']}.")
    if args.details:
        print("\n" + "\n\n".join(details))


if __name__ == "__main__":
    main()
