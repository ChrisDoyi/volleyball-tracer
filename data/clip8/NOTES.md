# clip8: Canada vs Italy friendly, full game 4k60p (Gatineau)

- YouTube: https://www.youtube.com/watch?v=W-O9dfvAvBs  (stretch 2:00-5:00; times in the files are from the start of the stretch)
- Video: 1280x720, 59.9401 fps, 10790 frames (180.0 s)
- Camera: low (about head height) on the floor right behind the end line; near players very large and often block the view; the camera PANS and drifts (not fixed; the 20 s window is a blur), so the net position changes
- Ball: Mikasa V200W (yellow/blue)
- Lighting / scene: bright, even modern gym; dark blue wall behind the net, many lines of other sports on the floor
- Level: senior international men (friendly)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.16, 0.42, 0.85, 0.455  (white top tape, slopes down to the right; posts at x ~0.08 and ~0.89)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | none | | |
| 80-89 s | none | | |
| 140-149 s | 0.334, 0.507, 0.777, 0.507 | tape | 0.29 |

Verdict: FAIL: nothing found at 20 s and 80 s; at 140 s a wrong line (y 0.507). The 0.6.0 pass in the same dump found y 0.435-0.476 at 2/20/160 s but also the floor (y 0.78-0.80) at 45/75 s.

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
