"""Ball detectors. Each returns a list of Candidate in normalized coords.

- MotionDetector: no model needed. Finds small, roundish moving blobs.
  Works for fixed cameras; produces false positives the tracker filters out.
- YoloDetector: Ultralytics YOLO. Use a volleyball-trained model for good
  results; a stock COCO model ("sports ball" class) works as a rough start.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from .tracker import Candidate


class MotionDetector:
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
            out.append(Candidate(cx / w, cy / h, score=float(circ)))
        return out


class YoloDetector:
    def __init__(self, model_path: str = "yolo11n.pt", conf: float = 0.15, imgsz: int = 640, device=None):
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
            imgsz=self.imgsz,
            conf=self.conf,
            classes=self.classes,
            device=self.device,
            verbose=False,
        )[0]
        out = []
        for box, score in zip(res.boxes.xywh.tolist(), res.boxes.conf.tolist()):
            cx, cy = box[0], box[1]
            out.append(Candidate(cx / w, cy / h, score=float(score)))
        return out


def make_detector(kind: str = "auto", model: str | None = None, device=None):
    """auto = YOLO when a model file is given (and ultralytics is installed), else motion."""
    if kind == "motion" or (kind == "auto" and not model):
        return MotionDetector()
    try:
        return YoloDetector(model or "yolo11n.pt", device=device)
    except ImportError:
        if kind == "yolo":
            raise
        return MotionDetector()
