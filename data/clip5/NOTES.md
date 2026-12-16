# clip5: UCLA vs The Masters 2026 Men's Volleyball (Fall Ball)

- YouTube: https://www.youtube.com/watch?v=XGQyW1bQ5rw  (stretch 0:00-3:00; times in the files are from the start of the stretch)
- Video: 1280x720, 60 fps, 10800 frames (180.0 s)
- Camera: fixed, low (about head height) behind one end line, slightly left of centre; the far court is small (ball ~5-11 px on the far side)
- Ball: Molten (white with red and green panels), not the Mikasa the model mostly saw in training
- Lighting / scene: warm yellow cast; a huge bright backlit window/curtain wall behind the net, spotlights at the top, very shiny floor with reflections, scoreboards on the walls, spectators and benches along both sides
- Level: college club / fall exhibition, men

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.22, 0.43, 0.78, 0.445  (coloured top tape; the posts are at x ~0.18 and ~0.80)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.374, 0.431, 0.777, 0.431 | tape | 0.51 |
| 80-89 s | 0.276, 0.441, 0.633, 0.441 | tape | 0.44 |
| 140-149 s | 0.276, 0.441, 0.680, 0.439 | tape | 0.40 |

Verdict: Height OK (within ~1 %), but too short: the found line covers only the middle part of the net (x 0.28-0.78 at best, 0.28-0.63 in two windows). Confidence low (0.40-0.51).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
- `crops/`: 120x120 crops around the ball (`ball_*`, name = time, model score, size) and around the strongest false-positive spots (`falsespot_x_y_nCOUNT`, COUNT = frames, of 3600 sampled, where it was the top candidate at score >= 0.4).

## Notes

Detection numbers (VolleyVision, every 3rd frame, 3600 frames):

| run | any candidate | best score >= 0.25 | median best score (when any) | ms/frame |
|---|---|---|---|---|
| clip5 @ 960 px | 86.3 % | 51.9 % | 0.271 (0.352) | 7.1 |
| clip5 @ 1280 px | 87.8 % | 51.0 % | 0.260 (0.332) | 7.6 |
| clip2 @ 1280 px (for comparison) | 86.0 % | 71.8 % | 0.608 (0.657) | 7.8 |
| COCO yolo11s.pt @ 1280, sports ball | 59.1 % | 10.7 % | 0.06 (0.102) | 9.2 |
| COCO yolo11m.pt @ 1280, sports ball | 48.9 % | 8.5 % | 0.0 (0.104) | 16.0 |

(The COCO runs also let baseball bat / glove through because the class filter matched the substring 'ball'; it makes no real difference, COCO is far worse either way, so no COCO dump was made.)

Eye check of 12 frames where the ball is clearly visible (38, 40, 41.5, 58, 60, 61, 99, 100, 101, 119, 121, 150 s): VolleyVision finds the real ball with low scores (about 0.2-0.45, sometimes 0.55) and misses it in several frames (e.g. 60 s, where COCO finds it at 0.23). COCO rarely fires and is low-confidence, with a few hits on the net post/antenna.

False positives: a persistent strong one on the left sideline near the bench (x 0.03-0.05, y 0.58-0.63, scores 0.3-0.72; top candidate in 184 + 98 of 3600 sampled frames; see crops/falsespot_*), plus jersey numbers (#3 at 0.67) and the wall scoreboard.

Likely causes, in order: the ball looks different (white/red/green Molten vs yellow/blue Mikasa) so scores are low; the ball is small on the far court and washes out against the bright window wall behind the net; static false hits on the sideline compete with it. Feeding 1280 px instead of 960 doesn't help here.
