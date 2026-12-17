// Usage: VB_EXT=/path/to/test-extension VB_CHROME=/path/to/chrome node browser_score_scout.mjs (serve the synthetic court2b.html on localhost:8000).
import assert from "node:assert/strict";
import { once } from "node:events";
import puppeteer from "puppeteer-core";
import { WebSocketServer } from "ws";

// Scripted detections keep this browser regression independent of small-ball
// detection and serve-side accuracy. Only scout frames get airborne replies.
const server = new WebSocketServer({ host: "127.0.0.1", port: 0 });
await once(server, "listening");
let finalServe;
const captures = [];
server.on("connection", socket => {
  let sent = new Set();
  socket.send(JSON.stringify({ type: "hello", capture_width: 320 }));
  socket.on("message", raw => {
    const msg = JSON.parse(raw);
    if (msg.type === "reset") sent = new Set();
    if (msg.type !== "frame") return;
    const { t, seq, scout } = msg;
    const events = [];
    const emit = (key, event) => {
      if (sent.has(key)) return;
      sent.add(key);
      events.push(event);
      captures.push(event);
    };
    if (scout) {
      for (const serve of [9.7, finalServe]) {
        if (t >= serve + 0.25 && t < serve + 0.8) emit("air" + serve, { type: "airborne", t });
      }
    } else {
      for (const [i, serve, side] of [[1, 0.7, "near"], [2, 9.7, "far"], [3, finalServe, "near"]]) {
        if (t >= serve + 0.12 && t < serve + 0.85 && !sent.has("serve" + i)) {
          emit("serve" + i, { type: "serve_start", t: serve, side, confidence: "clear depth" });
          events.push({ type: "segment_start", t: serve, seg: i, flight: serve, label: "serve" });
        }
      }
      for (const [i, end] of [[1, 2.1], [2, 11.1]]) {
        if (t >= end && t < end + 0.7) emit("end" + i, { type: "rally_end", t: end });
      }
    }
    socket.send(JSON.stringify({ type: "result", t, seq, ms: 1, events }));
  });
});

const browser = await puppeteer.launch({
  pipe: true, executablePath: process.env.VB_CHROME || "/usr/bin/google-chrome",
  headless: true, args: ["--no-sandbox", "--autoplay-policy=no-user-gesture-required"],
  enableExtensions: [process.env.VB_EXT],
});
const page = await browser.newPage();
try {
  const worker = await (await browser.waitForTarget(t => t.type() === "service_worker" &&
    t.url().endsWith("/background.js"))).worker();
  await worker.evaluate(url => chrome.storage.sync.set({ server: url, skipDead: true }),
    `ws://127.0.0.1:${server.address().port}`);
  await page.goto("http://localhost:8000/court2b.html?v=scout-score");
  await page.waitForFunction(() => document.querySelector("video")?.readyState >= 2);
  finalServe = await page.$eval("video", v => v.duration - 1.9);
  assert.ok(finalServe > 18, "Use a synthetic video at least 20 s long");
  await page.waitForFunction(() => document.querySelector(".vbt-pill")?.textContent.includes("Tracing"));
  await page.evaluate(() => document.querySelector("video").play());
  const wait = score => page.waitForFunction(expected =>
    document.querySelector(".vbt-score-value")?.textContent === expected, { timeout: 35000 }, score);

  await wait("Near 0 · Far 0");
  await page.waitForFunction(() => document.querySelector(".vbt-pill")?.textContent.includes("Between points"));
  const timing = await page.waitForFunction(() => {
    const status = document.querySelector(".vbt-pill")?.textContent || "";
    return /Skipped \d+ s · frames every \d+\.\d s/.test(status) ? status : false;
  });
  console.log("First automatic skip status:", await timing.jsonValue());
  await wait("Near 0 · Far 1");
  console.log("After automatic skip 1: Near 0 · Far 1");
  await wait("Near 1 · Far 1");
  await page.waitForFunction(() => document.querySelector("video").ended);
  assert.equal(await page.$eval(".vbt-score-value", e => e.textContent), "Near 1 · Far 1");
  assert.equal(captures.filter(e => e.type === "airborne").length, 2);
  console.log("After automatic skip 2 and at video end: Near 1 · Far 1");

  for (const mode of ["manual seek", "]"]) {
    await page.goto(`http://localhost:8000/court2b.html?v=${encodeURIComponent(mode)}`);
    await page.waitForFunction(() => document.querySelector(".vbt-pill")?.textContent.includes("Tracing"));
    await page.evaluate(() => document.querySelector("video").play());
    await page.waitForFunction(() => document.querySelector("video").currentTime >= 1.1);
    if (mode === "]") {
      await page.keyboard.press("]");
    } else {
      await page.$eval("video", v => { v.currentTime = 9; });
    }
    await page.waitForFunction(() => document.querySelector("video").currentTime >= 10.7);
    // Skipped by hand: the score carries on but is flagged as possibly missing a point.
    await page.waitForFunction(() => /^Near \d+ · Far \d+ \?$/.test(document.querySelector(".vbt-score-value")?.textContent || ""), { timeout: 35000 });
    console.log(`After ${mode}:`, await page.$eval(".vbt-score-value", e => e.textContent));
  }
} catch (error) {
  console.error(await page.evaluate(() => ({
    t: document.querySelector("video")?.currentTime,
    rate: document.querySelector("video")?.playbackRate,
    score: document.querySelector(".vbt-score-value")?.textContent,
    reason: document.querySelector(".vbt-score-value")?.title,
    pill: document.querySelector(".vbt-pill")?.textContent,
  })), captures);
  throw error;
} finally {
  await browser.close();
  for (const socket of server.clients) socket.terminate();
  server.close();
}
