// Usage: VB_EXT=/path/to/test-extension VB_CHROME=/path/to/chrome node browser_court_drag.mjs (serve court2b.html and truth.json on localhost:8000 from this folder, and run whiteball_helper.py).
import fs from "node:fs";
import assert from "node:assert/strict";
import puppeteer from "puppeteer-core";
const browser = await puppeteer.launch({ pipe: true, executablePath: process.env.VB_CHROME, headless: true, args: ["--no-sandbox"], enableExtensions: [process.env.VB_EXT] });
try {
  const page = await browser.newPage();
  page.on("pageerror", e => console.log("pageerror:", e.message));
  await page.setViewport({ width: 1120, height: 660 });
  const truth = JSON.parse(fs.readFileSync("truth.json"));
  const vk = "drag" + Date.now();
  await page.goto("http://localhost:8000/court2b.html?v=" + vk);
  await page.waitForFunction(() => document.querySelector(".vbt-pill")?.textContent.includes("Tracing"), { timeout: 30000 });
  await page.evaluate(() => { const v = document.querySelector("video"); v.currentTime = 3; });
  await new Promise(r => setTimeout(r, 800));
  const btn = t => page.evaluate(l => [...document.querySelectorAll(".vbt-btn")].find(b => b.textContent === l).click(), t);
  await btn("Mark court");
  const rect = await page.evaluate(() => { const r = document.querySelector("video").getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; });
  const px = ([x, y]) => [rect[0] + x * rect[2], rect[1] + y * rect[3]];
  // Corner 1 clicked 30 px off (too far for snapping), the rest right.
  const clicks = truth.corners.map((p, i) => i === 0 ? [p[0] - 30 / rect[2], p[1] + 12 / rect[3]] : p);
  for (const p of clicks) await page.mouse.click(...px(p));
  await page.waitForFunction(() => [...document.querySelectorAll(".vbt-btn")].some(b => b.textContent === "Yes, use it"), { timeout: 20000 });
  await new Promise(r => setTimeout(r, 400));
  await page.screenshot({ path: "drag-before.png" });
  const camBefore = await page.evaluate(() => document.querySelector(".vbt-court .dim")?.textContent);
  // Drag corner 1 onto the real corner.
  const from = px(clicks[0]), to = px(truth.corners[0]);
  await page.mouse.move(from[0] + 3, from[1] - 2);
  await page.mouse.down();
  for (let k = 1; k <= 10; k++) await page.mouse.move(from[0] + 3 + (to[0] - from[0]) * k / 10, from[1] - 2 + (to[1] - from[1]) * k / 10);
  await page.screenshot({ path: "drag-during.png" });
  await page.mouse.up();
  await page.waitForFunction(b => document.querySelector(".vbt-court .dim")?.textContent !== b, { timeout: 10000 }, camBefore);
  await new Promise(r => setTimeout(r, 400));
  await page.screenshot({ path: "drag-after.png" });
  const camAfter = await page.evaluate(() => document.querySelector(".vbt-court .dim")?.textContent);
  console.log("before:", camBefore, "\nafter: ", camAfter);
  const paused = await page.evaluate(() => document.querySelector("video").paused);
  assert.ok(paused, "video stayed paused while dragging");
  // Arrow nudge then confirm.
  await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowLeft");
  await new Promise(r => setTimeout(r, 1200));
  await btn("Yes, use it");
  const worker = await (await browser.waitForTarget(t => t.type() === "service_worker" && t.url().endsWith("/background.js"))).worker();
  let c; for (let i = 0; i < 30 && !c; i++) { c = await worker.evaluate(async k => (await chrome.storage.local.get("court:" + k))["court:" + k]?.c, vk); if (!c) await new Promise(r => setTimeout(r, 100)); }
  const err = Math.hypot((c[0][0] - truth.corners[0][0]) * 1280, (c[0][1] - truth.corners[0][1]) * 720);
  console.log("saved corner 1 error px:", err.toFixed(2));
  assert.ok(err < 3);
} finally { await browser.close(); }
