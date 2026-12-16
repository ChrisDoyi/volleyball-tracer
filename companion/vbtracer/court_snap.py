"""Find bright painted lines near manually selected court corners."""

import cv2
import numpy as np

from . import court

MAX_MOVE = 12.0


def _line(gray, corner, toward):
    """Find one bright stripe running toward the adjacent clicked corner."""
    direction = toward - corner
    length = np.linalg.norm(direction)
    if length < 18:
        return None
    direction /= length
    normal = np.array([-direction[1], direction[0]])
    distance = np.linspace(6, min(length - 3, 42), 24)
    if distance[-1] < 18:
        return None
    offsets = np.linspace(-MAX_MOVE, MAX_MOVE, 49)
    slopes = np.linspace(-0.24, 0.24, 17)
    shifted = offsets[None, :, None] + slopes[:, None, None] * distance
    base = corner + distance[None, None, :, None] * direction

    def samples(across):
        p = base + (shifted + across)[..., None] * normal
        shape = p.shape[:-1]
        x, y = (np.ascontiguousarray(p[..., axis].reshape(-1, len(distance)), dtype=np.float32)
                for axis in (0, 1))
        return cv2.remap(gray, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).reshape(shape)

    center = samples(0)
    # A stripe must be brighter than the surface on both sides. Sampling
    # several widths accommodates painted lines that shrink with perspective.
    merit = np.zeros(center.shape[:2])
    for width in (1.5, 2.5, 4.0):
        contrast = center - np.maximum(samples(width), samples(-width))
        quality = np.median(contrast, axis=-1)
        quality[np.mean(contrast >= 8, axis=-1) < 0.66] = 0
        merit = np.maximum(merit, quality)
    i, j = np.unravel_index(np.argmax(merit), merit.shape)
    best = merit[i, j]
    if best < 14:
        return None

    # Comparable parallel marks may be another sport's lines. Keep the click
    # when there is no single stripe that stands out.
    separation = np.abs((offsets[None, :] - offsets[j]) + (slopes[:, None] - slopes[i]) * 20)
    if np.any((merit >= 0.84 * best) & (separation >= 3.5)):
        return None
    return corner + offsets[j] * normal, direction + slopes[i] * normal


def snap_corners(frame, corners):
    """Return four normalized corners; never move one more than 12 frame pixels."""
    pts = np.asarray(corners, dtype=float)
    if pts.shape != (4, 2) or not np.isfinite(pts).all() or np.any((pts < 0) | (pts > 1)):
        raise ValueError("Expected four normalized court corners")
    if frame is None:
        return pts.tolist()
    h, w = frame.shape[:2]
    scale = np.array([w, h])
    picture = pts * scale
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    result = picture.copy()
    for i, click in enumerate(picture):
        a = _line(gray, click, picture[(i - 1) % 4])
        b = _line(gray, click, picture[(i + 1) % 4])
        if a is None or b is None:
            continue
        p, u = a
        q, v = b
        coeff = np.column_stack((u, -v))
        if abs(np.linalg.det(coeff)) < 0.20:
            continue
        crossing = p + np.linalg.solve(coeff, q - p)[0] * u
        if np.linalg.norm(crossing - click) <= MAX_MOVE and np.all((crossing >= 0) & (crossing < scale)):
            result[i] = crossing
    snapped = result / scale
    if np.array_equal(result, picture):
        return pts.tolist()
    before = court.calibrate(pts, w / h)
    after = court.calibrate(snapped, w / h)
    if after is None:
        return pts.tolist()
    if before is not None:
        # A small change at the net must not swing the drawn near end to
        # the side of the image. Such intersections are too risky to use.
        baseline = [[-4.5, 0, -9], [4.5, 0, -9]]
        old_x, _, old_z = before.project(baseline)
        new_x, _, new_z = after.project(baseline)
        if (np.all(old_z > 0.5) and np.all(new_z > 0.5)
                and abs(float(np.mean(new_x - old_x))) > 0.06):
            return pts.tolist()
    return snapped.tolist()
