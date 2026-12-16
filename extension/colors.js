// Shared palette (same as companion/vbtracer/render.py).
// Serve and set stand out (lavender: this started as a setting tool); every
// other touch shares one colour, so a pass or dig read as the wrong touch
// type doesn't paint the rally in misleading colours.
const VBT_OTHER = "#06D6A0";
const VBT_COLORS = {
  serve: "#FFD166",
  set: "#C8A2FF",
  receive: VBT_OTHER,
  dig: VBT_OTHER,
  attack: VBT_OTHER,
  block: VBT_OTHER,
  free: VBT_OTHER,
};
// Legend rows: each hides or shows its touch types together.
const VBT_GROUPS = [
  { name: "serve", types: ["serve"] },
  { name: "set", types: ["set"] },
  { name: "other touches", types: ["receive", "dig", "attack", "block", "free"] },
];

const VBT_DEFAULTS = {
  enabled: true,
  server: "ws://127.0.0.1:8765",
  lineWidth: 3,
  fadeSec: 1.0,
  trailSec: 0.8, // older parts of a line fade out over this long (0 = keep whole lines)
  showLegend: true,
  showStats: true,
  showSpeed: true, // ball speed after each touch and set height, on the video and in the side panel
  showCard: true, // summary card when a rally ends
  skipDead: false, // "Rallies only": skip the time between points
  avgOpen: false, // averages section of the side panel unfolded
  showDebug: false,
  labelTouches: false,
  showScore: true,
  hiddenTypes: [], // touch types whose tracers are hidden (click them in the legend)
  showTracers: true, // T: tracers on the video (tracking, stats and rallies only carry on)
  sideHidden: false, // H: side panel hidden
};
