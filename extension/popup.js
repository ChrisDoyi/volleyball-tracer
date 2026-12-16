const fields = ["enabled", "lineWidth", "trailSec", "fadeSec", "showLegend", "showStats", "showSpeed", "showCard", "skipDead", "showDebug", "server"];

chrome.storage.sync.get(VBT_DEFAULTS, (s) => {
  for (const f of fields) {
    const el = document.getElementById(f);
    if (el.type === "checkbox") el.checked = !!s[f];
    else el.value = s[f];
    el.addEventListener("change", () => {
      let v = el.type === "checkbox" ? el.checked : el.value;
      if (el.type === "number") v = Number.isFinite(parseFloat(v)) ? parseFloat(v) : VBT_DEFAULTS[f];
      if (f === "server") v = v.trim() || VBT_DEFAULTS.server;
      chrome.storage.sync.set({ [f]: v });
    });
  }
});

document.getElementById("forget").addEventListener("click", () => {
  chrome.storage.local.get(null, (all) => {
    const keys = Object.keys(all).filter((k) => k.startsWith("cache:"));
    chrome.storage.local.remove(keys, () => {
      document.getElementById("forget").textContent = `Forgot ${keys.length} video${keys.length === 1 ? "" : "s"}`;
    });
  });
});

const gymsBtn = document.getElementById("forgetGyms");
chrome.storage.local.get("netmem", (o) => {
  const n = Array.isArray(o.netmem) ? o.netmem.length : 0;
  gymsBtn.textContent = `Forget remembered gyms (${n})`;
});
gymsBtn.addEventListener("click", () => {
  chrome.storage.local.set({ netmem: [] }, () => {
    gymsBtn.textContent = "Forgot remembered gyms";
  });
});
