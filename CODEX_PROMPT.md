# Prompt for Codex (paste everything below the line)

This prompt is updated with every release. Current version: 0.12.1
(pre-analyze removed, touch-candidate audit, speed cross-check, touch
labelling, fair touch scoring, outlier-rally audit).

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
4. `companion/tools/eval/touch_candidates.{py,md}`, `outlier_rallies.md` and
   `score_touches.py`.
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
- Keep all of `cd companion && python -m pytest -q` passing (61 tests). Add
  tests for what you change.
- Commit as `ChrisDoyi <107819380+ChrisDoyi@users.noreply.github.com>`. Work on
  a new branch, `codex/<topic>`, and open a PR into `main`. Don't push to
  `main`. One PR per task below.
- Write commit messages and comments in plain language, explaining why.
- Commit every eval script you write, under `companion/tools/eval/`, with a
  one-line usage note at the top.

## Tasks, in order

1. **Automatic score counter** (Chris's request).
   - Rule: the video starts at 0-0, and the side that serves a point won the
     point before it. So each new serve gives the previous point to the
     serving side. The first serve of the video gives no point.
   - Sides are **Near** and **Far** (the camera's end and the other end),
     not team names, because one camera can't tell teams apart. Teams swap
     ends between sets, so add a "Swap sides" control.
   - Which side served comes from the tracker's existing end-line side logic
     (`_net_side`, `ball_side`, the size-based depth) at the serve's first
     sighting. Report how sure it is. If a serve's side isn't clear, or a
     rally might hold two points (a long lost-ball gap, as in clip5 27-61 s;
     see `outlier_rallies.md`), show the score with a "?" and don't guess.
     Accuracy over gimmicks: a wrong score is worse than no score.
   - Manual adjust for videos that start mid-game: in the side panel, +/-
     buttons for each side and a "Set score" box. Save per video
     (`score:<videoKey>`) with the video time of each change, so seeking back
     replays the score correctly from the saved start score.
   - Show the score small in the side panel and on the rally card. On by
     default, with a popup toggle to hide it.
   - Evaluate on the 19 clips before shipping: for each, compare the
     tracker's serve sides with the serving side seen in `frames/` stills,
     and where a broadcast scoreboard is visible (clip1 goes 0-0 to 3-6),
     compare the final score. Report per clip: serves found, serve sides
     right, wrong and unsure, and points missed or double-counted.
   - Tests: unit tests for the score rules (first serve, side swap, manual
     start score, seeking back, unsure serve shows "?"), and a puppeteer check
     that the panel shows and the +/- buttons work.

2. **Court-corner snapping.**
   - When a corner is clicked in Mark court, the helper refines it to the
     nearest intersection of two painted lines within about 12 px, using
     OpenCV on the frame the extension sends. Add a protocol message for it.
   - If no clean intersection is found, keep the click as it was. Never
     move a click further than 12 px. Show the viewer where the point moved
     to before the court is confirmed.
   - Test on the `frames/` stills of 3+ clips (clip14 has basketball and
     badminton lines, so include it): mark corners by eye, report how far
     the snapped points move and whether the drawn-back court lines fit
     better. Also check on synthetic video that speeds don't get worse.

3. **Score Chris's hand labels** (only if Chris has attached a labels file
   to this message; otherwise skip).
   - Run `score_touches.py` on each labelled clip and report per clip:
     reaction lag, timing spread, precision, recall, mean extra touches per
     rally and the "between points" count.
   - Group the extra and missed touches by kind using the flags in
     `touch_candidates.py` (short or sparse, small turn, after low and slow,
     merged across a point break).
   - Propose a tracker rule only for a kind that explains most extras, with
     its effect on the labelled rallies (extras removed, real touches lost).
     Change the tracker only if no labelled real touch is lost and all
     tests pass.

## Send back (Chris will paste this to Claude)

- Each PR link, branch name, and the files changed.
- `pytest` output (pass and fail counts), and the browser test output if
  the extension changed.
- Task 1: the per-clip serve-side table, the final scores against the
  scoreboard where visible, and screenshots of the panel.
- Task 2: snap distances and before/after line fit per clip, and the
  synthetic speed numbers before and after.
- Task 3, if done: the per-clip scores and the proposed rule with its effect.
- Anything you weren't sure about or left unfinished.
