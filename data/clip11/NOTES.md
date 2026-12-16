# clip11: Nov 7th Pool play

- YouTube: https://www.youtube.com/watch?v=CkbNKoVNms4  (from channel @maple8336; stretch 30:00-33:00; times in the files are from the start of the stretch)
- Video: 1280x720, 30.00 fps, 5400 frames (180.0 s)
- Camera: fixed, about head height behind the end line, centred; near players very large. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: not checked
- Lighting / scene: bright modern gym, blue wall curtains on both sides, a big bright window wall behind the middle of the net, exposed roof trusses; net has white vertical side bands
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.093, 0.357, 0.81, 0.384  (top-left corner of the left side band (0.093) to top-right corner of the right side band (0.81); the middle of the tape is invisible against the bright window, so the line is drawn between the two visible ends)

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.244, 0.165, 0.729, 0.187 | 0.17 | WRONG | 19.6 % | 68 % |
| 80-89 s | 0.094, 0.369, 0.739, 0.396 | 0.5 | near (1-2 %) | 1.3 % | 90 % |
| 140-149 s | 0.414, 0.604, 0.605, 0.604 | 0.18 | WRONG | 23.3 % | 27 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 98.3 % of frames, best score >= 0.25 in 60.9 %, median best score 0.418.
