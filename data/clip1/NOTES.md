# clip1: Lublin vs Czestochowa 2026 (PlusLiga, Poland), 'Ran Takahashi amazing in Lublin'

- YouTube: https://www.youtube.com/watch?v=nnaeNnyvFQM  (stretch 0:00-3:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30 fps, 5400 frames (180.0 s)
- Camera: fixed, high up in the stands behind one end line (broadcast-style end view), slightly zoomed; score bug along the top
- Ball: Mikasa V200W (yellow/blue)
- Lighting / scene: bright pro arena, even TV lighting; pink/white ad band on the net, LED boards behind it
- Level: professional

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.15, 0.388, 0.89, 0.395  (top edge of the ad band, antenna to antenna)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.149, 0.396, 0.849, 0.399 | tape | 0.87 |
| 80-89 s | 0.111, 0.371, 0.942, 0.391 | tape | 0.96 |
| 140-149 s | 0.330, 0.398, 0.835, 0.380 | tape | 0.58 |

Verdict: OK. All three windows land on the top of the ad band within ~2 % of frame height; the 80 s window runs a bit past the right antenna (x 0.94).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.

## Notes

- Around 7.9-8.7 s the ball really does rise out of the top of the frame (a high set/pass) and comes back about half a second later; detections there are real, not a tracer bug.
