// Usage: VB_EXT=/path/to/test-extension VB_CHROME=/path/to/chrome node browser_touch_labels.mjs (serve court2b.html on localhost:8000).
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import puppeteer from 'puppeteer-core';

const browser = await puppeteer.launch({
  pipe: true,
  executablePath: process.env.VB_CHROME || '/usr/bin/google-chrome',
  headless: true,
  args: ['--no-sandbox'],
  enableExtensions: [process.env.VB_EXT],
});
const downloadPath = await mkdtemp(join(tmpdir(), 'vbt-labels-'));
try {
  const page = await browser.newPage();
  await page.goto('http://localhost:8000/court2b.html?v=label-test');
  await page.waitForSelector('.vbt-hud');
  const target = await browser.waitForTarget(t =>
    t.type() === 'service_worker' && t.url().endsWith('/background.js'));
  const worker = await target.worker();
  const popupUrl = new URL('/popup.html', target.url()).href;
  const openPopup = async () => {
    await page.bringToFront();
    await worker.evaluate(() => chrome.action.openPopup());
    return (await browser.waitForTarget(t => t.url() === popupUrl)).asPage();
  };
  const read = async () => worker.evaluate(async () =>
    (await chrome.storage.local.get('labels:label-test'))['labels:label-test']);
  const seek = async seconds => page.evaluate(t => {
    document.querySelector('video').currentTime = t;
  }, seconds);
  const button = async text => page.evaluate(label =>
    [...document.querySelectorAll('.vbt-hud button')].find(button => button.textContent === label).click(), text);

  await page.keyboard.press('x');
  assert.equal(await read(), undefined);
  let popup = await openPopup();
  await popup.waitForSelector('#labelTouches');
  assert.equal(await popup.$eval('#labelTouches', el => el.checked), false);
  await popup.click('#labelTouches');
  await popup.close();
  await page.bringToFront();
  await page.waitForSelector('.vbt-label-count');
  await seek(1);
  await page.keyboard.press('x');
  await seek(2);
  await page.keyboard.press('x');
  await seek(3);
  await page.keyboard.press('z');
  await page.waitForFunction(() => document.querySelector('.vbt-label-count')?.textContent.includes('2 touches · 1 point'));
  const expected = { video_id: 'label-test', marks: [
    { t: 1, kind: 'touch' }, { t: 2, kind: 'touch' }, { t: 3, kind: 'point_over' },
  ] };
  assert.deepEqual(await read(), expected);
  console.log('Default off. Saved marks', JSON.stringify(expected));

  await browser.defaultBrowserContext().setDownloadBehavior({ policy: 'allow', downloadPath });
  popup = await openPopup();
  await popup.$eval('#exportLabels', button => button.click());
  await popup.waitForFunction(() => document.querySelector('#labelStatus').textContent === 'Labels exported.');
  const downloaded = join(downloadPath, 'volleyball-labels-label-test.json');
  let json;
  for (let i = 0; i < 50 && json === undefined; i++) {
    try { json = await readFile(downloaded, 'utf8'); } catch (error) {
      if (error.code !== 'ENOENT') throw error;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
  }
  assert.deepEqual(JSON.parse(json), expected);
  console.log('Popup exported the saved video labels as JSON.');
  await popup.close();

  for (const picker of ['Set net', 'Mark court']) {
    await button(picker);
    await page.keyboard.press('x');
    await page.keyboard.press('z');
    await page.keyboard.press('Backspace');
    await page.keyboard.press('Escape');
  }
  await seek(7);
  await page.keyboard.press('Backspace');
  await page.waitForFunction(() => document.querySelector('.vbt-pill')?.textContent === 'No recent mark to undo');
  assert.deepEqual(await read(), expected);
  await seek(3);
  await page.keyboard.press('Backspace');
  await page.waitForFunction(() => document.querySelector('.vbt-label-count')?.textContent.includes('2 touches · 0 points'));
  assert.deepEqual((await read()).marks, expected.marks.slice(0, 2));
  console.log('Picking leaves marks alone. Backspace only removes a recent mark.');

  await page.reload();
  await page.waitForFunction(() => document.querySelector('.vbt-label-count')?.textContent.includes('2 touches · 0 points'));
  assert.deepEqual((await read()).marks, expected.marks.slice(0, 2));
  await page.goto('http://localhost:8000/court2b.html?v=other-video');
  await page.waitForFunction(() => document.querySelector('.vbt-label-count')?.textContent.includes('0 touches · 0 points'));
  console.log('Marks survive reload and are kept separate per video.');
} finally {
  await browser.close();
  await rm(downloadPath, { recursive: true, force: true });
}
