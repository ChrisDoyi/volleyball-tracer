# clip12: Pak drop ins

- YouTube: https://www.youtube.com/watch?v=tMCmBT83ysA  (from channel @maple8336; stretch 10:00-13:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30.00 fps, 5400 frames (180.0 s)
- Camera: fixed, chest height behind the end line, left of centre. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: yellow/blue (Mikasa V200W style)
- Lighting / scene: indoor club facility: green sport floor, white walls with a big logo, see-through white netting curtains between courts, very bright and washed out, fans at the top
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.054, 0.28, 0.838, 0.311  (top of the tape (thin dark cable line) from the left net edge (x 0.054) to the right net edge (x 0.838))

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.032, 0.289, 0.613, 0.317 | 0.8 | near (1-2 %) | 1.3 % | 71 % |
| 80-89 s | 0.049, 0.317, 0.696, 0.336 | 0.82 | WRONG | 3.3 % | 82 % |
| 140-149 s | 0.053, 0.307, 0.607, 0.333 | 0.75 | WRONG | 3.0 % | 71 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 100.0 % of frames, best score >= 0.25 in 99.8 %, median best score 0.699.
