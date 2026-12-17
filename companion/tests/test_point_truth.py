
def test_point_review_preserves_confirmed_serves():
    import json
    from pathlib import Path
    base = Path(__file__).resolve().parents[1] / "tools/eval"
    truth = json.loads((base / "point_truth.json").read_text())
    serves = json.loads((base / "serve_truth.json").read_text())
    assert truth.keys() == serves.keys()
    for clip, data in truth.items():
        rows = data["rallies"]
        assert all(a["end_t"] < b["serve_t"] for a, b in zip(rows, rows[1:]))
        for s in serves[clip]["serves"]:
            if s["real"]:
                assert (s["t"], s["side"]) in [(r["serve_t"], r["server"]) for r in rows]
