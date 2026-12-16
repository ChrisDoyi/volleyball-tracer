# clip10: Nov 4th Friends

- YouTube: https://www.youtube.com/watch?v=Tv1Xt2WmAM4  (from channel @maple8336; stretch 20:00-23:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30.00 fps, 5400 frames (180.0 s)
- Camera: fixed, phone at about chest height behind the end line, a bit left of centre. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: yellow/blue (Mikasa V200W style)
- Lighting / scene: the same concrete university gym as clip3/clip4: balcony with railings above the far end, fluorescent strips, blue padded posts; the bottom tape is much brighter than the top tape
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.098, 0.265, 0.84, 0.297  (white top tape from the left net edge (x 0.098) to the right net edge (x 0.84); the bright band at y ~0.41-0.43 is the BOTTOM tape)

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.025, 0.261, 0.848, 0.237 | 0.82 | WRONG | 3.3 % | 100 % |
| 80-89 s | 0.076, 0.276, 0.699, 0.306 | 0.61 | near (1-2 %) | 1.4 % | 81 % |
| 140-149 s | 0.092, 0.301, 0.777, 0.311 | 0.83 | WRONG | 2.6 % | 92 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 99.9 % of frames, best score >= 0.25 in 97.6 %, median best score 0.762.
