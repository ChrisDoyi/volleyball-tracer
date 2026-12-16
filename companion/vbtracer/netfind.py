"""Find the net in a video frame.

The net's top tape is a long, thin, bright line, and the bottom tape is a
second one running parallel to it about a net's height lower. Looking for that
pair (instead of any long white line) keeps court lines, ad boards and
scoreboards from being mistaken for the net. Antennas, the thin vertical rods
standing on the tape at each end, mark where the net starts and stops.

In a side view (camera on the sideline) the net plane passes through the
camera, so the net, posts and floor centre line form one near-vertical line in
the middle of the picture; that line is used when no tape pair is found.

Returns ((x1, y1), (x2, y2)) in 0..1 frame fractions along the top tape, plus
the method used and a confidence score, or None.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

WORK_W = 960
MIN_MESH = 0.06  # edge density of net mesh is ~0.1+; plain floor between court lines ~0.02


def _bright_thin_mask(img_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    # Thin bright structures stand out from their surroundings (top-hat).
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    whiteish = (hsv[..., 1] < 80) & (hsv[..., 2] > 140)
    return ((tophat > 22) & whiteish).astype(np.uint8) * 255


def _segments(mask, min_len, angle_ok):
    lines = cv2.HoughLinesP(mask, 1, np.pi / 360, threshold=60, minLineLength=int(min_len), maxLineGap=18)
    out = []
    if lines is None:
        return out
    for x1, y1, x2, y2 in lines.reshape(-1, 4).astype(float):
        if x2 < x1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if angle_ok(ang):
            out.append((x1, y1, x2, y2))
    return out


def _merge(segs, tol=6.0):
    """Merge near-collinear segments into longer lines (keeps the widest extent)."""
    merged: list[list[float]] = []
    for s in sorted(segs, key=lambda s: -math.hypot(s[2] - s[0], s[3] - s[1])):
        x1, y1, x2, y2 = s
        for m in merged:
            mx1, my1, mx2, my2 = m
            if abs(_y_at(m, x1) - y1) < tol and abs(_y_at(m, x2) - y2) < tol:
                if x1 < mx1:
                    m[0], m[1] = x1, y1
                if x2 > mx2:
                    m[2], m[3] = x2, y2
                break
        else:
            merged.append([x1, y1, x2, y2])
    return merged


def _y_at(line, x):
    x1, y1, x2, y2 = line
    if abs(x2 - x1) < 1e-6:
        return (y1 + y2) / 2
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1)


def detect_net(img_bgr: np.ndarray):
    h0, w0 = img_bgr.shape[:2]
    scale = WORK_W / w0
    img = cv2.resize(img_bgr, (WORK_W, int(round(h0 * scale))), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    mask = _bright_thin_mask(img)

    # Tapes: long, within 35 degrees of horizontal (end and angled views).
    lines = _merge(_segments(mask, 0.18 * w, lambda a: abs(a) < 35))
    best = None
    for top in lines:
        tlen = math.hypot(top[2] - top[0], top[3] - top[1])
        for bot in lines:
            if bot is top:
                continue
            lo, hi = max(top[0], bot[0]), min(top[2], bot[2])
            if hi - lo < 0.5 * min(tlen, bot[2] - bot[0]):
                continue
            mid = (lo + hi) / 2
            gap = _y_at(bot, mid) - _y_at(top, mid)  # bottom tape lies below the top tape
            if not (0.05 * tlen < gap < 0.22 * tlen):
                continue
            # Parallel-ish?
            a1 = math.atan2(top[3] - top[1], top[2] - top[0])
            a2 = math.atan2(bot[3] - bot[1], bot[2] - bot[0])
            if abs(a1 - a2) > math.radians(6):
                continue
            # Net mesh between the tapes has lots of fine edges.
            band = np.zeros((h, w), np.uint8)
            pts = np.array([[lo, _y_at(top, lo) + 3], [hi, _y_at(top, hi) + 3], [hi, _y_at(bot, hi) - 3], [lo, _y_at(bot, lo) - 3]], np.int32)
            cv2.fillPoly(band, [pts], 255)
            edges = cv2.Canny(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 60, 160)
            area = max(1, int(np.count_nonzero(band)))
            mesh = np.count_nonzero(edges[band > 0]) / area
            if mesh < MIN_MESH:
                continue  # plain floor between two court lines, not a net
            score = tlen / w * (0.5 + min(mesh, 0.3))
            if best is None or score > best[0]:
                best = (score, top)

    if best is not None:
        score, top = best
        x1, x2 = _antenna_ends(mask, top, w, h) or (top[0], top[2])
        p1 = (x1 / w, _y_at(top, x1) / h)
        p2 = (x2 / w, _y_at(top, x2) / h)
        return {"net": [list(p1), list(p2)], "method": "tape", "confidence": round(min(1.0, score * 2), 2)}

    # Side view (camera on the sideline): the net, its posts and the centre line
    # on the floor all sit in one plane through the camera, so they line up as one
    # near-vertical line in the middle of the picture.
    verts = _segments(mask, 0.18 * h, lambda a: abs(abs(a) - 90) < 25)
    groups: list[list] = []
    for v in verts:
        xm = _x_at(v, h / 2)
        for g in groups:
            if abs(_x_at(g[0], h / 2) - xm) < 0.015 * w:
                g.append(v)
                break
        else:
            groups.append([v])
    best_v = None
    for g in groups:
        length = sum(math.hypot(v[2] - v[0], v[3] - v[1]) for v in g)
        xm = sum(_x_at(v, h / 2) for v in g) / len(g)
        centred = 1 - abs(xm / w - 0.5) * 2  # 1 in the middle, 0 at the edges
        if centred < 0.4:
            continue
        score = length / h * centred
        if best_v is None or score > best_v[0]:
            best_v = (score, g)
    if best_v is not None and best_v[0] > 0.3:
        g = best_v[1]
        ys = [c for v in g for c in (v[1], v[3])]
        y_top, y_bot = min(ys), max(ys)
        # Fit x = a*y + b through all the pieces.
        pts = np.array([(v[0], v[1]) for v in g] + [(v[2], v[3]) for v in g], float)
        a, b = np.polyfit(pts[:, 1], pts[:, 0], 1)
        return {
            "net": [[(a * y_top + b) / w, y_top / h], [(a * y_bot + b) / w, y_bot / h]],
            "method": "centreline",
            "confidence": round(min(1.0, best_v[0]), 2),
        }
    return None


def _x_at(line, y):
    x1, y1, x2, y2 = line
    if abs(y2 - y1) < 1e-6:
        return (x1 + x2) / 2
    return x1 + (x2 - x1) * (y - y1) / (y2 - y1)


def _antenna_ends(mask, top, w, h):
    """x of the two antennas: thin near-vertical lines standing on the tape."""
    verts = _segments(mask, 0.06 * h, lambda a: abs(abs(a) - 90) < 12)
    xs = []
    for x1, y1, x2, y2 in verts:
        bottom_x, bottom_y = (x1, y1) if y1 > y2 else (x2, y2)
        top_y = min(y1, y2)
        tape_y = _y_at(top, bottom_x)
        # Stands on (or just above) the tape and rises above it, within the tape's extent.
        if top[0] - 0.03 * w <= bottom_x <= top[2] + 0.03 * w and -0.02 * h < tape_y - bottom_y < 0.04 * h and top_y < tape_y - 0.04 * h:
            xs.append(bottom_x)
    if len(xs) < 2:
        return None
    xs.sort()
    left, right = xs[0], xs[-1]
    tlen = top[2] - top[0]
    if right - left < 0.5 * tlen:
        return None
    return left, right
