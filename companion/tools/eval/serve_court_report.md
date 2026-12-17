# Serve replay with the court marked

I marked the far-left, far-right, centre-right, and centre-left volleyball corners by eye on three 640 × 360 stills. The script replays the saved detections with those marks and compares emitted serve starts within 0.18 s of the unmarked review. The side column measures `_court_serve_origin` itself. Final verdicts can still come from other readings when the fit has no side.

| Clip | Marked still | Real right | Real wrong | Real 3D unsure | Real drops | False drops | Unresolved drops |
|---|---:|---:|---:|---:|---:|---:|---:|
| clip1 | 28 s | 0 | 0 | 5 | 0 | 0 | 0 |
| clip5 | 62 s | 0 | 0 | 4 | 0 | 0 | 2 |
| clip14 | 140 s | 1 | 0 | 3 | 0 | 0 | 1 |
| Total | | 1 | 0 | 12 | 0 | 0 | 3 |

- Clip1. All five labelled real serves remained and the fit had no side for any of them.
- Clip5. The court check suppressed starts at 63.217 s and 113.683 s. Both have unresolved labels. The confirmed false start at 145.967 s remained, with no 3D side.
- Clip14. The fit correctly called near at 23.233 s. It also called near at 97.900 s on an unresolved start. The court check suppressed an unresolved start at 58.033 s. It emitted a start at 58.900 s without a matching label.

The marks are estimates. Several painted lines are partially obscured and clip14 has overlapping court markings. A side call on one labelled real serve is too little evidence to use this as a substitute for the other readings. All 13 labelled real serves stayed detectable with these marks.

From this directory with `serve_truth.json` from the serve-review PR, run `VBRES=1280 VB_TESTDATA=/path/to/data python serve_court_replay.py` for the exact coordinates and per-serve results.
