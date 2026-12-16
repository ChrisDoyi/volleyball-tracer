"""Synthetic side-view volleyball rallies for testing (no real footage needed).

Ball flights are parabolas between touch points; a few blocky "players" move
around as distractors. Net is the vertical line x = 0.5.

    python tools/synthetic.py out.mp4
"""

from __future__ import annotations

import math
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


# ---------------------------------------------------------------------------
# End-line camera: a real 3D court seen from behind the near end line.
# Court axes in metres: X across (-4.5..4.5), Y up, Z along (near end line 0,
# net 9, far end line 18). The ball's picture size shrinks with distance, which
# is the only way to tell which side of the net it is on from this angle.

BALL_M = 0.21
TAPE_Y_M = 2.43
ANTENNA_X_M = 4.65
G_M = 9.81
END_CAM = (0.0, 5.0, -8.0)  # 8 m behind the near end line, 5 m up
END_FOCAL = 1.374  # in frame heights (about 66 degrees across a 16:9 frame)
END_PITCH = math.radians(12.7)  # looking down
ASPECT = 16 / 9

# (label, to_point, flight_seconds) starting from END_START.
END_RALLY = [
    ("serve", (-1.0, 0.9, 3.5), 1.05),
    ("receive", (0.5, 2.4, 8.0), 1.3),
    ("set", (-3.2, 3.1, 8.3), 1.1),
    ("attack", (-1.5, 0.7, 15.0), 0.45),
    ("dig", (0.3, 2.4, 10.0), 1.3),
    ("set", (3.0, 3.3, 10.6), 1.0),
    ("attack", (2.7, 2.95, 8.85), 0.22),
    ("block", (1.0, 0.8, 14.0), 0.9),
    ("dig", (0.2, 2.4, 10.0), 1.2),
    ("set", (-3.0, 3.1, 9.8), 1.0),
    ("attack", (-2.0, 0.11, 4.0), 0.42),
]
END_START = (1.5, 2.9, 19.0)


def project(X, Y, Z):
    """Court point -> (x, y) normalized picture coords, and depth from the camera."""
    cx, cy, cz = END_CAM
    dx, dy, dz = X - cx, Y - cy, Z - cz
    c, s = math.cos(END_PITCH), math.sin(END_PITCH)
    depth = dz * c - dy * s
    up = dz * s + dy * c
    x = (END_FOCAL * dx / depth + ASPECT / 2) / ASPECT
    y = 0.5 - END_FOCAL * up / depth
    return x, y, depth


def end_net():
    a = project(-ANTENNA_X_M, TAPE_Y_M, 9.0)
    b = project(ANTENNA_X_M, TAPE_Y_M, 9.0)
    return (a[0], a[1]), (b[0], b[1])


def end_rally_track(start_t: float, fps: float):
    """Returns (t, x, y, size) samples (size = ball diameter in frame heights) and touches."""
    samples, touches = [], []
    p0 = END_START
    t0 = start_t
    for label, p1, dur in END_RALLY:
        touches.append((t0, label))
        n = int(round(dur * fps))
        dur = n / fps
        vy = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
        for k in range(n):
            tt = k / fps
            X = p0[0] + (p1[0] - p0[0]) * tt / dur
            Z = p0[2] + (p1[2] - p0[2]) * tt / dur
            Y = p0[1] + vy * tt - 0.5 * G_M * tt * tt
            x, y, depth = project(X, Y, Z)
            if 0 <= x <= 1 and 0 <= y <= 1:
                samples.append((t0 + tt, x, y, END_FOCAL * BALL_M / depth))
        p0, t0 = p1, t0 + n / fps
    return samples, touches


def end_schedule(n_rallies: int, fps: float, gap: float = 3.0, lead: float = 0.5):
    samples, touches = [], []
    t = lead
    for _ in range(n_rallies):
        s, tc = end_rally_track(t, fps)
        samples += s
        touches += tc
        t = s[-1][0] + gap
    return samples, touches, t
