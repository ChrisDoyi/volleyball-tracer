// Shared palette (same as companion/vbtracer/render.py).
const VBT_COLORS = {
  serve: "#FFD166",
  receive: "#06D6A0",
  dig: "#F78C6B",
  set: "#4CC9F0",
  attack: "#EF476F",
  block: "#B388FF",
  free: "#FFFFFF",
};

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
  hiddenTypes: [], // touch types whose tracers are hidden (click them in the legend)
};
