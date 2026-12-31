#!/usr/bin/env node
// Render one frame of the browser version's VANISH graveyard stage
// (js/stage.js -> createStage('vanish')) with the browser's own drawing code,
// so the rugen stage uses exactly the art and layout the browser shows.
//
// Run: FONTCONFIG_FILE="$PWD/build/fonts.conf" \
//      LD_LIBRARY_PATH="$PWD/tools/browser_libs/lib" \
//      node tools/rugen_vanish.mjs <out.png>
import { chromium } from 'playwright';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const out = process.argv[2] || 'build/vanish.png';
const root = process.cwd();
const MIME = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json',
  '.png': 'image/png', '.gif': 'image/gif', '.webp': 'image/webp', '.woff2': 'font/woff2', '.html': 'text/html' };

const PAGE = `<!doctype html><html><body style="margin:0;background:#000">
<canvas id="c" width="640" height="360"></canvas>
<script type="module">
import { createStage } from '/js/stage.js';
const stage = await createStage('vanish');
const ctx = document.getElementById('c').getContext('2d');
stage.draw(ctx, 480);
window.__vanish = { name: stage.name, width: stage.width, groundY: stage.groundY };
</script></body></html>`;

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  if (url === '/__vanish.html') {
    res.writeHead(200, { 'content-type': 'text/html' });
    res.end(PAGE);
    return;
  }
  const file = path.join(root, url);
  if (!file.startsWith(root) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404); res.end('not found'); return;
  }
  res.writeHead(200, { 'content-type': MIME[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const port = server.address().port;

const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const page = await browser.newPage({ viewport: { width: 700, height: 400 } });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
await page.goto(`http://127.0.0.1:${port}/__vanish.html`, { waitUntil: 'load' });
try {
  await page.waitForFunction(() => window.__vanish, null, { timeout: 15000 });
} catch (e) {
  console.error('vanish render failed:', errors);
  await browser.close(); server.close(); process.exit(1);
}
const info = await page.evaluate(() => window.__vanish);
await page.waitForTimeout(150);
await page.locator('#c').screenshot({ path: out });
await browser.close();
server.close();
console.log(out, JSON.stringify(info), errors.length ? errors : '');
