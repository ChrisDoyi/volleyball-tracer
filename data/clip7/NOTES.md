# clip7: LCHS v Ganesha Set 1 (high school boys)

- YouTube: https://www.youtube.com/watch?v=omHLFljKWec  (stretch 2:00-5:00; times in the files are from the start of the stretch)
- Video: 1280x720, 29.97 fps, 5396 frames (180.0 s)
- Camera: fixed, raised in the bleachers behind the end line, off to the left corner, looking down at an angle
- Ball: all-white ball (brand not readable)
- Lighting / scene: older high school gym, mixed daylight and ceiling lights, very shiny wood floor with big reflections, colourful posters on the far wall behind the net
- Level: high school boys

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.20, 0.37, 0.79, 0.375  (red-and-white top tape between the red posts at x ~0.20 and ~0.79)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.191, 0.370, 0.600, 0.370 | tape | 0.26 |
| 80-89 s | 0.191, 0.372, 0.648, 0.372 | tape | 0.45 |
| 140-149 s | 0.192, 0.394, 0.378, 0.450 | tape | 0.19 |

Verdict: PARTLY. Height right at 20 s and 80 s (y 0.370-0.372) but too short (ends at x 0.60-0.65) and low confidence (0.26-0.45); 140 s window wrong (tilted line, conf 0.19).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
