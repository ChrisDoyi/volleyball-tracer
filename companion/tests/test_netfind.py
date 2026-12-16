import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vbtracer.netfind import detect_net  # noqa: E402


def _court_image(with_net=True):
    """End-line view: floor, court lines, net with two tapes, mesh and antennas."""
    h, w = 720, 1280
    img = np.full((h, w, 3), (40, 40, 50), np.uint8)
    cv2.rectangle(img, (0, 330), (w, h), (150, 120, 60), -1)  # floor
    # Court lines (white, long and horizontal: easy to confuse with the net).
    for y in (620, 520, 430):
        cv2.line(img, (150, y), (1130, y), (235, 235, 235), 4)
    if with_net:
        top, bot, x1, x2 = 280, 370, 200, 1080
        for x in range(x1, x2, 14):  # mesh
            cv2.line(img, (x, top), (x, bot), (25, 25, 25), 1)
        for y in range(top, bot, 14):
            cv2.line(img, (x1, y), (x2, y), (25, 25, 25), 1)
        cv2.line(img, (x1, top), (x2, top), (245, 245, 245), 6)  # top tape
        cv2.line(img, (x1, bot), (x2, bot), (235, 235, 235), 3)  # bottom tape
        for x in (240, 1040):  # antennas
            cv2.line(img, (x, top - 120), (x, top), (240, 240, 240), 3)
    return img


def test_finds_top_tape_not_court_lines():
    r = detect_net(_court_image())
    assert r is not None and r["method"] == "tape"
    (x1, y1), (x2, y2) = r["net"]
    assert abs(y1 - 280 / 720) < 0.01 and abs(y2 - 280 / 720) < 0.01
    # Antennas trim the ends.
    assert abs(x1 - 240 / 1280) < 0.02 and abs(x2 - 1040 / 1280) < 0.02


def test_court_lines_alone_are_not_a_net():
    assert detect_net(_court_image(with_net=False)) is None


def test_side_view_uses_centre_line():
    h, w = 720, 1280
    img = np.full((h, w, 3), (40, 40, 50), np.uint8)
    cv2.rectangle(img, (0, 330), (w, h), (150, 120, 60), -1)
    cv2.line(img, (650, 700), (640, 360), (235, 235, 235), 4)  # centre line on the floor
    cv2.line(img, (640, 360), (636, 200), (230, 230, 230), 3)  # far post
    cv2.line(img, (300, 690), (420, 360), (235, 235, 235), 4)  # attack/baselines, slanted
    cv2.line(img, (990, 690), (870, 360), (235, 235, 235), 4)
    r = detect_net(img)
    assert r is not None and r["method"] == "centreline"
    (x1, _), (x2, _) = r["net"]
    assert abs(x1 - 0.5) < 0.03 and abs(x2 - 0.5) < 0.03
