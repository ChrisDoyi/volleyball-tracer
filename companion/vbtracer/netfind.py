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
# Seen square on, the mesh is about 1 m tall and the tape about 9.5 m long, so
# the gap between the tapes is about a tenth of the tape's length, at any
# distance. Seen at an angle the tape looks shorter, so the ratio grows a bit.
NET_ASPECT = 0.105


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


def detect_net(img_bgr: np.ndarray, debug: list | None = None, hints: list | None = None):
    """hints: nets the user confirmed on earlier videos, each with the
    fingerprint of its gym ({"net", "sig", "id"}). When this picture is the
    same gym from the same spot, that net is used (moved with the camera)."""
    h0, w0 = img_bgr.shape[:2]
    scale = WORK_W / w0
    img = cv2.resize(img_bgr, (WORK_W, int(round(h0 * scale))), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]
    mask = _bright_thin_mask(img)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    remembered = _check_hints(img, hints, w, h) if hints else None
    found = _candidates(img, gray, mask)
    ranks = _rank(found, gray, w, h)
    for c, r in zip(found, ranks):
        if debug is not None:
            debug.append((round(float(r), 3), c["kind"], [round(v / s, 3) for v, s in zip(c["line"], (w, h, w, h))], round(c["mesh"], 2), round(c["ratio"], 3)))
    cands = [(float(r), c["line"]) for c, r in zip(found, ranks)]

    # The best few lines that are not the same line twice: when the best one
    # is wrong, the net is usually among the next two or three.
    picked = []
    for score, line in sorted(cands, key=lambda c: -c[0]):
        if all(not _same_line(line, q, h) for _, q in picked):
            picked.append((score, line))
        if len(picked) == 4:
            break

    def ends(line):
        line = _widen(line, [c["line"] for c in found], h)
        x1, x2 = _antenna_ends(mask, line, w, h) or (line[0], line[2])
        return [[x1 / w, _y_at(line, x1) / h], [x2 / w, _y_at(line, x2) / h]]

    if remembered is not None:
        line, ncc, hint_id = remembered
        alts = [ends(q) for _, q in picked if not _same_line(line, q, h)][:3]
        return {"net": [[line[0] / w, line[1] / h], [line[2] / w, line[3] / h]], "method": "remembered",
                "confidence": round(ncc, 2), "alts": alts, "hint_id": hint_id}
    if picked:
        score, top = picked[0]
        # Confidence: how far ahead of the runner-up the winner is.
        lead = score - picked[1][0] if len(picked) > 1 else 3.0
        conf = 1 / (1 + math.exp(-lead)) if _rank_model() else min(1.0, score * 3)
        return {"net": ends(top), "method": "tape", "confidence": round(conf, 2),
                "alts": [ends(q) for _, q in picked[1:]]}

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


def _candidates(img, gray, mask):
    """Lines that could be the top tape, each with what was measured about it.

    Two kinds: a pair of parallel bright lines (top and bottom tape) with mesh
    between them, and a bright line with mesh above it (the bottom tape, when
    the top one is lost against a bright wall): the top is where the mesh stops."""
    h, w = gray.shape
    # Tapes: long, within 35 degrees of horizontal (end and angled views).
    lines = _merge(_segments(mask, 0.18 * w, lambda a: abs(a) < 35))
    edges = cv2.Canny(gray, 60, 160)
    tex = _texture(gray)
    out = []
    for top in lines:
        tlen = math.hypot(top[2] - top[0], top[3] - top[1])
        a1 = math.atan2(top[3] - top[1], top[2] - top[0])
        for bot in lines:
            if bot is top:
                continue
            blen = math.hypot(bot[2] - bot[0], bot[3] - bot[1])
            lo, hi = max(top[0], bot[0]), min(top[2], bot[2])
            if hi - lo < 0.5 * min(tlen, blen):
                continue
            mid = (lo + hi) / 2
            gap = _y_at(bot, mid) - _y_at(top, mid)  # bottom tape lies below the top tape
            # Either tape can be partly hidden, so compare with the longer one.
            length = max(tlen, blen)
            if not (0.05 * length < gap < 0.22 * length):
                continue
            # The two tapes are parallel in the picture: within a degree or two
            # from behind the end line, a few more when seen from an angle.
            a2 = math.atan2(bot[3] - bot[1], bot[2] - bot[0])
            if abs(a1 - a2) > math.radians(max(2.5, 0.2 * abs(math.degrees(a1)))):
                continue
            mesh = _mesh(edges, top, bot, lo, hi)
            if mesh < MIN_MESH:
                continue  # plain floor between two court lines, not a net
            ext = [min(top[0], bot[0]), 0, max(top[2], bot[2]), 0]
            ext[1], ext[3] = _y_at(top, ext[0]), _y_at(top, ext[2])
            score = length / w * (0.2 + min(mesh, 0.3)) * _aspect_fit(gap / length) * _placement(top, h) * _framing(ext, w, h)
            out.append({"kind": "pair", "line": ext, "score": score, "mesh": mesh, "ratio": gap / length, "length": length})
        # The same line as the bottom tape, with the top tape lost against a
        # bright wall behind it: the mesh above it still shows where the net is.
        est = _top_from_mesh(tex, edges, top, tlen, h)
        if est is not None:
            line, mesh = est
            score = 0.7 * tlen / w * (0.2 + min(mesh, 0.3)) * _placement(line, h) * _framing(line, w, h)
            gap = _y_at(top, w / 2) - _y_at(line, w / 2)
            out.append({"kind": "mesh", "line": line, "score": score, "mesh": mesh, "ratio": gap / max(1.0, tlen), "length": tlen})
    return out


