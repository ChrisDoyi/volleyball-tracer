import json
from pathlib import Path
import sys

EVAL = Path(__file__).resolve().parents[1] / "tools" / "eval"
sys.path.insert(0, str(EVAL))
from serve_review import report


def test_serve_truth_has_unique_starts_and_only_real_serves_have_sides():
    truth = json.loads((EVAL / "serve_truth.json").read_text())
    assert set(truth) == {f"clip{i}" for i in range(1, 20)}
    assert sum(len(clip["serves"]) for clip in truth.values()) == 153
    for clip in truth.values():
        times = [label["t"] for label in clip["serves"]]
        assert times == sorted(set(times))
        for label in clip["serves"]:
            assert label["real"] is None or isinstance(label["real"], bool)
            if label["real"] is True:
                assert label["side"] in ("near", "far")
            else:
                assert label["side"] is None


def test_review_keeps_unresolved_starts_out_of_side_accuracy(capsys):
    review = {"clip1": [
        dict(t=1, side="far", ratio=1.4, crossing=True, confidence="one reading"),
        dict(t=2, side=None, ratio=None, crossing=False, confidence="no reading", since_end=0.1),
        dict(t=3, side="near", ratio=0.7, crossing=True, confidence="one reading"),
    ]}
    truth = {"clip1": {"serves": [
        dict(t=1, real=True, side="far"),
        dict(t=2, real=False, side=None),
        dict(t=3, real=None, side=None),
    ]}}
    report(review, truth)
    output = capsys.readouterr().out
    assert "| clip1 | 1 | 1 | 1 | 1 | 0 | 0 |" in output
    assert "Also no reading and ≤0.15 s since rally end: {'false': 1}" in output
