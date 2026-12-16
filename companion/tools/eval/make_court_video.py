"""Synthetic end-line video with court lines and a white ball (gravity + drag).
Run: python make_court_video.py out.webm truth.json [gap_seconds]
With a gap: 3 rallies of serve, receive, set, kill to the floor, bounce, catch.
Remux for seeking in Chrome: ffmpeg -i out.webm -c copy out2.webm
"""
import os as _os
COMPANION = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
import sys, json, math
sys.path.insert(0, COMPANION)
sys.path.insert(0, _os.path.join(COMPANION, 'tools'))
import numpy as np, cv2
from vbtracer import court
from synthetic import project, END_RALLY, END_START, DEFAULT_CAM, TAPE_Y_M, ANTENNA_X_M, G_M

W, H, FPS = 1280, 720, 60
out_path = sys.argv[1]
def P(X, Y, Z):  # court.py axes (net Z=0) -> pixels
    x, y, d = project(X, Y, Z + 9, DEFAULT_CAM)
    return x * W, y * H, d

bg = np.zeros((H, W, 3), np.uint8); bg[:] = (40, 70, 110)
floor = np.array([P(x, 0, z)[:2] for x, z in [(-7, -11), (7, -11), (7, 11), (-7, 11)]], np.int32)
cv2.fillPoly(bg, [floor], (60, 120, 170))
def ln(a, b, col=(200, 200, 200), th=3):
    pa, pb = P(*a)[:2], P(*b)[:2]
    cv2.line(bg, (int(pa[0]), int(pa[1])), (int(pb[0]), int(pb[1])), col, th, cv2.LINE_AA)
for z in (-9, 9, 0, 3, -3):
    ln((-4.5, 0, z), (4.5, 0, z))
for x in (-4.5, 4.5):
    ln((x, 0, -9), (x, 0, 9))
ln((-4.5, TAPE_Y_M, 0), (4.5, TAPE_Y_M, 0), (215, 215, 215), 4)
ln((-4.5, TAPE_Y_M - 1, 0), (4.5, TAPE_Y_M - 1, 0), (90, 90, 90), 2)
for x in (-4.5, 4.5):
    ln((x, 0, 0), (x, TAPE_Y_M, 0), (90, 90, 90), 3)

# flights: start at END_START, aim each at its target ignoring drag, fly with drag
flights = []
p0 = np.array([END_START[0], END_START[1], END_START[2] - 9])
t = 0.5
track = []
RALLY = END_RALLY[:3] + [('attack', (-1.5, 0.11, 15.0), 0.45), ('dig', (-1.3, 1.3, 16.0), 0.75), ('dig', (-1.2, 1.0, 16.6), 0.45)]
GAP = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
for rally in range(3 if len(sys.argv) > 3 else 2):
    p0 = np.array([END_START[0], END_START[1], END_START[2] - 9])
    for label, p1, dur in (RALLY if len(sys.argv) > 3 else END_RALLY):
        p1 = np.array([p1[0], p1[1], p1[2] - 9])
        vy = (p1[1] - p0[1] + 0.5 * G_M * dur * dur) / dur
        # a bit more push to make up for drag
        v0 = np.array([(p1[0] - p0[0]) / dur, vy, (p1[2] - p0[2]) / dur]) * 1.0
        n = int(round(dur * FPS))
        ts = np.arange(n) / FPS
        pos = court.simulate(p0, v0, ts)
        end = court.simulate(p0, v0, [n / FPS])[0]
        flights.append({"label": label, "t": t, "kmh": float(np.linalg.norm(v0) * 3.6),
                        "average_kmh": float(np.linalg.norm(end - p0) / (n / FPS) * 3.6)})
        for k in range(n):
            track.append((t + ts[k], pos[k]))
        p0 = end
        t += n / FPS
    t += GAP
total = t + 0.5
vw = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*'VP80'), FPS, (W, H))
ti = 0
for f in range(int(total * FPS)):
    tt = f / FPS
    img = bg.copy()
    while ti < len(track) and track[ti][0] < tt - 1e-6:
        ti += 1
    if ti < len(track) and abs(track[ti][0] - tt) < 1e-6:
        X, Y, Z = track[ti][1]
        x, y, d = P(X, Y, Z)
        r = max(2.0, DEFAULT_CAM["focal"] * court.BALL_M / d * H / 2)
        if 0 <= x < W and 0 <= y < H:
            cv2.circle(img, (int(round(x)), int(round(y))), int(round(r)), (255, 255, 255), -1, cv2.LINE_AA)
    vw.write(img)
vw.release()
corners = [[round(c, 5) for c in project(X, 0.0, Z + 9, DEFAULT_CAM)[:2]] for X, Z in court.FAR_HALF]
json.dump({"flights": flights, "corners": corners}, open(sys.argv[2], 'w'), indent=1)
print(len(flights), "flights", round(total, 1), "s", corners)
