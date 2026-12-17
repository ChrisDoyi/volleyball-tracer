# Point review

Run `python point_review.py sheets` with VB_TESTDATA pointing at data and
VBRES set to 1280. Each tile shows the still at the start of two seconds of
observed points. Run `python point_report.py` for the proposed resolutions.

Rows include possible rallies. Null server means the exchange itself is
unclear. Missing counts non-null serves with no start in serve_truth.json
within 2.5 seconds, including both endpoints. The same window resolves
each previously undecided start independently. Two starts can match one
serve, as at 155.4 and 157.2667 in clip 15. False here means unmatched,
including when evidence is inconclusive.

Times are seconds within the clip. Serve timestamps from the earlier
review can differ from contact. Other starts use the preceding still or
visible launch path. Ends are approximate. Confidence describes the server.
Winners are mechanically shifted from the next server, even across edits,
and are null on the final row. The abrupt cuts in clip 5 and the low
confidence in clip 18 warrant review before scoring.
