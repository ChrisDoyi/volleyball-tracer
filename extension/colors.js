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
  showLegend: true,
  showStats: true,
  showDebug: false,
};
