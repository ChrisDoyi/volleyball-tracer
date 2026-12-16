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


def _rec_gym_image():
    """Low phone camera in a rec gym: long ceiling lights across the top, and a
    bright wall behind the net so its top tape doesn't stand out; only the
    bottom tape and the mesh above it do."""
    h, w = 720, 1280
    img = np.full((h, w, 3), (150, 150, 155), np.uint8)  # grey concrete
    for y in (20, 95, 130):  # rows of ceiling lights and beams
        cv2.line(img, (120, y), (1180, y), (250, 250, 250), 5)
    cv2.rectangle(img, (0, 200), (w, 330), (225, 225, 228), -1)  # bright wall behind the net
    cv2.rectangle(img, (0, 330), (w, 430), (60, 60, 70), -1)  # dark curtain lower down
    cv2.rectangle(img, (0, 430), (w, h), (90, 150, 210), -1)  # wood floor
    top, bot, x1, x2 = 252, 345, 180, 1100
    for x in range(x1, x2, 13):  # mesh: dark strands
        cv2.line(img, (x, top), (x, bot), (40, 40, 40), 1)
    for y in range(top, bot, 13):
        cv2.line(img, (x1, y), (x2, y), (40, 40, 40), 1)
    cv2.line(img, (x1, top), (x2, top), (232, 232, 232), 4)  # top tape, lost against the wall
    cv2.line(img, (x1, bot), (x2, bot), (240, 240, 240), 4)  # bottom tape, against the curtain
    for x in (120, 1160):  # posts
        cv2.rectangle(img, (x - 18, 240), (x + 18, 500), (170, 90, 30), -1)
    return img, top / h


def test_rec_gym_net_not_ceiling_lights():
    img, top = _rec_gym_image()
    r = detect_net(img)
    assert r is not None
    (x1, y1), (x2, y2) = r["net"]
    assert abs(y1 - top) < 0.03 and abs(y2 - top) < 0.03, r


def test_server_uses_median_of_frames():
    from vbtracer.server import Session

    class _Det:
        def __call__(self, frame):
            return []

    s = Session(lambda: _Det())
    img = _court_image()
    rng = np.random.default_rng(1)
    results = []
    for i in range(5):
        f = img.copy()
        # A "player" standing in front of a different part of the net each time.
        x = int(rng.integers(250, 950))
        cv2.rectangle(f, (x, 200), (x + 120, 650), (30, 30, 200), -1)
        results.append(s.find_net(f, first=(i == 0)))
    assert [r for r, _ in results[:3]] == [None, None, None]
    result, sig = results[-1]
    assert sig  # the gym's fingerprint comes back too, to remember the net by
    (x1, y1), (x2, y2) = result["net"]
    assert abs(y1 - 280 / 720) < 0.01 and abs(y2 - 280 / 720) < 0.01


def test_remembered_net_follows_the_same_camera_spot():
    from vbtracer.netfind import encode_signature, scene_signature

    img = _court_image()
    mine = [[0.2, 0.39], [0.8, 0.39]]  # what the user confirmed on an earlier video
    hint = {"net": mine, "sig": encode_signature(scene_signature(img)), "id": 7}
    # Same gym, camera set up 12 px further right and 9 px lower.
    moved = cv2.warpAffine(img, np.float32([[1, 0, 12], [0, 1, 9]]), (1280, 720), borderMode=cv2.BORDER_REPLICATE)
    r = detect_net(moved, hints=[hint])
    assert r["method"] == "remembered" and r["hint_id"] == 7
    (x1, y1), (x2, y2) = r["net"]
    assert abs(x1 - (0.2 + 12 / 1280)) < 0.004 and abs(y1 - (0.39 + 9 / 720)) < 0.004
    # A different gym: the remembered net is not used.
    other, _ = _rec_gym_image()
    r = detect_net(other, hints=[hint])
    assert r is not None and r["method"] == "tape"


def test_offers_next_best_lines():
    img = _court_image()
    # A second net-like structure higher up: a balcony rail with bars under it.
    for x in range(150, 1130, 9):
        cv2.line(img, (x, 120), (x, 210), (90, 90, 90), 1)
    cv2.line(img, (150, 120), (1130, 120), (245, 245, 245), 5)
    cv2.line(img, (150, 210), (1130, 210), (245, 245, 245), 3)
    r = detect_net(img)
    lines = [r["net"]] + r["alts"]
    ys = [round((a[0][1] + a[1][1]) / 2, 3) for a in lines]
    assert any(abs(y - 280 / 720) < 0.01 for y in ys) and any(abs(y - 120 / 720) < 0.01 for y in ys), ys
