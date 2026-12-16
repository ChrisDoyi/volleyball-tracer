# clip6: Rocky 17 National vs Elevation 18 Peak (girls club)

- YouTube: https://www.youtube.com/watch?v=EaH8a-SNFeo  (stretch 5:00-8:00; times in the files are from the start of the stretch)
- Video: 1280x720, 59.275 fps, 10669 frames (180.0 s)
- Camera: fixed, raised (about 2-3 m, on a stand or bleacher) behind one end line, a bit left of centre; far court small
- Ball: not readable at this distance (USAV club events usually use Molten); several other balls in play on neighbouring courts
- Lighting / scene: huge convention-hall facility, hundreds of bright LED high-bay lights filling the top half of the frame, grey/blue sport courts, many courts and nets side by side, crowds everywhere
- Level: girls club, 17s/18s

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.25, 0.548, 0.73, 0.555  (white top tape between the black 'orco' post pads at x 0.24 and 0.735)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.202, 0.476, 0.949, 0.513 | tape | 0.97 |
| 80-89 s | 0.268, 0.548, 0.724, 0.556 | tape | 0.56 |
| 140-149 s | 0.220, 0.487, 0.757, 0.468 | tape | 0.54 |

Verdict: MIXED. 80 s window correct; 20 s and 140 s windows pick a neighbouring/far court's net (y 0.47-0.51, wider span).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.

## Notes

- Every frame has candidates (avg 8.7 per frame): balls on the neighbouring courts and warm-up balls are real volleyballs, so this clip tests ignoring other courts.
