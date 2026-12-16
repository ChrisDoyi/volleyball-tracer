"""Synthetic side-view volleyball rallies for testing (no real footage needed).

Ball flights are parabolas between touch points; a few blocky "players" move
around as distractors. Net is the vertical line x = 0.5.

    python tools/synthetic.py out.mp4
"""

from __future__ import annotations

import sys

import numpy as np

G = 1.6  # gravity in frame heights / s^2 (image y points down)

# (label, to_x, to_y, flight_seconds) starting from the previous point.
RALLY = [
    ("serve", 0.78, 0.78, 1.15),
    ("receive", 0.64, 0.62, 1.0),
    ("set", 0.56, 0.40, 0.9),
    ("attack", 0.30, 0.82, 0.38),
    ("dig", 0.38, 0.60, 1.0),
    ("set", 0.45, 0.40, 0.9),
    ("attack", 0.82, 0.90, 0.40),
]
RALLY_START = (0.06, 0.45)
NET = ((0.5, 0.0), (0.5, 1.0))


def rally_track(start_t: float, fps: float):
    """Returns list of (t, x, y) samples and list of (t_touch, label)."""
    samples, touches = [], []
    x0, y0 = RALLY_START
    t0 = start_t
    for label, x1, y1, dur in RALLY:
        touches.append((t0, label))
        n = int(round(dur * fps))
        dur = n / fps  # whole frames, so each flight ends exactly at the next touch
        vy = (y1 - y0 - 0.5 * G * dur * dur) / dur
        for k in range(n):
            tt = k / fps
            samples.append((t0 + tt, x0 + (x1 - x0) * tt / dur, y0 + vy * tt + 0.5 * G * tt * tt))
        x0, y0, t0 = x1, y1, t0 + n / fps
    return samples, touches


def schedule(n_rallies: int, fps: float, gap: float = 3.0, lead: float = 0.5):
    samples, touches = [], []
    t = lead
    for _ in range(n_rallies):
        s, tc = rally_track(t, fps)
        samples += s
        touches += tc
        t = s[-1][0] + gap
    return samples, touches, t


def make_video(path: str, n_rallies: int = 2, fps: float = 60.0, size=(640, 360), seed: int = 0):
    import cv2

    rng = np.random.default_rng(seed)
    w, h = size
    samples, touches, total = schedule(n_rallies, fps)
    by_frame = {int(round(t * fps)): (x, y) for t, x, y in samples}
    n_frames = int(total * fps)
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    players = [[rng.uniform(0.1, 0.9), 0.75, rng.uniform(-0.15, 0.15)] for _ in range(6)]
    bg = np.full((h, w, 3), (60, 90, 120), np.uint8)
    cv2.rectangle(bg, (0, int(0.9 * h)), (w, h), (40, 120, 170), -1)
    cv2.line(bg, (w // 2, int(0.35 * h)), (w // 2, int(0.9 * h)), (230, 230, 230), 2)
    r = max(3, int(0.012 * h))
    for f in range(n_frames):
        img = bg.copy()
        for p in players:
            p[0] += p[2] / fps
            if not 0.05 < p[0] < 0.95:
                p[2] = -p[2]
            px = int(p[0] * w)
            cv2.rectangle(img, (px - 10, int(0.6 * h)), (px + 10, int(0.9 * h)), (90, 60, 50), -1)
        if f in by_frame:
            x, y = by_frame[f]
            cv2.circle(img, (int(x * w), int(y * h)), r, (240, 245, 250), -1, cv2.LINE_AA)
        noise = rng.normal(0, 3, img.shape).astype(np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        writer.write(img)
    writer.release()
    return touches


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "synthetic.mp4"
    touches = make_video(out)
    print(f"Wrote {out} with {len(touches)} touches")
