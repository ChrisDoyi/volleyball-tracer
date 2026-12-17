# How to use Volleyball Tracer

## Get started

Unzip Volleyball Tracer and make sure Python 3.10 or newer is installed.
Start the helper for your computer and leave its window open while you watch.
The first start sets up the volleyball AI model and can take a few minutes.

- **Mac.** Open Terminal, type `cd ` with a space, and drag the `companion`
  folder into Terminal. Press Enter, then run `bash start_helper_mac.sh`.
- **Windows.** Open the `companion` folder and double-click
  `start_helper_windows.bat`.

In Chrome, open `chrome://extensions`, turn on **Developer mode**, and use
**Load unpacked** to select the unzipped `extension` folder. Open a volleyball
video on YouTube and press play. The version badge is at the top left of the
video. Look for **Tracing** at the top right, without a **basic detector**
warning, when using the AI model.

**To update**, leave the new zip in Downloads and restart the helper from
the same folder. On Mac, press **Ctrl+C** in the helper's Terminal, then rerun
`bash start_helper_mac.sh`. On Windows, close the helper window and
double-click `start_helper_windows.bat` again. Check the version badge after
Chrome reloads the extension and the video.

## Mark the net and watch

Let the video play for a few seconds. When the extension asks whether the
dashed blue line is on top of the net, click **Yes** if it lines up. Click
**No** to see other lines when available. Pick the right line or click
**None of them, I'll mark it** and click both ends of the net's top tape.
Use **Set net** to mark it by hand at any time or **Auto net** to try again.

The coloured lines follow the ball after a touch. **Yellow** is a serve,
**lavender** is a set, and **green** is any other touch. Click a colour in
the side-panel legend to hide or show those tracers.

## Keep score

The score counts automatically. When a team serves, it usually gets the
previous point. The score shows **?** when it's unsure. In the match-clip
test, it got roughly three points in four right on its own. Check the rest
against the game score and answer prompts or fix the totals as needed.

- While the video plays, press **`,`** to add a point to the team nearest the
  camera or **`.`** to add one to the team farthest away.
- Use **Near +**, **Near −**, **Far +**, and **Far −** to adjust by one. To
  replace both totals, enter them and click **Set score**.
- Click **Score is right** when the displayed totals are correct and you
  want to clear **?**. Use **Swap sides** when the teams change ends.

## Replay and save rallies

| Key | What it does |
| --- | --- |
| **G** | Toggles **Rallies only** to skip the time between points. |
| **R** | Replays the last rally at half speed. |
| **`[`** / **`]`** | Goes to the previous or next rally. |
| **T** / **H** | Toggles the tracers or the side panel, respectively. |

A rally card shows a short summary after the point. Click a rally in the side
panel to watch it again. To save one, click **⇩ clip**, adjust the start and
end, then click **▶ Preview**. Choose **Save with tracers** or **Save raw**.
Let the clip finish playing while it records. Find the saved video in Downloads.

## If something stops working

- **No tracers.** Restart the helper, refresh YouTube, and check for
  **Tracing**. Press **T** if the lines were hidden. If the pill says
  **Tracer off**, enable **Tracers on** in the Chrome extension popup.
- **Basic detector.** Restart the helper with the normal start script to
  use the AI model. If the warning stays, check the helper window for errors.
- **Extension is out of date.** Open `chrome://extensions`, click the reload
  icon on **Volleyball Tracer**, and refresh YouTube. If the badge stays
  old, load the `extension` folder from the updated copy.
