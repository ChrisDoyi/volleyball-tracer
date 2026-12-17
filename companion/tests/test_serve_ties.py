from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "eval"))
from serve_ties import variants


def test_relaxed_size_and_receive_height_are_independent_readings():
    row = dict(readings=["far", None, "near"], ratio=1.2, receive_y=[0.60, 0.42])
    assert variants(row) == ("far", "far")
    assert variants({**row, "ratio": None, "receive_y": [0.43, 0.42]}) == (None, "near")
    assert variants({**row, "ratio": 1.0, "receive_y": [0.50, 0.42]}) == (None, None)
