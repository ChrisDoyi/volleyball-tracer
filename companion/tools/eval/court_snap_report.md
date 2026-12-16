# Court corner snapping

Corner order is far left, far right, centre right, centre left. All pixel
distances refer to the source image. The browser previews original clicks as
hollow circles and moved corners as filled dots. **Use original clicks**
restores the manual calibration before saving.

## Saved stills

```sh
python companion/tools/eval/court_snap_replay.py stills /path/to/testdata/data
```

| Clip and still | Corner moves (px) | Before → after line fit |
|---|---|---|
| [clip 1 at 28 s][clip1] | 0, 0, 0, 0 | Unchanged. The candidate on the broadcast boundary pulled the projected near baseline sideways, so the safeguard kept all original clicks. |
| [clip 5 at 62 s][clip5] | 0, 0, 0, 0 | Unchanged. The painted intersections did not stand apart clearly from glare and players. |
| [clip 14 at 140 s][clip14] | 0, 0, 0, 0 | Unchanged with overlapping basketball, badminton and volleyball markings. The still provides no verified improvement. |

These stills show the fallback behavior in clutter. They do not establish that
snapping improves calibration in real gyms.

## Synthetic video

```sh
cd companion/tools/eval
python make_court_video.py court.webm truth.json
python court_snap_replay.py synthetic court.webm truth.json snap
python speed_replay.py 2 snap-before.json court.webm
python speed_replay.py 2 snap-after.json court.webm
```

Clicks were offset from known corners by about 6–8 px. Snap moves were
6.99, 6.42, 7.07 and 5.00 px. Corner errors went from 7.21, 6.40, 7.81
and 6.40 px to 0.82, 0.66, 1.00 and 1.51 px. Mean projection error at
the independent near-half line endpoints fell from 27.35 to 2.58 px.

Matched speed events were 20/22 both times, with zero unmatched speed events.
The table shows absolute error in arc-fit speed against the off-hand truth.

| Touch | N | Median before → after | Worst before → after |
|---|---:|---:|---:|
| Serve | 2 | 10.74% → 5.30% | 12.56% → 7.11% |
| Set | 6 | 1.38% → 1.38% | 2.62% → 2.62% |
| Attack | 4 | 7.19% → 3.51% | 10.84% → 5.20% |

The Chrome test sent perturbed clicks from the paused synthetic video,
checked the preview before saving, and exercised the original-click option.
Its mean corner error fell from 6.96 to 0.87 px.

[clip1]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_028.0.jpg
[clip5]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_062.0.jpg
[clip14]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip14/frames/t_140.0.jpg
