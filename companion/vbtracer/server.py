"""Companion app: receives video frames from the browser extension, finds the
ball, and sends back tracer events.

Run:  python -m vbtracer.server            (localhost only)
      python -m vbtracer.server --lan      (let another computer on your network connect)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import logging
import os
import time

import cv2
import numpy as np
import websockets

from . import court
from .court_snap import snap_corners
from .detectors import MotionDetector, make_action_detector, make_detector
from .netfind import detect_net, encode_signature, scene_signature
from .tracker import Tracker, TrackerConfig

log = logging.getLogger("vbtracer")
SLOW_MS = 0  # testing aid: pretend each frame takes this much longer
NET_FRAMES = 7  # frames kept for the net finder's median
NET_WORK_W = 960


class Session:
    def __init__(self, detector_factory):
        self.detector = detector_factory()
        self.tracker = Tracker(TrackerConfig(start_score=getattr(self.detector, "start_score", 0.0)))
        self.debug = False
        self.frames = 0
        self.last_cands = []
        self.net_frames: list[np.ndarray] = []
        self.net_hints: list = []  # nets the user confirmed before, with their gym's fingerprint
        self.court_corners = None  # the viewer's court clicks, to redo the camera if the frame changes
        self.scout_prev = None  # (t, sightings) of the last scouting frame
        self.scout_hits = 0
        # Optional serve check with VolleyVision's action model (None if not
        # installed): the last second or so of frames, small, to look back at
        # when the tracker finds a serve.
        self.actions = None
        self.recent_frames: list[tuple[float, np.ndarray]] = []

    def serve_pose(self, t_serve: float) -> dict:
        """Was a player in a serving pose just before the ball left the hand?
        Looks at up to 4 frames from 0.7 s before the serve to just after."""
        frames = [(ft, f) for ft, f in self.recent_frames if t_serve - 0.7 <= ft <= t_serve + 0.15]
        if len(frames) > 4:
            step = (len(frames) - 1) / 3
            frames = [frames[round(i * step)] for i in range(4)]
        if not frames:
            return {"ran": False}
        boxes = [b for _, f in frames for b in self.actions(f)]
        if not boxes:
            return {"ran": True, "seen": False}
        best = max(boxes, key=lambda b: b["conf"])
        return {"ran": True, "seen": True, "h": round(best["h"], 4), "x": round(best["x"], 4),
                "y": round(best["y"], 4), "conf": round(best["conf"], 2)}

    def find_net(self, frame: np.ndarray, first: bool):
        """Look for the net in the median of the last few frames sent for it.

        Players and the ball move between frames while the net stays put, so
        the median shows the net (and the gym) with the people mostly gone."""
        if first:
            self.net_frames = []
        h, w = frame.shape[:2]
        if w > NET_WORK_W:
            frame = cv2.resize(frame, (NET_WORK_W, int(round(h * NET_WORK_W / w))), interpolation=cv2.INTER_AREA)
        if self.net_frames and self.net_frames[-1].shape != frame.shape:
            self.net_frames = []
        self.net_frames = (self.net_frames + [frame])[-NET_FRAMES:]
        if len(self.net_frames) < 4:
            return None, None
        median = np.median(np.stack(self.net_frames), axis=0).astype(np.uint8)
        return detect_net(median, hints=self.net_hints), encode_signature(scene_signature(median))

    def scene_sig(self, frame: np.ndarray) -> str:
        """Fingerprint of the gym, for a net the user just set by hand."""
        return encode_signature(scene_signature(frame))

    def configure(self, msg: dict):
        if "aspect" in msg and msg["aspect"]:
            self.tracker.cfg.aspect = float(msg["aspect"])
        if "net" in msg:
            self.tracker.set_net(msg["net"])
            if self.court_corners and "court" not in msg:
                self.set_court(self.court_corners)  # the tape picks the net height
        if "debug" in msg:
            self.debug = bool(msg["debug"])
        if "court" in msg:
            return self.set_court(msg["court"], msg.get("court_req"))
        return None

    def set_court(self, corners, req=None) -> dict:
        """Work out the camera from the four clicked court corners (or forget
        it with None). The reply draws the whole court back over the video so
        the viewer can see at a glance whether the clicks were right."""
        reply = {"type": "court_result", "req": req, "ok": False}
        self.court_corners = corners or None
        if not corners:
            self.tracker.set_court(None)
            return reply
        aspect = self.tracker.cfg.aspect
        cam = court.calibrate(corners, aspect, self.tracker.net_raw)
        self.tracker.set_court(cam)
        if cam is None:
            reply["error"] = "Those corners don't fit a court seen from behind. Check the order and try again."
            log.info("Court corners rejected")
            return reply
        reply.update(ok=True, **court.summary(cam))
        log.info("Court marked: camera %.1f m up, %.1f m behind the net, lens %.2f, net %.2f m",
                 cam.C[1], -cam.C[2], cam.f, cam.net_height)
        return reply

    def reset(self, wait_for_serve: bool = False):
        self.tracker.reset()
        if wait_for_serve:
            # Skipped ahead to just before a serve: draw nothing until it's hit.
            self.tracker.in_play = False
        if hasattr(self.detector, "reset"):
            self.detector.reset()

    def process(self, t: float, jpeg: bytes, scout: bool = False) -> list[dict]:
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return []
        if scout:
            return self.scout(t, self.detector(frame))
        self.scout_prev = None
        h, w = frame.shape[:2]
        if abs(self.tracker.cfg.aspect - w / h) > 1e-3:
            self.tracker.cfg.aspect = w / h
            if self.court_corners:
                self.set_court(self.court_corners)
        cands = self.detector(frame)
        self.last_cands = [[round(c.x, 4), round(c.y, 4), round(c.score, 2), round(c.size, 4)] for c in cands[:30]]
        if self.actions is None:
            return self.tracker.update(t, cands)
        small = frame if w <= 960 else cv2.resize(frame, (960, int(round(h * 960 / w))), interpolation=cv2.INTER_AREA)
        self.recent_frames = [(ft, f) for ft, f in self.recent_frames if t - 1.5 <= ft < t] + [(t, small)]
        out = self.tracker.update(t, cands)
        for ev in list(out):
            if ev["type"] == "serve_start" and ev.get("confidence") != "missed serve":
                pose = self.serve_pose(ev["t"])
                self.tracker.note_serve_pose(ev["t"], pose)
                out.append({"type": "serve_pose", "t": ev["t"], **pose})
        return out


    def scout(self, t: float, cands) -> list[dict]:
        """Fast-forwarding between points: frames come too far apart to track,
        so only say when a ball is flying (above the net tape, and moving
        between two frames). The overlay then goes back a couple of seconds
        and plays the start of the point at normal speed.

        One moving pair is enough. Waiting for two in a row skipped about 7%
        of whole rallies on the 19 test clips (21% when frames come 0.8 s
        apart), mostly in gyms where the ball spends little time above the
        tape. A false stop only costs a few seconds at 1x; a skipped rally
        is lost."""
        a = self.tracker.cfg.aspect
        floor = max(0.3, getattr(self.detector, "start_score", 0.0))
        net = self.tracker.net_raw
        up = []
        for c in cands:
            if c.score < floor:
                continue
            if net is not None:
                (x1, y1), (x2, y2) = net
                tape = y1 + (y2 - y1) * (c.x - x1) / (x2 - x1) if x2 != x1 else min(y1, y2)
                if c.y > tape:
                    continue
            up.append((c.x * a, c.y))
        prev = self.scout_prev
        self.scout_prev = (t, up)
        moving = False
        if prev and 0 < t - prev[0] < 1.0:
            for x, y in up:
                d = min((math.hypot(x - px, y - py) for px, py in prev[1]), default=None)
                if d is not None and 0.02 < d < 0.6:
                    moving = True
                    break
        self.scout_hits = self.scout_hits + 1 if moving else 0
        if self.scout_hits >= 1:
            self.scout_hits = 0
            return [{"type": "airborne", "t": t}]
        return []


def default_width(det) -> int:
    """A small far-away ball needs every pixel: shrinking 1280 px video to 960
    halves how often the AI is sure it sees the ball in phone footage. An
    NVIDIA GPU takes full 720p frames in the same ~11 ms; elsewhere stay at 960."""
    return 1280 if str(getattr(det, "device", "") or "").startswith("cuda") else 960


def extension_version():
    """Version of the extension files next to this helper (to spot a stale extension)."""
    path = os.path.join(os.path.dirname(__file__), "..", "..", "extension", "manifest.json")
    try:
        with open(path) as f:
            return json.load(f).get("version")
    except (OSError, ValueError):
        return None


ACTIONS = None  # the optional action model, loaded once at startup


async def handler(ws, detector_factory, capture_width, detector_kind=None):
    log.info("Overlay connected from %s", ws.remote_address)
    session = Session(detector_factory)
    session.actions = ACTIONS
    hello = {
        "type": "hello",
        "capture_width": capture_width,
        "version": 1,
        "ext_version": extension_version(),
        "detector": detector_kind,
    }
    await ws.send(json.dumps(hello))
    async for raw in ws:
        try:
            msg = json.loads(raw)
        except (TypeError, ValueError):
            continue
        typ = msg.get("type")
        if typ == "frame":
            start = time.perf_counter()
            jpeg = base64.b64decode(msg["jpeg"].split(",", 1)[-1])
            events = await asyncio.to_thread(session.process, float(msg["t"]), jpeg, bool(msg.get("scout")))
            if SLOW_MS:
                await asyncio.sleep(SLOW_MS / 1000)
            ms = (time.perf_counter() - start) * 1000
            out = {"type": "result", "seq": msg.get("seq"), "t": msg["t"], "ms": round(ms, 1), "events": events}
            if session.debug:
                out["cands"] = session.last_cands
                out["tracking"] = session.tracker.current is not None
            await ws.send(json.dumps(out))
            session.frames += 1
            if session.frames % 300 == 0:
                log.info("Processed %d frames (last %.1f ms)", session.frames, ms)
        elif typ == "detect_net":
            jpeg = base64.b64decode(msg["jpeg"].split(",", 1)[-1])
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            first = msg.get("req") in (None, 1)
            result, sig = await asyncio.to_thread(session.find_net, frame, first) if frame is not None else (None, None)
            if result:
                result["net"] = [[float(v) for v in p] for p in result["net"]]
                result["alts"] = [[[float(v) for v in p] for p in a] for a in result.get("alts", [])]
                log.info("Net found (%s, confidence %.2f)", result["method"], result["confidence"])
            await ws.send(json.dumps({"type": "net_result", "req": msg.get("req"), "result": result, "sig": sig}))
        elif typ == "court_snap":
            try:
                jpeg = base64.b64decode(msg["jpeg"].split(",", 1)[-1])
                frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                corners = await asyncio.to_thread(snap_corners, frame, msg["corners"])
            except (KeyError, TypeError, ValueError, cv2.error):
                corners = None
            await ws.send(json.dumps({"type": "court_snap_result", "req": msg.get("req"), "corners": corners}))
        elif typ == "net_hints":
            hints = msg.get("hints")
            session.net_hints = hints if isinstance(hints, list) else []
        elif typ == "net_sig":
            jpeg = base64.b64decode(msg["jpeg"].split(",", 1)[-1])
            frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            sig = await asyncio.to_thread(session.scene_sig, frame) if frame is not None else None
            await ws.send(json.dumps({"type": "net_sig", "sig": sig, "key": msg.get("key")}))
        elif typ == "reset":
            session.reset(bool(msg.get("wait_for_serve")))
        elif typ == "config":
            reply = session.configure(msg)
            if reply:
                await ws.send(json.dumps(reply))
    log.info("Overlay disconnected")


async def main_async(args):
    def factory():
        return make_detector(args.detector, args.model, args.device)

    # Load once up front so model errors show at startup, not on first frame.
    det = factory()
    if isinstance(det, MotionDetector):
        kind = "motion"
        log.info("Ball detector: basic motion detector (misses the ball in most games; "
                 "start without options to use the volleyball AI model)")
    else:
        kind = "model"
        log.info("Ball detector: AI model on %s", getattr(det, "device", None) or "cpu")
    global ACTIONS
    if kind == "model":
        ACTIONS = make_action_detector(args.device)
        log.info("Serve check with the action model: %s", "on" if ACTIONS else
                 "off (no models/volleyvision_actions.pt; see HANDOFF.md)")
    if args.capture_width is None:
        args.capture_width = default_width(det)
    log.info("Frames up to %d px wide", args.capture_width)
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    async with websockets.serve(
        lambda ws: handler(ws, factory, args.capture_width, kind), host, args.port, max_size=8 * 1024 * 1024
    ):
        log.info("Listening on ws://%s:%d  (Ctrl+C to stop)", host, args.port)
        await asyncio.Future()


def main():
    p = argparse.ArgumentParser(description="Volleyball tracer companion app")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--lan", action="store_true", help="accept connections from other computers on your network")
    p.add_argument("--detector", default="auto", choices=["auto", "yolo", "motion"])
    p.add_argument("--model", default=None, help="path to a YOLO model (.pt) trained on volleyballs")
    p.add_argument("--device", default=None, help="cuda, mps or cpu (default: best available)")
    p.add_argument(
        "--capture-width",
        type=int,
        default=None,
        help="width of frames the extension sends (default: the video's own width up to 1280 on an NVIDIA GPU, else 960)",
    )
    p.add_argument("--simulate-slow", type=float, default=0, help=argparse.SUPPRESS)
    args = p.parse_args()
    global SLOW_MS
    SLOW_MS = args.simulate_slow
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
