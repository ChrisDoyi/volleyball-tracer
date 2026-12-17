# Game scorecard: baseline

`VBRES=1280 VB_TESTDATA=... python score_card.py` with `point_truth.json` (Codex, PR #26), on main 0.12.14 (Dec 17).

| Clip | Points | Right | Wrong | Asked | Lost | Phantom | Extra asks | Doubts | Score (true) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| clip1 | 7 | 4 | 0 | 3 | 0 | 0 | 0 | 2 | 1-3 ? (3-5) |
| clip2 | 6 | 4 | 1 | 1 | 0 | 0 | 0 | 1 | 3-2 ? (2-4) |
| clip3 | 6 | 5 | 0 | 1 | 0 | 1 | 0 | 1 | 3-3 ? (4-2) |
| clip4 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 1 | 2-3 ? (3-3) |
| clip5 | 6 | 3 | 1 | 0 | 2 | 1 | 3 | 1 | 6-0 ? (3-4) |
| clip6 | 6 | 3 | 0 | 2 | 1 | 1 | 1 | 1 | 3-1 ? (3-3) |
| clip7 | 7 | 6 | 0 | 0 | 1 | 0 | 1 | 1 | 5-1 ? (6-2) |
| clip8 | 6 | 4 | 1 | 1 | 0 | 1 | 0 | 2 | 4-2 ? (3-3) |
| clip9 | 5 | 2 | 0 | 0 | 3 | 0 | 0 | 1 | 2-0 ? (4-1) |
| clip10 | 6 | 4 | 0 | 0 | 2 | 1 | 1 | 1 | 3-2 ? (4-2) |
| clip11 | 3 | 2 | 0 | 0 | 1 | 1 | 1 | 1 | 2-1 ? (1-2) |
| clip12 | 7 | 7 | 0 | 0 | 0 | 0 | 0 | 1 | 4-3 ? (4-3) |
| clip13 | 4 | 2 | 1 | 1 | 0 | 0 | 0 | 2 | 3-1 ? (1-3) |
| clip14 | 5 | 4 | 1 | 0 | 0 | 0 | 0 | 1 | 2-3 ? (1-4) |
| clip15 | 7 | 7 | 0 | 0 | 0 | 2 | 1 | 1 | 7-2 ? (5-2) |
| clip16 | 6 | 5 | 0 | 0 | 1 | 0 | 1 | 1 | 1-4 ? (1-5) |
| clip17 | 5 | 4 | 0 | 1 | 0 | 1 | 0 | 1 | 2-3 ? (2-3) |
| clip18 | 6 | 2 | 1 | 0 | 3 | 2 | 0 | 2 | 3-2 ? (3-4) |
| clip19 | 6 | 5 | 1 | 0 | 0 | 1 | 0 | 1 | 3-4 ? (1-5) |
| Total | 109 | 78 | 7 | 10 | 14 | 12 | 9 | 23 | |

Right without asking: 78/109 (72%). Silently wrong (wrong + lost + phantom): 33. Asked: 19.

Points before the first serve the tracker saw are left out: a clip that starts
mid-game has nothing to score yet, and the score counts from its first serve.

## Reading it

- The labels come from stills every 2 s, so serve times are often whole-second
  estimates; a tracker serve within 2.5 s counts as the same serve.
- clip5 has video edits (huddles cut against play) and clip18 looks like a
  drop-in with no clear game; without them: 73/97 right (75%), 5 wrong,
  9 lost, 9 phantom.
- The two label passes disagree in places (clip9 108.5 and 138.7 s were
  "false" in serve_truth.json and real here), so a rule that moves fewer than
  about 3 points either way is inside the label noise.

## Rules tried and not shipped (Dec 17)

| Change | Right | Lost | Phantom | Asks |
|---|---|---|---|---|
| Void a serve within 3-6 s of the last rally end | down 4-10 | up 5-11 | down 5-8 | about the same |
| Void the weaker of two serve starts under 10 s apart | -1 | +1 | -4 | -2 (draft labels) |
| Void a sideless serve with no net crossing | 0 | 0 | 0 | -4, but voids a real far serve (clip6 97.8 s) |
| Drop the "no rally followed" void (0.12.10) | +1 | -5 | +12 | +8 |

The person-size check (tallest player in the still before a serve) doesn't
separate near from far serves either: camera height and distance swamp it.