# ------------------------------------------------------------ ranking
# Which candidate is the top tape is decided by a small model trained on
# hand-marked nets from 19 gyms (tools/train_netrank.py writes
# netrank_weights.json). Each candidate is described by the old hand-made
# score, how level and long it is, whether a tape really runs along it, and
# what the picture looks like across it: a strip from a net's height above
# the line to two below, averaged along the line (brightness, fine texture
# such as mesh, thin bright stripes such as tapes).
PROFILE_K = np.arange(-20, 40)  # offsets across the line, in 1/20 of a net's height
PROFILE_BIN = 4
_RANK = None


def _rank_model():
    global _RANK
    if _RANK is None:
        import json
        import os
        try:
            with open(os.path.join(os.path.dirname(__file__), "netrank_weights.json")) as f:
                m = json.load(f)
            _RANK = (np.array(m["w"]), np.array(m["mu"]), np.array(m["sd"]))
        except (OSError, ValueError, KeyError):
            _RANK = False
    return _RANK


def _band(img, line, d0, d1, w, step=2.0):
    """Mean of img over a strip running along the line, d0..d1 px below it."""
    h = img.shape[0]
    xs = np.arange(max(0.0, line[0]), min(w - 1.0, line[2]), step)
    if len(xs) < 5:
        return 0.0
    xi = xs.astype(int)
    base = line[1] + (line[3] - line[1]) * (xs - line[0]) / max(1e-6, line[2] - line[0])
    vals = []
    for d in range(int(round(d0)), int(round(d1)) + 1):
        yi = np.round(base + d).astype(int)
        ok = (yi >= 0) & (yi < h)
        if ok.any():
            vals.append(float(img[yi[ok], xi[ok]].mean()))
    return float(np.mean(vals)) if vals else 0.0


def rank_features(cands, gray, w, h):
    """One row of numbers per candidate, for the ranking model."""
    tex = _texture(gray)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 9))).astype(np.float32)
    edges = cv2.Canny(gray, 60, 160).astype(np.float32) / 255
    grayf = gray.astype(np.float32)
    rows = []
    for c in cands:
        l = c["line"]
        L = l[2] - l[0]
        g = NET_ASPECT * L
        ym = (l[1] + l[3]) / 2 / h
        tilt = abs(math.degrees(math.atan2(l[3] - l[1], L)))
        base = [
            math.log(c["score"] + 1e-4),
            _band(tex, l, 1.2 * g, 1.8 * g, w),
            min(tilt, 10.0),
            (ym - 0.4) ** 2,
            _band(edges, l, -0.6 * g, -0.1 * g, w),
            _tape_support(th, l, w),
            float(c["kind"] == "mesh"),
            L / w,
            _band(edges, l, 0.15 * g, 0.85 * g, w),
            _band(grayf / 255, l, 0.15 * g, 0.85 * g, w),
        ]
        xs = np.arange(max(0.0, l[0]), min(w - 1.0, l[2]), 3.0)
        P = np.zeros((3, len(PROFILE_K)))
        if len(xs) >= 3:
            xi = xs.astype(int)
            yl = l[1] + (l[3] - l[1]) * (xs - l[0]) / max(1e-6, L)
            for j, k in enumerate(PROFILE_K):
                yi = np.round(yl + k * g / 20).astype(int)
                ok = (yi >= 0) & (yi < h)
                if ok.sum() < 3:
                    continue
                P[0, j] = grayf[yi[ok], xi[ok]].mean()
                P[1, j] = tex[yi[ok], xi[ok]].mean()
                P[2, j] = th[yi[ok], xi[ok]].mean()
        P[0] = (P[0] - P[0].mean()) / (P[0].std() + 1e-6)
        P[2] = P[2] / (P[2].max() + 1e-6)
        prof = P.reshape(3, -1, PROFILE_BIN).mean(2).ravel()
        rows.append(base + list(prof))
    return np.array(rows, dtype=np.float64).reshape(len(cands), -1)


