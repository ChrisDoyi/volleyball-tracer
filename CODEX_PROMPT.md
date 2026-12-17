# Prompt for Codex (paste everything below the line)

This prompt is updated with every release. Current version: 0.12.5
(with the court marked, a toss back to the server isn't a serve).

---

You're working on **Volleyball Tracer**, in the private GitHub repo
`ChrisDoyi/volleyball-tracer` on the `main` branch. It is a Chrome extension
plus a Python helper that draws ball-path tracers and stats over YouTube
volleyball video, filmed from a fixed camera behind the end line.

## Read first

1. `HANDOFF.md`: architecture, event protocol, design decisions, setup, test
   data, eval scripts with their latest numbers, and open issues.
2. `README.md`: user-facing features.
3. The code: `extension/content.js`, `companion/vbtracer/{server,tracker,court}.py`
   and `companion/tests/`.
4. `companion/tools/eval/touch_candidates.{py,md}`, `outlier_rallies.md`,
   `score_touches.py`, `serve_score_report.md` and `extension/score.js`.
5. Real test data: the `test-data` branch (`data/clipN/dets_1280.json.gz`,
   `NOTES.md`, `frames/`). Clone it next to the repo with
   `git clone -b test-data <repo> testdata`, then
   `export VB_TESTDATA=$PWD/testdata/data VBRES=1280`.

## Rules

- Accuracy over features. Never show a number that might be wrong. Hide it
  instead.
- Don't download or run the VolleyVision model, and don't fetch YouTube video.
  Work from the saved detections on `test-data` and from synthetic video
  (`companion/tools/eval/make_court_video.py`).
- Keep all of `cd companion && python -m pytest -q` passing (76 tests, plus `node companion/tools/eval/score_rules.test.cjs`). Add
  tests for what you change.
- Commit as `ChrisDoyi <107819380+ChrisDoyi@users.noreply.github.com>`. Work on
  a new branch, `codex/<topic>`, and open a PR into `main`. Don't push to
  `main`. One PR per task below.
- Write commit messages and comments in plain language, explaining why.
- Commit every eval script you write, under `companion/tools/eval/`, with a
  one-line usage note at the top.

## Tasks, in order

1. **Check the court-based serve filter on real clips, and stop toss-backs
   joining the rally.** 0.12.5 (`Tracker._court_serve_check`) rejects a
   dead-ball flight as a serve when the marked court's 3D fit says it didn't
   start near an end line at hitting height flying toward the net. It is
   only tested on synthetic video.
   - Mark corners by eye on 3+ clips (from `frames/`), replay with the court
     set, and report serves before and after with the dropped ones (clip,
     time) so Chris can check them on YouTube.
   - Related, seen in synthetic video: a toss back to the server within 2 s
     of the ball being lost joins the rally as a "dig" unless the floor
     contact was seen. With the court marked, a flight that starts far from
     where the previous one was lost (further than the ball could have
     travelled) should start a dead ball instead. Add a test.

2. **Measure the real 8x frame spacing.** `scout_skips.py` shows Rallies
   only skips 3 of 111 rallies whole when scout frames come 0.4 s of video
   apart, and 7 at 0.8 s. Since 0.12.3 the score is only kept through a skip
   when frames were at most 0.6 s apart. Nobody knows the real spacing on
   Chris's Mac.
   - Record the video-time gap between scout frames during each skip and show
     the median in the debug view and in the status line after the skip
     ("Skipped 14 s · frames every 0.5 s").
   - If the helper can't keep up, try sending smaller scout frames (scout
     only needs a ball above the tape) and report the spacing before and
     after on synthetic video.

3. **Score Chris's hand labels** (only if Chris has attached a labels file
   to this message; otherwise skip).
   - Run `score_touches.py` on each labelled clip and report per clip:
     reaction lag, timing spread, precision, recall, mean extra touches per
     rally and the "between points" count.
   - Group the extra and missed touches by kind using the flags in
     `touch_candidates.py`.
   - Propose a tracker rule only for a kind that explains most extras, with
     its effect on the labelled rallies. Change the tracker only if no
     labelled real touch is lost and all tests pass.

## Send back (Chris will paste this to Claude)

- Each PR link, branch name, and the files changed.
- `pytest` output (pass and fail counts), and the browser test output if
  the extension changed.
- Task 1: serves before and after per clip, the dropped ones, and the new test.
- Task 2: the spacing shown on synthetic video, before and after.
- Task 3, if done: the per-clip scores and the proposed rule with its effect.
- Anything you weren't sure about or left unfinished.
