"""Court calibration and 3D ball flights, for ball speeds you can trust.

The camera is worked out once per gym from the four corners of the far half
of the court (clicked by the viewer): where the sidelines meet the far end line
and the centre line under the net. That square, 9 m by 9 m on the floor, fixes
the lens's zoom and where the camera stands and points. The net tape then
tells a men's net (2.43 m) from a women's (2.24 m).

With the camera known, a ball's flight between two touches is fitted in 3D:
a throw under gravity and air drag that, seen through this camera, lands on
every sighting of the ball. Its speed at the start is the speed off the hand.

Court axes, in metres: X across the court (-4.5 to 4.5), Y up, Z along it from
the net (0) to the far end line (9); the camera is at negative Z.
Picture coordinates are fractions of the frame (x across, y down).
"""

from __future__ import annotations

import math

import numpy as np

BALL_M = 0.21
G = 9.81
# Air drag: deceleration = DRAG * speed^2 (per metre). A volleyball (270 g,
# 21 cm) with a drag coefficient of about 0.25 at spike and serve speeds.
DRAG = 0.019
NET_HEIGHTS = (2.43, 2.24)

# Far half of the court: far-left, far-right (far end line), then right and
# left at the centre line, as the viewer sees them from behind the near end.
FAR_HALF = np.array([[-4.5, 9.0], [4.5, 9.0], [4.5, 0.0], [-4.5, 0.0]])


class Camera:
    """A pinhole camera in court coordinates."""

    def __init__(self, f: float, R: np.ndarray, C: np.ndarray, aspect: float):
        self.f = float(f)  # focal length in frame heights
        self.R = np.asarray(R, float)  # court -> camera (x right, y down, z forward)
        self.C = np.asarray(C, float)  # camera position in the court
        self.aspect = float(aspect)
        self.net_height = NET_HEIGHTS[0]

    def project(self, P):
        """Court points (N x 3) -> picture x, y (fractions) and depth (m)."""
        Q = (np.atleast_2d(P) - self.C) @ self.R.T
        z = Q[:, 2]
        x = 0.5 + self.f * Q[:, 0] / z / self.aspect
        y = 0.5 + self.f * Q[:, 1] / z
        return x, y, z

    def ray(self, x, y):
        """Direction (court axes) of the line of sight through a picture point."""
        d = np.array([(x - 0.5) * self.aspect / self.f, (y - 0.5) / self.f, 1.0])
        d = self.R.T @ d
        return d / np.linalg.norm(d)

    def to_dict(self):
        return {"f": self.f, "R": self.R.tolist(), "C": self.C.tolist(), "aspect": self.aspect,
                "net_height": self.net_height}


def _homography(src, dst):
    A = []
    for (X, Z), (u, v) in zip(src, dst):
        A.append([X, Z, 1, 0, 0, 0, -u * X, -u * Z, -u])
        A.append([0, 0, 0, X, Z, 1, -v * X, -v * Z, -v])
    _, _, vt = np.linalg.svd(np.array(A, float))
    return vt[-1].reshape(3, 3)


