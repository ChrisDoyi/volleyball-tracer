"""Draws tracers onto frames (used by the offline video mode).

Mirrors the browser overlay: thin lines, colour by touch type, each segment
fades out after it ends (next touch or net crossing).
"""

from __future__ import annotations

import cv2
import numpy as np

# Same palette as the extension (hex RGB).
_OTHER = "#06D6A0"
COLORS_HEX = {
    "serve": "#FFD166",
    "receive": _OTHER,
    "dig": _OTHER,
    "set": "#C8A2FF",
    "attack": _OTHER,
    "block": _OTHER,
    "free": _OTHER,
}


def _bgr(hex_rgb: str):
    h = hex_rgb.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return (b, g, r)


COLORS = {k: _bgr(v) for k, v in COLORS_HEX.items()}


class Overlay:
    """Keeps segments from tracker events and renders them at a given time."""

    def __init__(self, fade_seconds: float = 1.0, line_scale: float = 0.004):
        self.fade = fade_seconds
        self.line_scale = line_scale
        self.segs: dict[int, dict] = {}

    def apply(self, events: list[dict]):
        for ev in events:
            typ = ev["type"]
            if typ == "reset":
                self.segs.clear()
            elif typ == "segment_start":
                self.segs[ev["seg"]] = {"label": ev["label"], "pts": [], "end": None}
            elif typ == "point":
                s = self.segs.get(ev["seg"])
                if s is not None:
                    s["pts"].append((ev["t"], ev["x"], ev["y"]))
            elif typ == "segment_end":
                s = self.segs.get(ev["seg"])
                if s is not None:
                    s["end"] = ev["t"]
            elif typ == "trim":
                s = self.segs.get(ev["seg"])
                if s is not None:
                    s["pts"] = [p for p in s["pts"] if p[0] <= ev["t"]]
            elif typ == "label":
                s = self.segs.get(ev["seg"])
                if s is not None:
                    s["label"] = ev["label"]

    def draw(self, frame: np.ndarray, t: float, legend: bool = True) -> np.ndarray:
        h, w = frame.shape[:2]
        thick = max(2, int(round(self.line_scale * h)))
        out = frame
        dead = []
        for sid, s in self.segs.items():
            if s["end"] is not None and t > s["end"]:
                alpha = 1.0 - (t - s["end"]) / self.fade
            else:
                alpha = 1.0
            if alpha <= 0:
                dead.append(sid)
                continue
            pts = [(int(x * w), int(y * h)) for (pt, x, y) in s["pts"] if pt <= t + 1e-6]
            if len(pts) < 2:
                continue
            layer = out.copy()
            cv2.polylines(layer, [np.array(pts, np.int32)], False, COLORS.get(s["label"], (255, 255, 255)), thick, cv2.LINE_AA)
            out = cv2.addWeighted(layer, alpha, out, 1 - alpha, 0)
        for sid in dead:
            del self.segs[sid]
        if legend:
            self._legend(out)
        return out

    def _legend(self, frame):
        h = frame.shape[0]
        scale = h / 1080
        y = int(30 * scale) + 10
        for name, col in COLORS.items():
            cv2.line(frame, (10, y), (10 + int(30 * scale) + 8, y), col, max(2, int(4 * scale)), cv2.LINE_AA)
            cv2.putText(frame, name, (20 + int(34 * scale), y + int(8 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale + 0.2, col, 1, cv2.LINE_AA)
            y += int(30 * scale) + 6
