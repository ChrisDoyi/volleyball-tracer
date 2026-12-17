import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/eval"))
from tracer_card import metrics


def test_arrival_times_across_segments_and_repeated_trims():
    events = [
        dict(type="segment_start", seg=1, flight=1),
        dict(type="point", seg=1, t=1, arrival=1.3),
        dict(type="point", seg=1, t=1.2, arrival=1.3, pred=1),
        dict(type="point", seg=1, t=1.4, arrival=1.45, pred=1),
        dict(type="trim", seg=1, t=1.2),
        dict(type="trim", seg=1, t=1.2),
        dict(type="segment_start", seg=2, flight=1),
        dict(type="point", seg=2, t=1.6, arrival=1.7, pred=1),
        dict(type="drop", seg=2),
    ]
    counts, gaps = metrics(events)
    assert counts == (1, .3, .3, 0, 1, .25, 3, 1)
    assert gaps == [(1, 1.45, 1.7)]
    assert metrics([])[0] == (0, "-", "-", 0, 0, 0, 0, 0)
