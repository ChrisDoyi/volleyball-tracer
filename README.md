# Volleyball Tracer

Draws thin ball-path tracers over volleyball videos on YouTube while you watch,
coloured by touch type (serve yellow, set lavender, every other touch one
shared colour), fading after the next contact or net crossing. Shows air time
per touch, and ball speed once the court is marked.

It has two parts:

- **Chrome extension** (`extension/`): sits on top of the YouTube player, sends
  video frames to the helper app, and draws the tracers it gets back.
- **Helper app** (`companion/`): a small Python program that finds the ball in
  each frame, follows its path, spots touches and net crossings, and labels
  each touch. Nothing leaves your computer.

> Status: first prototype. Tracking and labels are tuned on synthetic test
> rallies; accuracy on real matches still needs testing and tuning.

## Setup

### 1. Helper app

You need Python 3.10 or newer ([python.org](https://www.python.org/downloads/)).

- **Windows PC:** install Python 3.12 from python.org (tick "Add python.exe to
  PATH"), then double-click `companion/start_helper_windows.bat` (if Windows
  warns about it, click More info, then Run anyway). It uses the volleyball AI
  model and sets up the GPU version of PyTorch on an NVIDIA card (a few GB, one
  time).
- **Mac:** open Terminal, type `cd ` (with a space), drag the `companion`
  folder into the window, press Enter, then run `bash start_helper_mac.sh`.
  It uses the volleyball AI model too (on Apple Silicon it runs on the Mac's
  GPU; the first start installs it, about 500 MB, a few minutes).

The first run installs what it needs. Leave the window open while watching.
It prints `Listening on ws://127.0.0.1:8765` when ready.

### 2. Chrome extension

1. Open `chrome://extensions` in Chrome.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and pick the `extension` folder.
4. Pin "Volleyball Tracer" from the puzzle-piece menu to get to its settings.

### 3. Watch

1. Open a match on YouTube. A small pill at the top right of the player should
   say **Tracing**. If it says "Helper app not running", start step 1.
2. The net is found automatically about five seconds after the video starts
   playing (the pill says "net (auto) ✓"). It looks at several frames at once,
   so players walking in front of the net don't throw it off, and it ignores
   long ceiling lights and balcony edges near the top of the picture. It then
   asks **"Is the dashed blue line on the top of the net?"**: click **Yes**, or
   **No**. After No it shows the next best lines it saw, numbered and in
   colour: click the right one (or press 1, 2, 3), or **None of them, I'll
   mark it** and click the two ends of the net. Gyms with balconies, several
   courts side by side, or a camera on the floor can fool it, so it's worth
   the one glance. You can always click **Set net** or **Auto net** later.
   Saved per video.
   **Remembered gyms:** every net you confirm, pick or mark is kept with a
   small fingerprint of the empty gym. A later video filmed from the same spot
   (a channel that always films from the same place, a club's fixed camera)
   gets that net straight away, moved with the camera if it sits a little
   differently, with no question ("Same gym as an earlier video: net set ✓").
   On the test clips it recognised the same camera spot 55 times out of 57
   (the two misses were a camera that pans) and never matched a different
   gym (19 gyms).
   **First guess:** which line is the net is decided by a small model trained
   on nets marked by hand in 19 gyms (pro, club, school, rec drop-ins; floor,
   chest-height and raised cameras). On gyms it wasn't trained on it puts the
   line at the right height about twice as often as before (24 of 57 frames,
   was 13), and pieces of the tape hidden behind players are joined up.
   Retrain with `python companion/tools/train_netrank.py <test-data>/data --loco`. The last 12 gyms are kept; the popup has **Forget remembered gyms**. The net lets the tracer count touches per side, spot
   blocks, and fade tracers when the ball crosses. With a camera behind the
   end line (the net runs across the picture) it tells the sides apart by the
   ball's size: a ball the size it would be at the net is at the net, bigger
   is the near side, smaller the far side. That needs the volleyball model
   (`--model volleyball`); the basic motion detector can't measure the ball,
   so labels then follow the usual rally order.
3. Play. Each line fades from its tail as it ages, and fades out fully after
   the next touch or net crossing. Tail length, fade time and line width are in
   the extension's settings.

### Training tools (panel at the top left of the video)

- **Legend:** serve, set and "other touches". Click one to hide or show its
  tracers, e.g. hide everything but sets to study setting.
- **Air time:** the last four touches with their air time. Averages per
  touch type (set tempo and height) are folded away under "Averages"; click it
  to open. Only types with at least three touches are listed.
- **Ball speed (mark the court once per gym):** click **Mark court** and
  click the four corners of the far half of the court (a small map shows which
  corner is next, with a magnifier under the pointer; arrow keys nudge the last
  click). The helper works out the camera and draws every court line back over
  the video; if they sit on the real lines, click **Yes, use it**. Each flight
  is then fitted in 3D (gravity and air drag) and its speed off the hand is
  shown as "62 km/h" where it started, in the panel, on the rally card and in
  the CSV. Only speeds the fit is sure of are shown. In a simulated end-line
  game the median error was 2.5% (worst 9.5%). The court is remembered with
  the gym's net for later videos from the same camera spot. With the court
  marked, sets and spikes are also recognised from their path, and a ball that
  hits the floor ends the point's touch count (the bounce and the player
  catching it don't count).
- **Set height:** once a set comes down, "2.1 m above net" appears over its
  highest point, and the panel lists each set's height, the average, and the
  highest set (click to watch). Measured from the ball's size;
  only given for balls that peak near the net, where it's reliable (sets,
  mostly). Within about 0.3 m in tests.
- **Rally card:** when a point ends, a small card sums it up: rally number,
  touches, length, the fastest touch and the highest set.
- **Rallies:** click one to jump back to it, or **⇩ clip** to save it as a
  video. A box shows where the clip starts and ends: 2.5 s before the serve
  (the toss and run-up) to ¾ s after the ball was last seen. Move either end
  with −1 s / −¼ / +¼ / +1 s (the video jumps there so you can see the frame),
  or pause where you want it and click **Here**. **▶ Preview** plays just the
  clip. Then **Save with tracers** or **Save raw** (the plain video, no
  overlay, every frame of the video, with the game's sound). It plays the
  clip once while recording, then an .mp4 lands in your Downloads (plays on a
  Mac, iPhone and Windows; older Chrome makes .webm). Opening the box replays
  that rally; the rally list stays as it was, and you can save older rallies
  too.
  **Replay last rally at ½ speed** rewinds to the start of the last rally and
  plays it in slow motion, then goes back to normal speed.
- **Rallies only** (button at the top, or the G key): skips the time between
  points. It plays at 8x while the helper only watches for a ball flying above
  the net, then backs up 2.5 s and plays the serve at normal speed (if no serve
  follows within 6 s, it was a ball tossed back and skipping carries on). It waits 2.5 s after a point
  seems over before speeding up, and if the ball turns up again within a few
  seconds (a high ball the tracker lost for a moment) the point carries on at
  normal speed with no jump back.
- **Keys** (on the video page): **]** next rally (if it hasn't been seen yet,
  it fast-forwards at double speed until the next serve, then backs up to it),
  **[** previous rally (or back to the start of this one), **R** replay the last rally slowly, **G** rallies
  only on/off, **T** tracers on/off, **H** side panel on/off. Tracking, stats
  and rallies only carry on whatever is hidden. YouTube's own keys still work.
- **Save all touches (CSV):** every touch with its time, rally, air time,
  speed and set height, for a spreadsheet.

### Keep score

The score panel starts at 0–0. Each confirmed serve awards the preceding
point to the side that serves. The panel shows question marks while a
point is awaiting the next serve or when the tracker cannot follow the
score reliably. Use **Set score** to enter the current totals, the **+** and
**−** buttons to adjust a total, or **Swap sides** after the teams change
ends. Manual changes are saved at the current video time. Turn off
**Show score** in the popup to hide the panel and rally-card score.

### Label touches by hand

Open the Volleyball Tracer popup and turn on **Label touches**. With the
video focused, press **X** for each contact and **Z** when the point ends.
**Backspace** undoes the last mark if the playhead is within three seconds of
it. The side panel counts the marks for the current video. The helper can
stay off while you label.

From the same video, open the popup and click **Export labels** to download
the JSON. To compare against saved detections, label complete points in the
clip's stretch from `NOTES.md`. The scorer estimates your reaction lag from
nearby tracker touches and matches within 0.20 seconds after correction.
Each rally starts half a second before its first corrected touch and ends
at its point-over mark. Flights in the gaps are reported separately. The
scorer leaves the lead-in before the first labelled rally and the unfinished
tail out of the score.

```sh
VBRES=1280 VB_TESTDATA=/path/to/testdata/data \
  python companion/tools/eval/score_touches.py /path/to/labels.json clip14
```

### Updating

Download the new zip and leave it in Downloads. On the Mac, press Ctrl+C in
the helper's Terminal window, then the up arrow and Enter to run the start
command again. On Windows, close the helper window and double-click
`start_helper_windows.bat` again. It checks the newest
`%USERPROFILE%\Downloads\volleyball-tracer-prototype*.zip` and installs it
if the project has no `.updated` marker or the zip is newer. It keeps
`companion\.venv` and `companion\models`. Only download updates you trust.
Run `companion\start_helper_windows.bat --dry-run` from the project folder
to check the selection without unpacking the zip or starting the helper.
The tracer in Chrome notices the new version and reloads itself, along with the
YouTube tab. (Updates before this one still need the extension's reload button
in chrome://extensions once.)

### Using the PC from the Mac

Run the helper on the PC with `start_helper_windows.bat --lan`, find the PC's
local IP address, and in the extension settings on the Mac set Helper app to
`ws://<PC address>:8765`.

### Better ball detection (AI model)

Both start scripts use the volleyball AI model unless told otherwise. The
basic detector (small moving blobs, no download) misses the ball in most real
games; to use it anyway:

```
bash start_helper_mac.sh --detector motion        # Mac
start_helper_windows.bat --detector motion        # Windows
```

The first run installs the AI add-on (a few minutes) and downloads a 6 MB
volleyball model from the open-source VolleyVision project
(github.com/Shaamallow/VolleyVision; no license stated, so personal use only).
The download is pinned to one version and checked by hash.

On an NVIDIA graphics card the helper hands the AI each frame at the video's
own size (up to 1280 px wide). A far-away ball is only a dozen pixels across,
and shrinking 720p frames to 960 px halved how often the AI was sure it saw the
ball in phone footage, at no speed gain on an RTX 3080. Other computers use
960 px; set it with `--capture-width 1280` (or lower on a slow machine).

## How it works

1. **Ball detection.** Default: a motion detector that finds small, roundish
   moving blobs (works for fixed cameras, no AI model needed). Optional: a YOLO
   model (`--model path/to/model.pt`, needs `pip install ultralytics`); a model
   trained on volleyballs is the next big accuracy step.
2. **Tracking.** Keeps the candidate that fits a smooth flight path, fills
   small gaps, and ignores false detections (heads, shoes) that don't move like
   a ball.
3. **Touches.** A touch is when the ball suddenly leaves its fitted flight
   path and starts a new smooth path. Net crossings come from the net line.
4. **Labels.** Rally order: first flight is the serve; after a crossing,
   touches 1/2/3 on a side are receive or dig / set / attack. A touch right
   after a crossing near the net is a block; a set that goes over is an attack
   (dump), a first touch that goes over is a free ball. Without a net line the
   usual order (serve, receive, set, attack, dig, ...) is assumed.
5. **Gravity checks.** A ball in the air always falls with gravity, which
   the tracker uses to tell play from everything else:
   - a ball that flies out of the top of the picture and comes back down
     continues the same flight (drawn as a new piece, with no line across
     the gap and no extra touch);
   - a ball that stops falling (rolling, held, carried) ends the point;
   - a ball picked up again mid-point is only drawn once it falls like a
     ball in the air, so a ball carried past the camera never shows;
   - if the ball was hidden and comes back on its own path, that's not a
     touch, even when the prediction across the gap was a bit off.
6. **Point over.** Camera behind the end line: when the ball stays low in
   the picture (below the net tape) for a second without rising much
   (bouncing on the floor, rolling, being dribbled by the server), the point
   is over and those bounces are taken back off the screen and the stats.
   Spots where the detector keeps "seeing" a ball (a logo, a light, a spare
   ball) are learned over a few seconds and ignored, and anything parked dead
   still (a ball held on the far side, a ball cart) is ignored within a third
   of a second.
7. **Missed serve.** If the serve wasn't seen, a rally is still picked up
   once several flights in a row are joined by touches and mostly up in the
   air (players knocking a ball about low down between points don't count).

## Testing without the browser

Draw tracers onto a video file and print touches and air times:

```
cd companion
python -m vbtracer.process_video match.mp4 out.mp4 --net 0.5,0.3,0.5,0.9
```

`--net` is the net line as fractions of the frame (x1,y1,x2,y2).

Run the tests (synthetic rallies, no footage needed):

```
cd companion
pip install pytest
python -m pytest tests
python tools/synthetic.py synthetic.mp4   # makes a test video
```

## Roadmap

- [x] Extension overlay + helper app, live tracers on YouTube
- [x] Touch detection, net crossing, rule-based touch colours, air time
- [x] ~~Pre-analyze mode~~ (removed in 0.12: it couldn't scan much faster than the video plays)
- [x] Automatic net detection (net tapes and antennas; centre line for side views)
- [x] Net crossings and blocks for end-line cameras (from the ball's size)
- [x] Tune on real indoor fixed-camera matches (9 gyms: pro, club, high school,
      rec; Mikasa, Molten, white balls; raised, corner and floor cameras)
- [x] Remembered gyms (a confirmed net is reused for the same camera spot) and
      "is it one of these?" when the automatic net is wrong
- [ ] Net finder for floor-level cameras and multi-court halls (ask-to-confirm for now)
- [ ] Volleyball-trained ball model (TrackNetV3 or YOLO) on the RTX 3080
- [x] Ball speed after each touch, from a 3D fit through the marked court
- [x] Set height above the net, rally summary card, rallies-only playback,
      keyboard shortcuts, rally clips with tracers (ideas from Balltime/Hudl,
      SwingVision and Toptracer)
- [x] Court calibration (click 4 corners) for exact speeds
- [ ] Landing spots on a court map (the 3D fit already knows them)
- [ ] One-click installer; Chrome Web Store