def calibrate(corners, aspect: float, net=None) -> Camera | None:
    """Camera from the far half court's four corners (picture fractions, in
    FAR_HALF order) and, optionally, the net tape ((x1, y1), (x2, y2)).

    None if the corners can't come from a real camera."""
    pts = np.array(corners, float)
    if pts.shape != (4, 2):
        return None
    # Picture points in frame heights from the centre (principal point).
    uv = np.column_stack([(pts[:, 0] - 0.5) * aspect, pts[:, 1] - 0.5])
    H = _homography(FAR_HALF, uv)
    h1, h2 = H[:, 0], H[:, 1]
    # Square pixels, centred lens: the floor's two axes are at right angles and
    # equally long, which leaves one unknown, the zoom (w = 1 / f^2).
    a = np.array([h1[0] * h2[0] + h1[1] * h2[1], h1[0] ** 2 + h1[1] ** 2 - h2[0] ** 2 - h2[1] ** 2])
    b = np.array([h1[2] * h2[2], h1[2] ** 2 - h2[2] ** 2])
    w = -float(a @ b) / float(a @ a)
    if not w > 0:
        return None
    f = 1.0 / math.sqrt(w)
    if not 0.3 < f < 8.0:  # about 135 to 7 degrees top to bottom
        return None
    M = np.diag([1 / f, 1 / f, 1.0]) @ H
    lam = 2.0 / (np.linalg.norm(M[:, 0]) + np.linalg.norm(M[:, 1]))
    if M[2, 2] * lam < 0:
        lam = -lam  # the court is in front of the camera
    r1, r3, t = lam * M[:, 0], lam * M[:, 1], lam * M[:, 2]
    r2 = np.cross(r3, r1)  # court Y (up) is -y (down) in the picture...
    if r2[1] > 0:
        r2 = -r2  # ...so it must point up the picture
    R = np.column_stack([r1, r2, r3])
    u, _, vt = np.linalg.svd(R)  # nearest true rotation
    R = u @ vt
    C = -R.T @ t
    if C[2] >= 0 or C[1] <= 0:
        return None  # must stand behind the net, above the floor
    cam = Camera(f, R, C, aspect)
    if net is not None:
        # Which net height fits the tape in the picture better?
        (x1, y1), (x2, y2) = net
        errs = []
        for h in NET_HEIGHTS:
            px, py, _ = cam.project(np.array([[-4.5, h, 0.0], [4.5, h, 0.0]]))
            # Height of the tape line at the predicted ends' x.
            yy = [y1 + (y2 - y1) * (xx - x1) / (x2 - x1) for xx in px] if x2 != x1 else [y1, y2]
            errs.append(abs(py[0] - yy[0]) + abs(py[1] - yy[1]))
        cam.net_height = NET_HEIGHTS[int(np.argmin(errs))]
    return cam


# --------------------------------------------------------------- 3D flights
def simulate_many(p0, v0, ts, drag=DRAG, step=1 / 120):
    """Ball positions (B x len(ts) x 3) at times ts (from 0, increasing) for
    B throws at once, each from p0[b] with velocity v0[b] (B x 3)."""
    p = np.array(p0, float).reshape(-1, 3).copy()
    v = np.array(v0, float).reshape(-1, 3).copy()
    out = np.empty((p.shape[0], len(ts), 3))
    g = np.array([0.0, -G, 0.0])

    def acc(v):
        return g - drag * np.linalg.norm(v, axis=1, keepdims=True) * v

    t = 0.0
    for i, tt in enumerate(ts):
        while t < tt - 1e-9:
            h = min(step, tt - t)
            k1 = acc(v)
            v2 = v + 0.5 * h * k1
            k2 = acc(v2)
            v3 = v + 0.5 * h * k2
            k3 = acc(v3)
            v4 = v + h * k3
            k4 = acc(v4)
            p = p + h / 6 * (v + 2 * v2 + 2 * v3 + v4)
            v = v + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
            t += h
        out[:, i] = p
    return out


def simulate(p0, v0, ts, drag=DRAG):
    """Ball positions at times ts (from 0), thrown from p0 with velocity v0."""
    return simulate_many(p0, v0, ts, drag)[0]


class Flight3D:
    def __init__(self, p0, v0, rms_px, speed_sd, n):
        self.p0 = p0  # where the ball left the hand (court metres)
        self.v0 = v0  # its velocity then (m/s)
        self.speed = float(np.linalg.norm(v0))
        self.rms_px = rms_px  # how far, on average, the fit misses a sighting (pixels at 720p)
        self.speed_sd = speed_sd  # uncertainty of the speed (m/s)
        self.n = n


