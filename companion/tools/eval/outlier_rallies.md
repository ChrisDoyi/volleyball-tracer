# Why clip 1 and clip 5 show so many touches

Replay from the repository root with the saved 1280 px detections.

```sh
VBRES=1280 VB_TESTDATA=/path/to/testdata/data \
  python companion/tools/eval/rally_flights.py clip1 clip5
```

Times below are seconds into each clip. Counts are retained flights and replay
rally groups. The stills are spaced two seconds apart, so individual contacts
and exact point boundaries need hand labels.

| Clip | Retained flights | Tracker rallies | Flight counts in tracker order | Short or sparse |
|---|---:|---:|---|---:|
| clip1 | 126 | 9 | 18, 13, 13, 26, 13, 8, 7, 8, 20 | 51 |
| clip5 | 154 | 12 | 18, 41, 4, 5, 8, 12, 19, 2, 9, 5, 5, 26 | 43 |

Short or sparse means under 0.25 s or at most seven non-predicted sightings,
as defined in [the touch-candidate audit](touch_candidates.md). These
counts indicate where to look for bad splits.

## Clip 1

Long points explain a substantial share of the high average. The broadcast
score goes from 0–0 at [4 s][clip1-4] to 3–6 at [176 s][clip1-176], consistent
with nine completed points. That makes several merged points a poor overall
explanation. For example, the 26-flight group starts at 55.30 s and ends its
last flight at 76.10 s. The score stays 1–2 in the [58 s][clip1-58],
[64 s][clip1-64] and [70 s][clip1-70] stills, and players are still defending
and attacking. The 20-flight last group shows a similar long exchange at
[164 s][clip1-164] and [168 s][clip1-168].

The replay also includes suspect splits and probable dead-ball tails.

- At 44.70 s, a 0.17 s flight with six sightings gives way to another flight
  at 44.87 s with a 3.9° change in local direction. It is worth labelling this
  boundary before treating it as a contact.
- At 28.50 and 28.87 s, the tracker starts two low flights just before
  `rally_end` at 30.43 s. The [28 s][clip1-28] still shows active play, while
  the [30 s][clip1-30] still shows upright players and a ball low beside a
  player. This brackets a likely dead-ball tail without establishing the
  exact end.
- The final flight starts at 171.93 s and ends around 172.33 s. At
  [172 s][clip1-172], players are gathering and the ball is low on court.
  The tracker emits `rally_end` at 173.77 s. This is another good point to
  label to distinguish the last contact from a bounce or pickup.

## Clip 5

One 41-flight tracker group accounts for over a quarter of the clip's count.
It runs from 27.17 to 61.08 s and spans a visible point break. Players contest
the ball at the net at [42 s][clip5-42], the blue team gathers with play
stopped at [44 s][clip5-44], and players are back in passing and attacking
positions with a ball over the net at [46 s][clip5-46].

The tracker loses the flight that starts at 42.63 s around 42.90 s and
takes up another flight at 44.55 s, an observed gap of about 1.65 s. That is
inside the tracker's two-second lost-ball grace period. Both flights remain
in the same rally and there is no rally-end event around the huddle.
The eventual rally-end event is at 63.10 s. The stills cannot establish
whether the first flight after the gap came from the next serve or from
someone putting a dead ball back into circulation.

Some of clip 5's other high counts reflect sustained play. Its last group
has 26 flights from 151.28 to 178.17 s, with examples of a dig at
[156 s][clip5-156], a net contest at [164 s][clip5-164] and an attack at
[178 s][clip5-178]. It also has a short split at 162.37 s that leads into
a flight at 162.52 s with a 3.6° change in local direction. The second
group alone has eight flights that are both under 0.25 s and have at most
seven sightings. These are candidates for jitter or very quick contacts.

The inspected examples show no confirmed switch to a second ball. The
huddle is enough to establish one missed point boundary in clip 5. The
stills do not give a dependable floor-contact time or a rule to separate
all short dead-ball gaps from live saves. Keep the tracker behavior in
place until these intervals have human labels, especially 42–46 s in clip 5
and 28–31 s in clip 1.

[clip1-4]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_004.0.jpg
[clip1-28]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_028.0.jpg
[clip1-30]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_030.0.jpg
[clip1-58]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_058.0.jpg
[clip1-64]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_064.0.jpg
[clip1-70]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_070.0.jpg
[clip1-164]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_164.0.jpg
[clip1-168]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_168.0.jpg
[clip1-172]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_172.0.jpg
[clip1-176]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip1/frames/t_176.0.jpg
[clip5-42]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_042.0.jpg
[clip5-44]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_044.0.jpg
[clip5-46]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_046.0.jpg
[clip5-156]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_156.0.jpg
[clip5-164]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_164.0.jpg
[clip5-178]: https://github.com/ChrisDoyi/volleyball-tracer/blob/test-data/data/clip5/frames/t_178.0.jpg
