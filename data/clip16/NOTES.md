# clip16: Phoenix Cup - Vs Wukong Gold

- YouTube: https://www.youtube.com/watch?v=jrySETLlIgk  (from playlist PLSgkhutXoYES1DZb-uw2oG5iggmV2WP72; stretch 32:15-35:15; times in the files are from the start of the stretch)
- Video: 1280x720, 59.94 fps, 10790 frames (180.0 s)
- Camera: fixed, very low (on the floor) behind the end line, centred. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: not checked
- Lighting / scene: white air-supported dome (beach-style white background), orange court with blue surround, blue curtains and many spectators behind; multi-court tournament
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.103, 0.473, 0.91, 0.472  (the top tape is invisible against the white dome; the line is just above the top row of the mesh, from x 0.103 to the right side band at x 0.91 (uncertainty about ±0.005). The bright band at y ~0.60 is the BOTTOM tape)

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.127, 0.502, 0.749, 0.474 | 0.52 | near (1-2 %) | 1.3 % | 77 % |
| 80-89 s | 0.061, 0.483, 0.952, 0.474 | 0.62 | OK | 0.6 % | 100 % |
| 140-149 s | 0.062, 0.496, 0.952, 0.459 | 0.35 | OK | 0.9 % | 100 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 42.6 % of frames, best score >= 0.25 in 26.9 %, median best score 0.539.
