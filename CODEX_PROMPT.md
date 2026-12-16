# Prompt for Codex (paste everything below the line)

This prompt is updated with every release. Current version: 0.12.0.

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
4. Real test data: the `test-data` branch (`data/clipN/dets_1280.json.gz`,
   `NOTES.md`, `frames/`). Clone it next to the repo with
   `git clone -b test-data <repo> testdata`, then
   `export VB_TESTDATA=$PWD/testdata/data VBRES=1280`.

## Rules

- Accuracy over features. Never show a number that might be wrong. Hide it
  instead.
- Don't download or run the VolleyVision model, and don't fetch YouTube video.
  Work from the saved detections on `test-data` and from synthetic video
  (`companion/tools/eval/make_court_video.py`).
- Keep all of `cd companion && python -m pytest -q` passing (51 tests at
  0.12.0). Add tests for what you change.
- Commit as `ChrisDoyi <107819380+ChrisDoyi@users.noreply.github.com>`. Work on
  a new branch, `codex/<topic>`, and open a PR into `main`. Don't push to
  `main`.
- Write commit messages and comments in plain language, explaining why.

## Tasks, in order

1. **Delete the unreachable pre-analyze code** in `extension/content.js`.
   - Pre-analyze was removed from the UI in 0.12.0. The code to delete:
     `startAnalysis`, `analysisFrame`, `completeAnalysis`, `finishAnalysis`,
     `showCover`, `updateCover`, `hideCover`, `serializeCache`,
     `deserializeCache`, `cachedRallyEvents`, `skipCachedDeadTime`, the
     `cache` and `analyzing` state, and every `inCache(...)` or
     `cache.store` branch. Old saved `cache:` entries are already removed on
     load.
   - Live behaviour must not change. Check with `node --check` and the
     puppeteer test `companion/tools/eval/browser_rallies_only.mjs` (setup
     notes are in that file and in HANDOFF.md).
2. **Touch-count investigation on real detections.** Chris reports rallies
   showing 1–2 more touches than really happened.
   - Use `companion/tools/eval/rally_flights.py` on all 19 clips to list every
     flight per rally.
   - Look for likely false touches:
     - flights shorter than 0.25 s with few sightings;
     - small direction changes;
     - flights after the ball is low and slow at the end of a point.
   - Use `frames/t_*.jpg` and each clip's `NOTES.md` where they help.
   - Report what you find, with counts per clip and examples (clip and time).
   - Only change the tracker if the evidence is clear and the synthetic tests
     still pass. Otherwise, propose the rule and its expected effect.
3. **Snap court corners to the real lines** (optional, if time allows).
   - When the viewer clicks a corner in Mark court, the helper could refine
     it to the nearest intersection of two painted lines within about 12 px.
     Use OpenCV on the frame the extension sends; you'll need to add a message
     to the protocol.
   - Test on the `frames/` stills: mark corners by eye on 3+ clips and
     report how far the snapped points move and whether the drawn-back court
     lines fit better.

## Send back (Chris will paste this to Claude)

- The PR link and branch name, and a list of the files changed.
- `pytest` output (pass and fail counts) and the browser test output.
- For task 2:
  - a table per clip (rallies, flights, suspected false touches by kind);
  - 5–10 concrete examples with clip and time;
  - what you changed, or propose to change, and the before and after counts.
- For task 3, if done: the snap distances and before/after line fit per clip.
- Anything you weren't sure about or left unfinished.
