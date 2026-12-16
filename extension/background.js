// Relays between the page overlay and the companion app's WebSocket.
// The socket lives here (not in the page) so it works for localhost and for a
// PC on the home network without mixed-content or local-network blocks.

// Just reloaded for an update? Refresh the tab that asked for it.
chrome.storage.local.get("reloadTab", ({ reloadTab }) => {
  if (reloadTab == null) return;
  chrome.storage.local.remove("reloadTab");
  chrome.tabs.reload(reloadTab).catch(() => {});
});

// Queue edits so that presses in quick succession, even across tabs, keep every mark.
let labelEdits = Promise.resolve();
chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (msg?.type !== "edit_labels" || !sender.tab) return;
  const { videoId, t, kind } = msg;
  if (typeof videoId !== "string" || !videoId || !Number.isFinite(t) || t < 0 ||
      !["touch", "point_over", "undo"].includes(kind)) return;
  labelEdits = labelEdits.then(async () => {
    const key = "labels:" + videoId;
    const saved = await chrome.storage.local.get(key);
    const record = saved[key] || { video_id: videoId, marks: [] };
    const marks = record.marks;
    if (kind === "undo") {
      if (!marks.length || Math.abs(t - marks[marks.length - 1].t) > 3) {
        respond({ message: "No recent mark to undo" });
        return;
      }
      marks.pop();
    } else {
      marks.push({ t, kind });
    }
    await chrome.storage.local.set({ [key]: record });
    const touches = marks.filter((mark) => mark.kind === "touch").length;
    const message = kind === "touch" ? `Touch ${touches} ✓`
      : kind === "point_over" ? "Point over ✓" : "Last mark removed";
    respond({ message });
  }).catch(() => respond({ message: "Could not save the mark" }));
  return true;
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "vbtracer") return;
  let ws = null;
  let closedByPage = false;

  const send = (msg) => {
    try {
      port.postMessage(msg);
    } catch (_) {
      /* page went away */
    }
  };

  function open(url) {
    if (ws) {
      try {
        ws.close();
      } catch (_) {}
    }
    try {
      ws = new WebSocket(url);
    } catch (e) {
      send({ type: "status", state: "error", detail: String(e) });
      return;
    }
    ws.onopen = () => send({ type: "status", state: "connected" });
    ws.onmessage = (e) => {
      try {
        send(JSON.parse(e.data));
      } catch (_) {}
    };
    ws.onclose = () => {
      if (!closedByPage) send({ type: "status", state: "disconnected" });
    };
    ws.onerror = () => {};
  }

  port.onMessage.addListener((msg) => {
    if (msg.type === "reload_extension") {
      // Newer files on disk (the helper installed an update): reload, then
      // refresh the tab that asked so it runs the new version.
      const tab = port.sender && port.sender.tab ? port.sender.tab.id : null;
      chrome.storage.local.set({ reloadTab: tab }, () => chrome.runtime.reload());
      return;
    }
    if (msg.type === "connect") {
      open(msg.server);
    } else if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(msg));
    }
  });

  port.onDisconnect.addListener(() => {
    closedByPage = true;
    if (ws) ws.close();
  });
});
