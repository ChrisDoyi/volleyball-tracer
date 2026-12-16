# test-data (data only, no code)

Real-footage test data for tuning the tracker, made on Chris's PC (RTX 3080). One folder per clip under `data/`:

- `NOTES.md`: source video and stretch, resolution/fps, camera position, ball, lighting, the net by eye, and what the 0.7.0 auto net finder found.
- `dets_1280.json.gz`: every VolleyVision candidate per frame, detector fed full 1280 px frames. `{"header": {...}, "rows": [[t, [[x, y, size, score], ...]], ...]}`.
- `events_tracker060_1280.json`: tracker events from the 0.6.0 helper in the same pass (comparison only).
- `frames/`: a still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: net finder result drawn on a frame with a 5 % grid.

The code lives on `main`; this branch has no shared history with it.

## clip10-clip19 (added 2026-12-16)

From Chris's sources: the YouTube channel @maple8336 (clips 10-15, 18, 19) and the playlist PLSgkhutXoYES1DZb-uw2oG5iggmV2WP72 (clips 16, 17). All fixed cameras behind one end line, indoor, 3-minute stretches checked for camera movement. Same files as above, plus `netmed/` (net-finder input medians) and `netcheck.jpg` (by-eye line in green on med_080, finder at 80 s in red, 4x close-ups of both ends and the middle). Tracker events are `events_tracker093_1280.json`. The NOTES tables are the 0.9.3 net finder.