def _tape_support(th, line, w, reach=2):
    """Share of the line's length with a thin bright stripe right on it."""
    h = th.shape[0]
    xs = np.arange(max(0.0, line[0]), min(w - 1.0, line[2]), 3.0)
    if len(xs) < 5:
        return 0.0
    hits = 0
    for x in xs:
        yc = int(round(_y_at(line, x)))
        lo, hi = max(0, yc - reach), min(h, yc + reach + 1)
        if hi > lo and th[lo:hi, int(x)].max() > 15:
            hits += 1
    return hits / len(xs)


def _rank(cands, gray, w, h):
    """Candidates' scores from the model (the old score when it's missing)."""
    m = _rank_model()
    if not cands or not m:
        return [c["score"] for c in cands]
    wts, mu, sd = m
    X = rank_features(cands, gray, w, h)
    return list(((X - mu) / sd) @ wts)


def _widen(line, others, h, tol=0.01):
    """The tape is often found in pieces (a player or a post hides part of it
    in the median frame): stretch the chosen line over every other piece
    lying on it."""
    x1, x2 = line[0], line[2]
    slope = math.atan2(line[3] - line[1], line[2] - line[0])
    for o in others:
        if abs(math.atan2(o[3] - o[1], o[2] - o[0]) - slope) > math.radians(1.5):
            continue
        if abs(_y_at(line, o[0]) - o[1]) < tol * h and abs(_y_at(line, o[2]) - o[3]) < tol * h:
            x1, x2 = min(x1, o[0]), max(x2, o[2])
    return [x1, _y_at(line, x1), x2, _y_at(line, x2)]


def _same_line(a, b, h):
    """Two lines over the same stretch of picture, within 1.5% of its height."""
    lo, hi = max(a[0], b[0]), min(a[2], b[2])
    if hi - lo < 0.4 * min(a[2] - a[0], b[2] - b[0]):
        return False
    return max(abs(_y_at(a, x) - _y_at(b, x)) for x in (lo, (lo + hi) / 2, hi)) < 0.015 * h


# ---------------------------------------------------------------- memory
# A channel usually films every match from the same spot, and a gym's fixed
# camera always sees the same picture. So each net the user confirms is kept
# with a small "fingerprint" of the empty gym (the median frame, blurred and
# with the lighting taken out). A new video whose fingerprint matches one of
# those gets that net straight away, moved by however far the picture moved
# (a camera set up slightly differently), instead of guessing from scratch.
SIG_W, SIG_H = 128, 72
SCENE_MATCH = 0.6  # same camera spot: 0.67-0.95 on the test clips; other gyms <= 0.46


