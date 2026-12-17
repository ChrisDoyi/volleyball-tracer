from pathlib import Path
import sys
import json
from types import SimpleNamespace

BASE = Path(__file__).resolve().parents[1] / "tools/eval"
sys.path.insert(0, str(BASE))
from speed_card import rejection, court


def test_clicks_are_in_extension_order():
    data = json.loads((BASE / "court_truth.json").read_text())
    assert len(data) == 19
    for item in data.values():
        if item["confidence"] == "impossible":
            assert item["corners"] is None
            continue
        a, b, c, d = item["corners"]
        assert a[0] < b[0] and d[0] < c[0] and a[1] < d[1] and b[1] < c[1]


def test_independent_check_reasons():
    fit = SimpleNamespace(n=12, rms_px=1, speed_sd=1, speed=20, p0=(0, 2, 0))
    assert rejection(fit, None) == "no independent fit"
    assert rejection(fit, SimpleNamespace(rms_px=5)) == "independent residual"
    fit.n = 7
    assert rejection(fit, None) == "few points"
