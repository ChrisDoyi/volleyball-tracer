# Point review at 1280 pixels

Run `python point_review.py sheets` with VB_TESTDATA pointing at the data
directory and VBRES set to 1280. Each tile covers two seconds, with measured
points over the still at the beginning of the interval.

This is a draft annotation set. Rows include possible rallies, including
play already underway at the start of the clip. A null time means the
boundary was outside the clip or could not be identified. Times are in
clip seconds. Decimal serve times usually identify the tracker's first
sighting, which can differ from hand contact. Whole seconds are estimates.
End times estimate the transition to dead ball from the path and player
positions. Do not use these as frame-level labels.

The next reviewed serve supplies the previous winner where continuity
appears clear. The score also supplies evidence in clip 1. Clip 5 has
abrupt edits, including a huddle at 44 s and play at 46 s. Its next visible
server need not be the winner of the previous visible exchange.

Unmatched means no observed serve start within one second of an estimated
start. Guessed missed-serve events do not count. A partial rally with no
visible start is excluded from that column. An unmatched candidate is
not necessarily a tracker miss. Clip 18 has no confirmed serve in the
prior review and its candidate rows especially need a second look.
