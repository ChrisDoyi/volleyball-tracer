# Prompt for Codex (paste everything below the line)

This prompt is updated with every release. Current version: 0.12.2
(adds the automatic score and court-corner snapping).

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
- Keep all of `cd companion && python -m pytest -q` passing (68 tests, plus `node companion/tools/eval/score_rules.test.cjs`). Add
  tests for what you change.
- Commit as `ChrisDoyi <107819380+ChrisDoyi@users.noreply.github.com>`. Work on
  a new branch, `codex/<topic>`, and open a PR into `main`. Don't push to
  `main`. One PR per task below.
- Write commit messages and comments in plain language, explaining why.
- Commit every eval script you write, under `companion/tools/eval/`, with a
  one-line usage note at the top.

## Tasks, in order

1. **Keep the score through Rallies only.** Since PR #9, frames
   aren't fed to the score while fast-forwarding (`!ff` in the result
   handler). When 1x tracking resumes, the jump in video time past
   `scoreCoverage + 1.5` adds an "untracked video" gap, so the score turns
   to "?" for the rest of the video after the first skip. Chris uses Rallies
   only most of the time, so this makes the score useless for him.
   - Treat skipped time as covered when the skip started after a
     `rally_end` and stopped on a ball the scout found that then became a
     confirmed `serve_start`. Otherwise (the scout ran past a whole rally,
     the viewer pressed `]`, a manual seek) keep the gap.
   - Test: extend `browser_score.mjs` (or `browser_rallies_only.mjs`) to
     play synthetic video with Rallies only on, and check the score stays a
     number across a skip and shows the right total at the end.

2. **Fewer unsure serves.** 60 of 153 serves on the 19 clips had no clear
   side ("ambiguous" or "insufficient depth" in `_serve_origin`), and one is
   enough to turn the score to "?" until the viewer sets it.
   - Break the 60 down by reason and look at why (first sighting near the
     net, toss seen too briefly, size noise on far serves).
   - Try using more of the serve's first flight than 0.24 s, and, with the
     court marked, the 3D fit's start point (the side is then exact).
   - Never trade unsure for wrong: report right, wrong and unsure on the
     checked stills (`serve_stills.json`) before and after. Keep a change
     only if wrong stays at 0.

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
- Task 1: the browser test output with Rallies only on.
- Task 2: unsure serves by reason, and right/wrong/unsure before and after.
- Task 3, if done: the per-clip scores and the proposed rule with its effect.
- Anything you weren't sure about or left unfinished.
