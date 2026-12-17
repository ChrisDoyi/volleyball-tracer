// Usage: node score_card.cjs < observations.json  (called by score_card.py)
// Feeds each clip's score events to extension/score.js in the order the
// helper sent them, the way content.js does, and prints what the score did.
const path = require("path");
const SCORE = require(path.join(__dirname, "..", "..", "..", "extension", "score.js"));

let input = "";
process.stdin.on("data", (d) => (input += d));
process.stdin.on("end", () => {
  const clips = JSON.parse(input);
  const out = {};
  for (const [clip, { events, end }] of Object.entries(clips)) {
    const observations = [];
    for (const e of events) SCORE.add(observations, e);
    const score = SCORE.at(end, observations, []);
    out[clip] = { near: score.near, far: score.far, unsure: score.unsure, history: score.history };
  }
  process.stdout.write(JSON.stringify(out));
});
