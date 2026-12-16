import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "eval"))
from score_touches import clip_location, load_labels, match_touches, report, score, tracker_times


def test_score_handmade_labels(tmp_path):
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"video_id": "gym", "marks": [
        {"t": 99, "kind": "touch"}, {"t": 112, "kind": "touch"},
        {"t": 103, "kind": "touch"}, {"t": 105, "kind": "point_over"},
        {"t": 101, "kind": "touch"}, {"t": 109, "kind": "touch"},
        {"t": 110, "kind": "point_over"},
    ]}))
    video, offset = clip_location("YouTube: https://www.youtube.com/watch?v=gym (stretch 1:40-2:00)")
    marks = load_labels(path, video, offset, 20)
    events = [dict(type="segment_start", seg=i, t=t, flight=t)
              for i, t in enumerate((0.9, 2.5, 9.1, 11, 14))]
    events += [dict(type="segment_start", seg=5, t=1.5, flight=0.9), dict(type="drop", seg=4)]
    output = report(*score(marks, tracker_times(events)))
    assert "Rally 1: labelled 2 [1.000, 3.000], tracker 2 [0.900, 2.500], matched 1 [1.000 ↔ 0.900], extra 1 [2.500], missed 1 [3.000]" in output
    assert "Rally 2: labelled 1 [9.000], tracker 1 [9.100], matched 1" in output
    assert "Unscored trailing labels: 1" in output
    assert "Precision 66.7% | Recall 66.7% | Mean extra touches per rally 0.50" in output
    with pytest.raises(ValueError, match="different video"):
        load_labels(path, "other", offset, 20)


def test_overlapping_tolerances_are_matched_one_to_one():
    assert match_touches([1, 1.2], [1.14, 1.3])[0] == [(1, 1.14), (1.2, 1.3)]
    assert match_touches([1, 1.1], [1.08])[0] == [(1.1, 1.08)]
    assert match_touches([10], [10.15])[0] == [(10, 10.15)]
    assert match_touches([10], [10.20])[0] == [(10, 10.20)]
    assert match_touches([10], [10.21])[0] == []


def test_quarter_second_reaction_lag(tmp_path):
    path = tmp_path / "lagged-labels.json"
    path.write_text(json.dumps({"video_id": "gym", "marks": [
        {"t": t, "kind": "touch"} for t in (101.25, 102.25, 103.25)
    ] + [{"t": 104.25, "kind": "point_over"}]}))
    output = report(*score(load_labels(path, "gym", 100, 20), [1, 2, 3]))
    assert "Reaction lag: +0.250 s" in output
    assert "Matched timing spread (SD): 0.000 s" in output
    assert "Precision 100.0% | Recall 100.0% | Mean extra touches per rally 0.00" in output
    print(output)


def test_between_point_flights_are_separate_from_extras(tmp_path):
    path = tmp_path / "with-gap-labels.json"
    path.write_text(json.dumps({"video_id": "gym", "marks": [
        {"t": 1.25, "kind": "touch"}, {"t": 2.25, "kind": "point_over"},
        {"t": 4.25, "kind": "touch"}, {"t": 5.25, "kind": "point_over"},
    ]}))
    output = report(*score(load_labels(path, "gym", 0, 20), [0.2, 1, 2.5, 3.2, 4, 5.9]))
    assert "Reaction lag: +0.250 s" in output
    assert "Between points: 2 [2.500, 3.200]" in output
    assert "Precision 100.0% | Recall 100.0% | Mean extra touches per rally 0.00" in output
    print(output)


def test_loose_labels_get_a_warning_instead_of_summary_metrics():
    marks = [(t, "touch") for t in (1, 2, 3, 4)] + [(5, "point_over")]
    output = report(*score(marks, [0.82, 2.18, 2.82, 4.18]))
    assert "Matched timing spread (SD): 0.180 s" in output
    assert "too loose to score" in output
    assert "Precision" not in output
