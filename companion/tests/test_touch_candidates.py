from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "eval"))
from touch_candidates import Flight, classify, depth_reversal, read_flights, touches_shown


def test_low_slow_flags_the_next_flight_until_the_point_resumes():
    events = []
    for seg, start, speed in ((1, 1, 0.4), (2, 1.2, 0.1), (3, 1.4, 0.4)):
        events.append(dict(type="segment_start", seg=seg, flight=start, t=start, rally=1,
                           label="serve" if seg == 1 else "set"))
        for i in range(5):
            events.append(dict(type="point", seg=seg, t=start + 0.04 * i, x=0.4 + i * speed * 0.04, y=0.7))
    events += [dict(type="point", seg=3, t=1.62, x=0.1, y=0.1, pred=1),
               dict(type="segment_start", seg=4, flight=1.4, t=1.6, rally=1, label="set"),
               dict(type="drop", seg=4), dict(type="rally_end", t=1.65)]
    flights = read_flights(events)
    assert len(flights) == touches_shown(events) == 3
    assert len(flights[-1].points) == 5
    assert classify(flights, events, ((0, 0.4), (1, 0.4)), 16 / 9) == 1
    assert "c" not in flights[1].kinds
    assert "c" in flights[2].kinds
    events.append(dict(type="rally_resume", t=1.68, end=1.65))
    flights = read_flights(events)
    classify(flights, events, ((0, 0.4), (1, 0.4)), 16 / 9)
    assert all("c" not in f.kinds for f in flights)


def test_known_depth_reversal_can_look_continuous():
    joined, split = depth_reversal()
    assert split < joined < 1


def test_small_turn_and_short_or_sparse_are_independent():
    before = [(1 + i / 30, 0.2 + i / 60, 0.1) for i in range(7)]
    after = [(1.2 + i / 30, 0.3 + i / 60, 0.1) for i in range(8)]

    first = Flight(1, 1, {p[0]: p for p in before}, end=1.3)
    second = Flight(1.2, 1, {p[0]: p for p in after}, end=1.43)
    classify([first, second], [], ((0, 0.4), (1, 0.4)), 16 / 9)
    assert first.kinds == ["a"]
    assert second.kinds == ["a", "b"]
