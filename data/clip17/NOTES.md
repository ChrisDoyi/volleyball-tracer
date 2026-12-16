# clip17: NACIVT DAY 1 - Core Black vs Nimbus - Set 1

- YouTube: https://www.youtube.com/watch?v=_yandoI4jg0  (from playlist PLSgkhutXoYES1DZb-uw2oG5iggmV2WP72; stretch 11:40-14:40; times in the files are from the start of the stretch)
- Video: 1280x720, 30.00 fps, 5400 frames (180.0 s)
- Camera: fixed, about head height behind the end line, a bit left of centre; recording-app logo in the top-left corner. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: not checked
- Lighting / scene: convention hall, green courts, many courts and nets behind, crowds, fluorescent strips; referee stand on the right
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.123, 0.476, 0.777, 0.481  (tape top from the left side band (0.123) to the right net edge (0.777))

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.089, 0.543, 0.742, 0.554 | 0.96 | WRONG | 7.1 % | 95 % |
| 80-89 s | 0.116, 0.476, 0.815, 0.487 | 0.69 | OK | 0.3 % | 100 % |
| 140-149 s | 0.116, 0.478, 0.790, 0.489 | 0.88 | OK | 0.5 % | 100 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 60.2 % of frames, best score >= 0.25 in 28.6 %, median best score 0.227.
