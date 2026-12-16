// Volleyball Tracer overlay: grabs frames from the page's video, sends them to
// the companion app, and draws the returned ball path on top of the video.
(() => {
  "use strict";

  let settings = { ...VBT_DEFAULTS };
  let video = null;
  let container = null;
  let canvas = null;
  let ctx = null;
  let hud = null;
  let side = null;
  let statusEl = null;

  let port = null;
  let connected = false;
  let captureWidth = 640;
  let inflight = 0;
  let seq = 0;
  let lastSendAt = 0;
  let protectedVideo = false;
  let lastMs = null;

  const segments = new Map(); // id -> {label, pts: [{t,x,y}], end}
  const flights = []; // recent {label, air}
  let net = null; // [[x1,y1],[x2,y2]] normalized
  let picking = null; // points while choosing the net
  let showNetUntil = 0;

  const grab = document.createElement("canvas");
  const grabCtx = grab.getContext("2d", { willReadFrequently: false });

  // ---------------------------------------------------------------- settings
  chrome.storage.sync.get(VBT_DEFAULTS, (s) => {
    settings = { ...VBT_DEFAULTS, ...s };
    boot();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "sync") return;
    const oldServer = settings.server;
    for (const [k, v] of Object.entries(changes)) settings[k] = v.newValue;
    if (settings.server !== oldServer) reconnect();
    if (!settings.enabled) clearAll();
    renderSide();
  });

  // ------------------------------------------------------------- connection
  function connectPort() {
    try {
      port = chrome.runtime.connect({ name: "vbtracer" });
    } catch (_) {
      return; // extension reloaded; page needs a refresh
    }
    port.onMessage.addListener(onMessage);
    port.onDisconnect.addListener(() => {
      port = null;
      connected = false;
      inflight = 0;
      setStatus();
      setTimeout(connectPort, 1000);
    });
    port.postMessage({ type: "connect", server: settings.server });
  }

  function reconnect() {
    connected = false;
    inflight = 0;
    if (port) port.postMessage({ type: "connect", server: settings.server });
  }

  function send(msg) {
    if (port) {
      try {
        port.postMessage(msg);
      } catch (_) {}
    }
  }

  function onMessage(msg) {
    if (msg.type === "status") {
      const was = connected;
      connected = msg.state === "connected";
      inflight = 0;
      if (connected && !was) {
        sendConfig();
        send({ type: "reset" });
      }
      if (!connected) setTimeout(reconnect, 3000);
      setStatus();
    } else if (msg.type === "hello") {
      captureWidth = msg.capture_width || 640;
    } else if (msg.type === "result") {
      inflight = Math.max(0, inflight - 1);
      lastMs = msg.ms;
      applyEvents(msg.events || []);
      setStatus();
    }
  }

  function sendConfig() {
    if (!video) return;
    const aspect = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    send({ type: "config", aspect, net });
  }

  // ---------------------------------------------------------------- events
  function applyEvents(events) {
    for (const ev of events) {
      switch (ev.type) {
        case "reset":
          segments.clear();
          break;
        case "segment_start":
          segments.set(ev.seg, { label: ev.label, pts: [], end: null });
          break;
        case "point": {
          const s = segments.get(ev.seg);
          if (s) s.pts.push({ t: ev.t, x: ev.x, y: ev.y });
          break;
        }
        case "segment_end": {
          const s = segments.get(ev.seg);
          if (s) s.end = ev.t;
          if (ev.reason === "touch" && ev.air_time != null) {
            flights.unshift({ label: ev.label, air: ev.air_time });
            flights.length = Math.min(flights.length, 6);
            renderSide();
          }
          break;
        }
        case "label": {
          const s = segments.get(ev.seg);
          if (s) s.label = ev.label;
          break;
        }
      }
    }
  }

  function clearAll() {
    segments.clear();
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  // ------------------------------------------------------------- page setup
  function findVideo() {
    return document.querySelector("video.html5-main-video") || document.querySelector("video");
  }

  function attach(v) {
    detach();
    video = v;
    container = v.closest(".html5-video-player") || v.parentElement;
    if (getComputedStyle(container).position === "static") container.style.position = "relative";

    canvas = document.createElement("canvas");
    canvas.className = "vbt-canvas";
    container.appendChild(canvas);
    ctx = canvas.getContext("2d");
    canvas.addEventListener("click", onPickClick);

    hud = document.createElement("div");
    hud.className = "vbt-hud";
    statusEl = document.createElement("span");
    statusEl.className = "vbt-pill";
    const netBtn = document.createElement("button");
    netBtn.className = "vbt-btn";
    netBtn.textContent = "Set net";
    netBtn.title = "Click the top and bottom of the net (or its two ends) on the video";
    netBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startPicking();
    });
    hud.append(statusEl, netBtn);
    container.appendChild(hud);

    side = document.createElement("div");
    side.className = "vbt-side";
    container.appendChild(side);

    v.addEventListener("seeking", onSeek);
    v.addEventListener("loadedmetadata", onNewMedia);
    loadNet();
    renderSide();
    setStatus();
    scheduleFrame();
  }

  function detach() {
    if (!video) return;
    video.removeEventListener("seeking", onSeek);
    video.removeEventListener("loadedmetadata", onNewMedia);
    canvas && canvas.remove();
    hud && hud.remove();
    side && side.remove();
    video = canvas = ctx = hud = side = statusEl = null;
    segments.clear();
  }

  function onSeek() {
    segments.clear();
    send({ type: "reset" });
  }

  function onNewMedia() {
    segments.clear();
    flights.length = 0;
    protectedVideo = false;
    loadNet();
    sendConfig();
    send({ type: "reset" });
    renderSide();
  }

  function videoKey() {
    const id = new URLSearchParams(location.search).get("v");
    return "net:" + (id || location.pathname);
  }

  function loadNet() {
    const key = videoKey();
    chrome.storage.local.get(key, (o) => {
      net = o[key] || null;
      sendConfig();
    });
  }

  // ------------------------------------------------------------ net picking
  function startPicking() {
    picking = [];
    canvas.classList.add("vbt-picking");
    hud.classList.add("vbt-attn");
    statusEl.textContent = "Click one end of the net…";
  }

  function onPickClick(e) {
    if (!picking) return;
    e.stopPropagation();
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    picking.push([(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]);
    if (picking.length === 1) {
      statusEl.textContent = "Now click the other end…";
      return;
    }
    net = picking;
    picking = null;
    canvas.classList.remove("vbt-picking");
    hud.classList.remove("vbt-attn");
    chrome.storage.local.set({ [videoKey()]: net });
    showNetUntil = performance.now() + 2500;
    sendConfig();
    send({ type: "reset" });
    setStatus();
  }

  // ---------------------------------------------------------- frame capture
  function scheduleFrame() {
    if (!video) return;
    if ("requestVideoFrameCallback" in video) {
      const v = video;
      v.requestVideoFrameCallback((now, meta) => {
        if (v !== video) return;
        captureFrame(meta.mediaTime);
        scheduleFrame();
      });
    } else {
      setTimeout(() => {
        captureFrame(video && video.currentTime);
        scheduleFrame();
      }, 1000 / 30);
    }
  }

  function captureFrame(t) {
    if (!settings.enabled || !connected || protectedVideo || !video || video.paused) return;
    if (inflight >= 2) {
      // Companion is busy; drop this frame. Unstick if a reply got lost.
      if (performance.now() - lastSendAt > 2000) inflight = 0;
      return;
    }
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    if (!vw || !vh) return;
    const w = Math.min(captureWidth, vw);
    const h = Math.round((w * vh) / vw);
    if (grab.width !== w || grab.height !== h) {
      grab.width = w;
      grab.height = h;
    }
    let data;
    try {
      grabCtx.drawImage(video, 0, 0, w, h);
      data = grab.toDataURL("image/jpeg", 0.8);
    } catch (e) {
      protectedVideo = true; // DRM or cross-origin video: frames can't be read
      setStatus();
      return;
    }
    inflight++;
    lastSendAt = performance.now();
    send({ type: "frame", t, seq: ++seq, jpeg: data });
  }

  // ------------------------------------------------------------------- draw
  function contentRect() {
    const vr = video.getBoundingClientRect();
    const cr = container.getBoundingClientRect();
    const vw = video.videoWidth || 16;
    const vh = video.videoHeight || 9;
    const scale = Math.min(vr.width / vw, vr.height / vh);
    const w = vw * scale;
    const h = vh * scale;
    return {
      left: vr.left - cr.left + (vr.width - w) / 2,
      top: vr.top - cr.top + (vr.height - h) / 2,
      width: w,
      height: h,
    };
  }

  function draw() {
    requestAnimationFrame(draw);
    if (!video || !canvas) return;
    const r = contentRect();
    const dpr = window.devicePixelRatio || 1;
    const W = Math.round(r.width * dpr);
    const H = Math.round(r.height * dpr);
    if (canvas.width !== W || canvas.height !== H) {
      canvas.width = W;
      canvas.height = H;
    }
    canvas.style.left = r.left + "px";
    canvas.style.top = r.top + "px";
    canvas.style.width = r.width + "px";
    canvas.style.height = r.height + "px";
    ctx.clearRect(0, 0, W, H);
    if (!settings.enabled) return;

    const now = video.currentTime;
    const lw = Math.max(1.5, settings.lineWidth * dpr * (r.height / 720));
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = lw;

    for (const [id, s] of segments) {
      let alpha = 1;
      if (s.end != null && now > s.end) alpha = 1 - (now - s.end) / settings.fadeSec;
      if (alpha <= 0) {
        segments.delete(id);
        continue;
      }
      const pts = s.pts.filter((p) => p.t <= now + 0.02);
      if (pts.length < 2) continue;
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = VBT_COLORS[s.label] || "#fff";
      ctx.beginPath();
      ctx.moveTo(pts[0].x * W, pts[0].y * H);
      // Smooth the path with quadratic curves through midpoints.
      for (let i = 1; i < pts.length - 1; i++) {
        const mx = ((pts[i].x + pts[i + 1].x) / 2) * W;
        const my = ((pts[i].y + pts[i + 1].y) / 2) * H;
        ctx.quadraticCurveTo(pts[i].x * W, pts[i].y * H, mx, my);
      }
      const last = pts[pts.length - 1];
      ctx.lineTo(last.x * W, last.y * H);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    const showNet = picking || performance.now() < showNetUntil;
    if (showNet && (net || (picking && picking.length))) {
      const p = picking && picking.length ? picking : net;
      ctx.strokeStyle = "rgba(255,255,255,0.8)";
      ctx.setLineDash([6 * dpr, 6 * dpr]);
      ctx.beginPath();
      ctx.moveTo(p[0][0] * W, p[0][1] * H);
      if (p[1]) ctx.lineTo(p[1][0] * W, p[1][1] * H);
      else ctx.arc(p[0][0] * W, p[0][1] * H, 4 * dpr, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  // --------------------------------------------------------------- HUD bits
  function setStatus() {
    if (!statusEl || picking) return;
    let dot = "";
    let text = "";
    if (!settings.enabled) {
      text = "Tracer off";
    } else if (protectedVideo) {
      dot = "bad";
      text = "This video is protected; can't trace it";
    } else if (!connected) {
      dot = "bad";
      text = "Helper app not running";
    } else {
      dot = "ok";
      text = "Tracing" + (lastMs != null ? ` · ${Math.round(lastMs)} ms` : "") + (net ? "" : " · no net set");
    }
    statusEl.innerHTML = `<span class="vbt-dot ${dot}"></span>`;
    statusEl.appendChild(document.createTextNode(text));
  }

  function renderSide() {
    if (!side) return;
    side.style.display = settings.enabled && (settings.showLegend || settings.showStats) ? "" : "none";
    side.textContent = "";
    if (settings.showLegend) {
      for (const [name, col] of Object.entries(VBT_COLORS)) {
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = `<span class="sw" style="background:${col}"></span>`;
        row.appendChild(document.createTextNode(name));
        side.appendChild(row);
      }
    }
    if (settings.showStats && flights.length) {
      const h = document.createElement("h4");
      h.textContent = "Air time";
      side.appendChild(h);
      for (const f of flights) {
        const row = document.createElement("div");
        row.className = "row";
        row.innerHTML = `<span class="sw" style="background:${VBT_COLORS[f.label] || "#fff"}"></span>`;
        row.appendChild(document.createTextNode(f.label));
        const val = document.createElement("span");
        val.className = "val";
        val.textContent = f.air.toFixed(2) + " s";
        row.appendChild(val);
        side.appendChild(row);
      }
    }
  }

  // ------------------------------------------------------------------- boot
  function boot() {
    connectPort();
    // YouTube is a single-page app: watch for the video element changing.
    setInterval(() => {
      const v = findVideo();
      if (v && v !== video) attach(v);
      else if (!v && video) detach();
    }, 1000);
    requestAnimationFrame(draw);
  }
})();
