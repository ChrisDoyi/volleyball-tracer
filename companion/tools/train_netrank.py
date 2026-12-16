"""Train the net finder's ranking model from hand-marked nets.

Usage: python tools/train_netrank.py <test-data dir> [--loco] [--lam 10]

The test-data dir has one folder per clip (data/clipN) with netmed/med_*.png
(median frames) and NOTES.md holding the net marked by eye:
"**By eye (correct):** x1, y1, x2, y2". Writes vbtracer/netrank_weights.json.
--loco first reports how well it does on each clip when trained without it.
"""
import argparse
import glob
import json
import math
import os
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from vbtracer import netfind as NF  # noqa: E402

GOOD_ERR = 0.012  # within 1.2% of the picture height along the marked net


def truth(notes):
    m = re.search(r"\*\*By eye \(correct\):\*\*\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)", notes)
    return list(map(float, m.groups())) if m else None


def y_at(x, a):
    return a[1] + (a[3] - a[1]) * (x - a[0]) / (a[2] - a[0])


def line_err(l, tr):
    xa, xb = max(l[0], tr[0]), min(l[2], tr[2])
    if xb - xa < 0.3 * (tr[2] - tr[0]):
        return 9.0
    return max(abs(y_at(x, l) - y_at(x, tr)) for x in np.linspace(xa, xb, 5))


def load(root):
    sets = []
    for d in sorted(glob.glob(os.path.join(root, "clip*")), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0)):
        try:
            tr = truth(open(os.path.join(d, "NOTES.md")).read())
        except OSError:
            continue
        if not tr:
            continue
        for png in sorted(glob.glob(os.path.join(d, "netmed", "med_*.png"))):
            img = cv2.imread(png)
            h0, w0 = img.shape[:2]
            work = cv2.resize(img, (NF.WORK_W, int(round(h0 * NF.WORK_W / w0))), interpolation=cv2.INTER_AREA)
            h, w = work.shape[:2]
            gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
            cands = NF._candidates(work, gray, NF._bright_thin_mask(work))
            if not cands:
                continue
            X = NF.rank_features(cands, gray, w, h)
            y = np.array([line_err([c["line"][0] / w, c["line"][1] / h, c["line"][2] / w, c["line"][3] / h], tr) < GOOD_ERR for c in cands], float)
            sets.append((os.path.basename(d), X, y))
        print(os.path.basename(d), "loaded", flush=True)
    return sets


def train(sets, lam, iters=500, lr=0.3):
    allx = np.vstack([X for _, X, _ in sets])
    mu, sd = allx.mean(0), allx.std(0) + 1e-6
    w = np.zeros(allx.shape[1])
    use = [(X, y) for _, X, y in sets if y.any()]
    for _ in range(iters):
        g = -lam * w
        for X, y in use:
            Z = (X - mu) / sd
            s = Z @ w
            p = np.exp(s - s.max())
            p /= p.sum()
            q = p * y
            q /= q.sum()
            g += Z.T @ (q - p)
        w += lr * g / len(use)
    return w, mu, sd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--loco", action="store_true")
    ap.add_argument("--lam", type=float, default=10.0)
    a = ap.parse_args()
    sets = load(a.root)
    if a.loco:
        hit = old = 0
        for clip in sorted({c for c, _, _ in sets}, key=lambda c: int(re.sub(r"\D", "", c))):
            w, mu, sd = train([s for s in sets if s[0] != clip], a.lam)
            row = ""
            for c, X, y in sets:
                if c != clip:
                    continue
                ok = y[int(np.argmax(((X - mu) / sd) @ w))] > 0
                hit += ok
                old += y[int(np.argmax(X[:, 0]))] > 0
                row += "1" if ok else ("." if y.any() else "x")
            print(f"  {clip}: {row}")
        print(f"Left-out clips, right height first time: {hit}/{len(sets)} (old score {old}/{len(sets)})")
    w, mu, sd = train(sets, a.lam)
    out = os.path.join(os.path.dirname(__file__), "..", "vbtracer", "netrank_weights.json")
    with open(out, "w") as f:
        json.dump({"w": [round(v, 5) for v in w], "mu": [round(v, 6) for v in mu], "sd": [round(v, 6) for v in sd],
                   "trained_on": len(sets), "lam": a.lam}, f)
    print("Wrote", out)


if __name__ == "__main__":
    main()
