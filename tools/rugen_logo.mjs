#!/usr/bin/env node
// Render the "SHEET FIGHTER" logo for the rugen theme with the browser's own
// Anton font, so the native title screen carries the same wordmark.
//
// Run: FONTCONFIG_FILE="$PWD/build/fonts.conf" \
//      LD_LIBRARY_PATH="$PWD/tools/browser_libs/lib" \
//      node tools/rugen_logo.mjs <out.png>
import { chromium } from 'playwright';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const out = process.argv[2] || 'build/sheet_logo.png';
const font = pathToFileURL(path.resolve('assets/fonts/anton-latin.woff2')).href;

const html = `<!doctype html>
<html><head><meta charset="utf-8"><style>
@font-face { font-family: Anton; src: url('${font}') format('woff2'); font-display: block; }
html, body { margin: 0; padding: 0; background: transparent; }
.logo {
  width: 546px; height: 182px; box-sizing: border-box; padding: 8px 0 0 10px;
  display: flex; flex-direction: column; justify-content: center;
  font-family: Anton, sans-serif; line-height: 0.84; letter-spacing: 1px;
  transform: rotate(-3deg);
}
.l1, .l2 {
  font-size: 86px; text-transform: uppercase;
  -webkit-text-stroke: 7px #0a0a0a; paint-order: stroke fill;
  text-shadow: 5px 6px 0 rgba(0, 0, 0, 0.45);
}
.l1 { color: #ffffff; }
.l2 { color: #e11d2b; }
</style></head>
<body><div class="logo"><span class="l1">Sheet</span><span class="l2">Fighter</span></div></body></html>`;

const browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const page = await browser.newPage({ viewport: { width: 546, height: 182 }, deviceScaleFactor: 2 });
await page.setContent(html, { waitUntil: 'load' });
await page.evaluate(() => document.fonts.ready);
await page.waitForTimeout(120);
await page.screenshot({ path: out, omitBackground: true, clip: { x: 0, y: 0, width: 546, height: 182 } });
await browser.close();
console.log(out);
