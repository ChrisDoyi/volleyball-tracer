"""Usage: VBRES=1280 python point_review.py output_dir with VB_TESTDATA set."""
import sys
from pathlib import Path

import cv2
import numpy as np

from replay_real import DATA, replay


def sheet(clip, output):
    _, events = replay(clip)
    tiles = []
    for t in range(0, 180, 2):
        path = Path(DATA) / clip / "frames" / f"t_{t:03}.0.jpg"
        pic = cv2.imread(str(path), cv2.IMREAD_REDUCED_COLOR_4) if path.exists() else None
        tile = np.zeros((54, 96, 3), np.uint8) if pic is None else cv2.resize(pic, (96, 54))
        for e in events:
            if e["type"] == "point" and t <= e["t"] < t + 2 and not e.get("pred"):
                cv2.circle(tile, (round(96*e["x"]), round(54*e["y"])), 1, (0, 255, 255))
        cv2.putText(tile, str(t), (0, 9), 0, .3, (0, 0, 255))
        tiles.append(tile)
    cv2.imwrite(str(output / f"{clip}.jpg"), np.vstack([np.hstack(tiles[i:i+10]) for i in range(0, 90, 10)]))


if __name__ == "__main__":
    for i in range(1, 20):
        sheet(f"clip{i}", Path(sys.argv[1]))
