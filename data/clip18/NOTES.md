# clip18: Tibet drop ins

- YouTube: https://www.youtube.com/watch?v=E47V7vnczKI  (from channel @maple8336; stretch 3:00-6:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30.00 fps, 5400 frames (180.0 s)
- Camera: fixed, low (on the floor) behind the end line, centred. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: not checked
- Lighting / scene: community gym, red portable posts with stands, shiny wood floor with many coloured lines, green wall padding, framed pictures and a big board hung behind the net
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.148, 0.209, 0.78, 0.223  (tape top from the left net edge (0.148) to the right net edge (0.78); ~0.5 % sag)

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.351, 0.552, 0.991, 0.561 | 0.63 | WRONG | 33.8 % | 68 % |
| 80-89 s | 0.041, 0.508, 0.830, 0.516 | 0.97 | WRONG | 29.6 % | 100 % |
| 140-149 s | 0.294, 0.533, 0.947, 0.533 | 0.78 | WRONG | 31.7 % | 77 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 97.1 % of frames, best score >= 0.25 in 81.5 %, median best score 0.585.
