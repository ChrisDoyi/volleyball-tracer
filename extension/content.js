// Volleyball Tracer overlay: grabs frames from the page's video, sends them to
// the helper app, and draws the returned ball path on top of the video.
//
// Frames are traced live as the video plays.
(() => {
  "use strict";

  let settings = { ...VBT_DEFAULTS };
  let video = null;
  let container = null;
  let canvas = null;
  let ctx = null;
  let courtLayer = null; // top layer for marking the court, above YouTube's own overlays
  let courtCtx = null;
  let hud = null;
  let verEl = null;
  let side = null;
  let statusEl = null;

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

  const newStore = () => ({ segments: new Map(), flights: [], rallies: [], speeds: new Map(), heights: new Map(), tags: [] });
  // Live tracking is redone after every seek, so rallies and averages seen live
  // are kept here for the whole video.
  let rallyLog = [];
  let statsLog = {};
  let touchLog = []; // every touch this video (live), for "fastest" and the CSV export
  const CATCH_UP_MS = 160; // a late-confirmed flight draws in over this long
  const SPEED_TAG_SEC = 1.6; // how long a touch's speed stays on the video
  let replay = null; // { until, rate } while a rally replays in slow motion
  const FF_RATE = 2; // ] mid-rally: speed while the current point plays out (still tracked)
  // Between points: this fast, with the helper only watching for a ball in the
  // air; then back a couple of seconds to play the serve at normal speed.
  const FF_FAST = 8;
  let ffCheck = null; // { from, until } back at normal speed after a ball was seen: was it a serve?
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
  let live = newStore();
  const seqTarget = new Map(); // seq -> store and scout state when the frame was sent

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
  // Ball speed needs the camera, worked out from four court corners the viewer
  // clicks once per gym (the far half court: a 9 m square on the floor).
  let court = null; // [[x, y] x 4] picture fractions, far-left, far-right, centre-right, centre-left
  let courtPick = null; // { pts, mouse, wasPlaying } while clicking the corners
  let courtCheck = null; // { pts, res } helper's answer, drawn for the viewer to confirm
  let courtReq = 0;
  let courtSnapReq = 0;
  let courtBox = null;
  let showCourtUntil = 0;
  let courtLines = null; // the marked court drawn back from the helper's camera
  let orphaned = false;
  let labelRecord;
  let scorePanel = null;
  let scoreText = null;
  let scoreWhy = null;
  let scoreOk = null;
  let scoreCoverage = 0;
  let scoreRewind = null;
  let scoreEvents = [];
  let scoreChanges = null;

  const grab = document.createElement("canvas");
  const grabCtx = grab.getContext("2d");

  // ---------------------------------------------------------------- settings
  chrome.storage.sync.get(VBT_DEFAULTS, (s) => {
    settings = { ...VBT_DEFAULTS, ...s };
    boot();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === "local") {
      const change = changes["labels:" + videoKey()];
      if (change && settings.labelTouches) {
        labelRecord = change.newValue || null;
        renderSide();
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
    if ("labelTouches" in changes) loadLabels();
    if ("skipDead" in changes) {
      if (skipBtn) skipBtn.classList.toggle("vbt-on", !!settings.skipDead);
      if (!settings.skipDead) {
        scoreRewind = null;
        stopFastForward();
      }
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
    scoreRewind = null;
    if (ff) ff.scoreScout = null;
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
        scoreRewind = null;
        if (ff) ff.scoreScout = null;
        setTimeout(() => { if (!connected) reconnect(); }, 3000);
      }
      setStatus();
    } else if (msg.type === "net_result") {
      onNetResult(msg.result, msg.sig);
    } else if (msg.type === "net_sig") {
      onNetSig(msg);
    } else if (msg.type === "court_snap_result") {
      finishCourtSnap(msg.req, msg.corners);
    } else if (msg.type === "court_result") {
      onCourtResult(msg);
    } else if (msg.type === "hello") {
      captureWidth = msg.capture_width || 640;
      helperDetector = msg.detector || null;
      checkExtensionVersion(msg.ext_version);
    } else if (msg.type === "result") {
      inflight = Math.max(0, inflight - 1);
      lastMs = msg.ms;
      framesDone++;
      if (msg.cands) debugInfo = { cands: msg.cands, tracking: msg.tracking, t: msg.t };
      const request = seqTarget.get(msg.seq);
      const store = request?.store || live;
      if (store === live && request?.scout && request.scout === ff) {
        const firstFrame = ff.scoutSpacing.last == null;
        const close = VBT_SCORE.scoutFrame(ff.scoutSpacing, msg.t);
        // Frames further apart than this can let a short rally slip past the
        // scout (scout_skips.py: 3 of 111 rallies at 0.4 s, 7 at 0.8 s), so
        // only a closely sampled skip may keep the score.
        if (!close || (firstFrame && msg.t - ff.floor > 0.6 + 1e-9)) ff.scoreScout = false;
      }
      if (request && !request.scout && store === live && !ff && !recording) {
        observeScore(msg.t, msg.events || []);
      }
      seqTarget.delete(msg.seq);
      applyEvents(msg.events || [], store);
      setStatus();
    }
  }

  function sendConfig() {
    if (!video) return;
    const aspect = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    const c = courtCheck ? courtCheck.pts : courtPick && courtPick.sent ? courtPick.sent : court;
    send({ type: "config", aspect, net, debug: !!settings.showDebug, court: c || null, court_req: courtReq });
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
    } else if (!open.closed && ev.t > open.end + 0.05 && !(open.floorT != null && ev.t > open.floorT - 0.02)) {
      // (Not after the ball hit the floor: the bounce and the catch aren't touches.)
      open.touches++;
      open.end = ev.t;
    }
  }

  function applyEvents(events, store) {
    if (!store.speeds) store.speeds = new Map();
    if (!store.heights) store.heights = new Map();
    for (const ev of events) {
      const id = ev.seg != null ? ev.seg : null;
      switch (ev.type) {
        case "reset":
          if (store === live) store.segments.clear();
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
        case "floor": {
          // The ball came down onto the floor (seen with the court marked): the
          // point's touches end here.
          if (ralliesFrozen(store)) break;
          const list = store === live ? rallyLog : store.rallies;
          const r = [...list].reverse().find((x) => x.t <= ev.t);
          if (r && r.floorT == null) r.floorT = ev.t;
          break;
        }
        case "airborne":
          if (store === live) onAirborne(ev.t);
          break;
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
            shownAt: performance.now(),
          });
          if (!ralliesFrozen(store)) {
            noteRally(store === live ? rallyLog : store.rallies, ev);
            if (store === live) onLiveFlight(ev);
          }
          break;
        case "point": {
          const s = store.segments.get(id);
          if (s && ev.pred) s.pts.push({ t: ev.t, x: ev.x, y: ev.y, pred: true });
          else if (s) {
            // A real sighting replaces the guess for the same moment.
            s.pts = s.pts.filter((q) => !(q.pred && Math.abs(q.t - ev.t) < 1e-4));
            s.pts.push({ t: ev.t, x: ev.x, y: ev.y });
            s.realT = Math.max(s.realT ?? -Infinity, ev.t);
          }
          break;
        }
        case "speed": {
          // Ball speed off the hand, from a 3D fit of the whole flight through
          // the camera worked out from the marked court. It comes as the flight
          // ends. (Older helpers sent guesses without "sd": those aren't shown.)
          if (ev.sd == null) break;
          const kmh = plausibleKmh(ev.label, ev.kmh);
          if (kmh == null) break;
          store.speeds.set(ev.flight, kmh);
          let first = null;
          for (const sg of store.segments.values()) {
            if (sg.flight !== ev.flight) continue;
            sg.kmh = kmh;
            sg.kmhAt = ev.t;
            if (sg.pts.length && (!first || sg.pts[0].t < first.pts[0].t)) first = sg;
          }
          if (first) addSpeedTag(store, first, kmh, ev.t);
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
            const kmh = s ? store.speeds.get(s.flight) : undefined;
            const peak = s ? store.heights.get(s.flight) : undefined;
            const flight = s ? s.flight : ev.t - ev.air_time;
            // A flight first thought to have ended untouched, then touched after all.
            const untouched = (f) => f.flight === flight && f.air == null;
            const early = store.flights.find(untouched) || (store === live ? touchLog.find(untouched) : null);
            if (early) removeRec(store, early);
            const rec = { label: ev.label, air: ev.air_time, t: ev.t, flight, kmh, peak };
            if (s) s.touch = rec;
            addRec(store, rec);
          } else if (s && store.speeds.has(s.flight) && !store.flights.some((f) => f.flight === s.flight)) {
            // The flight ended with no touch seen (a kill, an ace, out of the
            // picture): keep its speed for the lists, with no air time.
            const rec = { label: s.label, air: null, t: ev.t, flight: s.flight, kmh: store.speeds.get(s.flight), peak: store.heights.get(s.flight) };
            s.touch = rec;
            addRec(store, rec);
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
            const counted = !(r && r.floorT != null && s.start > r.floorT - 0.02);
            if (r && r.touches > 1 && counted) r.touches--;
          }
          if (s.touch) removeRec(store, s.touch);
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

  // A touch (or a flight that ended untouched, air null) for the lists, the
  // averages and the CSV. Live touches seen again after a seek count once.
  function statKey(rec) {
    return (rec.air == null ? "end " : "") + rec.label + " " + rec.t.toFixed(1);
  }

  // Did this flight start after the ball had already hit the floor?
  function afterFloor(store, t) {
    const list = store === live ? rallyLog : store.rallies;
    const r = [...list].reverse().find((x) => x.t <= t + 0.05);
    return !!(r && r.floorT != null && t > r.floorT - 0.02);
  }

  function addRec(store, rec) {
    if (afterFloor(store, rec.flight)) return; // a bounce or a catch, not a touch
    store.flights.push(rec);
    if (store !== live) return;
    if (store.flights.length > 6) store.flights.shift();
    const k = statsLog[rec.label] || (statsLog[rec.label] = { n: 0, sum: 0, vn: 0, vsum: 0, hn: 0, hsum: 0, seen: new Set() });
    const key = statKey(rec);
    if (!k.seen.has(key)) {
      k.seen.add(key);
      if (rec.air != null) {
        k.n++;
        k.sum += rec.air;
      }
      if (rec.kmh != null) {
        k.vn++;
        k.vsum += rec.kmh;
      }
      if (rec.peak != null) {
        k.hn++;
        k.hsum += rec.peak;
      }
      touchLog.push(rec);
    }
    renderSide(true);
  }

  function removeRec(store, rec) {
    const i = store.flights.indexOf(rec);
    if (i >= 0) store.flights.splice(i, 1);
    if (store !== live) return;
    const key = statKey(rec);
    const g = touchLog.find((f) => statKey(f) === key);
    const k = statsLog[rec.label];
    if (g) {
      touchLog = touchLog.filter((f) => f !== g);
      if (k && k.seen.has(key)) {
        k.seen.delete(key);
        if (g.air != null) {
          k.n--;
          k.sum -= g.air;
        }
        if (g.kmh != null) {
          k.vn--;
          k.vsum -= g.kmh;
        }
        if (g.peak != null) {
          k.hn--;
          k.hsum -= g.peak;
        }
      }
    }
    renderSide(true);
  }

  // "82 km/h" next to where the flight started, shown as its speed comes in.
  function addSpeedTag(store, seg, kmh, at) {
    const p = seg.pts[Math.min(seg.pts.length - 1, 2)];
    store.tags = (store.tags || []).filter((g) => g.flight !== seg.flight);
    store.tags.push({ flight: seg.flight, label: seg.label, x: p.x, y: p.y, kmh, at });
    if (store === live && store.tags.length > 8) store.tags.shift();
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
    courtLayer = el("canvas", "vbt-court-layer");
    container.appendChild(courtLayer);
    courtCtx = courtLayer.getContext("2d");

    // Version, always shown top left, so an old install is never used by accident.
    verEl = el("div", "vbt-version", `v${chrome.runtime.getManifest().version}`);
    container.appendChild(verEl);

    hud = el("div", "vbt-hud");
    statusEl = el("span", "vbt-pill");
    const netBtn = el("button", "vbt-btn", "Set net");
    netBtn.title = "Click the two ends of the net on the video";
    netBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startPicking();
    });
    const autoBtn = el("button", "vbt-btn", "Auto net");
    autoBtn.title = "Find the net automatically";
    autoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (netFromMem) forgetMem(netFromMem); // not happy with the remembered one
      netDetect = { tries: 0, results: [], busy: false, gaveUp: false, nextAt: 0, forced: true };
      flashStatus("Looking for the net…", 4000);
    });
    const courtBtn = el("button", "vbt-btn", "Mark court");
    courtBtn.title = "For ball speeds: click the 4 corners of the far half of the court (once per gym)";
    courtBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      startCourtPick();
    });
    skipBtn = el("button", "vbt-btn", "Rallies only");
    skipBtn.title = "Skip the time between points (G). Fast-forwards until the next serve.";
    skipBtn.classList.toggle("vbt-on", !!settings.skipDead);
    skipBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      setSkipDead(!settings.skipDead);
    });
    hud.append(statusEl, netBtn, autoBtn, courtBtn, skipBtn);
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

    courtBox = el("div", "vbt-ask vbt-court");
    container.appendChild(courtBox);

    v.addEventListener("seeking", onSeek);
    v.addEventListener("ended", onScoutEnded);
    v.addEventListener("loadedmetadata", onNewMedia);
    loadVideoData();
    renderSide(true);
    setStatus();
    scheduleFrame();
  }

  function detach() {
    if (!video) return;
    if (picking) stopPicking();
    if (courtPick || courtCheck) stopCourtPick(false);
    video.removeEventListener("seeking", onSeek);
    video.removeEventListener("ended", onScoutEnded);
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
    for (const n of [canvas, courtLayer, verEl, hud, side, netAsk, cardEl, courtBox]) n && n.remove();
    courtLayer = courtCtx = verEl = null;
    video = canvas = ctx = hud = side = statusEl = netAsk = cardEl = skipBtn = courtBox = null;
    scorePanel = scoreText = scoreWhy = scoreOk = null;
    netAskText = netYesBtn = netNoBtn = null;
    live = newStore();
    rallyLog = [];
    statsLog = {};
    touchLog = [];
  }

  function onSeek() {
    if (ownSeek) ownSeek = false;
    else {
      scoreRewind = null;
      if (ff && !recording) stopFastForward(); // the viewer took over
      ffCheck = null;
    }
    ffPending = null;
    lastLiveFlight = null;
    live = newStore();
    lastCaptureMode = null; // the next live frame resets the tracker
    renderSide(true);
  }

  function onNewMedia() {
    live = newStore();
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

  chrome.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg?.type === "label_video") respond({ videoId: video && videoKey() });
  });

  function loadLabels() {
    labelRecord = undefined;
    if (!video || !settings.labelTouches) return;
    const id = videoKey();
    const key = "labels:" + id;
    chrome.storage.local.get(key, (data) => {
      if (!video || !settings.labelTouches || id !== videoKey()) return;
      labelRecord = data[key] || null;
      renderSide();
    });
  }

  function loadVideoData() {
    const key = videoKey();
    loadLabels();
    scoreEvents = [];
    scoreCoverage = 0;
    scoreRewind = null;
    scoreChanges = null;
    chrome.storage.local.get("score:" + key, (data) => {
      if (!video || key !== videoKey()) return;
      scoreChanges = data["score:" + key]?.changes || [];
      refreshScore();
    });
    court = null;
    courtLines = null;
    chrome.storage.local.get(["net:" + key, "cache:" + key, "court:" + key], (o) => {
      if (key !== videoKey()) return;
      const sc = o["court:" + key];
      court = sc && Array.isArray(sc.c) && sc.c.length === 4 ? sc.c : null;
      const saved = o["net:" + key];
      net = saved ? (Array.isArray(saved) ? saved : saved.p) : null;
      netAuto = !!(saved && saved.auto);
      netFromMem = (saved && saved.mem) || null;
      netAlts = (saved && saved.alts) || [];
      stopChoosing();
      netDetect = { tries: 0, results: [], busy: false, gaveUp: false, nextAt: 0 };
      if (net && netAuto && !saved.ok) showNetAsk();
      else hideNetAsk();
      // Free space used by scans from older versions.
      if (o["cache:" + key]) chrome.storage.local.remove("cache:" + key);
      sendConfig();
      setStatus();
    });
  }

  function observeScore(t, events) {
    const result = VBT_SCORE.scoutResult(scoreRewind, t, events);
    if (result === "waiting") {
      scoreRewind.last = Math.max(scoreRewind.last, t);
      return;
    }
    scoreRewind = null;
    if (result !== "covered" && t > scoreCoverage + 1.5) {
      VBT_SCORE.add(scoreEvents, { type: "score_gap", t: scoreCoverage + 1.5, why: "untracked video" });
    }
    scoreCoverage = Math.max(scoreCoverage, t);
    for (const event of events) {
      if (["serve_start", "serve_side", "serve_void", "serve_unvoid", "rally_end", "rally_resume", "score_gap"].includes(event.type)) {
        VBT_SCORE.add(scoreEvents, event);
      }
    }
  }

  function scoreAt(t) {
    const observations = t > scoreCoverage + 1.5
      ? [...scoreEvents, { type: "score_gap", t: scoreCoverage + 1.5, why: "untracked video" }]
      : scoreEvents;
    const result = VBT_SCORE.at(t, observations, scoreChanges || []);
    if (!scoreChanges) result.unknown = true;
    return result;
  }

  function refreshScore() {
    if (!settings.showScore || !video || !scoreText) return;
    const current = scoreAt(video.currentTime);
    const text = VBT_SCORE.display(current);
    if (scoreText.textContent !== text) scoreText.textContent = text;
    scoreText.title = current.reason || (current.pending ? "Point over: the next serve gives it to the serving side" : current.confidence);
    if (scoreOk) scoreOk.style.display = current.unsure && !current.unknown ? "" : "none";
    if (scoreWhy) {
      scoreWhy.textContent = current.unknown ? ""
        : current.dropped ? "Who won the last point? Press , (near) or . (far). Ignore if no point ended."
        : current.unsure ? current.reason + ". Fix it with the buttons below if it's wrong." : "";
      scoreWhy.style.display = scoreWhy.textContent ? "" : "none";
      scoreWhy.classList.toggle("vbt-score-ask", !!current.dropped && !current.unknown);
    }
  }

  function saveScore(change) {
    if (!video || !scoreChanges || !Number.isFinite(video.currentTime)) return;
    const key = "score:" + videoKey();
    scoreChanges.push({ t: video.currentTime, ...change });
    chrome.storage.local.set({ [key]: { changes: scoreChanges } }, () => {
      if (chrome.runtime.lastError) flashStatus("Could not save the score", 1800);
    });
    refreshScore();
  }

  function makeScorePanel() {
    scorePanel = el("section", "vbt-score");
    scorePanel.addEventListener("keydown", e => e.stopPropagation());
    scorePanel.addEventListener("click", e => e.stopPropagation());
    scoreText = el("div", "vbt-score-value");
    scoreText.setAttribute("aria-live", "polite");
    scorePanel.appendChild(scoreText);
    scoreWhy = el("div", "vbt-score-why");
    scorePanel.appendChild(scoreWhy);
    const controls = el("div", "vbt-score-controls");
    const button = (label, description, action) => {
      const b = el("button", "vbt-btn", label);
      b.type = "button";
      b.title = description;
      b.setAttribute("aria-label", description);
      b.addEventListener("click", action);
      return b;
    };
    for (const side of ["near", "far"]) {
      const name = side === "near" ? "Near" : "Far";
      for (const delta of [1, -1]) {
        controls.appendChild(button(name + (delta > 0 ? " +" : " −"), name + (delta > 0 ? " plus one" : " minus one"),
          () => saveScore({ type: "adjust", side, delta })));
      }
    }
    controls.appendChild(button("Swap sides", "Swap sides", () => saveScore({ type: "swap" })));
    scoreOk = button("Score is right", "The score shown is right: clear the question mark", () => saveScore({ type: "ok" }));
    controls.appendChild(scoreOk);
    scorePanel.appendChild(controls);
    const form = el("form", "vbt-score-controls");
    const input = (label) => {
      const box = el("input");
      box.type = "number";
      box.min = "0";
      box.step = "1";
      box.required = true;
      box.placeholder = label;
      box.setAttribute("aria-label", label + " score");
      form.appendChild(box);
      return box;
    };
    const near = input("Near");
    const far = input("Far");
    const apply = el("button", "vbt-btn", "Set score");
    form.appendChild(apply);
    form.addEventListener("submit", e => {
      e.preventDefault();
      if ([near, far].every(box => Number.isSafeInteger(box.valueAsNumber) && box.valueAsNumber >= 0)) {
        saveScore({ type: "set", near: near.valueAsNumber, far: far.valueAsNumber });
        form.reset();
      }
    });
    scorePanel.appendChild(form);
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
    showNetUntil = performance.now() + 2500;
    sendConfig();
    send({ type: "reset" });
    lastCaptureMode = null;
    flashStatus("Net set ✓");
  }

  // ------------------------------------------------------ court marking
  // Four clicks, with a magnifier under the pointer and a little court map
  // showing which corner is next. The helper works out the camera and draws
  // every court line back over the video: if they sit on the real lines, the
  // camera is right and speeds can be trusted.
  const CORNER_NAMES = [
    "far left corner: left sideline meets the far end line",
    "far right corner: right sideline meets the far end line",
    "right end of the centre line, under the net",
    "left end of the centre line, under the net",
  ];

  function startCourtPick() {
    if (!video || !canvas) return;
    if (!connected) return flashStatus("Start the helper app first", 3000);
    if (picking) stopPicking();
    const wasPlaying = courtPick ? courtPick.wasPlaying : courtCheck ? courtCheck.wasPlaying : !video.paused;
    courtCheck = null;
    removeCheckListeners();
    courtPick = { pts: [], mouse: null, wasPlaying };
    video.pause(); // a still picture to click on
    for (const t of PICK_EVENTS) window.addEventListener(t, onCourtEvent, true);
    window.addEventListener("pointermove", onCourtMove, true);
    window.addEventListener("keydown", onCourtKey, true);
    hud.classList.add("vbt-attn");
    renderCourtBox();
  }

  function stopCourtPick(resume = true) {
    const was = courtPick || courtCheck;
    const play = courtPick ? courtPick.wasPlaying : courtCheck ? courtCheck.wasPlaying : false;
    courtPick = null;
    courtCheck = null;
    for (const t of PICK_EVENTS) window.removeEventListener(t, onCourtEvent, true);
    window.removeEventListener("pointermove", onCourtMove, true);
    window.removeEventListener("keydown", onCourtKey, true);
    removeCheckListeners();
    if (container) container.style.cursor = "";
    if (courtBox) courtBox.classList.remove("vbt-show");
    hud && hud.classList.remove("vbt-attn");
    if (was) sendConfig(); // back to the court in use (or none)
    if (resume && play && video) video.play().catch(() => {});
    setStatus();
  }

  function courtXY(e) {
    const r = canvas.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height];
  }

  function onCourtMove(e) {
    if (!courtPick || !canvas) return;
    const [x, y] = courtXY(e);
    courtPick.mouse = x >= 0 && x <= 1 && y >= 0 && y <= 1 ? [x, y] : null;
  }

  function onCourtEvent(e) {
    if (!courtPick || !canvas) return;
    if ((courtBox && courtBox.contains(e.target)) || (hud && hud.contains(e.target))) return;
    const [x, y] = courtXY(e);
    if (x < 0 || x > 1 || y < 0 || y > 1) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    const pts = courtPick.pts;
    if (e.type === "pointerdown" && pts.length < 4) {
      pts.push([x, y]);
      renderCourtBox();
      return;
    }
    // Send on the click that ends the fourth press, so none of it reaches YouTube.
    if (e.type === "click" && pts.length === 4 && !courtPick.sent && !courtPick.snapReq) {
      const req = ++courtSnapReq;
      courtPick.snapReq = req;
      const jpeg = grabJpeg(video.videoWidth);
      if (connected && jpeg && send({ type: "court_snap", req, corners: pts, jpeg })) {
        setTimeout(() => finishCourtSnap(req), 1200);
        renderCourtBox();
      } else {
        finishCourtSnap(req);
      }
    }
  }

  function finishCourtSnap(req, corners) {
    if (!courtPick || courtPick.snapReq !== req) return;
    courtPick.snapReq = null;
    const clicks = courtPick.pts.map(p => [...p]);
    courtPick.sent = clicks.map((p, i) => {
      const next = corners?.[i];
      if (!Array.isArray(next) || next.length !== 2 || next.some(v => !Number.isFinite(v) || v < 0 || v > 1)) return p;
      const distance = Math.hypot((next[0] - p[0]) * video.videoWidth, (next[1] - p[1]) * video.videoHeight);
      return distance > 0.05 && distance <= 12.000001 ? next : p;
    });
    courtPick.original = clicks;
    courtReq++;
    sendConfig();
    renderCourtBox();
  }

  function onCourtKey(e) {
    if (!courtPick && !courtCheck) return;
    const k = e.key;
    if (k === "Escape") {
      e.stopPropagation();
      e.preventDefault();
      return stopCourtPick();
    }
    if (courtCheck) return nudgeCheckCorner(e);
    if (!courtPick) return;
    if (k === "Backspace" || ((k === "z" || k === "Z") && (e.ctrlKey || e.metaKey))) {
      e.stopPropagation();
      e.preventDefault();
      return undoCorner();
    }
    // Arrow keys nudge the last corner by one video pixel (Shift: five).
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[k];
    const last = courtPick.pts[courtPick.pts.length - 1];
    if (!d || !last || courtPick.sent || courtPick.snapReq) return;
    e.stopPropagation();
    e.preventDefault();
    const step = e.shiftKey ? 5 : 1;
    last[0] = Math.min(1, Math.max(0, last[0] + (d[0] * step) / (video.videoWidth || 1280)));
    last[1] = Math.min(1, Math.max(0, last[1] + (d[1] * step) / (video.videoHeight || 720)));
  }

  function undoCorner() {
    if (!courtPick || courtPick.sent || courtPick.snapReq) return;
    courtPick.pts.pop();
    renderCourtBox();
  }

  function onCourtResult(msg) {
    if (msg.req !== courtReq) return; // a court sent with an ordinary config
    if (msg.ok) courtLines = msg.lines ? { lines: msg.lines, net: msg.net_lines || [] } : null;
    if (courtCheck && !courtPick) {
      // A corner was dragged: redraw the court from the new corners, or put
      // the corner back if they no longer fit a court.
      courtCheck.pending = false;
      if (msg.ok) {
        courtCheck.res = msg;
        courtCheck.good = courtCheck.pts;
        courtCheck.error = null;
      } else {
        courtCheck.pts = courtCheck.good;
        courtCheck.error = "That doesn't fit a court, so the corner went back. Try again.";
        courtReq++;
        sendConfig();
      }
      renderCourtBox();
      return;
    }
    if (!courtPick || !courtPick.sent) return;
    if (!msg.ok && courtPick.original && courtPick.sent.some((p, i) => p !== courtPick.original[i])) {
      courtPick.sent = courtPick.original;
      courtReq++;
      sendConfig();
      return;
    }
    if (!msg.ok) {
      courtPick.pts = [];
      courtPick.sent = null;
      courtPick.error = msg.error || "Those corners didn't work. Try again.";
      renderCourtBox();
      return;
    }
    courtCheck = { pts: courtPick.sent, good: courtPick.sent, original: courtPick.original, res: msg, wasPlaying: courtPick.wasPlaying, sel: null, drag: null };
    courtPick = null;
    for (const t of PICK_EVENTS) window.removeEventListener(t, onCourtEvent, true);
    window.removeEventListener("pointermove", onCourtMove, true);
    for (const t of CHECK_EVENTS) window.addEventListener(t, onCheckEvent, true);
    renderCourtBox();
  }

  function confirmCourt() {
    if (!courtCheck || courtCheck.pending || courtCheck.drag) return;
    court = courtCheck.pts;
    const key = videoKey();
    chrome.storage.local.set({ ["court:" + key]: { c: court } });
    // Remember it with this gym's net, for later videos from the same spot.
    const m = netMem.find((x) => x.vk === key || x.id === netFromMem);
    if (m && net) {
      m.court = moveWithNet(court, net, m.p);
      saveMem();
    } else if (net) rememberNet(net);
    showCourtUntil = performance.now() + 2500;
    stopCourtPick();
    flashStatus("Court marked ✓ Ball speeds on", 4500);
    renderSide(true);
  }

  function forgetCourt() {
    court = null;
    courtLines = null;
    chrome.storage.local.remove("court:" + videoKey());
    const m = netMem.find((x) => x.vk === videoKey() || x.id === netFromMem);
    if (m && m.court) {
      delete m.court;
      saveMem();
    }
    stopCourtPick();
    flashStatus("Court cleared: no ball speeds", 3000);
    renderSide(true);
  }

  // Move points along with the net: the same turn, zoom and shift that takes
  // net a to net b (a camera put back in nearly the same spot).
  function moveWithNet(pts, a, b) {
    if (!a || !b) return pts.map((p) => [...p]);
    const A = video && video.videoWidth ? video.videoWidth / video.videoHeight : 16 / 9;
    const c = (p) => [p[0] * A, p[1]];
    const [a0, a1, b0, b1] = [c(a[0]), c(a[1]), c(b[0]), c(b[1])];
    const da = [a1[0] - a0[0], a1[1] - a0[1]];
    const db = [b1[0] - b0[0], b1[1] - b0[1]];
    const n = da[0] * da[0] + da[1] * da[1] || 1;
    // s = db / da as complex numbers
    const sr = (db[0] * da[0] + db[1] * da[1]) / n;
    const si = (db[1] * da[0] - db[0] * da[1]) / n;
    return pts.map((p) => {
      const q = [c(p)[0] - a0[0], c(p)[1] - a0[1]];
      const x = b0[0] + sr * q[0] - si * q[1];
      const y = b0[1] + si * q[0] + sr * q[1];
      return [x / A, y];
    });
  }

  function courtMap(next, done) {
    // A court seen from behind the near end line; the far half is on top.
    const C = [[35, 8], [85, 8], [96, 44], [24, 44]];
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 120 100");
    svg.setAttribute("class", "vbt-map");
    const add = (tag, attrs) => {
      const n = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
      svg.appendChild(n);
      return n;
    };
    const line = (x1, y1, x2, y2, cls = "ln") => add("line", { x1, y1, x2, y2, class: cls });
    line(35, 8, 85, 8);
    line(35, 8, 4, 96);
    line(85, 8, 116, 96);
    line(4, 96, 116, 96);
    line(24, 44, 96, 44);
    line(30, 26, 90, 26, "ln thin"); // far attack line
    line(18, 61, 102, 61, "ln thin"); // near attack line
    add("rect", { x: 22, y: 33, width: 76, height: 8, class: "net" });
    add("path", { d: "M35 8 L85 8 L96 44 L24 44 Z", class: "half" });
    C.forEach(([x, y], i) => {
      const cls = i === next ? "dot next" : i < done ? "dot done" : "dot";
      add("circle", { cx: x, cy: y, r: i === next ? 6.5 : 5, class: cls });
      const t = add("text", { x, y: y + 2.6, class: "num" });
      t.textContent = String(i + 1);
    });
    return svg;
  }

  function renderCourtBox() {
    if (!courtBox) return;
    courtBox.textContent = "";
    courtBox.classList.add("vbt-show");
    const btn = (text, fn, title) => {
      const b = el("button", "vbt-btn", text);
      if (title) b.title = title;
      b.addEventListener("mousedown", (e) => e.stopPropagation());
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        e.preventDefault();
        fn();
      });
      return b;
    };
    const textCol = el("div", "vbt-court-text");
    const buttons = el("div", "vbt-court-btns");
    if (courtCheck) {
      const r = courtCheck.res;
      courtBox.appendChild(courtMap(-1, 4));
      textCol.append(
        el("div", "big", "Do the yellow lines sit on the court's lines?"),
        el("div", null, "All of them, including the near half and the 3 m lines. If some are off, drag the corner that's wrong (arrow keys then nudge it a pixel at a time)."),
        el("div", "dim", `Camera ${r.height_m} m up, ${r.behind_net_m} m behind the net · net ${r.net_height === 2.24 ? "2.24 m (women)" : "2.43 m (men)"}`)
      );
      if (courtCheck.original && courtCheck.pts.some((p, i) => p !== courtCheck.original[i])) {
        textCol.appendChild(el("div", "dim", "Hollow circles mark your clicks. The filled dots show the adjusted corners."));
      }
      if (courtCheck.pending) textCol.appendChild(el("div", "dim", "Redrawing the court…"));
      if (courtCheck.error) textCol.appendChild(el("div", "err", courtCheck.error));
      const yes = btn("Yes, use it", confirmCourt);
      yes.disabled = !!(courtCheck.pending || courtCheck.drag);
      buttons.append(yes);
      if (courtCheck.original && courtCheck.pts.some((p, i) => p !== courtCheck.original[i])) {
        buttons.append(btn("Use original clicks", () => {
          const { original, wasPlaying } = courtCheck;
          courtCheck = null;
          courtPick = { pts: original, sent: original, original, wasPlaying };
          courtReq++;
          sendConfig();
          renderCourtBox();
        }));
      }
      buttons.append(btn("Redo", startCourtPick), btn("Cancel", () => stopCourtPick()));
    } else if (courtPick) {
      const n = courtPick.pts.length;
      courtBox.appendChild(courtMap(n < 4 ? n : -1, n));
      if (courtPick.snapReq) textCol.append(el("div", "big", "Checking for painted lines…"));
      else if (courtPick.sent) textCol.append(el("div", "big", "Working out the camera…"));
      else {
        textCol.append(
          el("div", "big", `Click corner ${n + 1} of 4`),
          el("div", null, CORNER_NAMES[n]),
          el("div", "dim", "Click the outside edge of the lines. Arrow keys nudge the last click; Backspace undoes it.")
        );
        if (courtPick.error) textCol.appendChild(el("div", "err", courtPick.error));
      }
      if (n && !courtPick.sent && !courtPick.snapReq) buttons.append(btn("Undo", undoCorner));
      if (court && !n) buttons.append(btn("Clear court", forgetCourt, "Stop showing ball speeds for this video"));
      buttons.append(btn("Cancel", () => stopCourtPick()));
    }
    courtBox.append(textCol, buttons);
  }

  // Corners clicked so far, the outline between them and a magnifier.
  // ------------------------------------------ dragging corners to fix them
  // While the viewer checks the drawn court, each corner is a handle: press
  // and drag it onto the real corner (with the magnifier), or nudge the last
  // one with the arrow keys. The helper redraws the court after each change.
  const CHECK_EVENTS = ["pointerdown", "pointermove", "pointerup", "pointercancel", "mousedown", "mouseup", "click", "dblclick"];
  const HANDLE_PX = 16; // how close (CSS px) a press must be to grab a corner

  function removeCheckListeners() {
    for (const t of CHECK_EVENTS) window.removeEventListener(t, onCheckEvent, true);
  }

  function nearestHandle(e) {
    const r = canvas.getBoundingClientRect();
    let best = null;
    let bestD = HANDLE_PX;
    courtCheck.pts.forEach((p, i) => {
      const d = Math.hypot(r.left + p[0] * r.width - e.clientX, r.top + p[1] * r.height - e.clientY);
      if (d <= bestD) {
        best = i;
        bestD = d;
      }
    });
    return best;
  }

  function onCheckEvent(e) {
    if (!courtCheck || !canvas) return;
    const drag = courtCheck.drag;
    if (!drag && ((courtBox && courtBox.contains(e.target)) || (hud && hud.contains(e.target)))) return;
    const [x, y] = courtXY(e);
    const inside = x >= 0 && x <= 1 && y >= 0 && y <= 1;
    if (e.type === "pointermove") {
      if (drag) {
        const nx = Math.min(1, Math.max(0, x + drag.off[0]));
        const ny = Math.min(1, Math.max(0, y + drag.off[1]));
        courtCheck.pts = courtCheck.pts.map((p, i) => (i === drag.i ? [nx, ny] : p));
        e.stopImmediatePropagation();
        e.preventDefault();
      } else if (container) {
        container.style.cursor = inside && nearestHandle(e) != null ? "grab" : "";
      }
      return;
    }
    if (!drag && !inside) return;
    // Nothing on the video reaches YouTube while checking (a click would play it).
    e.stopImmediatePropagation();
    e.preventDefault();
    if (e.type === "pointerdown") {
      const i = nearestHandle(e);
      if (i == null) return;
      const p = courtCheck.pts[i];
      courtCheck.drag = { i, off: [p[0] - x, p[1] - y] };
      courtCheck.sel = i;
      courtCheck.error = null;
      if (container) container.style.cursor = "grabbing";
      renderCourtBox();
    } else if ((e.type === "pointerup" || e.type === "pointercancel") && drag) {
      courtCheck.drag = null;
      if (container) container.style.cursor = "grab";
      if (courtCheck.pts[drag.i] !== courtCheck.good[drag.i]) resolveCheck();
      else renderCourtBox();
    }
  }

  // Arrow keys nudge the last dragged corner by one video pixel (Shift: five).
  function nudgeCheckCorner(e) {
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    const i = courtCheck.sel;
    if (!d || i == null || courtCheck.drag) return;
    e.stopPropagation();
    e.preventDefault();
    const step = e.shiftKey ? 5 : 1;
    const p = courtCheck.pts[i];
    const q = [
      Math.min(1, Math.max(0, p[0] + (d[0] * step) / (video.videoWidth || 1280))),
      Math.min(1, Math.max(0, p[1] + (d[1] * step) / (video.videoHeight || 720))),
    ];
    courtCheck.pts = courtCheck.pts.map((r, j) => (j === i ? q : r));
    clearTimeout(courtCheck.nudgeT);
    courtCheck.nudgeT = setTimeout(resolveCheck, 250);
  }

  function resolveCheck() {
    if (!courtCheck) return;
    // Corners placed by hand are the viewer's call: no more "original clicks".
    courtCheck.original = null;
    courtCheck.pending = true;
    courtReq++;
    sendConfig();
    renderCourtBox();
  }

  function drawCornerHandles(W, H, dpr) {
    const c = courtCheck;
    c.pts.forEach((p, i) => {
      const on = c.sel === i;
      ctx.beginPath();
      ctx.arc(p[0] * W, p[1] * H, (on ? 8 : 7) * dpr, 0, Math.PI * 2);
      ctx.fillStyle = on ? "rgba(255,212,0,0.45)" : "rgba(255,212,0,0.2)";
      ctx.fill();
      ctx.lineWidth = 2 * dpr;
      ctx.strokeStyle = on ? "#fff" : "rgba(255,255,255,0.85)";
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(p[0] * W, p[1] * H, 1.5 * dpr, 0, Math.PI * 2);
      ctx.fillStyle = "#fff";
      ctx.fill();
    });
    if (c.drag) drawLens(c.pts[c.drag.i], W, H, dpr);
  }

  // Everything for marking the court is drawn on its own layer above the
  // player, before the tracers, so nothing YouTube shows over a paused video
  // and no error in the tracer drawing can hide it.
  function drawCourtLayer(W, H, dpr) {
    if (!courtLayer) return;
    const main = ctx;
    ctx = courtCtx;
    try {
      if (courtCheck) {
        drawCourtLines({ lines: courtCheck.res.lines || [], net: courtCheck.res.net_lines || [] }, W, H, dpr);
        if (!courtCheck.drag) drawCornerMoves(W, H, dpr);
        drawCornerHandles(W, H, dpr);
      } else if (courtLines && court && performance.now() < showCourtUntil) drawCourtLines(courtLines, W, H, dpr);
      if (courtPick) drawCourtPick(W, H, dpr);
    } finally {
      ctx = main;
    }
  }

  function drawCornerMoves(W, H, dpr) {
    if (!courtCheck.original) return;
    ctx.save();
    ctx.strokeStyle = "#fff";
    ctx.fillStyle = "#ffe06a";
    ctx.lineWidth = 1.5 * dpr;
    courtCheck.pts.forEach((p, i) => {
      const click = courtCheck.original[i];
      if (p === click) return;
      ctx.beginPath();
      ctx.arc(click[0] * W, click[1] * H, 4 * dpr, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(click[0] * W, click[1] * H);
      ctx.lineTo(p[0] * W, p[1] * H);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(p[0] * W, p[1] * H, 3 * dpr, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.restore();
  }

  function drawCourtPick(W, H, dpr) {
    const pts = courtPick.pts;
    ctx.lineWidth = 2 * dpr;
    ctx.strokeStyle = "rgba(255,212,0,0.95)";
    ctx.fillStyle = "rgba(255,212,0,0.95)";
    if (pts.length > 1) {
      ctx.beginPath();
      pts.forEach((p, i) => (i ? ctx.lineTo(p[0] * W, p[1] * H) : ctx.moveTo(p[0] * W, p[1] * H)));
      if (pts.length === 4) ctx.closePath();
      ctx.stroke();
    }
    for (const p of pts) {
      ctx.beginPath();
      ctx.arc(p[0] * W, p[1] * H, 3 * dpr, 0, Math.PI * 2);
      ctx.fill();
    }
    const m = courtPick.mouse || (pts.length ? pts[pts.length - 1] : null);
    if (!m || courtPick.sent) return;
    drawLens(m, W, H, dpr);
  }

  function drawLens(m, W, H, dpr) {
    if (!video.videoWidth) return;
    // Magnifier: 4x around the pointer, beside it and away from the
    // instructions at the top, so it covers neither.
    const R = 70 * dpr;
    const zoom = 4;
    const cx = Math.min(W - R - 4, Math.max(R + 4, m[0] * W + (m[0] > 0.7 ? -R - 30 * dpr : R + 30 * dpr)));
    const cy = Math.min(H - R - 4, Math.max(R + 4, m[1] * H + (m[1] < 0.55 ? R + 20 * dpr : -R - 20 * dpr)));
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    const sw = ((2 * R) / zoom) * (vw / W);
    const sh = ((2 * R) / zoom) * (vh / H);
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.clip();
    try {
      ctx.drawImage(video, m[0] * vw - sw / 2, m[1] * vh - sh / 2, sw, sh, cx - R, cy - R, 2 * R, 2 * R);
    } catch (err) {
      ctx.fillStyle = "#222";
      ctx.fillRect(cx - R, cy - R, 2 * R, 2 * R);
    }
    ctx.strokeStyle = "rgba(255,212,0,0.9)";
    ctx.lineWidth = 1 * dpr;
    ctx.beginPath();
    ctx.moveTo(cx - R, cy);
    ctx.lineTo(cx - 5 * dpr, cy);
    ctx.moveTo(cx + 5 * dpr, cy);
    ctx.lineTo(cx + R, cy);
    ctx.moveTo(cx, cy - R);
    ctx.lineTo(cx, cy - 5 * dpr);
    ctx.moveTo(cx, cy + 5 * dpr);
    ctx.lineTo(cx, cy + R);
    ctx.stroke();
    ctx.restore();
    ctx.lineWidth = 2 * dpr;
    ctx.strokeStyle = "rgba(255,255,255,0.9)";
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.stroke();
  }

  function drawCourtLines(lines, W, H, dpr) {
    ctx.lineWidth = 2 * dpr;
    ctx.setLineDash([]);
    const poly = (pl) => {
      ctx.beginPath();
      pl.forEach((p, i) => (i ? ctx.lineTo(p[0] * W, p[1] * H) : ctx.moveTo(p[0] * W, p[1] * H)));
      ctx.stroke();
    };
    ctx.strokeStyle = "rgba(255,212,0,0.95)";
    for (const pl of lines.lines) poly(pl);
    ctx.strokeStyle = "rgba(0,229,255,0.95)";
    for (const pl of lines.net) poly(pl);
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
        if (m.court && !court) {
          // Same gym: the court is where it was, moved as much as the net moved.
          court = moveWithNet(m.court, m.p, result.net);
          chrome.storage.local.set({ ["court:" + videoKey()]: { c: court, mem: m.id } });
          sendConfig();
        }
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
    const old = netMem.find((m) => m.vk === key);
    netMem = netMem.filter((m) => m.vk !== key);
    const entry = { id: Date.now(), p, sig, vk: key, at: Date.now() };
    if (key === videoKey() && court) entry.court = court;
    else if (old && old.court) entry.court = moveWithNet(old.court, old.p, p);
    netMem.unshift(entry);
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
    const scout = ff && !ff.needEnd && store === live ? ff : null;
    seqTarget.set(s, { store, scout });
    if (seqTarget.size > 500) seqTarget.delete(seqTarget.keys().next().value);
    inflight++;
    lastSendAt = performance.now();
    return send({ type: "frame", t, seq: s, jpeg: data, scout: !!scout });
  }

  function onFrame(t) {
    maybeDetectNet();
    if (!settings.enabled || !connected || protectedVideo || !video || video.paused) return;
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
    // Guessed points (ball hidden, kept on its gravity path) don't shape the curve.
    for (const s of segs) for (const p of s.pts) if (p.t <= now + 0.02 && !p.pred) pts.push(p);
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


  function draw() {
    requestAnimationFrame(draw);
    if (!video || !canvas) return;
    checkReplay();
    checkRecording();
    checkClipPreview();
    checkFastForward();
    checkPendingSkip();
    checkScoutResume();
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
    if (courtLayer) {
      if (courtLayer.width !== W || courtLayer.height !== H) {
        courtLayer.width = W;
        courtLayer.height = H;
      }
      Object.assign(courtLayer.style, { left: canvas.style.left, top: canvas.style.top, width: canvas.style.width, height: canvas.style.height });
      courtCtx.clearRect(0, 0, W, H);
      drawCourtLayer(W, H, dpr);
    }
    if (!settings.enabled) return;

    const now = video.currentTime;
    const store = live;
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
      if (settings.showTracers === false) continue;
      const k = pieceOf(s);
      if (!fits.has(k)) fits.set(k, fitFlight(flightPts.get(k), now));
      const fit = fits.get(k);
      const last = s.pts[s.pts.length - 1];
      // Open live segments run slightly ahead of the last detection to stay on the ball.
      // While the ball is hidden (behind a player at a touch) the line stops at
      // the last real sighting instead of following a guessed path through
      // their body. Once the touch is found, it runs to the touch point.
      const ahead = store === live && s.end == null ? 0.04 : 0;
      const lastReal = s.realT ?? last.t;
      let t1 = Math.min(now, s.end != null ? s.end : lastReal + ahead);
      // A flight the helper confirmed late (after a touch it waits for a few
      // sightings) sweeps in over a moment instead of popping in whole.
      if (store === live && s.shownAt != null) {
        const grow = (performance.now() - s.shownAt) / CATCH_UP_MS;
        if (grow < 1) t1 = Math.min(t1, s.pts[0].t + Math.max(0, t1 - s.pts[0].t) * grow);
      }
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
    if (settings.showSpeed && settings.showTracers !== false) {
      drawSpeedTags(store, now, W, H, dpr, r.height, hiddenTypes);
      drawPeakTags(store, now, W, H, dpr, r.height, hiddenTypes);
    }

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
    refreshScore();
    if (!statusEl || picking || performance.now() < flashUntil) return;
    if (courtPick || courtCheck) {
      statusEl.textContent = "Marking the court · Esc to cancel";
      return;
    }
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
    } else if (!connected) {
      dot = "bad";
      text = "Helper app not running";
    } else {
      dot = "ok";
      text = "Tracing" + (lastMs != null ? ` · ${Math.round(lastMs)} ms` : "") + (net ? (netAuto ? " · net (auto) ✓" : " · net ✓") : " · no net set") + (court ? " · court ✓" : "");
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
    return live.flights.slice(-4).reverse();
  }

  function currentRallies() {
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
    for (const g of store.tags || []) {
      if (hiddenTypes.includes(g.label)) continue;
      const age = now - g.at;
      if (age < 0 || age > SPEED_TAG_SEC) continue;
      const a = Math.min(1, age / 0.1, (SPEED_TAG_SEC - age) / 0.4);
      const x = g.x * W + 8 * dpr;
      const y = g.y * H - 6 * dpr;
      const text = `${g.kmh} km/h`;
      ctx.globalAlpha = a;
      ctx.strokeStyle = "rgba(0,0,0,0.75)";
      ctx.strokeText(text, x, y);
      ctx.fillStyle = VBT_COLORS[g.label] || "#fff";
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

  // When did this rally's last flight end?
  function rallyEnd(store, r, list) {
    if (r.endT != null) return r.endT;
    const next = list.find((x) => x.t > r.t + 0.5);
    let end = r.end;
    for (const sg of store.segments.values()) {
      if (sg.flight >= r.t - 0.05 && (!next || sg.flight < next.t - 0.05) && sg.end != null) end = Math.max(end, sg.end);
    }
    if (r.closed || next) r.endT = end;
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
    if (!settings.showCard || !container || recording) return;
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
    if (settings.showScore) cardEl.append(el("div", "c2 vbt-card-score", VBT_SCORE.display(scoreAt(endT))));
    if (line2.length) cardEl.append(el("div", "c2", line2.join(" · ")));
    cardEl.classList.add("vbt-show");
    clearTimeout(cardEl._t);
    cardEl._t = setTimeout(() => cardEl && cardEl.classList.remove("vbt-show"), 4500);
  }

  // ------------------------------------------- rallies only (skip dead time)
  // Readings no player could hit (a set at 90 km/h): leave them out. The
  // helper only sends speeds its 3D fit is sure of, so this rarely fires.
  const MAX_KMH = { set: 60, receive: 100, dig: 110, free: 70, serve: 140, attack: 150, block: 150 };
  const MIN_KMH = { serve: 25, attack: 30 }; // slower than this is a misread toss or tip
  function plausibleKmh(label, kmh) {
    if (kmh == null || kmh > (MAX_KMH[label] || 150) || kmh < (MIN_KMH[label] || 0)) return undefined;
    return kmh;
  }

  function onLiveRallyEnd(r, t, list) {
    if (ff && ff.needEnd) {
      // ] pressed mid-rally: this rally is over, now look for the next serve.
      if (r) setTimeout(() => showRallyCard(r, list, t, touchLog), 0);
      ff.needEnd = false;
      ff.endT = t;
      ff.floor = video.currentTime;
      ff.scoutSpacing = { last: null, gaps: [] };
      video.playbackRate = FF_FAST;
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
    if (!settings.skipDead || video.paused || recording || replay || ff) return;
    startFastScout(p.endT, video.currentTime, true);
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
    scoreRewind = null;
    const now = video.currentTime;
    const open = [...rallyLog].reverse().find((r) => r.t <= now + 0.1);
    const midRally = !!open && !open.closed && lastLiveFlight != null && now - lastLiveFlight < 4;
    if (!ff) ff = { prevRate: video.playbackRate || 1 };
    ff.scoreScout = null;
    ff.endT = midRally ? null : now;
    ff.floor = midRally ? null : now;
    ff.scoutSpacing = { last: null, gaps: [] };
    ff.needEnd = midRally;
    video.playbackRate = midRally ? FF_RATE : FF_FAST;
    if (!midRally) lastCaptureMode = null;
    if (video.paused) video.play().catch(() => {});
    flashStatus(midRally ? `Finishing this point at ×${FF_RATE}…` : `Fast-forwarding ×${FF_FAST} to the next serve…`, 3000);
  }

  // While fast-forwarding mid-rally: if no flights come for a while, the rally
  // is over even without a clear end (ball lost out of the picture).
  function checkFastForward() {
    if (!ff || !ff.needEnd || !video) return;
    const now = video.currentTime;
    if (lastLiveFlight == null || now - lastLiveFlight > 4) {
      ff.needEnd = false;
      ff.endT = now;
      ff.floor = now;
      ff.scoutSpacing = { last: null, gaps: [] };
      video.playbackRate = FF_FAST;
    }
  }

  function startFastScout(endT, floor, afterRallyEnd = false) {
    scoreRewind = null;
    if (!ff) ff = { prevRate: video.playbackRate || 1 };
    ff.scoreScout = afterRallyEnd && floor <= scoreCoverage + 1.5;
    ff.scoutSpacing = { last: null, gaps: [] };
    ff.endT = endT;
    ff.floor = floor;
    ff.needEnd = false;
    video.playbackRate = FF_FAST;
    lastCaptureMode = null; // the tracker starts afresh after scouting
    flashStatus(`Between points: ×${FF_FAST} until the next serve`, 3000);
  }

  // Scouting at high speed found a ball flying: go back a little and play it
  // at normal speed, so the serve is tracked from the toss.
  function onAirborne(t) {
    if (!ff || ff.needEnd || !video) return;
    if (t < (ff.floor ?? ff.endT) + 0.3) return;
    const samePoint = ff.endT != null && t < ff.endT + FF_SAME_POINT;
    const target = Math.max(ff.floor ?? ff.endT + 0.5, t - 2.5);
    // Only a continuous, automatic scout can vouch for the skipped time.
    // A known serve before the rewind target means we scouted past a rally.
    const rewinding = video.currentTime - target > 0.3;
    if (rewinding && !samePoint && ff.scoreScout &&
        !scoreEvents.some(e => e.type === "serve_start" && e.t > ff.floor && e.t < target - 0.1)) {
      scoreRewind = { from: target, last: target, airborne: t };
    }
    const summary = VBT_SCORE.scoutSummary(ff.scoutSpacing, Math.max(0, (rewinding ? target : video.currentTime) - ff.floor));
    stopFastForward();
    if (rewinding) {
      rallyLog = rallyLog.filter((r) => r.t < target - 0.1);
      ownSeek = true;
      waitForServe = !samePoint;
      video.currentTime = target;
    }
    lastCaptureMode = null;
    // If no flight shows up soon it was a ball tossed back: carry on skipping.
    ffCheck = { from: target, until: target + 6 };
    flashStatus([samePoint ? "Point still going" : "Ball in play", summary].filter(Boolean).join(" · "), 2500);
  }

  function onScoutEnded() {
    if (!ff || ff.needEnd) return;
    const summary = VBT_SCORE.scoutSummary(ff.scoutSpacing, Math.max(0, video.currentTime - ff.floor));
    stopFastForward();
    if (summary) flashStatus(summary, 3500);
  }

  // Back at normal speed after a ball in the air: no flight by now means it
  // wasn't a serve, so skip on.
  function checkScoutResume() {
    if (!ffCheck || !video) return;
    if (!settings.skipDead || ff || recording || replay) {
      ffCheck = null;
      return;
    }
    if (lastLiveFlight != null && lastLiveFlight >= ffCheck.from - 0.1) {
      ffCheck = null; // a point is under way
      return;
    }
    const now = video.currentTime;
    if (now < ffCheck.from - 1 || now > ffCheck.until + 30) {
      ffCheck = null; // the viewer moved
      return;
    }
    if (now < ffCheck.until || video.paused) return;
    ffCheck = null;
    startFastScout(now - FF_SAME_POINT, now);
  }

  function stopFastForward() {
    if (!ff) return;
    if (video) video.playbackRate = ff.prevRate;
    ff = null;
  }

  function setSkipDead(on) {
    settings.skipDead = on;
    chrome.storage.sync.set({ skipDead: on });
    if (!on) {
      scoreRewind = null;
      stopFastForward();
    }
    if (skipBtn) skipBtn.classList.toggle("vbt-on", on);
    flashStatus(on ? "Rallies only: skipping the time between points" : "Rallies only: off", 2500);
  }

  // ------------------------------------------------------ keyboard shortcuts
  // ] next rally, [ previous rally, R replay last rally slowly, G rallies only,
  // H tracers on/off. (YouTube's own keys are left alone.)
  function onKey(e) {
    if (!video || picking || courtPick || courtCheck || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    const k = e.key;
    const key = k.toLowerCase();
    const labelKind = key === "x" ? "touch" : key === "z" ? "point_over" : key === "backspace" ? "undo" : null;
    if (settings.labelTouches && labelKind && !choosing) {
      e.stopPropagation();
      e.preventDefault();
      if (e.repeat || !Number.isFinite(video.currentTime)) return;
      const videoId = videoKey();
      chrome.runtime.sendMessage({ type: "edit_labels", videoId, t: video.currentTime, kind: labelKind }, (reply) => {
        const failed = chrome.runtime.lastError;
        if (video && videoId === videoKey() && settings.labelTouches) {
          flashStatus(failed ? "Could not save the mark" : reply?.message || "Could not save the mark", 1400);
        }
      });
      return;
    }
    if (settings.showScore && scoreChanges && (k === "," || k === ".") && !video.paused &&
      !e.metaKey && !e.ctrlKey && !e.altKey) {
      // One key per point while playing: , for Near, . for Far (same as Near + / Far +).
      // Paused, they stay YouTube's frame step.
      e.stopPropagation();
      e.preventDefault();
      if (e.repeat) return;
      const side = k === "," ? "near" : "far";
      saveScore({ type: "adjust", side, delta: 1 });
      flashStatus(`Point to ${side === "near" ? "Near" : "Far"}`, 1200);
      return;
    }
    if (!["[", "]", "r", "R", "g", "G", "h", "H", "t", "T"].includes(k)) return;
    e.stopPropagation();
    e.preventDefault();
    const now = video.currentTime;
    const list = rallyLog;
    if (k === "]") {
      const next = list.find((r) => r.t > now + 1.6);
      if (next) seekTo(next.t - 1.5);
      else fastForwardToNextRally();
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
      // The side panel (legend, touches, rallies) on or off; nothing else changes.
      settings.sideHidden = !settings.sideHidden;
      chrome.storage.sync.set({ sideHidden: settings.sideHidden });
      renderSide(true);
      flashStatus(settings.sideHidden ? "Panel hidden (H to show)" : "Panel shown", 1500);
    } else if (k === "t" || k === "T") {
      // Tracers on the video on or off; tracking, stats and rallies only carry on.
      settings.showTracers = !settings.showTracers;
      chrome.storage.sync.set({ showTracers: settings.showTracers });
      flashStatus(settings.showTracers ? "Tracers on" : "Tracers off (T to show)", 1500);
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
    const store = live;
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
    if (recording || !video || !container) return;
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
    if (recording || !video) return;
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
    side.style.display = !settings.sideHidden && (settings.labelTouches ||
      settings.showScore || (settings.enabled && (settings.showLegend || settings.showStats))) ? "" : "none";
    side.textContent = "";
    if (settings.showScore) {
      if (!scorePanel) makeScorePanel();
      side.appendChild(scorePanel);
      refreshScore();
    }
    if (settings.labelTouches && labelRecord !== undefined) {
      const marks = labelRecord?.marks || [];
      const touches = marks.filter((mark) => mark.kind === "touch").length;
      const points = marks.length - touches;
      side.appendChild(el("div", "keys vbt-label-count", `Labels: ${touches} touch${touches === 1 ? "" : "es"} · ${points} point${points === 1 ? "" : "s"}`));
    }
    if (!settings.enabled && settings.labelTouches) return;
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
      for (const g of VBT_GROUPS) {
        const off = g.types.every((t) => hiddenTypes.includes(t));
        const r = row(g.types[0]);
        r.lastChild.textContent = g.name;
        if (off) r.classList.add("off");
        side.appendChild(
          clickable(r, () => {
            const h = new Set(settings.hiddenTypes || []);
            for (const t of g.types) off ? h.delete(t) : h.add(t);
            settings.hiddenTypes = [...h];
            chrome.storage.sync.set({ hiddenTypes: settings.hiddenTypes });
            renderSide(true);
          }, `Click to ${off ? "show" : "hide"} ${g.name} tracers`)
        );
      }
    }
    if (!settings.showStats) return;
    const fl = currentFlights();
    const sp = (kmh) => (settings.showSpeed && kmh != null ? ` · ${kmh} km/h` : "");
    const pk = (label, m) => (settings.showSpeed && label === "set" && m != null ? ` · ${m.toFixed(1)} m` : "");
    if (fl.length) {
      side.appendChild(el("h4", null, settings.showSpeed && court ? "Last touches (air time · speed)" : "Last touches (air time)"));
      for (const f of fl) {
        const air = f.air != null ? f.air.toFixed(2) + " s" : "end";
        side.appendChild(row(f.label, air + sp(f.kmh) + pk(f.label, f.peak)));
      }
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
    if (settings.showSpeed && !court) {
      side.appendChild(el("div", "keys", "Ball speeds: click Mark court (once per gym)"));
    }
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
      const all = rallyLog;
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
    side.appendChild(el("div", "keys", "Keys: [ ] rallies · R replay · G rallies only · T tracers · H this panel · , . point to Near / Far"));
  }

  function currentTouches() {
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
      lines.push([start.toFixed(2), fmtTime(start), rally || "", f.label, f.air != null ? f.air.toFixed(2) : "", f.kmh ?? "", f.peak ?? ""].join(","));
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
      if (video) setStatus();
    }, 1000);
    requestAnimationFrame(draw);
  }
})();
