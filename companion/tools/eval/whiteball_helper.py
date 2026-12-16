"""Helper for browser tests on synthetic video: a white ball found by colour (no AI model).
Run: python companion/tools/eval/whiteball_helper.py  (listens on ws://127.0.0.1:8765)"""
import os as _os
COMPANION = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
import sys
sys.path.insert(0, COMPANION)
import cv2, numpy as np
from vbtracer import server
from vbtracer.tracker import Candidate

class WhiteBall:
    start_score = 0.25
    device = 'cpu'
    def __call__(self, frame):
        h, w = frame.shape[:2]
        m = cv2.inRange(frame, (225, 225, 225), (255, 255, 255))
        n, lab, stats, cents = cv2.connectedComponentsWithStats(m)
        out = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if 4 <= area <= 900 and 0.5 < bw / max(1, bh) < 2:
                out.append(Candidate(cents[i][0] / w, cents[i][1] / h, score=0.8, size=min(bw, bh) / h))
        return out
if __name__ == "__main__":
    server.make_detector = lambda *a, **k: WhiteBall()
    sys.argv = ['vbtracer.server']
    server.main()
