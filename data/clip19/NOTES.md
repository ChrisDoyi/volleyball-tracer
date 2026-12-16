# clip19: IMG 2109

- YouTube: https://www.youtube.com/watch?v=Fm5KkyxqYeE  (from channel @maple8336; stretch 33:20-36:20; times in the files are from the start of the stretch)
- Video: 1280x720, 59.94 fps, 10790 frames (180.0 s)
- Camera: fixed, about head height behind the end line, left of centre; camera rolled so the tape slopes ~4 % of frame height across. Checked steady: image shift between 1 s, 60 s, 120 s and 178 s under 1 px at 640 px wide.
- Ball: yellow/blue (Mikasa V200W style)
- Lighting / scene: arena-style gym (Waterloo Wolves banners), Ontario Volleyball multi-court event, heavily overexposed white/green floor, net seen against white banners and wall
- Level: rec / club men (Toronto-area drop-ins and tournaments)

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.222, 0.358, 0.72, 0.4  (tape top from the left side band (0.222) to the right post/antenna (0.72); the right part is faint against the white banners, the mesh top is ~0.01 below the line)

Checked on 5x zooms of the 1280 px median (80-89 s) at both ends and the middle; see `netcheck.jpg` (green line on `netmed/med_080.png`, red = the finder at 80 s, with 4x close-ups of left end, middle and right end underneath).

Net finder of main 0.9.3 (`vbtracer.netfind.detect_net`) on `netmed/med_*.png`:

| median of | found x1, y1, x2, y2 | confidence | verdict | mean height error | covers by-eye span |
|---|---|---|---|---|---|
| 20-29 s | 0.069, 0.327, 0.900, 0.383 | 0.8 | WRONG | 2.5 % | 100 % |
| 80-89 s | 0.225, 0.363, 0.897, 0.378 | 0.67 | near (1-2 %) | 1.1 % | 99 % |
| 140-149 s | 0.340, 0.313, 0.951, 0.359 | 0.43 | WRONG | 5.6 % | 76 % |

(verdict: OK = mean |dy| <= 1 % of frame height over the by-eye span and covers >= 80 % of it; short = height OK but covers less; near = 1-2 %; WRONG = more.)

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05), detector fed full 1280 px frames.
- `events_tracker093_1280.json`: tracker events from the installed helper (companion code of 0.9.1-0.9.3) in the same pass, with the net it found itself; comparison only.
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netmed/med_020.png`, `med_080.png`, `med_140.png`: net-finder input medians (7 frames t0 + 1.5*i at 1280x720, JPEG q85 round trip, INTER_AREA to 960x540, uint8 median).
- `netcheck.jpg`: by-eye line check (see above).

Detection: candidate in 100.0 % of frames, best score >= 0.25 in 90.8 %, median best score 0.512.
