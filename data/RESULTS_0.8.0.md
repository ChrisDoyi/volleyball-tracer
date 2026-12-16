# 0.8.0 results on Chris's PC (main 9ef7d8f)

Tests: `python -m pytest -q companion/tests` → **34 passed**.

## Tracker replay (dets_1280.json.gz → 0.8.0 Tracker, by-eye net from NOTES.md, aspect 1280/720, start_score 0.25)

| clip | rally_end | segment_end touch | other segment_end reasons |
|---|---|---|---|
| clip1 | 9 | 104 | out 15, net 4, lost 20, dead 4 |
| clip2 | 8 | 55 | out 5, lost 10, net 11, dead 2 |
| clip3 | 10 | 56 | dead 7, net 13, lost 13, out 5 |
| clip4 | 9 | 64 | net 17, lost 10, out 5, dead 1 |
| clip5 | 12 | 117 | net 16, lost 38, out 9, dead 2 |
| clip6 | 9 | 24 | lost 25, net 6 |
| clip7 | 10 | 24 | lost 23, net 10, out 3 |
| clip8 | 8 | 65 | out 6, lost 17, dead 2, net 13 |
| clip9 | 9 | 13 | dead 2, lost 11, net 2 |

clip5: **no rally_end between 71.0 and 72.5 s** (confirmed).

## Net finder (0.8.0 `netfind.detect_net` on the 27 netmed PNGs)

Found line as x1, y1, x2, y2 (fractions), confidence, and verdict against the by-eye net in each clip's NOTES.md.

| clip | 20 s | 80 s | 140 s |
|---|---|---|---|
| clip1 | .134,.396,.891,.389 (0.79) OK | .149,.407,.849,.376 (0.83) OK, tilted ~1.5 % | .229,.400,.957,.378 (0.97) OK, runs past right antenna |
| clip2 | .104,.359,.836,.378 (0.96) OK | .101,.354,.838,.382 (0.74) OK | .125,.363,.865,.387 (0.74) OK |
| clip3 | .200,.398,.796,.361 (0.68) WRONG-ish, tilted, left end 4 % low | .121,.359,.853,.365 (0.89) OK | .200,.365,.796,.383 (0.84) OK (right end ~1 % low) |
| clip4 | .307,.340,.924,.350 (0.88) WRONG (balcony edge) | .177,.379,.892,.411 (0.91) OK | .439,.391,.889,.430 (0.51) short, right end 2 % low |
| clip5 | .318,.431,.778,.433 (0.48) OK height, a bit short on the left | .275,.441,.680,.441 (0.45) short | .276,.441,.593,.439 (0.37) short |
| clip6 | .160,.466,.730,.478 (0.68) WRONG (far courts' nets) | .268,.485,.730,.478 (0.66) WRONG | .020,.506,.845,.506 (0.82) WRONG |
| clip7 | .312,.452,.497,.439 (0.15) WRONG | .209,.356,.497,.383 (0.20) WRONG/short | .193,.348,.494,.394 (0.13) WRONG |
| clip8 | none | .217,.533,.424,.533 (0.21) WRONG | .103,.424,.822,.433 (0.52) OK |
| clip9 | .060,.376,.445,.370 (0.55) WRONG (wall stripe) | .229,.363,.828,.365 (0.52) WRONG (wall stripe) | .229,.363,.827,.372 (0.52) WRONG |

Summary: 11 OK, 3 short, 13 wrong or none (of 27). 0.7.0 on the same windows (Session.find_net, run earlier): 9 OK, 5 short, 13 wrong or none. Better on clips 3 and 8; worse on clip 6 (0.7.0 had the 80 s window right).

Correction to clip8 NOTES.md: the camera there is **not** fixed. It pans and drifts between and inside windows (the 20 s median is a blur, the net moves from y ~0.43 to ~0.45). So clip 8 is a weak test for the net finder. The 140 s window is steady and found correctly.

Remaining failure types: nets of neighbouring courts (clip6), wall stripes/banners above a faint net in an overexposed gym (clip9), a raised corner camera with a busy poster wall (clip7, very low confidence), a balcony edge (clip4 20 s).
