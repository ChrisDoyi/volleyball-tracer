# Serve review on saved detections

On 0.12.9, the tracker emitted 153 observed serve starts across 19 clips. I reviewed each start on two saved stills with the detected ball path drawn on the first. The labels in `serve_truth.json` are based on visible launch position, player formation and movement, and the path. A path alone cannot tell whether the ball was served. I used `real: null` when the two-second stills could not resolve what happened. Guessed “missed serve” markers were excluded.

The review found 65 visually supported real serves, 37 false starts and 51 unresolved. On the 65 real labels, the final verdict gave 61 correct sides, two wrong sides and two unknown sides. That is 61/63 correct when it called a side, and 61/65 when unknowns are included in the denominator. These are results on the reviewed subset of detected serves. The dataset cannot measure missed serves or establish accuracy on the unresolved cases.

| Clip | Real | False | Unresolved | Right | Wrong | Side unknown |
|---|---:|---:|---:|---:|---:|---:|
| clip1 | 5 | 0 | 0 | 4 | 0 | 1 |
| clip2 | 2 | 1 | 5 | 2 | 0 | 0 |
| clip3 | 2 | 2 | 6 | 2 | 0 | 0 |
| clip4 | 3 | 2 | 3 | 3 | 0 | 0 |
| clip5 | 4 | 1 | 4 | 4 | 0 | 0 |
| clip6 | 3 | 2 | 2 | 3 | 0 | 0 |
| clip7 | 5 | 0 | 2 | 5 | 0 | 0 |
| clip8 | 6 | 1 | 1 | 5 | 1 | 0 |
| clip9 | 2 | 4 | 2 | 1 | 0 | 1 |
| clip10 | 3 | 3 | 2 | 3 | 0 | 0 |
| clip11 | 1 | 2 | 2 | 1 | 0 | 0 |
| clip12 | 4 | 4 | 4 | 4 | 0 | 0 |
| clip13 | 1 | 1 | 4 | 1 | 0 | 0 |
| clip14 | 4 | 0 | 2 | 4 | 0 | 0 |
| clip15 | 4 | 3 | 6 | 4 | 0 | 0 |
| clip16 | 6 | 1 | 1 | 6 | 0 | 0 |
| clip17 | 3 | 3 | 2 | 3 | 0 | 0 |
| clip18 | 0 | 4 | 3 | 0 | 0 | 0 |
| clip19 | 7 | 3 | 0 | 6 | 1 | 0 |
| Total | 65 | 37 | 51 | 61 | 2 | 2 |

The two apparent wrong calls are clip8 at 162.229 s (far verdict, near launch at the right edge) and clip19 at 56.823 s (near verdict, far launch with the near side in receive formation). These calls warrant checking at full frame cadence. The real serves with no side are clip1 at 83.767 s and clip9 at 82.666 s.

## False-serve candidates

Of the 11 “no reading” starts, five were false, two real and four unresolved. A blanket filter for no reading would lose both confirmed real serves. There is also one start with no final verdict before the clip ends, which is distinct from “no reading.”

Requiring the serve flight to have no emitted net-crossing split and no decisive size change would drop 25 starts (11 false, five real, nine unresolved). Adding both a “no reading” verdict and a start within 0.15 s of the preceding tracker rally end leaves one drop, clip12 at 124.033 s (an in-court bump). On this replay the narrower candidate loses zero labelled real starts and leaves all 51 unresolved starts alone. It would change the count of confirmed false starts from 37 to 36. That single example is too little evidence for a tracker change, and the rule relies on the rally-end timing and a later verdict.

False serves can also have persuasive side evidence. Clip11 at 10.633 s shows players walking between points. Clip19 at 158.625 s shows the teams gathered through the candidate flight. Both produce ties.

## Reproduce

From `companion/tools/eval` with the helper's Python dependencies installed and `VB_TESTDATA` pointing at the saved data folder:

```sh
VBRES=1280 python serve_review.py replay /tmp/serve-review.json clip{1..19}
python serve_review.py sheets /tmp/serve-review.json "$VB_TESTDATA" /tmp/serve-sheets
python serve_review.py report /tmp/serve-review.json serve_truth.json
```
