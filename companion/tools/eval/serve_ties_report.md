# Serve-side ties on the 19 saved clips

The 0.12.9 replay produced ten ties. Seven were visually false starts and three were unresolved. The review did not establish a true serve side for any tie. Start and receive disagreed in seven cases without a whole-flight reading. In the other three, the whole-flight and receive readings disagreed without a start reading.

I tried using whole-flight size ratios below 0.90 or above 1.12, preserving any existing whole-flight calls. This adds a majority to two of the ten ties. One is a false start and one is unresolved. I also tested receive picture height as a separate tie-breaker. A receive at least 0.12 frame heights below the local tape suggests a far serve into the near court. A receive within 0.04 frame heights of the tape suggests a near serve into the far court. This gives four calls, three on false starts and one on an unresolved start. These are exploratory cutoffs on the same sample.

| Clip | Time | Reviewed | Start | Whole | Receive | Relaxed size verdict | Height reading |
|---|---:|---|---|---|---|---|---|
| clip2 | 82.867 | unresolved | far | — | near | far | — |
| clip2 | 140.050 | false | — | far | near | — | far |
| clip3 | 104.267 | unresolved | near | — | far | — | — |
| clip9 | 108.500 | false | — | far | near | — | far |
| clip9 | 138.700 | false | near | — | far | near | — |
| clip11 | 10.633 | false | near | — | far | — | — |
| clip13 | 134.467 | false | far | — | near | — | — |
| clip16 | 20.370 | false | far | — | near | — | — |
| clip16 | 107.841 | unresolved | — | far | near | — | near |
| clip19 | 158.625 | false | far | — | near | — | far |

There were ten ties before the change and ten after the audit because neither experimental rule was used in the tracker. The size experiment alone would leave eight ties and the height experiment alone would leave six. Neither added a verified correct serve-side call.

From this directory, generate `/tmp/serve-review.json` using `serve_review.py` and `serve_truth.json` from the serve-review PR. Then run `python serve_ties.py /tmp/serve-review.json serve_truth.json`.
