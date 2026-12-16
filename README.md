# test-data (data only, no code)

Real-footage test data for tuning the tracker, made on Chris's PC (RTX 3080). One folder per clip under `data/`:

- `NOTES.md`: source video and stretch, resolution/fps, camera position, ball, lighting, the net by eye, and what the 0.7.0 auto net finder found.
- `dets_1280.json.gz`: every VolleyVision candidate per frame, detector fed full 1280 px frames. `{"header": {...}, "rows": [[t, [[x, y, size, score], ...]], ...]}`.
- `events_tracker060_1280.json`: tracker events from the 0.6.0 helper in the same pass (comparison only).
- `frames/`: a still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: net finder result drawn on a frame with a 5 % grid.

The code lives on `main`; this branch has no shared history with it.
