// Usage: VB_EXT=/path/to/test-extension VB_CHROME=/path/to/chrome node browser_score.mjs (serve court2b.html on localhost:8000).
import assert from "node:assert/strict";
import puppeteer from "puppeteer-core";

const browser = await puppeteer.launch({
  pipe: true, executablePath: process.env.VB_CHROME || "/usr/bin/google-chrome",
  headless: true, args: ["--no-sandbox"], enableExtensions: [process.env.VB_EXT],
});
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1120, height: 660 });
  await page.goto("http://localhost:8000/court2b.html?v=score-test");
  const wait = value => page.waitForFunction(expected =>
    document.querySelector(".vbt-score-value")?.textContent === expected, {}, value);
  const seek = t => page.evaluate(t => { document.querySelector("video").currentTime = t; }, t);
  const click = name => page.click('.vbt-score [aria-label="' + name + '"]');
  await wait("Near 0 · Far 0");
  await page.type('.vbt-score input[aria-label="Near score"]', "6");
  await page.type('.vbt-score input[aria-label="Far score"]', "4");
  await page.click(".vbt-score form button");
  await wait("Near 6 · Far 4");
  await seek(0.9);
  await click("Near plus one");
  await wait("Near 7 · Far 4");
  await click("Far minus one");
  await wait("Near 7 · Far 3");
  await click("Swap sides");
  await wait("Near 3 · Far 7");
  await seek(0.2);
  await wait("Near 6 · Far 4");
  await seek(0.9);
  await wait("Near 3 · Far 7");
  await page.screenshot({ path: process.env.VB_SCORE_SCREENSHOT || "score-panel.png" });
  await page.reload();
  await wait("Near 6 · Far 4");
  await seek(0.9);
  await wait("Near 3 · Far 7");
  assert.equal(await page.$eval(".vbt-score-value", el => el.textContent), "Near 3 · Far 7");
  console.log("Score shown by default. Set score, +/−, swap, seek, and reload passed.");
} finally {
  await browser.close();
}
