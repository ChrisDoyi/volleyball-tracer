import assert from 'node:assert/strict';
import puppeteer from 'puppeteer-core';
import fs from 'fs';
const ext = process.env.VB_EXT; // copy of extension/ with http://localhost:8000/* added to content_scripts matches
const truth = JSON.parse(fs.readFileSync(process.env.VB_TRUTH || 'truth2.json'));
const timeout = setTimeout(() => { console.log('hard timeout'); process.exit(1); }, 170000);
const browser = await puppeteer.launch({
  pipe: true,
  executablePath: process.env.VB_CHROME || '/usr/bin/google-chrome', headless: 'new',
  args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--no-sandbox', '--autoplay-policy=no-user-gesture-required', '--window-size=1000,600'],
  enableExtensions: [ext],
});
const page = await browser.newPage();
await page.setViewport({width: 1000, height: 600, deviceScaleFactor: 1});
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const pill = () => page.evaluate(() => document.querySelector('.vbt-pill')?.textContent);
await page.goto('http://localhost:8000/court2b.html');
await sleep(1500);
await page.evaluate(() => { const v = document.querySelector('video'); v.currentTime = 0.3; });
await sleep(800);
await page.evaluate(() => [...document.querySelectorAll('.vbt-btn')].find(b => b.textContent === 'Mark court').click());
await sleep(300);
for (const c of truth.corners) { await page.mouse.click(c[0] * 960, c[1] * 540); await sleep(120); }
await sleep(800);
await page.evaluate(() => [...document.querySelectorAll('.vbt-court .vbt-btn')].find(b => b.textContent.startsWith('Yes')).click());
await sleep(300);
await page.keyboard.press('g');
await sleep(200);
console.log('pill:', await pill());
await page.evaluate(() => { const v = document.querySelector('video'); v.currentTime = 0; v.play(); });
const t0 = Date.now();
let last = '';
let skipped = false, resumed = false;
while (Date.now() - t0 < 36000) {
  const s = await page.evaluate(() => { const v = document.querySelector('video'); return { t: v.currentTime, rate: v.playbackRate, ended: v.ended, pill: document.querySelector('.vbt-pill')?.textContent }; });
  if (s.rate === 8) skipped = true;
  if (skipped && s.rate === 1 && !s.ended) resumed = true;
  const line = `rate ${s.rate} ${s.pill}`;
  if (line !== last) { console.log(`wall ${((Date.now() - t0) / 1000).toFixed(1)} video ${s.t.toFixed(1)} ${line}`); last = line; }
  if (s.ended) break;
  if (Math.abs(s.t - 2.2) < 0.15) await page.screenshot({path: 'colours.png'});
  await sleep(150);
}
console.log('wall total', ((Date.now() - t0) / 1000).toFixed(1));
console.log('side:\n' + await page.evaluate(() => document.querySelector('.vbt-side')?.innerText));
await page.keyboard.press('h'); await sleep(200);
const display = await page.evaluate(() => document.querySelector('.vbt-side').style.display);
console.log('side display after H:', display);
await browser.close();
clearTimeout(timeout);
// A broken draw loop can leave the buttons working while live skipping stalls.
assert.ok(skipped, 'Expected fast-forward between points');
assert.ok(resumed, 'Expected normal playback after fast-forward');
assert.equal(display, 'none');
