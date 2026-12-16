// Relays between the page overlay and the companion app's WebSocket.
// The socket lives here (not in the page) so it works for localhost and for a
// PC on the home network without mixed-content or local-network blocks.

// Just reloaded for an update? Refresh the tab that asked for it.
chrome.storage.local.get("reloadTab", ({ reloadTab }) => {
  if (reloadTab == null) return;
  chrome.storage.local.remove("reloadTab");
  chrome.tabs.reload(reloadTab).catch(() => {});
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
