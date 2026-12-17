"""Usage: VBRES=1280 python point_review.py output_dir with VB_TESTDATA set."""
import sys
from pathlib import Path

import cv2
import numpy as np

from replay_real import DATA, replay


def sheet(clip, output):
    _, events = replay(clip)
    output.mkdir(parents=True, exist_ok=True)
    tiles = []
    for t in range(0, 180, 2):
        path = Path(DATA) / clip / "frames" / f"t_{t:03}.0.jpg"
        pic = cv2.imread(str(path), cv2.IMREAD_COLOR) if path.exists() else None
        tile = np.zeros((234, 416, 3), np.uint8) if pic is None else cv2.resize(pic, (416, 234))
        for e in events:
            if e["type"] == "point" and t <= e["t"] < t + 2 and not e.get("pred"):
                cv2.circle(tile, (round(416*e["x"]), round(234*e["y"])), 1, (0, 255, 255))
        cv2.putText(tile, str(t), (4, 23), 0, .8, (0, 0, 255))
        tiles.append(tile)
    for start in range(0, 90, 12):
        page = np.vstack([np.hstack(tiles[i:i+3]) for i in range(start, min(start+12, 90), 3)])
        cv2.imwrite(str(output / f"{clip}_{start*2}.jpg"), page)


if __name__ == "__main__":
    for i in range(1, 20):
        sheet(f"clip{i}", Path(sys.argv[1]))
