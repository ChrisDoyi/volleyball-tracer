# Serve origin follow-up

Replay the saved detections against the existing stills review from the
repository root.

```sh
VBRES=1280 VB_TESTDATA=/path/to/testdata/data python companion/tools/eval/serve_origin_replay.py clip{1..19}
```

## Why the early window was unsure

| Reason rejected by the 0.24 s fit | Count | What the saved detections show |
|---|---:|---|
| Origin near the net or invalid depth | 23 | The fitted origin fell inside the existing net margin or outside a physically valid depth. A first sighting after the ball has travelled is one possible cause. |
| Noisy size fit | 18 | The fitted error margin overlapped the side cutoff. Seven of these had a median early size indicating the far side. That proxy is insufficient to attribute the noise to far serves alone. |
| No clear motion toward the net | 12 | The early depth trend was stationary, pointed the wrong way, or had too little time support to estimate a slope. A brief toss is possible. |
| Too few early sizes | 7 | Four usable sizes are needed. Three starts had none in the early window, and the others had two or three. |
| **Total** | **60** | The counts classify the first gate that rejected each fit. They do not establish the server's side. |

## Before and after

I tried extending the fit to 0.32, 0.40, 0.50 and 0.65 s on the first flight.
The unguarded fallback at 0.40 s called nine more sides. The shipped fallback
retains seven by also requiring the early median depth to support the same
side outside the original net margin. Existing clear calls are unchanged.

| Method | All calls | All unsure | Checked right | Checked wrong | Checked unsure |
|---|---:|---:|---:|---:|---:|
| Previous 0.24 s only | 93 | 60 | 20 | 0 | 4 |
| Guarded 0.40 s fallback | 100 | 53 | 21 | 0 | 3 |

The checked recovery was clip 19 at 84.134 s, far side. The other six
recoveries lack a checked side in `serve_stills.json`. The 24 reviewed serves
are a spot check, so the zero wrong calls do not establish the error rate for
the whole set.

With a marked court, a second fallback fits the serve in 3D when size alone
is inconclusive. The fit must pass the speed estimator's quality checks,
start well away from the net at a plausible contact height, move toward
the net, and agree with any clear early size side. Synthetic tests exercised
serves from both ends with no size readings and rejected both a near-net
start and a flight moving away. The saved real replay has no marked courts,
so it cannot measure how often this fallback helps real footage.
