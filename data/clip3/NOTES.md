# clip3: intras fall 26' mens finals vs my brothers (set 2 but phone dies)

- YouTube: https://www.youtube.com/watch?v=teMqAo-o7kA  (stretch 0:00-3:00; times in the files are from the start of the stretch)
- Video: 1280x720, 60 fps, 10800 frames (180.0 s)
- Camera: phone on the floor/tripod at about chest height behind the end line
- Ball: Mikasa V200W (yellow/blue)
- Lighting / scene: concrete university gym, fluorescent strip lights across the top of the frame, balcony with railings above the far end, bright and even
- Level: college intramurals, men

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.15, 0.36, 0.88, 0.375  (white top tape; the net hangs between blue padded posts at x 0.11 and 0.91)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.200, 0.387, 0.842, 0.349 | tape | 0.83 |
| 80-89 s | 0.121, 0.322, 0.796, 0.332 | tape | 0.95 |
| 140-149 s | 0.120, 0.309, 0.819, 0.353 | tape | 1.00 |

Verdict: WRONG. The finder picks the balcony's lower edge / railing (y 0.31-0.33, or a tilted line between it and the tape) instead of the top tape at y ~0.36-0.375.

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
