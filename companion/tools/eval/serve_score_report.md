# Automatic score evaluation

Replay the saved detections from the repository root.

```sh
VBRES=1280 VB_TESTDATA=/path/to/testdata/data python companion/tools/eval/score_replay.py \
  clip{1..19} --truth companion/tools/eval/serve_stills.json
```

I inspected three stills per clip selected close to a detected serve, and
checked additional stills where those did not show a clear service setup.
The JSON records only the sides I could identify from a visible server or
a clear serving and receiving formation. Stills are two seconds apart and
cannot establish every contact or point boundary. The table keeps clear
but unverified estimates separate from checked estimates. For clips 15 and
18 the reviewed stills did not establish a serve side with enough confidence.

| Clip | Serves found | Right | Wrong | Side unknown | Clear side unverified | Visually supported missed boundaries |
|---|---:|---:|---:|---:|---:|---:|
| clip1 | 5 | 2 | 0 | 2 | 1 | unverified |
| clip2 | 8 | 1 | 0 | 1 | 6 | unverified |
| clip3 | 10 | 1 | 0 | 3 | 6 | unverified |
| clip4 | 8 | 1 | 0 | 1 | 6 | unverified |
| clip5 | 9 | 1 | 0 | 3 | 5 | 1 |
| clip6 | 7 | 1 | 0 | 4 | 2 | unverified |
| clip7 | 7 | 1 | 0 | 2 | 4 | unverified |
| clip8 | 8 | 2 | 0 | 3 | 3 | unverified |
| clip9 | 8 | 1 | 0 | 4 | 3 | unverified |
| clip10 | 8 | 1 | 0 | 2 | 5 | unverified |
| clip11 | 5 | 1 | 0 | 2 | 2 | unverified |
| clip12 | 12 | 1 | 0 | 7 | 4 | unverified |
| clip13 | 6 | 1 | 0 | 3 | 2 | unverified |
| clip14 | 6 | 1 | 0 | 0 | 5 | unverified |
| clip15 | 13 | 0 | 0 | 6 | 7 | unverified |
| clip16 | 8 | 2 | 0 | 2 | 4 | unverified |
| clip17 | 8 | 1 | 0 | 5 | 2 | unverified |
| clip18 | 7 | 0 | 0 | 6 | 1 | unverified |
| clip19 | 10 | 1 | 0 | 4 | 5 | unverified |

Of 153 confirmed serve starts, 60 had no reliable depth side and 73 clear
estimates could not be checked on the stills. Twenty clear estimates agreed
with the stills and none of the checked clear estimates disagreed. Four
additional reviewed starts had an unknown tracker side. This is a spot
check, so zero observed disagreements does not establish a match-wide error rate.

## Score check and missed points

- **Clip 1.** The broadcast score is 0–0 near the start and 3–6 at 176 s.
  The replay confirmed five serve starts and explicitly recovered three
  rally groups whose serves were missed. There is also a rally already in
  play at the first tracker pickup. A numeric automatic score would be
  unreliable here. The panel displays question marks rather than a final
  total. The last completed point is also only assignable after a new
  serve is confirmed.
- **Clip 5.** The 44 s still shows a break inside the 41-flight group and
  the replay emits a score-gap warning at 42.90 s. It keeps the score
  uncertain through later serves. See [the outlier audit](outlier_rallies.md).
- The stills leave additional missed or double-counted points unverified.
  No clip-wide point totals were inferred from unreadable or absent
  scoreboards. The score is provisional until the next serve awards the
  point, and stays hidden after a gap or unknown serving side until the
  viewer sets it.

The tracker uses early, size-based depth, a margin from the net plane and
motion toward the net. “Clear depth” describes the fit, not an externally
calibrated probability. Spot checks support the conservative display but
cannot establish whether every permitted award is correct.