def fit_flight(cam: Camera, pts, t0: float, size_scale: float = 1.0, drag: float | None = None,
               sd_px: float = 2.0, sd_size: float = 0.15, start=None, sd_start: float = 0.25) -> Flight3D | None:
    """Fit a throw under gravity and drag to one flight's sightings.

    pts: (t, x, y, score, size) with x in frame heights (x * aspect), as the
    tracker keeps them; size in frame heights (0 = unknown). t0: the touch.
    start: where the ball was at the touch (court metres), from the flight
    before it, if known: a short, fast flight (a spike) is then pinned down
    much better.
    """
    if drag is None:
        drag = DRAG
    pts = sorted(pts, key=lambda p: p[0])
    if len(pts) < 6:
        return None
    ts = np.array([p[0] for p in pts]) - t0
    if ts[0] < -1e-6:
        keep = ts >= -1e-6
        pts = [p for p, k in zip(pts, keep) if k]
        ts = ts[keep]
    xs = np.array([p[1] for p in pts]) / cam.aspect
    ys = np.array([p[2] for p in pts])
    ss = np.array([(p[4] if len(p) > 4 else 0.0) / size_scale for p in pts])
    sized = ss > 0
    sd = sd_px / 720.0

    # Start: back-project the first sightings at the depth their size gives
    # (or at the net when sizes are missing), and difference them.
    def guess_point(i):
        depth = cam.f * BALL_M / ss[i] if ss[i] > 0 else -cam.C[2]
        d_cam = np.array([(xs[i] - 0.5) * cam.aspect / cam.f, (ys[i] - 0.5) / cam.f, 1.0]) * depth
        return cam.C + cam.R.T @ d_cam

    n = len(ts)
    j = min(n - 1, max(3, n // 3))
    pa, pb = guess_point(0), guess_point(j)
    dt = ts[j] - ts[0]
    v = (pb - pa) / dt
    v[1] += 0.5 * G * dt
    th = np.concatenate([pa - v * ts[0], v])
    if start is not None:
        start = np.asarray(start, float)
        th[:3] = start
        th[3:] = (pb - start) / max(ts[j], 1e-3)
        th[4] += 0.5 * G * ts[j]

    def resid_of(th, P):
        px, py, z = cam.project(P)
        if np.any(z <= 0.5):
            return None
        r = [(xs - px) * cam.aspect / sd, (ys - py) / sd]
        if sized.any():
            r.append(np.log(ss[sized] * z[sized] / (cam.f * BALL_M)) / sd_size)
        if start is not None:
            r.append((th[:3] - start) / sd_start)
        return np.concatenate(r)

    def resid(th):
        return resid_of(th, simulate(th[:3], th[3:], ts, drag))

    r = resid(th)
    if r is None:
        return None
    cost = float(r @ r)
    lam = 1e-3
    J = None
    for _ in range(25):
        J = np.empty((len(r), 6))
        ths = th + np.eye(6) * 1e-4
        Ps = simulate_many(ths[:, :3], ths[:, 3:], ts, drag)
        for k in range(6):
            rk = resid_of(ths[k], Ps[k])
            if rk is None:
                return None
            J[:, k] = (rk - r) / 1e-4
        A = J.T @ J
        gvec = J.T @ r
        improved = False
        while lam < 1e8:
            try:
                step = np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-12), -gvec)
            except np.linalg.LinAlgError:
                return None
            r2 = resid(th + step)
            if r2 is not None and float(r2 @ r2) < cost:
                th, r, cost = th + step, r2, float(r2 @ r2)
                lam = max(lam / 3, 1e-6)
                improved = True
                break
            lam *= 4
        if not improved or np.linalg.norm(step) < 1e-6:
            break
    dof = max(1, len(r) - 6)
    scale = cost / dof
    try:
        cov = np.linalg.inv(J.T @ J) * max(1.0, scale)
    except np.linalg.LinAlgError:
        return None
    v0 = th[3:]
    sp = float(np.linalg.norm(v0))
    grad = v0 / max(sp, 1e-9)
    speed_sd = float(math.sqrt(max(0.0, grad @ cov[3:, 3:] @ grad)))
    m = 2 * len(ts)
    rms_px = float(math.sqrt(float(r[:m] @ r[:m]) / m)) * sd_px
    return Flight3D(th[:3], v0, rms_px, speed_sd, len(ts))


def trusted(fl: Flight3D | None, cam: Camera) -> bool:
    """Is this a speed worth showing? The fit must land on the sightings, be
    sure of itself, and start somewhere a ball can be hit from."""
    if fl is None or fl.n < 8:
        return False
    if fl.rms_px > 4.0 or fl.speed_sd > 0.08 * fl.speed + 0.3:
        return False
    x, y, z = fl.p0
    return abs(x) < 7.5 and -0.2 < y < 4.5 and -12.5 < z < 12.5 and 1.0 < fl.speed < 45.0
