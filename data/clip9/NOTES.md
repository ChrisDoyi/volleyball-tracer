# clip9: Serra High School Volleyball Game [Varsity '26] vs Palo Alto (boys)

- YouTube: https://www.youtube.com/watch?v=-92lO2isd78  (stretch 10:00-13:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30.0001 fps, 5400 frames (180.0 s)
- Camera: fixed, low (about chest height) on the floor behind the end line, centred; near players very large
- Ball: not checked closely (white/blue-ish at this size)
- Lighting / scene: very bright, partly overexposed white gym with many banners hanging from the ceiling, shiny floor with strong reflections, net hard to see against the white wall
- Level: high school boys varsity

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.235, 0.455, 0.80, 0.46  (faint white top tape above the blue 'SERRA' wall banner; posts at x ~0.23 and ~0.81)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.119, 0.394, 0.827, 0.361 | tape | 0.64 |
| 80-89 s | 0.052, 0.735, 0.902, 0.744 | tape | 0.62 |
| 140-149 s | 0.229, 0.386, 0.848, 0.406 | tape | 0.70 |

Verdict: WRONG in all three windows: a floor line (y 0.74) at 80 s and a tilted line on the wall stripe/banners (y 0.36-0.41) at 20 s and 140 s. The 0.6.0 pass in the same dump found y 0.456-0.459 at 45 s and 75 s, so the tape is findable.

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
