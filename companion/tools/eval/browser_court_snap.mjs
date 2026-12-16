// Usage: VB_EXT=/path/to/test-extension VB_CHROME=/path/to/chrome VB_TRUTH=truth.json node browser_court_snap.mjs (serve court2b.html on localhost:8000 and run the motion helper).
import assert from "node:assert/strict";
import fs from "node:fs";
import puppeteer from "puppeteer-core";

const browser = await puppeteer.launch({
  pipe: true, executablePath: process.env.VB_CHROME || "/usr/bin/google-chrome",
  headless: true, args: ["--no-sandbox"], enableExtensions: [process.env.VB_EXT],
});
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1120, height: 660 });
  const truth = JSON.parse(fs.readFileSync(process.env.VB_TRUTH || "truth2.json"));
  await page.goto("http://localhost:8000/court2b.html?v=snap-test");
  await page.waitForFunction(() => document.querySelector(".vbt-pill")?.textContent.includes("Tracing"));
  await page.waitForFunction(() => document.querySelector("video").readyState >= 2);
  const button = async text => page.evaluate(label => {
    [...document.querySelectorAll(".vbt-btn")].find(b => b.textContent === label).click();
  }, text);
  const worker = await (await browser.waitForTarget(t => t.type() === "service_worker" &&
    t.url().endsWith("/background.js"))).worker();
  const stored = () => worker.evaluate(async () =>
    (await chrome.storage.local.get("court:snap-test"))["court:snap-test"]?.c);
  const offsets = [[-6, 4], [5, 4], [6, -5], [-5, -4]];
  const clicks = truth.corners.map(([x, y], i) => [x + offsets[i][0] / 1280, y + offsets[i][1] / 720]);
  const distance = (a, b) => Math.hypot((a[0] - b[0]) * 1280, (a[1] - b[1]) * 720);
  async function mark() {
    await button("Mark court");
    for (const [x, y] of clicks) await page.mouse.click(x * 960, y * 540);
    await page.waitForFunction(() => [...document.querySelectorAll(".vbt-btn")]
      .some(b => b.textContent === "Use original clicks"));
  }
  await mark();
  assert.equal(await stored(), undefined);
  await page.screenshot({ path: process.env.VB_SNAP_SCREENSHOT || "court-snap-preview.png" });
  await button("Yes, use it");
  let snapped;
  for (let i = 0; i < 40 && !snapped; i++) {
    snapped = await stored();
    if (!snapped) await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert.ok(snapped);
  assert.ok(snapped.every((p, i) => distance(p, clicks[i]) <= 12.01));
  const error = points => points.reduce((sum, p, i) => sum + distance(p, truth.corners[i]), 0);
  assert.ok(error(snapped) < error(clicks));
  console.log("Preview displayed adjusted corners before confirmation.");
  console.log("Court error improved from", (error(clicks) / 4).toFixed(2), "to", (error(snapped) / 4).toFixed(2), "px per corner.");

  await mark();
  await button("Use original clicks");
  await page.waitForFunction(() => [...document.querySelectorAll(".vbt-court .vbt-btn")].some(b =>
    b.textContent === "Yes, use it") && ![...document.querySelectorAll(".vbt-court .vbt-btn")].some(b =>
    b.textContent === "Use original clicks"));
  await button("Yes, use it");
  let original;
  for (let i = 0; i < 40; i++) {
    original = await stored();
    if (original?.every((p, j) => distance(p, clicks[j]) <= 2)) break;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  assert.ok(original?.every((p, i) => distance(p, clicks[i]) <= 2));
  console.log("Use original clicks restored the manually selected corners.");
} finally {
  await browser.close();
}
