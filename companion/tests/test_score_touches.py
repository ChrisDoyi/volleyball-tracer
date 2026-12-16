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
