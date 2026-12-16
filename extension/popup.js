const fields = ["enabled", "lineWidth", "fadeSec", "showLegend", "showStats", "showDebug", "server"];

chrome.storage.sync.get(VBT_DEFAULTS, (s) => {
  for (const f of fields) {
    const el = document.getElementById(f);
    if (el.type === "checkbox") el.checked = !!s[f];
    else el.value = s[f];
    el.addEventListener("change", () => {
      let v = el.type === "checkbox" ? el.checked : el.value;
      if (el.type === "number") v = parseFloat(v) || VBT_DEFAULTS[f];
      if (f === "server") v = v.trim() || VBT_DEFAULTS.server;
      chrome.storage.sync.set({ [f]: v });
    });
  }
});
