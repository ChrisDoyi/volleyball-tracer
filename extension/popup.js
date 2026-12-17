const fields = ["enabled", "lineWidth", "trailSec", "fadeSec", "showLegend", "showStats", "showHeight", "showCard", "showScore", "skipDead", "showDebug", "labelTouches", "server"];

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

document.getElementById("exportLabels").addEventListener("click", async () => {
  const status = document.getElementById("labelStatus");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const reply = tab && await chrome.tabs.sendMessage(tab.id, { type: "label_video" });
    if (!reply?.videoId) {
      status.textContent = "Open the video you labelled.";
      return;
    }
    const key = "labels:" + reply.videoId;
    const saved = (await chrome.storage.local.get(key))[key];
    if (!saved?.marks.length) {
      status.textContent = "This video has no marks.";
      return;
    }
    const blob = new Blob([JSON.stringify(saved, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `volleyball-labels-${reply.videoId.replace(/[^\w-]/g, "_")}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = "Labels exported.";
  } catch (_) {
    status.textContent = "Could not export labels from this tab.";
  }
});
