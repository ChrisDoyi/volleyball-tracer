# Volleyball Tracer: handoff notes

Status as of 0.12.14 (2026-12-17). Ball speed was removed in 0.12.13; the
score is now measured on whole games (see "Score accuracy"). Read this first,
then `README.md` (user-facing features and setup). `CODEX_PROMPT.md` is out of
date: its tasks were done in PRs #26-#29.

## What it is

A training tool for Chris: thin, fading ball-path tracers drawn over YouTube
volleyball video in Chrome, with stats (air time, set height, rally
cards, clips, CSV). Footage is almost always a **fixed camera behind the end
line**, indoors, 30 or 60 fps, from rec, club and pro games.

Two parts talk over a websocket (`ws://127.0.0.1:8765`):

- `extension/`: a Chrome MV3 extension.
  - `content.js` grabs frames from the YouTube `<video>`, sends them to the
    helper, draws what comes back, and runs the UI. That covers the HUD
    buttons, side panel, net marking, rally cards, clips, rallies-only
    and the keys.
  - `background.js` relays the websocket. `popup.*` holds the settings.
  - `colors.js` holds the palette, legend groups and defaults.
  - The extension reloads itself when the helper reports a newer extension
    version (`ext_version` in the hello message).
- `companion/vbtracer/`: the Python helper.
  - `server.py`: websocket `Session` (`configure`, `process`, `scout`,
    `set_court`). The hello message carries `detector`: "model" or "motion".
  - `detectors.py`:
    - `YoloDetector` runs the third-party VolleyVision volleyball model.
      `--model volleyball` downloads it. It runs on MPS on the Mac and CUDA on
      the PC.
    - `MotionDetector` is a basic fallback that misses most real balls.
  - `tracker.py`: `Tracker.update(t, candidates)` turns detections into
    events. It handles segments and flights, touches, labels, net crossings,
    rally start, end and resume, set height, and speed.
  - `court.py` (unused since 0.12.13, see "Ball speed removed"): court
    calibration from 4 clicked corners, plus the 3D flight
    fit (gravity and quadratic drag, Levenberg–Marquardt, start pinned to the
    previous flight's end). Also `trusted()` and `summary()`, which give the
    court lines drawn back over the video.
  - `netfind.py`: auto net finder, trained ranker, and gym fingerprints for
    remembered gyms.
  - `render.py`: palette for rendered output.

### Event protocol (helper to extension, in `result.events`)

- `segment_start`, `point`, `segment_end` (`reason`: touch, net, lost, dead,
  out, floor; `air_time` on touches), `label`, `trim`, `drop`.
- `net_cross`, `height` (metres above tape), `rally_end` (`why`),
  `rally_resume`.
- `speed`: `kmh`, `sd`, `p0`. Only sent with court corners, which the
  extension no longer sends; it ignores `speed` events.
- `floor`: with court corners, the ball came down onto the floor. The
  extension still handles it, but it no longer comes (no corners are sent).
- `airborne`: only in scout mode, during 8x rallies-only, meaning a ball is
  flying above the tape.
- Other replies: `court_result` (camera summary and court lines),
  `net_result`, `net_sig`.

## Key design decisions

- **Ball speed removed (0.12.13).** Chris's rule: fix speeds within 24 h or
  scrap them. They were scrapped:
  - Two careful court markings of the same clips put the camera 19 vs 13 m,
    27 vs 16 m and 58 vs 32 m from the net. Serve speeds moved 15-45%
    (130 vs 73 km/h on clip5).
  - Codex's speed card (PR #27) showed serves at 7-82 km/h and a median
    attack of 23 km/h; Chris saw free balls at 50 km/h and serves at 15.
  - Earlier, size-based speeds were 10-160 km/h on one club video.
  - Removed from the extension: speed tags on the video, speeds in the side
    panel ("Best" now lists only the highest set), "fastest" on the rally
    card, the CSV's `speed_kmh` column, the **Mark court** button with its
    corner picker, check screen and court lines, and court corners in the
    `config` message. The popup setting is now "Show set height"
    (`showHeight`).
  - Kept: set height (from the ball's size, no court needed).
  - Left in place but unused: the helper's court code (`court.py`,
    `court_snap.py`, `set_court`, `_court_physics`, `_court_serve_check`,
    the `floor` and `speed` events), its tests and the speed eval tools. Old
    `court:<videoId>` entries and `court` fields in remembered gyms are left
    in storage and ignored.
  - Only revisit with a real depth source (a second camera, or a known
    camera height and distance typed in), checked against TV radar.
- **Colours** (Chris's request): serve yellow `#FFD166`, set lavender
  `#C8A2FF` (it started as a setting tool), and every other touch one colour,
  `#06D6A0`. Labels from touch order are often off by one, so only serve and
  set get their own colour.
  - Sets and attacks were relabelled from their 3D path only with the court
    marked (`Tracker._court_physics`); with speed removed, that no longer runs.
- **Pre-analyze was removed in 0.12.** The browser must play the video to hand
  over frames, and YouTube drops quality above 2x, so a 10-minute video still
  took 5–10 minutes. Its leftover code was deleted in 0.12.1 (PR #1).
- **Rallies only:**
  - After a point ends, it waits 2.5 s with no ball, then plays at 8x. Frames
    are sent with `scout: true`, so the tracker is not fed and the helper only
    looks for a ball above the tape that moved between two frames (one
    moving pair; 0.12.3 dropped the second, which skipped ~7% of rallies).
  - It then seeks back 2.5 s and plays at 1x, telling the helper to wait for a
    serve.
  - If no flight comes within 6 s, it skips on.
  - A ball back within 6 s of the end counts as the same point (no jump).
- **Keys:** `]` `[` rallies, `R` slow replay, `G` rallies only, `T` tracers,
  `H` side panel.

## Chris's setup

- **Mac** (MacBook Air, Apple Silicon). Testing is Mac-first.
  - The active copy is **`~/Downloads/volleyball-tracer`** (renamed from
    "volleyball-tracer 4" on 2026-12-16). Its `companion/.venv` runs Python
    3.15. The start script calls `.venv/bin/python` by path, so renaming the
    folder doesn't break it.
  - Chrome's unpacked extension is very likely that folder's `extension/`;
    check chrome://extensions → Volleyball Tracer → the path under "Source".
  - Start or update it in Terminal:

    ```
    cd ~/Downloads/volleyball-tracer/companion && bash start_helper_mac.sh
    ```

    The script installs the newest `~/Downloads/volleyball-tracer-prototype*.zip`
    if it is newer than `.updated`, then starts with `--model volleyball`.
  - To update: download the new zip to Downloads, Ctrl+C the helper, and run
    the command again. The extension reloads itself.
  - Pitfall seen before: the helper left running on an old version. If no
    tracers appear, restart it. The pill says "basic detector" if the AI model
    isn't loaded.
- **PC** (RTX 3080, Ryzen 9950X3D, Windows).
  - Folder: `C:\Users\Chris\Desktop\Claude Volleyball Tracker`.
  - Start it with `companion\start_helper_windows.bat` (runs
    `tools/start_windows.ps1`). It installs the newest
    `%USERPROFILE%\Downloads\volleyball-tracer-prototype*.zip` the same way,
    sets up CUDA PyTorch, and uses full 1280 px frames on CUDA.
  - Mac-to-PC: run `start_helper_windows.bat --lan` and set
    `ws://<PC>:8765` in the popup.
- The repo `ChrisDoyi/volleyball-tracer` is private.
  - Release artifacts are built with
    `git archive --format=zip --prefix=volleyball-tracer/ -o volleyball-tracer-prototype.zip HEAD`.
  - The model weights are not in git; the helper downloads them.
  - Commit author must be `ChrisDoyi <107819380+ChrisDoyi@users.noreply.github.com>`.
    `chris@users.noreply.github.com` belongs to a stranger and was rewritten
    out of history.
- **Constraint:** the third-party VolleyVision `.pt` model only runs on Chris's
  machines. Analysing its saved output (the `test-data` branch) is fine.

### Optional: serve check with the action model (0.12.11)

The helper can check each serve the tracker finds against VolleyVision's
action model (YOLOv8m, classes block, defense, serve, set, spike), which runs
on 4 frames from just before each serve. With it, a "serve" with no player in
a serving pose that never crossed the net is skipped by the score, and the
server's height (near end = tall, far end = short) is one more serving-side
reading. Without the file, nothing changes. To turn it on, on the Mac:

1. Open https://github.com/shukkkur/VolleyVision/tree/main/Stage%20II%20-%20Players%20%26%20Actions/actions/yV8_medium
   and download the weights file (`best.pt`, in `weights/` if there is such a folder).
2. Save it as `~/Downloads/volleyball-tracer/companion/models/volleyvision_actions.pt`.
3. Restart the helper. Its log says "Serve check with the action model: on".

It is untested on real end-line video: the model's author says it is
undertrained on views other than broadcast. Check the log's serve_pose events
against a game before trusting it.

## Chris's preferences

- Accuracy over gimmicks. "If you can't measure it accurately it's not worth
  having": a number is hidden rather than shown wrong.
- A finished tool, not a prototype: simple UI, sensible defaults, plain-language
  status messages.
- Thin tracers that fade quickly. Set colour lavender.
- Rallies-only fast (8x) and independent from what is hidden.
- Use Codex for heavy lifting, then have Claude review.

## Test data and evals

- Unit and simulation tests: `cd companion && python -m pytest -q`. **89 pass, 1 skipped**
  at 0.12.14, in about 55 s. Score rules: `node companion/tools/eval/score_rules.test.cjs`.
  - `test_endview.py`: synthetic end-line rallies with labels, rally ends,
    resume, speed and floor.
  - `test_court.py`: calibration, 3D fits and the helper's court message.
  - `test_scout.py`: 8x scouting.
  - `test_netfind.py`, `test_tracker.py`.
  - `tools/synthetic.py` holds the synthetic cameras and rallies (`DEFAULT_CAM`
    at 5 m up and 8 m behind the end line, `LOW_CAM` on a tripod).
- **Real detections:** the `test-data` branch, `data/clip1..clip19`.
  - Each clip has `dets_1280.json.gz`: every VolleyVision candidate per frame
    at 1280 px.
  - `NOTES.md` has the gym, ball, camera and the net marked by eye.
  - `frames/t_SSS.S.jpg` are stills every 2 s.
  - There is no hand-labelled touch ground truth yet. 0.12.1 adds the tool to
    make it (see "Touch labelling" below).
- `companion/tools/eval/`:
  - `replay_real.py`: replays real detections through the tracker. Run with
    `VB_TESTDATA=<test-data>/data VBRES=1280 python replay_real.py clip14`.
  - `rally_flights.py`: lists every flight per rally (for checking touch
    counts and labels).
  - `make_court_video.py`: synthetic court video plus truth. `speed_replay.py`
    compares speeds with that truth.
    - Latest, 30 fps processing: **20/22 flights shown, median error 2.5%,
      worst 9.5%**.
    - The two hidden ones are a 0.22 s blocked attack (7 sightings) and its
      chained follower.
    - Serve +3% to +9%, attacks +5%, sets about 1%.
    - PR #3 also computes the endpoint average (distance between contacts
      over time). It reads a median 54% low for sets against the speed off
      the hand, so the arc fit stays. Chris agreed: show the most consistent
      one.
  - `touch_candidates.py` / `.md` (PR #2): per-clip table of suspect touches
    over all 19 clips (385 of 1,248 flights flagged: short or sparse, small
    turn, or after a low slow ball) and 10 click-to-watch examples. A
    synthetic real contact passes the same image-plane test, so the flags
    only point at what to label.
  - `outlier_rallies.md` (PR #6): clip1 and clip5 average 13–14 flights per
    tracker rally. Mostly long points, but clip5 27–61 s is one tracker rally
    spanning a point break (a 1.65 s gap, under the 2 s lost-ball grace).
  - `score_touches.py` (PRs #4, #5): scores exported labels against a clip's
    replay. It estimates the labeller's reaction lag, matches within ±0.2 s
    after that, starts each rally 0.5 s before its first label, lists flights
    between points separately, and withholds the summary if the timing
    spread is over 0.12 s.
    `VBRES=1280 VB_TESTDATA=... python score_touches.py labels.json clip14`.
  - `scout_skips.py`: simulates Rallies only on the 19 clips. With one
    moving pair (0.12.3), 3 of 111 rallies are skipped whole at 0.4 s frame
    spacing and 7 at 0.8 s (two pairs: 8 and 23). About 45% of stops find no
    rally and play on after 6 s. The real frame spacing at 8x on the Mac is
    not measured yet.
  - `whiteball_helper.py`: helper with a colour-threshold detector for
    synthetic video.
  - `range_server.py`: a static server with byte ranges. Chrome needs these to
    seek; Python's `http.server` can't, which looks like a jump back to 0:00.
  - `browser_rallies_only.mjs`: puppeteer test.
    - It covers rallies only at 8x (10 s of dead time skipped in about 1.5 s,
      landing just before the serve) and the H key. (The court-marking
      browser tests were deleted with the Mark court button.)
    - Setup: a copy of `extension/` with `http://localhost:8000/*` added to
      `content_scripts.matches`, `google-chrome` and `puppeteer-core`.
- **Touch labelling** (0.12.1, extension): popup → "Label touches". `X` marks
  a touch, `Z` the end of a point, `Backspace` undoes a mark within 3 s.
  Keys do nothing while marking a net. Marks are kept per video in
  `labels:<videoId>`; "Export labels" in the popup downloads the JSON. Label
  at 0.5x for tighter timing.
- Other numbers, from earlier work:
  - Rewind fix (0.11.4): jump-backs for a ball back within 6 s of a point end
    went from 53 to 0 over 19 clips.
  - Remembered gyms: 55/57 same-spot matches, 0 false matches over 19 gyms.
  - Net ranker: right height on 24/57 frames of unseen gyms (was 13).

## Score accuracy (0.12.14)

- Truth: `companion/tools/eval/point_truth.json` (PR #26, Codex): every
  rally on the 19 clips with who served next and who won, with a
  confidence per row.
- `companion/tools/eval/score_card.py` (PRs #30, #33) replays each clip,
  feeds the score events to the real `extension/score.js` through node, and
  matches each counted point to the truth within 2.5 s. Points before the
  clip's first serve are left out.
  `VBRES=1280 VB_TESTDATA=<test-data>/data python score_card.py [--details]`
- Baseline (`score_card_report.md`): **78 of 109 points right without
  asking (72%)**, 7 wrong, 14 lost, 12 phantom points from false serves, 19
  "?" asks. Without clip5 (video edits) and clip18 (no clear game): 75%.
- 0.12.14 stopped the "?" for a ball lost for a moment mid-rally: 25 such
  flags, none at a missed point. Doubts went from 48 to 23.
- Tried and not shipped (each changed the count by less than the label
  noise): gap-based void serves, voiding the weaker of two close serves,
  voiding sideless serves that never cross, dropping the 0.12.10 void rule
  (12 more phantoms). Details in `score_card_report.md`.
- Next step for the score: false serves (tosses back, warm-up balls) cause
  most phantom and lost points. A reliable fix needs a serving-pose check on
  real end-line video (see "Optional: serve check with the action model").

- **Tracer drawing** (0.12.15): `extension/tracer.js` holds the curve fit and
  how far each line is drawn; content.js and the offline check share it.
  - `tracer_view.py` plays each clip's events into tracer.js frame by frame
    (`--latency` = helper delay) and scores the lines against the ball's
    sightings: on ball, no line yet, off path, stray. 19 clips, 0.1 s delay:
    off path 6% → 4% of flight frames, stray-line frames 2,210 → 903, on ball
    33% → 35%. About 29% of flight frames have no line yet, mostly serves
    held until they cross the net and balls picked up mid-point held until
    they fall like a ball (`prove_after`); showing those sooner lost real
    flights in a test, so it was left alone.
  - At a touch with the ball hidden, the tracker's guessed contact can dip
    below both sightings (down through the player). If it lies more than
    `touch_draw_detour` off the straight way, the new line starts at the last
    sighting and the old one stops there; otherwise `segment_end` carries
    `join` and the old line runs on to the contact.
  - `tracer_card.py` (arrival delays) is unchanged by this: the lateness
    there is mostly the ball being unseen after the touch.

## Open issues and ideas (most important first)

1. ~~Speeds on real footage are unverified.~~ Speed was removed in 0.12.13
   (see "Ball speed removed").
2. **Touch counts are 1–2 too high on real games** (Chris).
   - With the court marked, a floor contact ended the count. The court is
     gone (0.12.13), so there is no fix yet.
   - Suspects:
     - very short "touches" (0.17–0.2 s, about 6 sightings) mid-rally; clip14
       has several, e.g. 66.13, 102.30 and 145.93 s;
     - bounces and catches after a kill;
     - a toss-back counted before `rally_end` fires (2 s after the ball is
       lost).
   - Without hand-labelled ground truth, any rule change is a guess. The
     labelling tool now exists: label clip14's whole stretch, clip5 42–46 s
     and clip1 28–31 s first, then score them.
   - Merged points: a 1.65 s gap at a point break kept clip5's points
     together (see `outlier_rallies.md`).
3. **Labels follow touch order**, so one extra touch shifts every later
   label. (Physics labels needed the marked court, removed in 0.12.13.)
4. 8x scouting can stop on a ball tossed back over the net. It resumes after
   6 s at 1x. It could be tuned on real footage.
5. **Automatic score** (0.12.2, PR #9, `extension/score.js`): starts at
   0-0, each serve gives the previous point to the serving side (Near/Far,
   from `_serve_origin` in the tracker), with +/-, Set score and Swap sides
   saved per video by video time. Since 0.12.4 the numbers always show; a
   "?" after them (with the reason under it) flags a point it may have got
   wrong, until the viewer fixes it with +/−, Set score or "Score is right".
   (0.12.2 hid the numbers instead, which Chris found unusable: "? ?" after
   every point.)
   - The first touch after a serve (`serve_side` event) confirms the serve
     side, fills in an unclear one (counted, with a "?"), or contradicts it
     (point not counted, "?"). On the 19 clips it agreed with a clear serve
     start 70 times in 82, so it is only a hint.
   - Rallies only keeps the score through a skip only when scout frames came
     at most 0.6 s apart (0.12.3).
6. **Court-corner snapping** (unused since 0.12.13; its browser tests were
   deleted) (0.12.2, PR #8, `vbtracer/court_snap.py`):
   moves a click at most 12 px to a painted-line intersection, previews it,
   and offers "Use original clicks". Since 0.12.4 the check screen draws on
   its own layer above the player (Chris saw no yellow lines on YouTube) and
   every corner can be dragged with the magnifier or nudged with the arrow
   keys; the helper redraws the court after each change
   (`browser_court_drag.mjs`). Synthetic: line error 27 → 2.6 px,
   serve speed error 11% → 5%. On three real 640 px stills it found nothing
   clean and kept the clicks. Unproven on real frames.
7. **False serves** (unused since 0.12.13: needs the court) (0.12.5, `Tracker._court_serve_check`): with the court
   marked, a dead-ball flight counts as a serve only if its trusted 3D fit
   starts within 3 m of an end line (|z| >= 6) at 0.8-4.5 m and flies toward
   the net at 6+ m/s along the court. A toss back to the server is rejected
   (test: `test_marked_court_does_not_take_a_toss_back_to_the_server_as_a_serve`).
   Without the court nothing changes: Chris's "serves don't move sideways"
   rule doesn't hold in the picture (a near server beside the camera sweeps
   across it; 10 of 24 checked real serves moved more sideways than up/down),
   and the size-based depth direction misread 2 of 24 real serves.
   - Also seen in the synthetic test: a toss within 2 s of a point ending
     joins the rally as a "dig" unless the floor contact was seen.
8. **User-simulation agent** (Chris's plan): an agent that watches full
   games with the tracers as a user and scores its happiness, aiming for a
   90% effective rate.
9. Ideas:
   - landing spots on a court map (would need the court back, with a
     reliable camera fit).
