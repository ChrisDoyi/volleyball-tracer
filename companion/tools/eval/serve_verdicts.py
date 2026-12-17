"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python serve_verdicts.py clip{1..19}
Counts how many detected serves get a serving side (the verdict the score uses),
why, and how many match the hand-checked serves in serve_stills.json."""
import sys, json
from collections import Counter
sys.path[:0] = [str(__import__("pathlib").Path(__file__).resolve().parent), str(__import__("pathlib").Path(__file__).resolve().parents[2])]
from replay_real import replay
T = json.load(open(str(__import__("pathlib").Path(__file__).resolve().parent / "serve_stills.json")))
C = Counter()
for clip in sys.argv[1:]:
    tr, ev = replay(clip)
    v = {round(e["t"], 3): e for e in ev if e["type"] == "serve_side"}
    for e in ev:
        if e["type"] != "serve_start" or e["confidence"] == "missed serve": continue
        c = v.get(round(e["t"], 3))
        side = c["side"] if c else e["side"]
        C["serves"] += 1
        C["known" if side else "unknown"] += 1
        C["why:" + (c["confidence"] if c else "no verdict")] += 1
        for o in T.get(clip, {}).get("serves", []):
            if abs(o["t"] - e["t"]) < 0.2:
                C["truth_" + ("right" if side == o["side"] else "wrong" if side else "none")] += 1
print(json.dumps(C))