def scene_signature(img_bgr: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = cv2.resize(g, (SIG_W * 2, SIG_H * 2), interpolation=cv2.INTER_AREA)
    g = g - cv2.GaussianBlur(g, (0, 0), 12)  # take out lighting, keep the shapes
    g = cv2.resize(g, (SIG_W, SIG_H), interpolation=cv2.INTER_AREA)
    return (g - g.mean()) / (g.std() + 1e-6)


def encode_signature(sig: np.ndarray) -> str:
    import base64
    return base64.b64encode(np.clip(np.round(sig * 32), -127, 127).astype(np.int8).tobytes()).decode("ascii")


def decode_signature(text) -> np.ndarray | None:
    import base64
    try:
        a = np.frombuffer(base64.b64decode(text), np.int8).astype(np.float32) / 32
    except (TypeError, ValueError):
        return None
    if a.size != SIG_W * SIG_H:
        return None
    return a.reshape(SIG_H, SIG_W)


def match_scene(a: np.ndarray, b: np.ndarray):
    """How alike two fingerprints are (correlation, 1 = same) and how far the
    picture moved from a to b, as fractions of the frame (dx, dy)."""
    sa = cv2.resize(a, (SIG_W // 2, SIG_H // 2), interpolation=cv2.INTER_AREA)
    sb = cv2.resize(b, (SIG_W // 2, SIG_H // 2), interpolation=cv2.INTER_AREA)
    hh, ww = sa.shape
    best = -1.0
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            A = sa[max(0, dy):hh + min(0, dy), max(0, dx):ww + min(0, dx)]
            B = sb[max(0, -dy):hh + min(0, -dy), max(0, -dx):ww + min(0, -dx)]
            A = A - A.mean()
            B = B - B.mean()
            c = float((A * B).sum() / (math.sqrt(float((A * A).sum() * (B * B).sum())) + 1e-6))
            best = max(best, c)
    win = cv2.createHanningWindow((SIG_W, SIG_H), cv2.CV_32F)
    (sx, sy), _ = cv2.phaseCorrelate(a.astype(np.float32), b.astype(np.float32), win)
    return best, sx / SIG_W, sy / SIG_H


def _check_hints(img_bgr, hints, w, h):
    """The remembered net whose gym looks like this one, moved with the camera."""
    sig = scene_signature(img_bgr)
    best = None
    for hint in hints:
        try:
            (ax, ay), (bx, by) = hint["net"]
            ref = decode_signature(hint["sig"])
        except (KeyError, TypeError, ValueError):
            continue
        if ref is None:
            continue
        ncc, dx, dy = match_scene(ref, sig)
        if ncc >= SCENE_MATCH and (best is None or ncc > best[0]):
            line = [(float(ax) + dx) * w, (float(ay) + dy) * h, (float(bx) + dx) * w, (float(by) + dy) * h]
            best = (ncc, line, hint.get("id"))
    if best is None:
        return None
    return best[1], best[0], best[2]


def _texture(gray: np.ndarray) -> np.ndarray:
    """Thin dark or bright strands (net mesh, rails, writing): 1 where present."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    bh = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, k)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, k)
    return (np.maximum(bh, th) > 12).astype(np.float32)


def _mesh(edges, top, bot, lo, hi):
    """Edge density between two lines over lo..hi (net mesh is busy, floor is not)."""
    h, w = edges.shape
    band = np.zeros((h, w), np.uint8)
    pts = np.array([[lo, _y_at(top, lo) + 3], [hi, _y_at(top, hi) + 3], [hi, _y_at(bot, hi) - 3], [lo, _y_at(bot, lo) - 3]], np.int32)
    cv2.fillPoly(band, [pts], 255)
    area = max(1, int(np.count_nonzero(band)))
    return np.count_nonzero(edges[band > 0]) / area


def _aspect_fit(ratio):
    """1 when the gap between the tapes is the net's usual share of its length."""
    return math.exp(-0.5 * ((ratio - NET_ASPECT * 1.1) / 0.035) ** 2)


def _framing(line, w, h):
    """From behind the end line the whole net is in the picture, level or
    nearly so: a line running off both sides of the picture (a balcony, a
    banner) or tilted steeply (a railing seen at an angle) is less likely."""
    x1, y1, x2, y2 = line
    f = 1.0
    off = int(x1 < 0.03 * w) + int(x2 > 0.97 * w)
    f *= (1.0, 0.85, 0.5)[off]
    tilt = math.degrees(abs(math.atan2(y2 - y1, x2 - x1)))
    f *= math.exp(-0.5 * (tilt / 4.0) ** 2)
    return f


def _placement(line, h):
    """From behind the end line the camera points at the court, so the top tape
    sits near the middle of the picture (about 0.3-0.55 of the height). Long
    lights, beams and balcony edges run across the top of the picture."""
    y = (line[1] + line[3]) / 2 / h
    return float(np.clip((y - 0.1) / 0.17, 0, 1) * np.clip((0.92 - y) / 0.17, 0, 1))


def _top_from_mesh(tex, edges, bot, blen, h):
    """Top tape above a bottom-tape candidate, from where the mesh above it stops.

    Returns (top line, mesh density) or None when there is no mesh above."""
    if abs(bot[3] - bot[1]) > 0.2 * (bot[2] - bot[0]):  # within ~11 degrees: from behind the end line
        return None
    x1, x2 = bot[0] + 0.05 * (bot[2] - bot[0]), bot[2] - 0.05 * (bot[2] - bot[0])
    xs = np.arange(x1, x2, 2.0)
    if len(xs) < 20:
        return None
    hh, ww = tex.shape
    xi = np.clip(xs.round().astype(int), 0, ww - 1)
    base = np.array([_y_at(bot, x) for x in xs])
    kmax = int(0.2 * blen)
    dens = np.zeros(kmax + 1)
    for k in range(kmax + 1):
        yi = (base - k).round().astype(int)
        ok = (yi >= 0) & (yi < hh)
        dens[k] = tex[yi[ok], xi[ok]].mean() if ok.any() else 0.0
    s = max(4, int(0.025 * blen))
    g0 = NET_ASPECT * blen
    best_g, best_step = g0, 0.0
    for g in range(int(0.07 * blen), min(kmax - s, int(0.16 * blen)) + 1):
        inside = dens[max(3, g - 2 * s):g].mean()
        outside = dens[g + 1:g + 1 + s].mean()
        step = inside - outside
        if step > best_step:
            best_g, best_step = g, step
    if best_step < 0.1:
        best_g = g0  # no clear edge (busy background): trust the net's shape
    inside = dens[3:int(best_g)].mean()
    if inside < 0.25:
        return None  # nothing like a mesh above this line
    top = [bot[0], bot[1] - best_g, bot[2], bot[3] - best_g]
    if top[1] < 0 or top[3] < 0:
        return None
    mesh = _mesh(edges, top, bot, bot[0], bot[2])
    if mesh < 1.5 * MIN_MESH:
        return None
    return top, mesh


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
