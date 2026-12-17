"""Usage: VBRES=1280 VB_TESTDATA=/path/to/data python speed_card.py"""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import median
from unittest.mock import patch

from replay_real import Tracker, replay
from vbtracer import court


def rejection(fit, alt):
    if fit is None:
        return "no fit"
    if fit.n < 8:
        return "few points"
    if fit.rms_px > 4:
        return "residual"
    if fit.speed_sd > .12 * fit.speed + .3:
        return "uncertainty"
    if not court.trusted(fit, None):
        return "origin or speed limits"
    if alt is None:
        return "no independent fit"
    if alt.rms_px > 4:
        return "independent residual"
    if alt.speed_sd > .1 * alt.speed + .5:
        return "independent uncertainty"
    return "speed disagreement"


class Audit(Tracker):
    def _report_speed(self, seg, t_end, events):
        if self.court_cam is None:
            return super()._report_speed(seg, t_end, events)
        fits = []
        original = court.fit_flight

        def record(*args, **kwargs):
            fit = original(*args, **kwargs)
            fits.append(fit)
            return fit

        start = len(events)
        with patch.object(court, "fit_flight", record):
            super()._report_speed(seg, t_end, events)
        speed = next((e for e in events[start:] if e["type"] == "speed"), None)
        if speed:
            self.rows.append((speed["t"], speed["label"], speed["kmh"], speed["sd"], "shown"))
        else:
            f = fits[0]
            self.rows.append((round(t_end, 3), seg.label, round(f.speed*3.6) if f else "-",
                              round(f.speed_sd*3.6, 1) if f else "-", rejection(f, fits[-1] if len(fits)>1 else None)))


def run(clip, corners):
    def factory(cfg, net):
        tr = Audit(cfg, net=net)
        tr.rows = []
        tr.set_court(court.calibrate(corners, cfg.aspect, tr.net_raw) if corners else None)
        return tr

    tr, _ = replay(clip, tracker_cls=factory)
    if tr.court_cam is None:
        print(clip, "calibration rejected" if corners else "corners unavailable")
    return tr.rows


if __name__ == "__main__":
    shown = defaultdict(list)
    print("clip t label km/h sd status")
    data = json.loads(Path(__file__).with_name("court_truth.json").read_text())
    with ProcessPoolExecutor(max_workers=5) as pool:
        results = {clip: pool.submit(run, clip, review["corners"]) for clip, review in data.items()}
    for clip, result in results.items():
        for row in result.result():
            print(clip, *row)
            if row[-1] == "shown":
                shown[row[1]].append(row[2])
    print("label count median min max")
    for label, values in shown.items():
        print(label, len(values), median(values), min(values), max(values))
