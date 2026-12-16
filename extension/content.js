// Volleyball Tracer overlay: grabs frames from the page's video, sends them to
// the helper app, and draws the returned ball path on top of the video.
//
// Two modes:
//  - Live: frames are traced as the video plays.
//  - Pre-analyzed: for slower computers. The video is scanned ahead behind a
//    progress screen (as fast as the helper app keeps up), then plays from the
//    start with the saved tracers. Results are kept per video for rewatching.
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
  let cover = null;

  let port = null;
  let connected = false;
  let captureWidth = 640;
  let helperDetector = null; // "model" or "motion" (the basic detector misses most balls)
  let inflight = 0;
  let seq = 0;
  let lastSendAt = 0;
  let protectedVideo = false;
  let lastMs = null;
  let lastCaptureMode = null;
  let framesDone = 0;
  let debugInfo = null; // latest detections from the helper app (debug view)

  const newStore = () => ({ segments: new Map(), flights: [], rallies: [], speeds: new Map(), heights: new Map(), idOffset: 0, maxId: 0 });
  // Live tracking is redone after every seek, so rallies and averages seen live
  // are kept here for the whole video.
  let rallyLog = [];
  let statsLog = {};
  let touchLog = []; // every touch this video (live), for "fastest" and the CSV export
  const SPEED_TAG_SEC = 1.6; // how long a touch's speed stays on the video
  let replay = null; // { until, rate } while a rally replays in slow motion
  const SPEEDS_ON = false; // ball speeds (km/h): hidden until they can be measured accurately
  const FF_RATE = 2; // "Rallies only": playback speed between points (live tracking)
  let ff = null; // { prevRate, endT } while fast-forwarding between points
  // "Rallies only": a point called over is skipped only after this many seconds
  // of video with no ball (the tracker sometimes loses a high ball mid-point).
  const FF_GRACE = 2.5;
  // A ball back within this many seconds of the point "ending" is the same point
  // (the next serve comes later than this in a real game).
  const FF_SAME_POINT = 6;
  let ffPending = null; // { endT, r, list } a point just ended: skip soon, unless it carries on
  let ownSeek = false; // the next seek is ours (skipping dead time), not the viewer's
  let lastLiveFlight = null; // start of the latest flight the live tracker sent
  let waitForServe = false; // after skipping to just before a serve, the helper waits for it
  let recording = null; // a rally clip being saved
  let clipBox = null; // "save this rally" dialog: start, end, tracers or raw
  let clipPlan = null; // { r, list, from, until, previewUntil }
  let cardEl = null; // end-of-rally summary card
  let lastDrawT = null; // video time at the previous frame (to notice rallies ending in pre-analyzed playback)
  let live = newStore();
  let cache = null; // {start, end, store}: pre-analyzed range of this video
  let analyzing = null; // {start, end, store, prevMuted, prevRate, lastSeq, done}
  const seqTarget = new Map(); // seq -> store the result belongs to

  let net = null; // [[x1,y1],[x2,y2]] normalized
  let picking = null;
  let netAuto = false; // was the net found automatically (vs clicked)?
  let netDetect = { tries: 0, results: [], busy: false, gaveUp: false, nextAt: 0 };
  let showNetUntil = 0;
  let netAsk = null; // "Is this the net?" prompt after an automatic find
  let netAskText = null;
  let netNoBtn = null;
  let netYesBtn = null;
  let netAlts = []; // the finder's next-best lines, offered when its first pick is wrong
  let choosing = false; // showing those lines for the user to pick one
  let netFromMem = null; // id of the remembered net in use for this video
  let netMem = []; // nets confirmed on earlier videos, with their gym's fingerprint
  chrome.storage.local.get("netmem", (o) => {
    netMem = Array.isArray(o.netmem) ? o.netmem : [];
    sendHints();
  });
  let skipBtn = null; // "Rallies only" toggle
  let orphaned = false;

  const grab = document.createElement("canvas");
  const grabCtx = grab.getContext("2d");

  // ---------------------------------------------------------------- settings
  chrome.storage.sync.get(VBT_DEFAULTS, (s) => {
    settings = { ...VBT_DEFAULTS, ...s };
    boot();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "local") {
      const key = "cache:" + videoKey();
      if (key in changes && !changes[key].newValue) {
        cache = null;
        setStatus();
      }
      if ("netmem" in changes) {
        // Another tab (or the popup's Forget) changed the remembered gyms.
        const v = changes.netmem.newValue;
        netMem = Array.isArray(v) ? v : [];
        sendHints();
      }
      return;
    }
    if (area !== "sync") return;
    const oldServer = settings.server;
    for (const [k, v] of Object.entries(changes)) settings[k] = v.newValue;
    if (settings.server !== oldServer) reconnect();
    if ("showDebug" in changes) sendConfig();
    if ("skipDead" in changes) {
      if (skipBtn) skipBtn.classList.toggle("vbt-on", !!settings.skipDead);
      if (!settings.skipDead) stopFastForward();
    }
    if (!settings.enabled) live = newStore();
    renderSide(true);
  });

  // ------------------------------------------------------------- connection
  function connectPort() {
    try {
      port = chrome.runtime.connect({ name: "vbtracer" });
    } catch (_) {
      orphaned = true; // extension was reloaded (updated); this page runs the old copy
      setStatus();
      return;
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

  // After an update the helper has newer extension files than Chrome is
  // running: reload the extension (and this tab) once to pick them up.
  function checkExtensionVersion(theirs) {
    const mine = chrome.runtime.getManifest().version;
    if (!theirs || theirs === mine) return;
    chrome.storage.local.get("reloadTried", (r) => {
      if (r.reloadTried === theirs) {
        // Tried already and still old: Chrome loads the extension from another folder.
        flashStatus("Extension is out of date: click reload on it in chrome://extensions", 10000);
        return;
      }
      chrome.storage.local.set({ reloadTried: theirs }, () => {
        flashStatus("Updating the extension…", 5000);
        send({ type: "reload_extension" });
      });
    });
  }

  function reconnect() {
    connected = false;
    inflight = 0;
    if (port) port.postMessage({ type: "connect", server: settings.server });
  }

  function send(msg) {
    if (!port) return false;
    try {
      port.postMessage(msg);
      return true;
    } catch (_) {
      return false;
    }
  }

  function onMessage(msg) {
    if (msg.type === "status") {
      const was = connected;
      connected = msg.state === "connected";
      inflight = 0;
      netDetect.busy = false;
      if (connected && !was) {
        sendConfig();
        sendHints();
        send({ type: "reset" });
        lastCaptureMode = null;
      }
      if (!connected) {
        if (analyzing) finishAnalysis(true);
        setTimeout(reconnect, 3000);
      }
      setStatus();
    } else if (msg.type === "net_result") {
      onNetResult(msg.result, msg.sig);
    } else if (msg.type === "net_sig") {
      onNetSig(msg);
    } else if (msg.type === "hello") {
      captureWidth = msg.capture_width || 640;
      helperDetector = msg.detector || null;
      checkExtensionVersion(msg.ext_version);
    } else if (msg.type === "result") {
      inflight = Math.max(0, inflight - 1);
      lastMs = msg.ms;
      framesDone++;
      if (msg.cands) debugInfo = { cands: msg.cands, tracking: msg.tracking, t: msg.t };
      const store = seqTarget.get(msg.seq) || live;
      seqTarget.delete(msg.seq);
      if (analyzing && store === analyzing.store) analyzing.framesBack = (analyzing.framesBack || 0) + 1;
      applyEvents(msg.events || [], store);
      if (analyzing && analyzing.done && inflight === 0) completeAnalysis();
      else if (analyzing && analyzing.waiting && inflight <= 2) {
        analyzing.waiting = false;
        video.play().catch(() => {});
      }
      setStatus();
    }
  }

  function sendConfig() {
    if (!video) return;
    const aspect = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    send({ type: "config", aspect, net, debug: !!settings.showDebug });
  }

  // ---------------------------------------------------------------- events
  // While a rally clip is being checked or saved the video replays an older
  // rally; tracking it again must not change or add to the rally list.
  function ralliesFrozen(store) {
    return store === live && !!(recording || clipPlan);
  }

  function noteRally(list, ev) {
    // A flight starting with a serve opens a rally; later flights count as touches.
    if (Math.abs(ev.t - (ev.flight ?? ev.t)) > 0.002) return; // net-split continuation
    const open = [...list].reverse().find((x) => x.t <= ev.t);
    // A serve, or the first flight after a point ended, starts a rally.
    if (ev.label === "serve" || !open || (open.closed && ev.t > open.end + 0.5)) {
      if (!list.some((r) => Math.abs(r.t - ev.t) < 0.5)) {
        list.push({ t: ev.t, touches: 1, end: ev.t });
        list.sort((a, b) => a.t - b.t);
      }
    } else if (!open.closed && ev.t > open.end + 0.05) {
      open.touches++;
      open.end = ev.t;
    }
  }

  function applyEvents(events, store) {
    if (!store.speeds) store.speeds = new Map();
    if (!store.heights) store.heights = new Map();
    for (const ev of events) {
      // Segment ids restart when the helper resets; keep pre-analyzed ones apart.
      const id = ev.seg != null ? ev.seg + store.idOffset : null;
      if (id != null) store.maxId = Math.max(store.maxId, id);
      switch (ev.type) {
        case "reset":
          if (store === live) store.segments.clear();
          else store.idOffset = store.maxId + 1;
          break;
        case "rally_end": {
          if (ralliesFrozen(store)) break;
          // Point over: later flights belong to the next rally.
          const list = store === live ? rallyLog : store.rallies;
          const r = [...list].reverse().find((x) => x.t <= ev.t);
          if (r) {
            r.closed = true;
            r.endT = ev.t;
          }
          if (store === live) onLiveRallyEnd(r, ev.t, list);
          break;
        }
        case "rally_resume": {
          // The point wasn't over after all (the ball was lost, then seen again).
          if (ralliesFrozen(store)) break;
          const list = store === live ? rallyLog : store.rallies;
          const r = [...list].reverse().find((x) => x.t <= ev.t);
          if (r && r.closed) {
            r.closed = false;
            r.endT = null;
          }
          if (store === live) onLiveRallyResume();
          break;
        }
        case "net_cross": {
          if (ralliesFrozen(store)) break;
          const list = store === live ? rallyLog : store.rallies;
          const r = [...list].reverse().find((x) => x.t <= ev.t);
          if (r && !r.closed) r.cross = (r.cross || 0) + 1;
          break;
        }
        case "height": {
          // How high above the net tape this flight peaked (sets, mostly).
          store.heights.set(ev.flight, ev.m);
          const s = store.segments.get(id);
          if (s) s.peak = ev.m;
          break;
        }
        case "segment_start":
          // piece: a ball that left the picture and came back is fitted and drawn on its own.
          store.segments.set(id, {
            label: ev.label,
            pts: [],
            end: null,
            start: ev.t,
            flight: ev.flight ?? ev.seg,
            piece: ev.part,
          });
          if (!ralliesFrozen(store)) {
            noteRally(store === live ? rallyLog : store.rallies, ev);
            if (store === live) onLiveFlight(ev);
          }
          break;
        case "point": {
          const s = store.segments.get(id);
          if (s) s.pts.push({ t: ev.t, x: ev.x, y: ev.y });
          break;
        }
        case "speed": {
          // Ball speed just after the touch that started this flight. Off for
          // now: from one uncalibrated camera it isn't accurate enough to show.
          if (!SPEEDS_ON) break;
          store.speeds.set(ev.flight, ev.kmh);
          const s = store.segments.get(id);
          if (s) s.kmh = ev.kmh;
          const f = store.flights.find((x) => x.flight === ev.flight);
          if (f && f.kmh == null) f.kmh = plausibleKmh(f.label, ev.kmh);
          if (store === live) {
            const g = touchLog.find((x) => x.flight === ev.flight);
            if (g && g.kmh == null) g.kmh = plausibleKmh(g.label, ev.kmh);
          }
          break;
        }
        case "segment_end": {
          const s = store.segments.get(id);
          if (s) s.end = ev.t;
          if (!ralliesFrozen(store)) {
            // When the ball was last seen in this rally (clips end just after).
            const list = store === live ? rallyLog : store.rallies;
            const r = [...list].reverse().find((x) => x.t <= ev.t + 0.05);
            if (r && !r.closed && ev.t > (r.lastBall || 0)) r.lastBall = ev.t;
          }
          if (ev.reason === "touch" && ev.air_time != null) {
            const kmh = s ? plausibleKmh(ev.label, store.speeds.get(s.flight)) : undefined;
            noteSpeed(ev.label, kmh);
            const peak = s ? store.heights.get(s.flight) : undefined;
            if (s) s.touch = { label: ev.label, air: ev.air_time, t: ev.t, kmh, peak };
            store.flights.push({ label: ev.label, air: ev.air_time, t: ev.t, flight: s ? s.flight : undefined, kmh, peak });
            if (store === live) {
              const k = statsLog[ev.label] || (statsLog[ev.label] = { n: 0, sum: 0, vn: 0, vsum: 0, hn: 0, hsum: 0, seen: new Set() });
              const key = ev.t.toFixed(1); // the same touch tracked again after a seek counts once
              if (!k.seen.has(key)) {
                k.seen.add(key);
                k.n++;
                k.sum += ev.air_time;
                if (kmh != null) {
                  k.vn++;
                  k.vsum += kmh;
                }
                if (peak != null) {
                  k.hn++;
                  k.hsum += peak;
                }
                touchLog.push({ label: ev.label, air: ev.air_time, t: ev.t, flight: s ? s.flight : ev.t - ev.air_time, kmh, peak });
              }
            }
            if (store === live) {
              if (store.flights.length > 6) store.flights.shift();
              renderSide(true);
            }
          }
          break;
        }
        case "drop": {
          // The ball was bouncing on the floor (point over): this wasn't a flight.
          const s = store.segments.get(id);
          if (!s) break;
          store.segments.delete(id);
          if (s.start != null && Math.abs(s.start - s.flight) < 0.002) {
            const list = store === live ? rallyLog : store.rallies;
            const r = [...list].reverse().find((x) => x.t <= s.start);
            if (r && r.touches > 1) r.touches--;
          }
          if (s.touch) {
            const k = store.flights.findIndex((f) => f.t === s.touch.t && f.label === s.touch.label);
            if (k >= 0) store.flights.splice(k, 1);
            const st = store === live ? statsLog[s.touch.label] : null;
            const key = s.touch.t.toFixed(1);
            if (store === live) touchLog = touchLog.filter((f) => !(f.t === s.touch.t && f.label === s.touch.label));
            if (st && st.seen.has(key)) {
              st.seen.delete(key);
              st.n--;
              st.sum -= s.touch.air;
              if (s.touch.kmh != null) {
                st.vn--;
                st.vsum -= s.touch.kmh;
              }
              if (s.touch.peak != null) {
                st.hn--;
                st.hsum -= s.touch.peak;
              }
            }
          }
          if (store === live) renderSide(true);
          break;
        }
        case "trim": {
          // The ball was touched while hidden: drop predicted path after the touch.
          const s = store.segments.get(id);
          if (s) s.pts = s.pts.filter((p) => p.t <= ev.t);
          break;
        }
        case "label": {
          const s = store.segments.get(id);
          if (s) s.label = ev.label;
          break;
        }
      }
    }
  }

  function inCache(t) {
    return !!cache && t >= cache.start - 0.05 && t <= cache.end;
  }

  function activeStore(t) {
    return inCache(t) ? cache.store : live;
  }

  // ------------------------------------------------------------- page setup
  function findVideo() {
    return document.querySelector("video.html5-main-video") || document.querySelector("video");
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function attach(v) {
    detach();
    video = v;
    container = v.closest(".html5-video-player") || v.parentElement;
    if (getComputedStyle(container).position === "static") container.style.position = "relative";

    canvas = el("canvas", "vbt-canvas");
    container.appendChild(canvas);
    ctx = canvas.getContext("2d");

    hud = el("div", "vbt-hud");
    statusEl = el("span", "vbt-pill");
    const netBtn = el("button", "vbt-btn", "Set net");
    netBtn.title = "Click the two ends of the net on the video";
    netBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startPicking();
    });
    const lenSel = el("select", "vbt-btn vbt-select");
    for (const [val, label] of [
      ["60", "Next 1 min"],
      ["180", "Next 3 min"],
      ["600", "Next 10 min"],
      ["all", "Rest of video"],
    ]) {
      const o = el("option", null, label);
      o.value = val;
      lenSel.appendChild(o);
    }
    lenSel.addEventListener("click", (e) => e.stopPropagation());
    const preBtn = el("button", "vbt-btn", "Pre-analyze");
    preBtn.title = "For slower computers: scan ahead first, then play with tracers";
    preBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startAnalysis(lenSel.value);
    });
    const autoBtn = el("button", "vbt-btn", "Auto net");
    autoBtn.title = "Find the net automatically";
    autoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (netFromMem) forgetMem(netFromMem); // not happy with the remembered one
      netDetect = { tries: 0, results: [], busy: false, gaveUp: false, nextAt: 0, forced: true };
      flashStatus("Looking for the net…", 4000);
    });
    skipBtn = el("button", "vbt-btn", "Rallies only");
    skipBtn.title = "Skip the time between points (G). Fast-forwards until the next serve; instant when pre-analyzed.";
    skipBtn.classList.toggle("vbt-on", !!settings.skipDead);
    skipBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      setSkipDead(!settings.skipDead);
    });
    hud.append(statusEl, netBtn, autoBtn, skipBtn, lenSel, preBtn);
    container.appendChild(hud);
    window.addEventListener("keydown", onKey, true);

    // After an automatic find: is the line really on the top of the net?
    netAsk = el("div", "vbt-ask");
    netAskText = el("span", null, "Is the dashed blue line on the top of the net?");
    netYesBtn = el("button", "vbt-btn", "Yes");
    netNoBtn = el("button", "vbt-btn", "No");
    netYesBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      confirmAutoNet();
    });
    netNoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!choosing && netAlts.length) return startChoosing();
      stopChoosing();
      hideNetAsk();
      startPicking();
    });
    for (const b of [netYesBtn, netNoBtn]) b.addEventListener("mousedown", (e) => e.stopPropagation());
    netAsk.append(netAskText, netYesBtn, netNoBtn);
    container.appendChild(netAsk);

    side = el("div", "vbt-side");
    container.appendChild(side);

    v.addEventListener("seeking", onSeek);
    v.addEventListener("loadedmetadata", onNewMedia);
    loadVideoData();
    renderSide(true);
    setStatus();
    scheduleFrame();
  }

  function detach() {
    if (!video) return;
    if (analyzing) finishAnalysis(true);
    if (picking) stopPicking();
    video.removeEventListener("seeking", onSeek);
    video.removeEventListener("loadedmetadata", onNewMedia);
    window.removeEventListener("keydown", onKey, true);
    if (recording) {
      recording.rec.stop();
      recording = null;
    }
    ff = null;
    ffPending = null;
    stopChoosing();
    closeClipBox();
    for (const n of [canvas, hud, side, cover, netAsk, cardEl]) n && n.remove();
    video = canvas = ctx = hud = side = statusEl = cover = netAsk = cardEl = skipBtn = null;
    netAskText = netYesBtn = netNoBtn = null;
    live = newStore();
    rallyLog = [];
    statsLog = {};
    touchLog = [];
    cache = null;
  }

  function onSeek() {
    if (analyzing) return;
    if (ownSeek) ownSeek = false;
    else if (ff && !recording) stopFastForward(); // the viewer took over
    ffPending = null;
    lastLiveFlight = null;
    lastDrawT = null;
    live = newStore();
    lastCaptureMode = null; // the next live frame resets the tracker
    renderSide(true);
  }

  function onNewMedia() {
    if (analyzing) return;
    live = newStore();
    speedsSeen = {};
    rallyLog = [];
    statsLog = {};
    touchLog = [];
    protectedVideo = false;
    loadVideoData();
    sendConfig();
    send({ type: "reset" });
    renderSide(true);
  }

  function videoKey() {
    const id = new URLSearchParams(location.search).get("v");
    return id || location.pathname;
  }

  function loadVideoData() {
    const key = videoKey();
    cache = null;
    chrome.storage.local.get(["net:" + key, "cache:" + key], (o) => {
      if (key !== videoKey()) return;
      const saved = o["net:" + key];
      net = saved ? (Array.isArray(saved) ? saved : saved.p) : null;
      netAuto = !!(saved && saved.auto);
      netFromMem = (saved && saved.mem) || null;
      netAlts = (saved && saved.alts) || [];
      stopChoosing();
      netDetect = { tries: 0, results: [], busy: false, gaveUp: false, nextAt: 0 };
      if (net && netAuto && !saved.ok) showNetAsk();
      else hideNetAsk();
      const c = o["cache:" + key];
      if (c) cache = deserializeCache(c);
      sendConfig();
      setStatus();
    });
  }

  // ------------------------------------------------------------ net picking
  // YouTube layers its own click-catchers over the video, so while choosing
  // the net we listen at the window level (before anything else sees the
  // click) and use the click position relative to the video picture.
  const PICK_EVENTS = ["pointerdown", "pointerup", "mousedown", "mouseup", "click", "dblclick"];

  function startPicking() {
    picking = [];
    hud.classList.add("vbt-attn");
    statusEl.textContent = "Click one end of the net…";
    for (const t of PICK_EVENTS) window.addEventListener(t, onPickEvent, true);
    window.addEventListener("keydown", onPickKey, true);
  }

  function stopPicking() {
    picking = null;
    hud && hud.classList.remove("vbt-attn");
    for (const t of PICK_EVENTS) window.removeEventListener(t, onPickEvent, true);
    window.removeEventListener("keydown", onPickKey, true);
    setStatus();
  }

  function onPickKey(e) {
    if (e.key === "Escape") {
      e.stopPropagation();
      stopPicking();
    }
  }

  function onPickEvent(e) {
    if (!picking || !canvas) return;
    if (hud && hud.contains(e.target)) return; // let our own buttons work
    const r = canvas.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    const y = (e.clientY - r.top) / r.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return; // outside the video
    e.stopImmediatePropagation();
    e.preventDefault();
    if (e.type === "pointerdown" && picking.length < 2) {
      picking.push([x, y]);
      if (picking.length === 1) statusEl.textContent = "Now click the other end…";
      return;
    }
    // Finish on the click that ends the second press, so none of it reaches YouTube.
    if (e.type !== "click" || picking.length < 2) return;
    hideNetAsk();
    net = picking;
    stopPicking();
    netAuto = false;
    chrome.storage.local.set({ ["net:" + videoKey()]: { p: net, auto: false } });
    if (netFromMem) forgetMem(netFromMem); // the remembered net was wrong for this video
    netFromMem = null;
    rememberNet(net);
    // A new net changes the labels, so saved analysis is out of date.
    if (cache) {
      cache = null;
      chrome.storage.local.remove("cache:" + videoKey());
    }
    showNetUntil = performance.now() + 2500;
    sendConfig();
    send({ type: "reset" });
    lastCaptureMode = null;
    flashStatus("Net set ✓");
  }

  // ------------------------------------------------------- auto net finder
  // When a video has no net yet, send the helper app a frame every 1.5 s. It
  // looks for the net in the median of the frames so far (players move, the
  // net doesn't), and the net is used once two of the last three answers agree.
  function maybeDetectNet() {
    const d = netDetect;
    if (!video || !connected || protectedVideo || video.paused || d.busy || d.gaveUp) return;
    if (net && !d.forced) return;
    const now = performance.now();
    if (now < d.nextAt) return;
    const data = grabJpeg(1280);
    if (!data) return;
    d.busy = true;
    d.tries++;
    d.nextAt = now + 1500;
    send({ type: "detect_net", req: d.tries, jpeg: data });
  }

  function onNetResult(result, sig) {
    const d = netDetect;
    d.busy = false;
    if (sig) d.sig = sig;
    if (result && result.method === "remembered") {
      // Same gym, same camera spot as a video whose net the user confirmed.
      useNet(result.net, { auto: true, ok: true, mem: result.hint_id });
      netFromMem = result.hint_id;
      netAlts = result.alts || [];
      d.forced = false;
      d.gaveUp = true;
      const m = netMem.find((x) => x.id === result.hint_id);
      if (m) {
        m.at = Date.now();
        saveMem();
      }
      showNetUntil = performance.now() + 3000;
      flashStatus("Same gym as an earlier video: net set ✓", 4000);
      return;
    }
    if (result && result.net) d.results.push(result);
    const agreed = agreeingNets(d.results.slice(-3));
    if (agreed) {
      net = agreed;
      netAuto = true;
      netFromMem = null;
      const last = d.results[d.results.length - 1];
      netAlts = ((last && last.alts) || []).filter((a) => !closeNets(a, agreed)).slice(0, 3);
      d.forced = false;
      d.gaveUp = true; // done for this video
      chrome.storage.local.set({ ["net:" + videoKey()]: { p: net, auto: true, alts: netAlts } });
      if (cache) {
        cache = null;
        chrome.storage.local.remove("cache:" + videoKey());
      }
      sendConfig();
      send({ type: "reset" });
      lastCaptureMode = null;
      flashStatus("Net found automatically", 4000);
      showNetAsk();
      return;
    }
    if (d.tries >= 12) {
      d.gaveUp = true;
      if (d.forced) flashStatus("Couldn't find the net. Click Set net to mark it.", 6000);
      d.forced = false;
    }
  }

  function showNetAsk() {
    if (!netAsk) return;
    netAsk.classList.add("vbt-show");
    showNetUntil = Infinity; // keep the line on screen while asking
  }

  function hideNetAsk() {
    if (!netAsk) return;
    netAsk.classList.remove("vbt-show");
    if (showNetUntil === Infinity) showNetUntil = performance.now() + 1000;
  }

  function confirmAutoNet() {
    stopChoosing();
    hideNetAsk();
    if (net) {
      chrome.storage.local.set({ ["net:" + videoKey()]: { p: net, auto: true, ok: true } });
      if (!netFromMem) rememberNet(net);
    }
    flashStatus("Net confirmed ✓", 2000);
  }

  // Put a net in place for this video (picked, confirmed or remembered).
  function useNet(p, saved) {
    net = p;
    netAuto = !!saved.auto;
    chrome.storage.local.set({ ["net:" + videoKey()]: { p, ...saved } });
    // A new net changes the labels, so saved analysis is out of date.
    if (cache) {
      cache = null;
      chrome.storage.local.remove("cache:" + videoKey());
    }
    sendConfig();
    send({ type: "reset" });
    lastCaptureMode = null;
  }

  // ------------------------------------------------ "is it one of these?"
  // When the first pick is wrong the net is usually one of the next few lines
  // the finder saw: show them numbered and let one click (or key) choose.
  const ALT_COLORS = ["#ffd400", "#ff4fd8", "#7dff5a"];

  function startChoosing() {
    if (!netAlts.length || !netAsk) return;
    choosing = true;
    netAskText.textContent = `Is it one of these? Click the right line or press 1–${netAlts.length}.`;
    netYesBtn.style.display = "none";
    netNoBtn.textContent = "None of them, I'll mark it";
    showNetAsk();
    for (const t of PICK_EVENTS) window.addEventListener(t, onChooseEvent, true);
    window.addEventListener("keydown", onChooseKey, true);
  }

  function stopChoosing() {
    const was = choosing;
    choosing = false;
    for (const t of PICK_EVENTS) window.removeEventListener(t, onChooseEvent, true);
    window.removeEventListener("keydown", onChooseKey, true);
    if (was && netAsk) {
      netAskText.textContent = "Is the dashed blue line on the top of the net?";
      netYesBtn.style.display = "";
      netNoBtn.textContent = "No";
    }
  }

  function onChooseKey(e) {
    if (e.key === "Escape") {
      e.stopPropagation();
      stopChoosing();
      return;
    }
    const i = parseInt(e.key, 10) - 1;
    if (i >= 0 && i < netAlts.length) {
      e.stopPropagation();
      e.preventDefault();
      chooseAlt(i);
    }
  }

  function onChooseEvent(e) {
    if (!choosing || !canvas) return;
    if ((netAsk && netAsk.contains(e.target)) || (hud && hud.contains(e.target))) return;
    const r = canvas.getBoundingClientRect();
    const x = e.clientX - r.left;
    const y = e.clientY - r.top;
    if (x < 0 || x > r.width || y < 0 || y > r.height) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    if (e.type !== "click") return;
    let best = -1;
    let bestD = 0.04 * r.height;
    netAlts.forEach((a, i) => {
      const d = segDist(x, y, a[0][0] * r.width, a[0][1] * r.height, a[1][0] * r.width, a[1][1] * r.height);
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    });
    if (best >= 0) chooseAlt(best);
    else flashStatus("Click on one of the coloured lines", 2000);
  }

  function segDist(px, py, ax, ay, bx, by) {
    const dx = bx - ax;
    const dy = by - ay;
    const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(px - ax - t * dx, py - ay - t * dy);
  }

  function chooseAlt(i) {
    const p = netAlts[i];
    stopChoosing();
    hideNetAsk();
    netAlts = netAlts.filter((_, j) => j !== i).concat(net ? [net] : []);
    useNet(p, { auto: true, ok: true });
    netFromMem = null;
    rememberNet(p);
    showNetUntil = performance.now() + 2500;
    flashStatus("Net set ✓", 2000);
  }

  function drawAlts(W, H, dpr) {
    ctx.lineWidth = 3 * dpr;
    ctx.font = `bold ${13 * dpr}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    netAlts.forEach((a, i) => {
      const c = ALT_COLORS[i % ALT_COLORS.length];
      ctx.strokeStyle = c;
      ctx.setLineDash([8 * dpr, 6 * dpr]);
      ctx.beginPath();
      ctx.moveTo(a[0][0] * W, a[0][1] * H);
      ctx.lineTo(a[1][0] * W, a[1][1] * H);
      ctx.stroke();
      ctx.setLineDash([]);
      const bx = a[0][0] * W - 14 * dpr;
      const by = a[0][1] * H;
      ctx.fillStyle = c;
      ctx.beginPath();
      ctx.arc(bx, by, 10 * dpr, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#000";
      ctx.fillText(String(i + 1), bx, by + 0.5 * dpr);
    });
    ctx.textAlign = "start";
    ctx.textBaseline = "alphabetic";
  }

  // --------------------------------------------------- remembered gyms
  // Each net the user confirms is kept with a fingerprint of the empty gym
  // (from the helper). Later videos from the same camera spot get that net
  // at once instead of being guessed again.
  const MEM_MAX = 12;

  function sendHints() {
    send({ type: "net_hints", hints: netMem.map((m) => ({ net: m.p, sig: m.sig, id: m.id })) });
  }

  function saveMem() {
    chrome.storage.local.set({ netmem: netMem });
  }

  function rememberNet(p) {
    const key = videoKey();
    if (netDetect.sig) addMem(p, netDetect.sig, key);
    else if (video && connected) {
      const data = grabJpeg(1280);
      if (data) send({ type: "net_sig", jpeg: data, key });
    }
  }

  function onNetSig(msg) {
    if (!msg.sig || msg.key !== videoKey() || !net) return;
    addMem(net, msg.sig, msg.key);
  }

  function addMem(p, sig, key) {
    netMem = netMem.filter((m) => m.vk !== key);
    netMem.unshift({ id: Date.now(), p, sig, vk: key, at: Date.now() });
    netMem.sort((a, b) => (b.at || 0) - (a.at || 0));
    netMem = netMem.slice(0, MEM_MAX);
    saveMem();
    sendHints();
  }

  function forgetMem(id) {
    netMem = netMem.filter((m) => m.id !== id);
    saveMem();
    sendHints();
  }

  function closeNets(a, b) {
    // Same line: both ends within 3% of the frame, about the same slope.
    return (
      Math.abs(a[0][1] - b[0][1]) < 0.03 && Math.abs(a[1][1] - b[1][1]) < 0.03 &&
      Math.abs(Math.atan2(a[1][1] - a[0][1], a[1][0] - a[0][0]) - Math.atan2(b[1][1] - b[0][1], b[1][0] - b[0][0])) < 0.08
    );
  }

  function agreeingNets(results) {
    // Two results agree if both ends are within 3% of the frame of each other.
    const close = closeNets;
    for (let i = 0; i < results.length; i++) {
      const group = results.filter((r) => close(r.net, results[i].net));
      if (group.length >= 2) {
        // Average the group; take the widest ends seen.
        const avgY = (k) => group.reduce((s, r) => s + r.net[k][1], 0) / group.length;
        const left = Math.min(...group.map((r) => r.net[0][0]));
        const right = Math.max(...group.map((r) => r.net[1][0]));
        const n0 = group[0].net;
        const slope = (n0[1][1] - n0[0][1]) / (n0[1][0] - n0[0][0] || 1e-6);
        const y0 = avgY(0), x0 = group.reduce((s, r) => s + r.net[0][0], 0) / group.length;
        return [[left, y0 + slope * (left - x0)], [right, y0 + slope * (right - x0)]];
      }
    }
    return null;
  }

  // ---------------------------------------------------------- frame capture
  function scheduleFrame() {
    if (!video) return;
    const v = video;
    if ("requestVideoFrameCallback" in v) {
      v.requestVideoFrameCallback((now, meta) => {
        if (v !== video) return;
        const R = recording;
        if (R && R.started && R.perFrame) {
          drawRecFrame(R);
          if (R.track && R.track.requestFrame) R.track.requestFrame();
        }
        onFrame(meta.mediaTime);
        scheduleFrame();
      });
    } else {
      setTimeout(() => {
        if (v !== video) return;
        onFrame(v.currentTime);
        scheduleFrame();
      }, 1000 / 30);
    }
  }

  function grabJpeg(width = captureWidth) {
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    if (!vw || !vh) return null;
    const w = Math.min(width, vw);
    const h = Math.round((w * vh) / vw);
    if (grab.width !== w || grab.height !== h) {
      grab.width = w;
      grab.height = h;
    }
    try {
      grabCtx.drawImage(video, 0, 0, w, h);
      return grab.toDataURL("image/jpeg", 0.8);
    } catch (e) {
      protectedVideo = true; // DRM or cross-origin video: frames can't be read
      setStatus();
      return null;
    }
  }

  function sendFrame(t, store) {
    const data = grabJpeg();
    if (!data) return false;
    const s = ++seq;
    seqTarget.set(s, store);
    if (seqTarget.size > 500) seqTarget.delete(seqTarget.keys().next().value);
    inflight++;
    lastSendAt = performance.now();
    return send({ type: "frame", t, seq: s, jpeg: data });
  }

  function onFrame(t) {
    maybeDetectNet();
    if (analyzing) return analysisFrame(t);
    if (!settings.enabled || !connected || protectedVideo || !video || video.paused) return;
    if (inCache(t)) {
      lastCaptureMode = "cache";
      return;
    }
    if (inflight >= 2) {
      // Helper app is busy: skip this frame. Unstick if a reply got lost.
      if (performance.now() - lastSendAt > 2000) inflight = 0;
      return;
    }
    if (lastCaptureMode !== "live") {
      send({ type: "reset", wait_for_serve: waitForServe });
      waitForServe = false;
      live = newStore();
      lastCaptureMode = "live";
    }
    sendFrame(t, live);
  }

  // ------------------------------------------------------------ pre-analyze
  function startAnalysis(len) {
    if (analyzing || !video) return;
    if (!connected) {
      flashStatus("Start the helper app first");
      return;
    }
    if (protectedVideo) return;
    const start = video.currentTime;
    const dur = isFinite(video.duration) ? video.duration : start + 600;
    const end = len === "all" ? dur : Math.min(dur, start + parseFloat(len));
    if (end - start < 2) return;

    analyzing = {
      start,
      end,
      store: newStore(),
      prevMuted: video.muted,
      prevRate: video.playbackRate,
      rate: 1,
      lastAdjust: performance.now(),
      done: false,
      startedAt: performance.now(),
    };
    showCover();
    // The frame callback stops firing at the end of the video, so also watch for that.
    analyzing.watch = setInterval(() => {
      const a = analyzing;
      if (!a || a.done || !video) return;
      if (video.ended || video.currentTime >= a.end - 0.05) analysisFrame(a.end);
      else if (video.paused && !video.seeking && !a.waiting) video.play().catch(() => {});
      else if (a.waiting && inflight <= 2) {
        a.waiting = false;
        video.play().catch(() => {});
      }
    }, 500);
    sendConfig();
    send({ type: "reset" });
    lastCaptureMode = null;
    video.muted = true;
    video.playbackRate = 1;
    video.play().catch(() => {});
  }

  function analysisFrame(t) {
    const a = analyzing;
    if (a.done || !video) return;
    if (t >= a.end || video.ended) {
      a.done = true;
      video.pause();
      if (inflight === 0) completeAnalysis();
      else setTimeout(() => analyzing === a && completeAnalysis(), 5000);
      return;
    }
    // Scan as fast as possible without ever skipping frames: every gap in
    // the frames makes the tracer lose the ball.
    const nowMs = performance.now();
    const gap = a.prevT != null ? t - a.prevT : 0;
    a.prevT = t;
    if (gap > 1.7 / 30 && nowMs - a.lastAdjust > 150) {
      // The browser is showing frames faster than we can grab them: slow down.
      a.rate = Math.max(0.25, a.rate * 0.8);
      video.playbackRate = a.rate;
      a.lastAdjust = nowMs;
    } else if (inflight <= 2 && gap <= 1.2 / 30 && nowMs - a.lastAdjust > 500) {
      // Capped at 2x: YouTube lowers the picture quality when playing much faster.
      a.rate = Math.min(2, a.rate * 1.15);
      video.playbackRate = a.rate;
      a.lastAdjust = nowMs;
    }
    if (inflight >= 6) {
      // Helper app is behind: pause until it catches up instead of dropping frames.
      video.pause();
      a.waiting = true;
    }
    // 30 frames a second is plenty for tracing and doubles the scan speed of 60 fps video.
    if (a.lastT != null && t - a.lastT < 1 / 35) return;
    a.lastT = t;
    sendFrame(t, a.store);
    updateCover(t);
  }

  function completeAnalysis() {
    const a = analyzing;
    if (!a) return;
    const touches = a.store.flights.length;
    if (a.store.segments.size === 0) {
      // Nothing found: don't save, so live tracing still works on this part.
      finishAnalysis(false);
      flashStatus(`Pre-analyze found no ball (${a.framesBack || 0} frames checked); using live mode`, 8000);
      return;
    }
    cache = { start: a.start, end: a.end, store: a.store };
    chrome.storage.local.set({ ["cache:" + videoKey()]: serializeCache(cache) });
    finishAnalysis(false);
    flashStatus(`Pre-analyzed: ${touches} touches found`, 6000);
  }

  function finishAnalysis(cancelled) {
    const a = analyzing;
    analyzing = null;
    if (a) clearInterval(a.watch);
    if (!a || !video) return;
    hideCover();
    video.muted = a.prevMuted;
    video.playbackRate = a.prevRate || 1;
    video.currentTime = a.start;
    lastCaptureMode = null;
    if (!cancelled) video.play().catch(() => {});
    else video.pause();
    renderSide(true);
    setStatus();
  }

  function serializeCache(c) {
    const segs = [];
    for (const [id, s] of c.store.segments) {
      const flat = [];
      for (const p of s.pts) flat.push(+p.t.toFixed(3), +p.x.toFixed(4), +p.y.toFixed(4));
      segs.push([id, s.label, s.end, flat, s.flight, s.piece ?? null, s.kmh ?? null, s.peak ?? null]);
    }
    return { v: 1, start: c.start, end: c.end, segs, flights: c.store.flights };
  }

  function deserializeCache(d) {
    if (!d || d.v !== 1) return null;
    const store = newStore();
    for (const [id, label, end, flat, flight, piece, savedKmh, peak] of d.segs) {
      const kmh = SPEEDS_ON ? savedKmh : null;
      const pts = [];
      for (let i = 0; i + 2 < flat.length; i += 3) pts.push({ t: flat[i], x: flat[i + 1], y: flat[i + 2] });
      store.segments.set(id, { label, end, pts, flight: flight ?? id, piece: piece ?? undefined, kmh: kmh ?? undefined, peak: peak ?? undefined });
      if (kmh != null) store.speeds.set(flight ?? id, kmh);
      if (peak != null) store.heights.set(flight ?? id, peak);
    }
    store.flights = (d.flights || []).map((f) => (SPEEDS_ON ? f : { ...f, kmh: undefined }));
    // Rallies: flights that start with a serve, in time order.
    const firsts = new Map();
    for (const seg of store.segments.values()) {
      if (!seg.pts.length) continue;
      const f = firsts.get(seg.flight);
      if (!f || seg.pts[0].t < f.t) firsts.set(seg.flight, { t: seg.pts[0].t, label: seg.label });
    }
    for (const [flight, f] of [...firsts].sort((a, b) => a[0] - b[0])) {
      noteRally(store.rallies, { t: flight, flight, label: f.label });
    }
    return { start: d.start, end: d.end, store };
  }

  function showCover() {
    cover = el("div", "vbt-cover");
    const box = el("div", "vbt-cover-box");
    const title = el("div", "vbt-cover-title", "Analyzing video…");
    const bar = el("div", "vbt-bar");
    const fill = el("div", "vbt-bar-fill");
    bar.appendChild(fill);
    const info = el("div", "vbt-cover-info", "Starting…");
    const cancel = el("button", "vbt-btn", "Cancel");
    cancel.addEventListener("click", (e) => {
      e.stopPropagation();
      finishAnalysis(true);
    });
    box.append(title, bar, info, cancel);
    cover.appendChild(box);
    cover.addEventListener("click", (e) => e.stopPropagation());
    container.appendChild(cover);
    cover._fill = fill;
    cover._info = info;
  }

  function updateCover(t) {
    if (!cover || !analyzing) return;
    const a = analyzing;
    const frac = Math.min(1, Math.max(0, (t - a.start) / (a.end - a.start)));
    cover._fill.style.width = (frac * 100).toFixed(1) + "%";
    const elapsed = (performance.now() - a.startedAt) / 1000;
    let info = `${Math.round(frac * 100)}%  ·  ${a.rate.toFixed(1)}× speed  ·  ${a.store.flights.length} touches so far`;
    if (frac > 0.03 && elapsed > 2) {
      const left = Math.max(0, (elapsed / frac) * (1 - frac));
      info += `  ·  about ${left < 60 ? Math.ceil(left) + " s" : Math.ceil(left / 60) + " min"} left`;
    }
    cover._info.textContent = info;
  }

  function hideCover() {
    if (cover) cover.remove();
    cover = null;
  }

  // ------------------------------------------------------- smooth flights
  // A ball in flight follows a smooth arc, so each flight is drawn as a
  // least-squares curve through its detections instead of joining the dots.
  function polyfit(ts, vs, deg, ws) {
    const n = deg + 1;
    const A = Array.from({ length: n }, () => new Array(n).fill(0));
    const b = new Array(n).fill(0);
    for (let k = 0; k < ts.length; k++) {
      const pw = [1];
      for (let i = 1; i < n; i++) pw.push(pw[i - 1] * ts[k]);
      const w = ws ? ws[k] : 1;
      for (let i = 0; i < n; i++) {
        b[i] += w * pw[i] * vs[k];
        for (let j = 0; j < n; j++) A[i][j] += w * pw[i] * pw[j];
      }
    }
    // Gaussian elimination with partial pivoting.
    for (let c = 0; c < n; c++) {
      let piv = c;
      for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[piv][c])) piv = r;
      [A[c], A[piv]] = [A[piv], A[c]];
      [b[c], b[piv]] = [b[piv], b[c]];
      if (Math.abs(A[c][c]) < 1e-12) return null;
      for (let r = c + 1; r < n; r++) {
        const f = A[r][c] / A[c][c];
        for (let j = c; j < n; j++) A[r][j] -= f * A[c][j];
        b[r] -= f * b[c];
      }
    }
    const x = new Array(n).fill(0);
    for (let i = n - 1; i >= 0; i--) {
      let v = b[i];
      for (let j = i + 1; j < n; j++) v -= A[i][j] * x[j];
      x[i] = v / A[i][i];
    }
    return x;
  }

  function fitFlight(segs, now) {
    const pts = [];
    for (const s of segs) for (const p of s.pts) if (p.t <= now + 0.02) pts.push(p);
    pts.sort((a, b) => a.t - b.t);
    if (pts.length < 2) {
      const p = pts[0] || { x: 0, y: 0 };
      return () => [p.x, p.y];
    }
    const t0 = pts[0].t;
    const ts = pts.map((p) => p.t - t0);
    const span = ts[ts.length - 1];
    const degY = pts.length >= 4 && span >= 0.12 ? 2 : 1;
    const degX = pts.length >= 8 && span >= 0.4 ? 2 : 1;
    // Pin the curve to the contact points so consecutive flights join up.
    const ended = segs.some((s) => s.end != null && s.end <= now) && segs.every((s) => s.end != null);
    const ws = pts.map((_, i) => (i === 0 || (ended && i === pts.length - 1) ? 15 : 1));
    const cx = polyfit(ts, pts.map((p) => p.x), degX, ws);
    const cy = polyfit(ts, pts.map((p) => p.y), degY, ws);
    if (!cx || !cy) return (t) => [pts[0].x, pts[0].y];
    const ev = (c, t) => c.reduce((acc, v, i) => acc + v * Math.pow(t, i), 0);
    return (t) => [ev(cx, t - t0), ev(cy, t - t0)];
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

  let lastSideRender = 0;

  function draw() {
    requestAnimationFrame(draw);
    if (!video || !canvas) return;
    checkReplay();
    checkRecording();
    checkClipPreview();
    checkFastForward();
    checkPendingSkip();
    if (settings.skipDead && !analyzing && !recording && !replay && !video.paused && inCache(video.currentTime)) skipCachedDeadTime();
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
    if (!settings.enabled || analyzing) return;

    const now = video.currentTime;
    const store = activeStore(now);
    const lw = Math.max(1.5, settings.lineWidth * dpr * (r.height / 720));
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = lw;

    // Points of each flight (a touch-to-touch path, possibly split at the net,
    // or in pieces if the ball left the picture and came back).
    const flightPts = new Map();
    const pieceOf = (s) => (s.piece != null ? `${s.flight}/${s.piece}` : s.flight);
    for (const s of store.segments.values()) {
      const k = pieceOf(s);
      if (!flightPts.has(k)) flightPts.set(k, []);
      flightPts.get(k).push(s);
    }
    const fits = new Map();

    const hiddenTypes = settings.hiddenTypes || [];
    for (const [id, s] of store.segments) {
      if (!s.pts.length || s.pts[0].t > now + 0.02) continue;
      if (hiddenTypes.includes(s.label)) continue;
      let alpha = 1;
      if (s.end != null && now > s.end) alpha = 1 - (now - s.end) / settings.fadeSec;
      if (alpha <= 0) {
        if (store === live) store.segments.delete(id);
        continue;
      }
      const k = pieceOf(s);
      if (!fits.has(k)) fits.set(k, fitFlight(flightPts.get(k), now));
      const fit = fits.get(k);
      const last = s.pts[s.pts.length - 1];
      // Open live segments run slightly ahead of the last detection to stay on the ball.
      const ahead = store === live && s.end == null ? 0.08 : 0;
      const t1 = Math.min(now, s.end != null ? s.end : last.t + ahead);
      // Comet tail: the newest part is solid, older parts fade with age.
      const trail = settings.trailSec > 0 ? settings.trailSec : 0;
      const hold = trail * 0.3;
      const t0 = trail ? Math.max(s.pts[0].t, now - trail) : s.pts[0].t;
      if (t1 - t0 < 1 / 120) continue;
      const tSolid = trail ? Math.min(t1, Math.max(t0, now - hold)) : t0;
      ctx.strokeStyle = VBT_COLORS[s.label] || "#fff";
      // Fading part, in short pieces that each get their own opacity.
      if (tSolid > t0) {
        ctx.lineCap = "butt";
        const steps = Math.max(2, Math.ceil((tSolid - t0) * 120));
        let prev = fit(t0);
        for (let i = 1; i <= steps; i++) {
          const ta = t0 + ((tSolid - t0) * (i - 1)) / steps;
          const tb = t0 + ((tSolid - t0) * i) / steps;
          const p = fit(tb);
          const a = alpha * Math.max(0, 1 - (now - (ta + tb) / 2 - hold) / (trail - hold));
          if (a > 0.01) {
            ctx.globalAlpha = a;
            ctx.beginPath();
            ctx.moveTo(prev[0] * W, prev[1] * H);
            ctx.lineTo(p[0] * W, p[1] * H);
            ctx.stroke();
          }
          prev = p;
        }
        ctx.lineCap = "round";
      }
      if (t1 - tSolid < 1 / 240) continue;
      ctx.globalAlpha = alpha;
      ctx.beginPath();
      const steps = Math.max(2, Math.ceil((t1 - tSolid) * 120));
      for (let i = 0; i <= steps; i++) {
        const t = tSolid + ((t1 - tSolid) * i) / steps;
        const [x, y] = fit(t);
        if (i === 0) ctx.moveTo(x * W, y * H);
        else ctx.lineTo(x * W, y * H);
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    if (settings.showSpeed) {
      drawSpeedTags(store, now, W, H, dpr, r.height, hiddenTypes);
      drawPeakTags(store, now, W, H, dpr, r.height, hiddenTypes);
    }
    if (store !== live) cachedRallyEvents(now);
    lastDrawT = now;

    if (choosing) drawAlts(W, H, dpr);
    const showNet = !choosing && (picking || performance.now() < showNetUntil);
    if (showNet && (net || (picking && picking.length))) {
      const p = picking && picking.length ? picking : net;
      ctx.strokeStyle = "rgba(0,229,255,0.95)"; // cyan: visible against the white net tape
      ctx.lineWidth = 3 * dpr;
      ctx.setLineDash([6 * dpr, 6 * dpr]);
      ctx.beginPath();
      ctx.moveTo(p[0][0] * W, p[0][1] * H);
      if (p[1]) ctx.lineTo(p[1][0] * W, p[1][1] * H);
      else ctx.arc(p[0][0] * W, p[0][1] * H, 4 * dpr, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    if (settings.showDebug && debugInfo && store === live) {
      // Candidate ball detections from the latest processed frame.
      ctx.lineWidth = 2 * dpr;
      for (const [x, y, sc, size] of debugInfo.cands) {
        ctx.strokeStyle = sc > 0.6 ? "rgba(0,255,120,0.9)" : "rgba(255,220,0,0.8)";
        ctx.beginPath();
        // Ring just outside the detected ball size (its size tells near from far).
        const r = size ? (size * H) / 2 + 3 * dpr : 7 * dpr;
        ctx.arc(x * W, y * H, r, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // In pre-analyzed playback the air-time list follows the video time.
    if (store !== live && performance.now() - lastSideRender > 250) renderSide(true);
  }

  // --------------------------------------------------------------- HUD bits
  let flashUntil = 0;
  function flashStatus(text, ms = 2500) {
    if (!statusEl) return;
    statusEl.textContent = text;
    hud.classList.add("vbt-attn");
    flashUntil = performance.now() + ms;
    setTimeout(() => {
      if (hud && !picking) hud.classList.remove("vbt-attn");
      setStatus();
    }, ms + 100);
  }

  function setStatus() {
    if (!statusEl || picking || performance.now() < flashUntil) return;
    let dot = "";
    let text = "";
    if (orphaned) {
      dot = "bad";
      text = "Tracer was updated: refresh this page";
    } else if (!settings.enabled) {
      text = "Tracer off";
    } else if (protectedVideo) {
      dot = "bad";
      text = "This video is protected; can't trace it";
    } else if (recording && recording.started) {
      dot = "bad";
      const left = Math.max(0, recording.until - (video ? video.currentTime : 0));
      text = `Recording rally clip${recording.raw ? " (raw)" : ""} · ${Math.ceil(left)} s left`;
    } else if (analyzing) {
      dot = "ok";
      text = "Analyzing…";
    } else if (video && inCache(video.currentTime)) {
      dot = "ok";
      text = "Pre-analyzed" + (net ? "" : " · no net set");
    } else if (!connected) {
      dot = "bad";
      text = "Helper app not running";
    } else {
      dot = "ok";
      text = "Tracing" + (lastMs != null ? ` · ${Math.round(lastMs)} ms` : "") + (net ? (netAuto ? " · net (auto) ✓" : " · net ✓") : " · no net set");
      // The basic detector finds the ball in few real games: say so, or it looks broken.
      if (helperDetector === "motion") text += " · basic detector (restart helper for AI)";
      if (settings.showDebug) {
        text += ` · ${framesDone} frames`;
        if (debugInfo) text += ` · ${debugInfo.cands.length} seen` + (debugInfo.tracking ? " · ball locked" : "");
      }
    }
    statusEl.textContent = "";
    statusEl.appendChild(el("span", "vbt-dot " + dot));
    statusEl.appendChild(document.createTextNode(text));
  }

  function currentFlights() {
    if (video && inCache(video.currentTime)) {
      const now = video.currentTime;
      return cache.store.flights.filter((f) => f.t <= now).slice(-4).reverse();
    }
    return live.flights.slice(-4).reverse();
  }

  function currentRallies() {
    const now = video ? video.currentTime : 0;
    // Pre-analyzed: the rallies up to here (no spoilers). Live: every rally
    // watched so far, also after going back to an earlier one.
    if (video && inCache(now)) return cache.store.rallies.filter((r) => r.t <= now + 0.1);
    return rallyLog;
  }

  function fmtTime(t) {
    const m = Math.floor(t / 60);
    const sec = Math.floor(t % 60);
    return `${m}:${String(sec).padStart(2, "0")}`;
  }

  function seekTo(t, rate) {
    if (!video) return;
    if (replay) video.playbackRate = replay.rate;
    replay = null;
    video.currentTime = Math.max(0, t);
    if (rate) {
      replay = { rate: video.playbackRate || 1, until: null };
      video.playbackRate = rate;
    }
    video.play().catch(() => {});
  }

  function replayRally(r, list) {
    const next = list.find((x) => x.t > r.t + 0.5);
    seekTo(r.t - 1.5, 0.5);
    // Back to normal speed once the rally is over.
    replay.until = next ? Math.min(next.t - 1, r.end + 3) : r.end + 3;
    flashStatus("Replaying rally at half speed", 2500);
  }

  function checkReplay() {
    if (replay && video && replay.until != null && video.currentTime >= replay.until) {
      video.playbackRate = replay.rate;
      replay = null;
    }
  }

  // A small "62 km/h" next to where each touch sent the ball off, shown while
  // that flight is fresh.
  function drawSpeedTags(store, now, W, H, dpr, cssH, hiddenTypes) {
    const size = Math.max(11, Math.round(13 * (cssH / 720))) * dpr;
    ctx.font = `600 ${size}px system-ui, -apple-system, Segoe UI, Roboto, sans-serif`;
    ctx.textBaseline = "bottom";
    ctx.lineJoin = "round";
    ctx.lineWidth = Math.max(2, size / 5);
    for (const s of store.segments.values()) {
      if (plausibleKmh(s.label, s.kmh) == null || !s.pts.length || hiddenTypes.includes(s.label)) continue;
      const t0 = s.pts[0].t;
      const age = now - t0;
      if (age < 0.12 || age > SPEED_TAG_SEC) continue;
      const a = Math.min(1, (age - 0.12) / 0.1, (SPEED_TAG_SEC - age) / 0.4);
      // Just after the touch, where the line starts.
      const p = s.pts[Math.min(s.pts.length - 1, 2)];
      const x = p.x * W + 8 * dpr;
      const y = p.y * H - 6 * dpr;
      const text = `${s.kmh} km/h`;
      ctx.globalAlpha = a;
      ctx.strokeStyle = "rgba(0,0,0,0.75)";
      ctx.strokeText(text, x, y);
      ctx.fillStyle = VBT_COLORS[s.label] || "#fff";
      ctx.fillText(text, x, y);
    }
    ctx.globalAlpha = 1;
  }

  // "2.1 m above net" over the top of a set, shown once the set has landed.
  function drawPeakTags(store, now, W, H, dpr, cssH, hiddenTypes) {
    const size = Math.max(11, Math.round(13 * (cssH / 720))) * dpr;
    ctx.font = `600 ${size}px system-ui, -apple-system, Segoe UI, Roboto, sans-serif`;
    ctx.textBaseline = "bottom";
    ctx.textAlign = "center";
    ctx.lineJoin = "round";
    ctx.lineWidth = Math.max(2, size / 5);
    for (const s of store.segments.values()) {
      if (s.peak == null || s.peak < 0.3 || s.end == null || !s.pts.length) continue;
      if (hiddenTypes.includes(s.label)) continue;
      const age = now - s.end;
      if (age < 0 || age > SPEED_TAG_SEC) continue;
      const a = Math.min(1, age / 0.1, (SPEED_TAG_SEC - age) / 0.4);
      let top = s.pts[0];
      for (const p of s.pts) if (p.y < top.y) top = p;
      const text = `${s.peak.toFixed(1)} m above net`;
      ctx.globalAlpha = a;
      ctx.strokeStyle = "rgba(0,0,0,0.75)";
      ctx.strokeText(text, top.x * W, top.y * H - 10 * dpr);
      ctx.fillStyle = VBT_COLORS[s.label] || "#fff";
      ctx.fillText(text, top.x * W, top.y * H - 10 * dpr);
    }
    ctx.globalAlpha = 1;
    ctx.textAlign = "start";
  }

  // When did this rally's last flight end? (pre-analyzed rallies carry no rally_end)
  function rallyEnd(store, r, list) {
    if (r.endT != null) return r.endT;
    const next = list.find((x) => x.t > r.t + 0.5);
    let end = r.end;
    for (const sg of store.segments.values()) {
      if (sg.flight >= r.t - 0.05 && (!next || sg.flight < next.t - 0.05) && sg.end != null) end = Math.max(end, sg.end);
    }
    if (r.closed || next || (cache && store === cache.store)) r.endT = end;
    return end;
  }

  function touchesIn(list, t0, t1) {
    return list.filter((f) => {
      const st = f.flight ?? f.t - f.air;
      return st >= t0 - 0.05 && st <= t1 + 0.05;
    });
  }

  // ------------------------------------------------- end-of-rally summary
  function showRallyCard(r, list, endT, touchList) {
    if (!settings.showCard || !container || analyzing || recording) return;
    const n = list.indexOf(r) + 1;
    const ts = touchesIn(touchList, r.t, endT);
    let fastest = null;
    let highest = null;
    for (const f of ts) {
      if (f.kmh != null && (!fastest || f.kmh > fastest.kmh)) fastest = f;
      if (f.label === "set" && f.peak != null && (!highest || f.peak > highest.peak)) highest = f;
    }
    const dur = Math.max(0, endT - r.t);
    const line1 = [`Rally ${n}`, `${r.touches} touch${r.touches === 1 ? "" : "es"}`, `${dur.toFixed(1)} s`];
    const line2 = [];
    if (fastest && settings.showSpeed) line2.push(`fastest: ${fastest.label} ${fastest.kmh} km/h`);
    if (highest && settings.showSpeed) line2.push(`highest set: ${highest.peak.toFixed(1)} m`);
    if (!cardEl) {
      cardEl = el("div", "vbt-card");
      container.appendChild(cardEl);
    }
    cardEl.textContent = "";
    cardEl.append(el("div", "c1", line1.join(" · ")));
    if (line2.length) cardEl.append(el("div", "c2", line2.join(" · ")));
    cardEl.classList.add("vbt-show");
    clearTimeout(cardEl._t);
    cardEl._t = setTimeout(() => cardEl && cardEl.classList.remove("vbt-show"), 4500);
  }

  // Pre-analyzed playback: show the card as each rally ends.
  function cachedRallyEvents(now) {
    if (lastDrawT == null || now < lastDrawT || now - lastDrawT > 0.5 || video.paused) return;
    const list = cache.store.rallies;
    for (const r of list) {
      if (r.t > now) break;
      const end = rallyEnd(cache.store, r, list) + 0.6;
      if (lastDrawT < end && end <= now) showRallyCard(r, list, end - 0.6, cache.store.flights);
    }
  }

  // ------------------------------------------- rallies only (skip dead time)
  // Speeds the camera geometry got wrong (a dig at 130 km/h): leave them out.
  // ...and readings far above this video's usual for that touch (the ball's
  // size in the picture jumped about): a 120 km/h serve among 60s.
  const MAX_KMH = { set: 60, receive: 90, dig: 100, free: 90, serve: 140, attack: 140, block: 140 };
  let speedsSeen = {}; // touch type -> speeds kept so far in this video
  function plausibleKmh(label, kmh) {
    if (kmh == null || kmh > (MAX_KMH[label] || 140)) return undefined;
    const seen = speedsSeen[label];
    if (seen && seen.length >= 5) {
      const sorted = [...seen].sort((a, b) => a - b);
      if (kmh > 1.75 * sorted[sorted.length >> 1]) return undefined;
    }
    return kmh;
  }
  function noteSpeed(label, kmh) {
    if (kmh == null) return;
    (speedsSeen[label] || (speedsSeen[label] = [])).push(kmh);
  }

  function onLiveRallyEnd(r, t, list) {
    if (ff && ff.needEnd) {
      // ] pressed mid-rally: this rally is over, now look for the next serve.
      if (r) setTimeout(() => showRallyCard(r, list, t, touchLog), 0);
      ff.needEnd = false;
      ff.endT = t;
      return;
    }
    // Wait a moment: if the ball turns up again the point carries on, and
    // nothing is skipped or rewound.
    ffPending = { endT: t, r, list };
  }

  // A point that just ended: once FF_GRACE seconds pass with no ball, show
  // its summary and (rallies only) play fast to the next serve.
  function checkPendingSkip() {
    const p = ffPending;
    if (!p || !video || video.currentTime < p.endT + FF_GRACE) return;
    ffPending = null;
    if (p.r) showRallyCard(p.r, p.list, p.endT, touchLog);
    if (!settings.skipDead || video.paused || analyzing || recording || replay || ff) return;
    if (inCache(video.currentTime)) return;
    ff = { prevRate: video.playbackRate || 1, endT: p.endT };
    video.playbackRate = FF_RATE;
    flashStatus(`Between points: ×${FF_RATE} until the next serve`, 3000);
  }

  function onLiveRallyResume() {
    ffPending = null;
    if (ff && !ff.needEnd) {
      // Fast-forwarding already: back to normal speed, no jump back.
      stopFastForward();
      flashStatus("Point still going", 1500);
    }
  }

  function onLiveFlight(ev) {
    lastLiveFlight = ev.flight ?? ev.t;
    if (ffPending) {
      // The next point began straight away (an edited video): no skipping.
      const p = ffPending;
      ffPending = null;
      if (p.r) showRallyCard(p.r, p.list, p.endT, touchLog);
    }
    if (!ff || !video || ff.needEnd) return;
    const start = ev.flight ?? ev.t;
    if (start < ff.endT + 0.3) return;
    if (start < ff.endT + FF_SAME_POINT) {
      // Too soon for the next serve: the point was still going. Back to
      // normal speed where we are, no jump back.
      stopFastForward();
      flashStatus("Point still going", 1500);
      return;
    }
    // Next rally found: back up to just before it and play it at normal speed.
    // (Never into the stretch after the point that already played at normal speed.)
    const target = Math.max(ff.endT + FF_GRACE, start - 3);
    stopFastForward();
    if (video.currentTime - target > 0.5) {
      // What was tracked at double speed is tracked again: forget its rally entries.
      rallyLog = rallyLog.filter((r) => r.t < target - 0.1);
      ownSeek = true;
      waitForServe = true;
      video.currentTime = target;
    }
    flashStatus("Next rally", 1500);
  }

  // ] with no later rally known yet (live): play at double speed until the
  // current rally ends and the next serve is seen, then back up to it.
  function fastForwardToNextRally() {
    const now = video.currentTime;
    const open = [...rallyLog].reverse().find((r) => r.t <= now + 0.1);
    const midRally = !!open && !open.closed && lastLiveFlight != null && now - lastLiveFlight < 4;
    if (!ff) ff = { prevRate: video.playbackRate || 1 };
    ff.endT = midRally ? null : now;
    ff.needEnd = midRally;
    video.playbackRate = FF_RATE;
    if (video.paused) video.play().catch(() => {});
    flashStatus(`Fast-forwarding ×${FF_RATE} to the next serve…`, 3000);
  }

  // While fast-forwarding mid-rally: if no flights come for a while, the rally
  // is over even without a clear end (ball lost out of the picture).
  function checkFastForward() {
    if (!ff || !ff.needEnd || !video) return;
    const now = video.currentTime;
    if (lastLiveFlight == null || now - lastLiveFlight > 4) {
      ff.needEnd = false;
      ff.endT = now;
    }
  }

  function stopFastForward() {
    if (!ff) return;
    if (video) video.playbackRate = ff.prevRate;
    ff = null;
  }

  function skipCachedDeadTime() {
    const now = video.currentTime;
    const list = cache.store.rallies;
    if (!list.length) return;
    for (const r of list) {
      if (now >= r.t - 2.5 && now <= rallyEnd(cache.store, r, list) + 1.5) return; // in a rally
    }
    const next = list.find((r) => r.t - 2 > now);
    if (next) {
      // A ball back this soon after a point "ended" is the same point carrying on.
      const prev = [...list].reverse().find((r) => r.t < next.t - 0.5);
      if (prev && next.t - rallyEnd(cache.store, prev, list) < FF_SAME_POINT) return;
    }
    let target = null;
    if (next && inCache(next.t)) target = next.t - 2;
    else if (!next && cache.end - now > 3 && video.duration && video.duration - cache.end > 2) target = cache.end;
    if (target == null || target - now < 1) return;
    ownSeek = true;
    video.currentTime = target;
  }

  function setSkipDead(on) {
    settings.skipDead = on;
    chrome.storage.sync.set({ skipDead: on });
    if (!on) stopFastForward();
    if (skipBtn) skipBtn.classList.toggle("vbt-on", on);
    flashStatus(on ? "Rallies only: skipping the time between points" : "Rallies only: off", 2500);
  }

  // ------------------------------------------------------ keyboard shortcuts
  // ] next rally, [ previous rally, R replay last rally slowly, G rallies only,
  // H tracers on/off. (YouTube's own keys are left alone.)
  function onKey(e) {
    if (!video || picking || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    const k = e.key;
    if (!["[", "]", "r", "R", "g", "G", "h", "H"].includes(k)) return;
    e.stopPropagation();
    e.preventDefault();
    const now = video.currentTime;
    const list = inCache(now) ? cache.store.rallies : rallyLog;
    if (k === "]") {
      const next = list.find((r) => r.t > now + 1.6);
      if (next) seekTo(next.t - 1.5);
      else if (inCache(now) && (!video.duration || cache.end >= video.duration - 1)) flashStatus("That was the last rally", 2500);
      else if (inCache(now)) {
        // Past the last scanned rally: carry on live from the end of the scan.
        ownSeek = true;
        video.currentTime = cache.end + 0.1;
        fastForwardToNextRally();
      } else fastForwardToNextRally();
    } else if (k === "[") {
      const prev = list.filter((r) => r.t < now - 2.5);
      if (prev.length) seekTo(prev[prev.length - 1].t - 1.5);
      else flashStatus("No earlier rally", 2000);
    } else if (k === "r" || k === "R") {
      const done = list.filter((r) => r.t <= now);
      if (done.length) replayRally(done[done.length - 1], list);
    } else if (k === "g" || k === "G") {
      setSkipDead(!settings.skipDead);
    } else if (k === "h" || k === "H") {
      settings.enabled = !settings.enabled;
      chrome.storage.sync.set({ enabled: settings.enabled });
      flashStatus(settings.enabled ? "Tracers on" : "Tracers off", 1500);
    }
  }

  // ------------------------------------------------------- save rally clips
  // Plays the rally and records the picture with the tracers drawn on it.
  // ------------------------------------------------------- rally clips
  // A clip runs from just before the serve (the toss and run-up) to just
  // after the ball was last seen, so the end of the point is in it but not
  // the walk back. "⇩ clip" opens a small box to check and move both ends
  // and to choose the clip with tracers or the plain video.
  const CLIP_BEFORE = 2.5;
  const CLIP_AFTER = 0.75; // the ball is often still seen rolling for a moment

  function clipBounds(r, list) {
    const store = inCache(r.t) ? cache.store : live;
    const next = list.find((x) => x.t > r.t + 0.5);
    let last = Math.max(r.end, r.lastBall || 0);
    for (const sg of store.segments.values()) {
      if (sg.flight >= r.t - 0.05 && (!next || sg.flight < next.t - 0.05) && sg.end != null) last = Math.max(last, sg.end);
    }
    const from = Math.max(0, r.t - CLIP_BEFORE);
    let until = last + CLIP_AFTER;
    if (next) until = Math.min(until, next.t - CLIP_BEFORE);
    until = Math.max(from + 2, Math.min(until, r.t + 90));
    if (video && video.duration) until = Math.min(until, video.duration);
    return { from, until };
  }

  function openClipBox(r, list) {
    if (recording || !video || analyzing || !container) return;
    closeClipBox();
    stopFastForward();
    const b = clipBounds(r, list);
    clipPlan = { r, list, from: b.from, until: b.until, previewUntil: null };
    clipBox = el("div", "vbt-clipbox");
    for (const type of ["pointerdown", "pointerup", "mousedown", "mouseup", "click", "dblclick", "keydown"]) clipBox.addEventListener(type, (e) => e.stopPropagation());
    const btn = (label, title, fn, cls = "vbt-btn") => {
      const b = el("button", cls, label);
      b.title = title;
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        e.preventDefault();
        fn();
      });
      return b;
    };
    const title = el("div", "t");
    const edge = (which) => {
      const row = el("div", "rw");
      const lab = el("span", "lab");
      const nudge = (d) => () => moveClipEdge(which, d);
      row.append(
        lab,
        btn("−1 s", "Earlier", nudge(-1), "vbt-btn sm"),
        btn("−¼", "A little earlier", nudge(-0.25), "vbt-btn sm"),
        btn("+¼", "A little later", nudge(0.25), "vbt-btn sm"),
        btn("+1 s", "Later", nudge(1), "vbt-btn sm"),
        btn("Here", `Set the ${which === "from" ? "start" : "end"} to where the video is now`, () => moveClipEdge(which, null), "vbt-btn sm")
      );
      row._lab = lab;
      return row;
    };
    const rowS = edge("from");
    const rowE = edge("until");
    const acts = el("div", "rw acts");
    acts.append(
      btn("▶ Preview", "Play the clip from its start to its end", previewClip),
      btn("Save with tracers", "Save the clip with the tracers drawn on it", () => startClipSave(false), "vbt-btn vbt-on"),
      btn("Save raw", "Save the plain video, no tracers", () => startClipSave(true)),
      btn("✕", "Close", closeClipBox, "vbt-btn sm")
    );
    clipBox.append(title, rowS, rowE, acts);
    clipBox._render = () => {
      const p = clipPlan;
      if (!p) return;
      title.textContent = `Rally at ${fmtTime(p.r.t)}: clip ${fmtClock(p.from)} to ${fmtClock(p.until)} (${(p.until - p.from).toFixed(1)} s)`;
      rowS._lab.textContent = `Start ${fmtClock(p.from)}`;
      rowE._lab.textContent = `End ${fmtClock(p.until)}`;
    };
    container.appendChild(clipBox);
    clipBox._render();
    // Show the first frame of the clip so the start can be checked at a glance.
    showClipFrame(clipPlan.from);
  }

  function fmtClock(t) {
    const m = Math.floor(t / 60);
    const sec = t - m * 60;
    return `${m}:${sec < 10 ? "0" : ""}${sec.toFixed(1)}`;
  }

  function showClipFrame(t) {
    if (!video) return;
    if (replay) video.playbackRate = replay.rate;
    replay = null;
    if (clipPlan) clipPlan.previewUntil = null;
    ownSeek = true;
    video.pause();
    video.currentTime = Math.max(0, t);
  }

  function moveClipEdge(which, d) {
    const p = clipPlan;
    if (!p || !video) return;
    let t = d == null ? video.currentTime : p[which] + d;
    t = Math.max(0, Math.min(video.duration || Infinity, t));
    if (which === "from") p.from = Math.min(t, p.until - 1);
    else p.until = Math.max(t, p.from + 1);
    clipBox && clipBox._render();
    if (d != null) showClipFrame(p[which]);
  }

  function previewClip() {
    const p = clipPlan;
    if (!p || !video) return;
    showClipFrame(p.from);
    p.previewUntil = p.until;
    video.play().catch(() => {});
  }

  function checkClipPreview() {
    const p = clipPlan;
    if (p && p.previewUntil != null && video && video.currentTime >= p.previewUntil) {
      p.previewUntil = null;
      video.pause();
    }
  }

  function closeClipBox() {
    if (clipBox) clipBox.remove();
    clipBox = null;
    clipPlan = null;
  }

  function startClipSave(raw) {
    const p = clipPlan;
    if (!p) return;
    closeClipBox();
    saveClip(p.r, { from: p.from, until: p.until, raw });
  }

  async function saveClip(r, opts) {
    if (recording || !video || analyzing) return;
    const { from, until, raw } = opts;
    const w = Math.min(1280, video.videoWidth || 1280);
    const h = Math.round((w * (video.videoHeight || 720)) / (video.videoWidth || 1280));
    const rc = document.createElement("canvas");
    rc.width = w;
    rc.height = h;
    // Raw: one recorded frame for each frame of the video (from the video's
    // own frame callback), so a 30 fps game isn't stored twice over.
    const perFrame = raw && "requestVideoFrameCallback" in video;
    const stream = rc.captureStream(perFrame ? 0 : 30);
    // The game's sound too, when the browser lets us have it.
    let audio = [];
    try {
      if (video.captureStream) audio = video.captureStream().getAudioTracks();
    } catch (_) {
      audio = [];
    }
    for (const t of audio) stream.addTrack(t);
    // MP4 (H.264) when Chrome can make it: it plays on a Mac, an iPhone and
    // in Windows' own player. WebM otherwise.
    const types = audio.length
      ? ["video/mp4;codecs=avc1,mp4a.40.2", "video/mp4;codecs=avc1,opus", "video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"]
      : ["video/mp4;codecs=avc1", "video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
    const type = types.find((m) => MediaRecorder.isTypeSupported(m));
    const ext = type && type.startsWith("video/mp4") ? "mp4" : "webm";
    let rec;
    try {
      rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: raw ? 8e6 : 6e6 });
    } catch (err) {
      flashStatus("This browser can't record clips", 3000);
      return;
    }
    stopFastForward();
    if (replay) video.playbackRate = replay.rate;
    replay = null;
    const chunks = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recording = { rec, rc, rctx: rc.getContext("2d"), until, from, raw, audio, perFrame, track: stream.getVideoTracks()[0], prevRate: video.playbackRate || 1, started: false };
    rec.onstop = () => {
      for (const t of audio) t.stop();
      const blob = new Blob(chunks, { type: ext === "mp4" ? "video/mp4" : "video/webm" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `volleyball-rally-${videoKey()}-${fmtTime(r.t).replace(":", "m")}s${raw ? "-raw" : ""}.${ext}`;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => {
        URL.revokeObjectURL(a.href);
        a.remove();
      }, 2000);
      flashStatus("Clip saved to your Downloads", 3000);
    };
    video.pause();
    video.playbackRate = 1;
    video.currentTime = from;
    await new Promise((res) => video.addEventListener("seeked", res, { once: true }));
    rec.start(250);
    recording.started = true;

    hud.classList.add("vbt-attn");
    setStatus();
    video.play().catch(() => {});
  }

  function drawRecFrame(R) {
    R.rctx.drawImage(video, 0, 0, R.rc.width, R.rc.height);
    if (!R.raw && canvas && canvas.width) R.rctx.drawImage(canvas, 0, 0, R.rc.width, R.rc.height);
  }

  function checkRecording() {
    const R = recording;
    if (!R || !R.started) return;
    const done = video.currentTime >= R.until || video.ended || (video.paused && video.currentTime > R.from + 0.5);
    if (!done) {
      if (!R.perFrame) drawRecFrame(R);
      return;
    }
    recording = null;
    R.rec.stop();
    video.pause();
    video.playbackRate = R.prevRate;
    hud.classList.remove("vbt-attn");
    setStatus();
  }

  function renderSide() {
    if (!side) return;
    lastSideRender = performance.now();
    if (video && cache) setStatus();
    side.style.display = settings.enabled && (settings.showLegend || settings.showStats) ? "" : "none";
    side.textContent = "";
    const hiddenTypes = settings.hiddenTypes || [];
    const row = (label, value) => {
      const r = el("div", "row");
      const sw = el("span", "sw");
      sw.style.background = VBT_COLORS[label] || "#fff";
      r.append(sw, document.createTextNode(label));
      if (value) r.appendChild(el("span", "val", value));
      return r;
    };
    const clickable = (r, fn, title) => {
      r.classList.add("click");
      if (title) r.title = title;
      for (const type of ["pointerdown", "mousedown", "dblclick"]) r.addEventListener(type, (e) => e.stopPropagation());
      r.addEventListener("click", (e) => {
        e.stopPropagation();
        e.preventDefault();
        fn();
      });
      return r;
    };
    if (settings.showLegend) {
      for (const name of Object.keys(VBT_COLORS)) {
        const r = row(name);
        if (hiddenTypes.includes(name)) r.classList.add("off");
        side.appendChild(
          clickable(r, () => {
            const h = new Set(settings.hiddenTypes || []);
            if (h.has(name)) h.delete(name);
            else h.add(name);
            settings.hiddenTypes = [...h];
            chrome.storage.sync.set({ hiddenTypes: settings.hiddenTypes });
            renderSide(true);
          }, `Click to ${hiddenTypes.includes(name) ? "show" : "hide"} ${name} tracers`)
        );
      }
    }
    if (!settings.showStats) return;
    const fl = currentFlights();
    const sp = (kmh) => (settings.showSpeed && kmh != null ? ` · ${kmh} km/h` : "");
    const pk = (label, m) => (settings.showSpeed && label === "set" && m != null ? ` · ${m.toFixed(1)} m` : "");
    if (fl.length) {
      side.appendChild(el("h4", null, settings.showSpeed && SPEEDS_ON ? "Last touches (air time · speed)" : "Last touches (air time)"));
      for (const f of fl) side.appendChild(row(f.label, f.air.toFixed(2) + " s" + sp(f.kmh) + pk(f.label, f.peak)));
    }
    // Averages: folded away until clicked; one or two numbers per touch type
    // (sets: tempo and height; the rest: speed), types seen at least 3 times.
    const avgs = currentAverages().filter((a) => a.n >= 3);
    if (avgs.length) {
      const open = !!settings.avgOpen;
      const h = el("h4", "fold", `${open ? "▾" : "▸"} Averages`);
      side.appendChild(
        clickable(h, () => {
          settings.avgOpen = !open;
          chrome.storage.sync.set({ avgOpen: settings.avgOpen });
          renderSide(true);
        }, open ? "Hide averages" : "Show averages per touch type")
      );
      if (open) {
        for (const a of avgs) {
          const v = a.vn ? Math.round(a.vsum / a.vn) : null;
          let text;
          if (a.label === "set") text = `${(a.sum / a.n).toFixed(2)} s` + (settings.showSpeed && a.hn ? ` · ${(a.hsum / a.hn).toFixed(1)} m` : "");
          else text = settings.showSpeed && v != null ? `${v} km/h` : `${(a.sum / a.n).toFixed(2)} s`;
          side.appendChild(row(a.label, text));
        }
      }
    }
    const touches = currentTouches();
    if (settings.showSpeed) {
      const best = [];
      for (const label of ["serve", "attack"]) {
        let top = null;
        for (const f of touches) if (f.label === label && f.kmh != null && (!top || f.kmh > top.kmh)) top = f;
        if (top) best.push(top);
      }
      let high = null;
      for (const f of touches) if (f.label === "set" && f.peak != null && (!high || f.peak > high.peak)) high = f;
      if (best.length || high) {
        side.appendChild(el("h4", null, "Best (click to watch)"));
        for (const f of best) {
          const start = f.flight ?? f.t - f.air;
          side.appendChild(clickable(row(f.label, `${f.kmh} km/h · ${fmtTime(start)}`), () => seekTo(start - 1.5), `Watch this ${f.label}`));
        }
        if (high) {
          const start = high.flight ?? high.t - high.air;
          side.appendChild(
            clickable(row("set", `${high.peak.toFixed(1)} m above net · ${fmtTime(start)}`), () => seekTo(start - 1.5), "Watch the highest set")
          );
        }
      }
    }
    const rallies = currentRallies();
    if (rallies.length) {
      side.appendChild(el("h4", null, "Rallies (click to watch)"));
      const all = video && inCache(video.currentTime) ? cache.store.rallies : rallyLog;
      for (const r of rallies.slice(-5).reverse()) {
        const line = el("div", "row");
        line.append(el("span", "play", "▶"), document.createTextNode(`${fmtTime(r.t)} · ${r.touches} touch${r.touches === 1 ? "" : "es"}`));
        const save = el("span", "clip", "⇩ clip");
        save.title = "Save this rally as a video, with the tracers or raw (check the start and end first)";
        for (const type of ["pointerdown", "mousedown", "dblclick"]) save.addEventListener(type, (e) => e.stopPropagation());
        save.addEventListener("click", (e) => {
          e.stopPropagation();
          e.preventDefault();
          openClipBox(r, all);
        });
        line.appendChild(save);
        side.appendChild(clickable(line, () => seekTo(r.t - 1.5), "Watch this rally"));
      }
      const last = rallies[rallies.length - 1];
      const rep = el("div", "row replay", "↺ Replay last rally at ½ speed");
      side.appendChild(clickable(rep, () => replayRally(last, all), "Slow-motion replay of the last rally"));
    }
    if (touches.length) {
      const exp = el("div", "row replay", "⇩ Save all touches (CSV)");
      side.appendChild(clickable(exp, () => exportTouches(touches), "Download every touch with its time, rally, air time, speed and set height"));
    }
    side.appendChild(el("div", "keys", "Keys: [ ] rallies · R replay · G rallies only · H hide"));
  }

  function currentTouches() {
    if (video && inCache(video.currentTime)) {
      const now = video.currentTime;
      return cache.store.flights.filter((f) => f.t <= now);
    }
    return touchLog;
  }

  // A spreadsheet of the touches so far: open it in Excel or Google Sheets.
  function exportTouches(touches) {
    const rallies = currentRallies();
    const lines = ["video_time_s,clock,rally,touch,air_time_s,speed_kmh,peak_above_net_m"];
    for (const f of [...touches].sort((a, b) => a.t - b.t)) {
      const start = f.flight ?? f.t - f.air;
      let rally = 0;
      rallies.forEach((r, i) => {
        if (r.t <= start + 0.05) rally = i + 1;
      });
      lines.push([start.toFixed(2), fmtTime(start), rally || "", f.label, f.air.toFixed(2), f.kmh ?? "", f.peak ?? ""].join(","));
    }
    const blob = new Blob([lines.join("\n") + "\n"], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `volleyball-touches-${videoKey()}.csv`;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 1000);
    flashStatus(`Saved ${touches.length} touches`, 2500);
  }

  function currentAverages() {
    if (video && inCache(video.currentTime)) {
      const now = video.currentTime;
      const by = {};
      for (const f of cache.store.flights) {
        if (f.t > now) continue;
        const k = by[f.label] || (by[f.label] = { label: f.label, n: 0, sum: 0, vn: 0, vsum: 0, hn: 0, hsum: 0 });
        k.n++;
        k.sum += f.air;
        if (f.kmh != null) {
          k.vn++;
          k.vsum += f.kmh;
        }
        if (f.peak != null) {
          k.hn++;
          k.hsum += f.peak;
        }
      }
      return Object.values(by);
    }
    return Object.entries(statsLog)
      .filter(([, k]) => k.n > 0)
      .map(([label, k]) => ({ label, n: k.n, sum: k.sum, vn: k.vn || 0, vsum: k.vsum || 0, hn: k.hn || 0, hsum: k.hsum || 0 }));
  }

  // ------------------------------------------------------------------- boot
  function boot() {
    connectPort();
    // YouTube is a single-page app: watch for the video element changing.
    setInterval(() => {
      const v = findVideo();
      if (v && v !== video) attach(v);
      else if (!v && video) detach();
      if (video && !analyzing) setStatus();
    }, 1000);
    requestAnimationFrame(draw);
  }
})();
