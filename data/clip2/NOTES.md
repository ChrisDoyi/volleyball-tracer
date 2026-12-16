# clip2: CLIPoris vs Marc Likes Men, The 6ix Volleyball men's intermediate, pool play 3

- YouTube: https://www.youtube.com/watch?v=Zc2P2eyobgc  (stretch 0:00-3:00; times in the files are from the start of the stretch)
- Video: 1280x720, 60 fps, 10800 frames (180.0 s)
- Camera: fixed on a tripod at about head height, right behind the end line, players close to the camera
- Ball: Mikasa V200W (yellow/blue)
- Lighting / scene: rec facility, bright LED high-bay lights in the frame, dark ceiling, red/blue sport court, several courts and nets in the background
- Level: rec league, intermediate men

## Net (top tape), fractions of the frame: x1, y1, x2, y2

- **By eye (correct):** 0.125, 0.36, 0.86, 0.383  (white top tape)

0.7.0 auto net finder (`vbtracer.server.Session.find_net`, median of 7 frames 1.5 s apart, frames fed at 1280 px):

| frames | found x1, y1, x2, y2 | method | confidence |
|---|---|---|---|
| 20-29 s | 0.104, 0.360, 0.864, 0.387 | tape | 0.95 |
| 80-89 s | 0.126, 0.361, 0.861, 0.383 | tape | 0.75 |
| 140-149 s | 0.126, 0.356, 0.858, 0.387 | tape | 0.79 |

Verdict: OK in all three windows (on the white top tape).

## Files

- `dets_1280.json.gz`: {header, rows}; one row per frame `[t, [[x, y, size, score], ...]]`, every candidate of the VolleyVision model (conf 0.05) with the detector fed full 1280 px frames. x, y = centre as fractions of width/height; size = min(box w, h) / frame height.
- `events_tracker060_1280.json`: tracker events from the installed 0.6.0 helper in the same pass (for comparison only).
- `frames/t_SSS.S.jpg`: still every 2 s, 640 px wide.
- `netcheck_80s.jpg`: the frame at 84.5 s with a 5 % grid and the finder's line (red) for the 80-89 s window.
