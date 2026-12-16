"""Run the helper on a synthetic court video (make_court_video.py, no gap) and compare speeds with truth.
Run: python speed_replay.py STEP truth.json court.webm   (STEP 2 = 30 fps processing)
Latest (0.12.0, STEP 2): shown 20/22, median 2.5%, max 9.5%; labels and rally ends correct."""
import os as _os
COMPANION = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
import sys, json
sys.path.insert(0, COMPANION)
import cv2, numpy as np
exec(open(_os.path.join(_os.path.dirname(__file__), 'whiteball_helper.py')).read().split('server.make_detector')[0])
from vbtracer.server import Session
truth = json.load(open(sys.argv[2] if len(sys.argv) > 2 else 'truth.json'))
s = Session(lambda: WhiteBall())
sys.path.insert(0, _os.path.join(COMPANION, "tools")); from synthetic import end_net
s.configure({"aspect": 16 / 9, "net": [list(p) for p in end_net()]})
r = s.configure({"court": truth["corners"]})
print("court", r["ok"], r["height_m"], r["behind_net_m"], r["net_height"])
cap = cv2.VideoCapture(sys.argv[3] if len(sys.argv) > 3 else 'court.webm')
fps = 60; f = 0; evs = []
step = int(sys.argv[1]) if len(sys.argv) > 1 else 2  # 30 fps processing
while True:
    ok, img = cap.read()
    if not ok: break
    if f % step == 0:
        img = cv2.resize(img, (960, 540))
        ok2, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        evs += s.process(f / fps, jpg.tobytes())
    f += 1
sp = [e for e in evs if e["type"] == "speed"]
ends = [e for e in evs if e["type"] in ("rally_end", "rally_resume")]
print("rally events", [(e["type"], round(e["t"], 2), e.get("why")) for e in ends])
errs = []
for fl in truth["flights"]:
    m = [e for e in sp if abs(e["flight"] - fl["t"]) < 0.08]
    if m:
        e = m[0]; err = (e["kmh"] - fl["kmh"]) / fl["kmh"]; errs.append(abs(err))
        print(f'{fl["t"]:6.2f} {fl["label"]:8s} true {fl["kmh"]:5.1f}  got {e["kmh"]:4d} ±{e["sd"]:4.1f} ({e["label"]})  {err*100:+5.1f}%')
    else:
        print(f'{fl["t"]:6.2f} {fl["label"]:8s} true {fl["kmh"]:5.1f}  --')
print(f"shown {len(errs)}/{len(truth['flights'])}  median {np.median(errs)*100:.1f}%  max {max(errs)*100:.1f}%  extra {len(sp)-len(errs)}")
starts = [e for e in evs if e["type"] == "segment_start" and abs(e["t"] - e.get("flight", e["t"])) < 0.002]
drops = {e["seg"] for e in evs if e["type"] == "drop"}
print("flights", len([e for e in starts if e["seg"] not in drops]), "labels", [e["label"][:3] for e in starts if e["seg"] not in drops])
print("relabels", [(round(e.get("t", 0), 2), e["seg"], e["label"]) for e in evs if e["type"] == "label"], "floors", [e["t"] for e in evs if e["type"] == "floor"])
