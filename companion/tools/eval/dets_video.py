"""Usage: VB_TESTDATA=/path/to/data python dets_video.py clip19 0 60 site/  (writes site/clip19.mp4, .json and .html)

A video made from a real clip's saved detections, for testing the overlay in
Chrome without the real video: the clip's still (every 2 s) is the
background, and the ball the detector saw is drawn where it saw it, frame by
frame, at the clip's own frame rate. Run tracer_lag_helper.py to feed the
helper the same detections, so the real tracker runs on real ball paths while
the extension handles the video exactly as it would on YouTube.

The .json holds the detector's best sighting per frame (video time), which
tracer_lag.mjs compares with where the overlay draws the ball.
"""
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

DATA = os.environ.get("VB_TESTDATA", "testdata/data")
W, H = 960, 540


def main():
    clip, start, dur, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    d = json.load(gzip.open(f"{DATA}/{clip}/dets_1280.json.gz"))
    rows = [(t - start, c) for t, c in d["rows"] if start <= t < start + dur]
    fps = d["header"].get("fps") or round(1 / np.median(np.diff([r[0] for r in rows])))
    stills = {}
    best = []
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                             "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                             "-crf", "23", "-pix_fmt", "yuv420p", "-g", str(int(fps)), str(out / f"{clip}.mp4")],
                            stdin=subprocess.PIPE)
    for i, (t, cands) in enumerate(rows):
        k = int((t + start) // 2) * 2
        if k not in stills:
            im = cv2.imread(f"{DATA}/{clip}/frames/t_{k:05.1f}.jpg")
            stills[k] = cv2.resize(cv2.GaussianBlur(im, (0, 0), 1.5), (W, H)) // 2 + 20 if im is not None else \
                np.full((H, W, 3), 40, np.uint8)
        frame = stills[k].copy()
        top = max(cands, key=lambda c: c[3]) if cands else None
        if top is not None and top[3] >= 0.25:
            x, y, size, score = top
            r = max(3, int(round(size * H / 2)))
            cv2.circle(frame, (int(x * W), int(y * H)), r, (40, 200, 255), -1, cv2.LINE_AA)
            best.append([round(t, 4), round(x, 4), round(y, 4)])
        else:
            best.append([round(t, 4), None, None])
        cv2.putText(frame, f"{clip} {t + start:6.2f}", (8, H - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    (out / f"{clip}.json").write_text(json.dumps({"clip": clip, "start": start, "fps": fps, "best": best}))
    (out / f"{clip}.html").write_text(
        f'<!doctype html><html><body style="margin:0;background:#000"><div id="movie_player" style="width:960px;height:540px">'
        f'<video id="v" src="{clip}.mp4" muted playsinline style="width:960px;height:540px"></video></div></body></html>')
    print(f"{len(rows)} frames at {fps} fps -> {out / clip}.mp4")


if __name__ == "__main__":
    main()
