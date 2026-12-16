# clip4: intras fall 26' mens finals vs my brothers

- YouTube: https://www.youtube.com/watch?v=6vHgU6K9lUI  (stretch 13:20-16:20; times in the files are from the start of the stretch)
- Video: 1280x720, 60.0001 fps, 10800 frames (180.0 s)
- Camera: same gym and setup as clip3, phone behind the end line at chest height, slightly to the right
- Ball: Mikasa V200W (yellow/blue)
- Lighting / scene: same concrete gym as clip3, fluorescent lights at the top, balcony above the far end
- Level: college intramurals, men

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.19, 0.395, 0.89, 0.41  (white top tape)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.222, 0.402, 0.889, 0.422 | tape | 0.80 |
| 80-89 s | 0.190, 0.394, 0.892, 0.411 | tape | 0.96 |
| 140-149 s | 0.336, 0.359, 0.924, 0.432 | tape | 0.71 |

Verdict: Mostly OK: 20 s and 80 s windows are on the tape; the 140 s window is tilted (left end 4 % too high, on the balcony edge).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
