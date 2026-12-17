"""Ball detectors. Each returns a list of Candidate in normalized coords.

- MotionDetector: no model needed. Finds small, roundish moving blobs.
  Works for fixed cameras; produces false positives the tracker filters out.
- YoloDetector: Ultralytics YOLO. Use a volleyball-trained model for good
  results; a stock COCO model ("sports ball" class) works as a rough start.
"""

from __future__ import annotations

import logging
import math

import cv2
import numpy as np

from .tracker import Candidate


class MotionDetector:
    start_score = 0.0  # scores are shape-based, no confidence to gate on
    def __init__(self, diff_threshold: int = 18, min_area: float = 4, max_area_frac: float = 0.0025):
        self.diff_threshold = diff_threshold
        self.min_area = min_area
        self.max_area_frac = max_area_frac
        self.prev: list[np.ndarray] = []
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))

    def reset(self):
        self.prev = []

    def __call__(self, frame_bgr: np.ndarray) -> list[Candidate]:
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        if len(self.prev) == 2 and self.prev[-1].shape != gray.shape:
            self.prev = []
        if len(self.prev) < 2:
            self.prev.append(gray)
            return []
        g2, g1 = self.prev
        d1 = cv2.absdiff(gray, g1)
        d2 = cv2.absdiff(gray, g2)
        _, m1 = cv2.threshold(d1, self.diff_threshold, 255, cv2.THRESH_BINARY)
        _, m2 = cv2.threshold(d2, self.diff_threshold, 255, cv2.THRESH_BINARY)
        mask = cv2.bitwise_and(m1, m2)  # pixels that are "new" in this frame
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        mask = cv2.dilate(mask, self.kernel)
        self.prev = [g1, gray]

        h, w = gray.shape
        max_area = self.max_area_frac * w * h
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < self.min_area or area > max_area:
                continue
            perim = cv2.arcLength(c, True) or 1
            circ = 4 * math.pi * area / (perim * perim)
            x, y, bw, bh = cv2.boundingRect(c)
            elong = max(bw, bh) / max(1, min(bw, bh))
            if circ < 0.3 or elong > 3.5:
                continue
            m = cv2.moments(c)
            if m["m00"] == 0:
                continue
            cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
            # (No size: a frame-difference blob isn't the ball's outline.)
            out.append(Candidate(cx / w, cy / h, score=float(circ)))
        return out


class YoloDetector:
    # Low-confidence sightings may continue a track, but starting one needs this much.
    start_score = 0.25
    def __init__(self, model_path: str = "yolo11n.pt", conf: float = 0.05, imgsz: int | None = None, device=None):
        from ultralytics import YOLO  # optional dependency

        self.model = YOLO(model_path)
        self.conf = conf
        self.imgsz = imgsz
        self.device = device
        names = self.model.names
        self.classes = [i for i, n in names.items() if "ball" in str(n).lower()] or None

    def reset(self):
        pass

    def __call__(self, frame_bgr: np.ndarray) -> list[Candidate]:
        h, w = frame_bgr.shape[:2]
        res = self.model.predict(
            frame_bgr,
            # Match the frame size so a small ball isn't shrunk further.
            imgsz=self.imgsz or (max(h, w) + 31) // 32 * 32,
            conf=self.conf,
            classes=self.classes,
            device=self.device,
            verbose=False,
        )[0]
        out = []
        for box, score in zip(res.boxes.xywh.tolist(), res.boxes.conf.tolist()):
            cx, cy, bw, bh = box
            # Motion blur stretches the box along the flight; across it, the box
            # is the ball's diameter (used to tell near side from far side).
            out.append(Candidate(cx / w, cy / h, score=float(score), size=min(bw, bh) / h))
        return out


# Ready-made volleyball detector from the VolleyVision research project
# (github.com/Shaamallow/VolleyVision, YOLOv8, no license stated: personal use).
# Pinned to one commit and checked by hash so the file can't change underneath us.
VOLLEYBALL_MODEL_URL = (
    "https://raw.githubusercontent.com/Shaamallow/VolleyVision/"
    "3c3406c7db21e86083ccbc505fd0e5cee4670cc5/models/yolov8_tracking/best.pt"
)
VOLLEYBALL_MODEL_SHA256 = "f324027f2853a293df386b6bb637f486d14eeacbaac1cd214b47ce6192d62d0b"


def fetch_volleyball_model() -> str:
    import hashlib
    import os
    import urllib.request

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(here, "models", "volleyvision_ball.pt")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        print("Downloading the volleyball model (6 MB)...")
        tmp = path + ".part"
        import shutil
        import ssl

        try:  # python.org builds on macOS ship without system certificates
            import certifi

            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            ctx = ssl.create_default_context()
        with urllib.request.urlopen(VOLLEYBALL_MODEL_URL, context=ctx, timeout=60) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(tmp, path)
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if digest != VOLLEYBALL_MODEL_SHA256:
        os.remove(path)
        raise SystemExit("Volleyball model download didn't match the expected file; deleted it. Try again.")
    return path


def best_device():
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


def make_detector(kind: str = "auto", model: str | None = None, device=None):
    """auto = YOLO when a model is given (and ultralytics is installed), else motion.

    model="volleyball" downloads the ready-made volleyball detector.
    """
    if kind == "motion" or (kind == "auto" and not model):
        return MotionDetector()
    if model == "volleyball":
        model = fetch_volleyball_model()
    try:
        return YoloDetector(model or "yolo11n.pt", device=device or best_device())
    except ImportError:
        if kind == "yolo" or model:
            raise SystemExit("This needs the AI add-on: run  pip install ultralytics  (the start script does it for you).")
        return MotionDetector()


# Optional: VolleyVision's action model (YOLOv8m; classes block, defense,
# serve, set, spike), from the same research project as the ball model. Not
# downloaded automatically: put the weights file at companion/models/
# volleyvision_actions.pt (see HANDOFF.md). Without it nothing changes.
ACTIONS_MODEL_NAME = "volleyvision_actions.pt"


def actions_model_path() -> str:
    import os

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(here, "models", ACTIONS_MODEL_NAME)


class ActionDetector:
    """Finds players in a serving pose. Called only on a few frames around each
    serve the tracker finds, so its cost doesn't matter."""

    def __init__(self, model_path: str, conf: float = 0.35, device=None):
        from ultralytics import YOLO  # optional dependency

        self.model = YOLO(model_path)
        self.conf = conf
        self.device = device
        names = getattr(self.model, "names", {}) or {}
        self.serve_class = next((i for i, n in names.items() if str(n).lower().startswith("serv")), None)
        if self.serve_class is None:
            raise ValueError("this model has no 'serve' class")

    def __call__(self, frame_bgr: np.ndarray) -> list[dict]:
        """Serving players: centre x, y and box width, height, as fractions of
        the frame, with the model's confidence."""
        h, w = frame_bgr.shape[:2]
        res = self.model.predict(frame_bgr, conf=self.conf, classes=[self.serve_class], verbose=False,
                                 device=self.device)[0]
        return [{"x": cx / w, "y": cy / h, "w": bw / w, "h": bh / h, "conf": float(c)}
                for (cx, cy, bw, bh), c in zip(res.boxes.xywh.tolist(), res.boxes.conf.tolist())]


def make_action_detector(device=None):
    """The action model if its weights are installed (and ultralytics is), else None."""
    import os

    path = actions_model_path()
    if not os.path.exists(path):
        return None
    try:
        return ActionDetector(path, device=device or best_device())
    except Exception as exc:  # a broken or wrong file must not stop the helper
        logging.getLogger("vbtracer").warning("Action model not used: %s", exc)
        return None
