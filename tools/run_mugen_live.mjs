// Repeatable driver for the live browser harness (M.U.G.E.N, KOFA, SFA3).
//
// Import `runBatch` / `runPoseBatch` / `preparePage` from a Playwright script or
// use the CLI:
//   node tools/run_mugen_live.mjs --base-url URL --missing --out results.json
//   node tools/run_mugen_live.mjs --base-url URL --ids-file ids.json --out results.json
//   node tools/run_mugen_live.mjs --poses --base-url URL --missing --out poses.json
//   node tools/run_mugen_live.mjs --poses --collection kofa --base-url URL --missing --out poses.json
//   node tools/run_mugen_live.mjs --poses --collection sfa --base-url URL --all --out poses.json
// --collection defaults to mugen. Attack rows (`--results`) exist only for the
// M.U.G.E.N live proof; KOFA and SFA3 use the pose proof path (`--poses`).
// Then merge live rows with:
//   python3 tools/merge_mugen_live.py --results results.json
// and pose proof rows with:
//   python3 tools/merge_mugen_live.py --pose-results poses.json
//   python3 tools/merge_mugen_live.py --pose-collection kofa --pose-results poses.json
//   python3 tools/merge_mugen_live.py --pose-collection sfa --pose-results poses.json
// The CLI needs the `playwright` npm package (or an existing CDP endpoint via
// --cdp-url). On minimal Linux VMs it automatically uses the checked-in
// runtime libraries and fonts in tools/browser_libs/ so the installed
// Playwright Chromium can launch and render without system packages. The
// harness itself is tools/mugen_live_harness.js and uploads screenshots to
// /__relay (served by tools/mugen_server.py).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const HARNESS_PATH = path.join(HERE, 'mugen_live_harness.js');
export const HARNESS_SOURCE = fs.readFileSync(HARNESS_PATH, 'utf8');
export const COLLECTIONS = {
  mugen: {
    catalog: 'assets/mugen/index.json',
    live: 'shots/mugen/live-results.json',
    defaultLiveOut: 'build/mugen/live-new.json',
    defaultPoseOut: 'build/mugen/live-poses-new.json',
  },
  kofa: {
    catalog: 'assets/kofa/index.json',
    live: 'shots/kofa/live-results.json',
    defaultPoseOut: 'build/kofa/live-poses-new.json',
  },
  sfa: {
    source: 'js/data.js',
    live: 'shots/sfa/live-results.json',
    defaultPoseOut: 'build/sfa/live-poses-new.json',
  },
};

export function loadCollectionCatalog(root, collection, catalogOverride = null) {
  const cfg = COLLECTIONS[collection];
  if (!cfg) throw new Error(`unknown collection: ${collection}`);
  if (cfg.catalog) {
    const catalogPath = catalogOverride ? path.resolve(catalogOverride) : path.join(root, cfg.catalog);
    const catalog = JSON.parse(fs.readFileSync(catalogPath, 'utf8'));
    return catalog.characters.map((c) => ({ id: c.id, name: c.name }));
  }
  const dataJs = fs.readFileSync(path.join(root, cfg.source), 'utf8');
  const block = dataJs.match(/const SFA_ROSTER = \[([\s\S]*?)\n\];/);
  if (!block) throw new Error('SFA_ROSTER block not found in js/data.js');
  const entries = [];
  const re = /^\s+id: '([^']+)',\n\s+name: '([^']+)',/gm;
  let match;
  while ((match = re.exec(block[1])) !== null) {
    entries.push({ id: match[1], name: match[2] });
  }
  if (entries.length !== 5) throw new Error(`SFA_ROSTER parse found ${entries.length} fighters`);
  return entries;
}

export async function preparePage(page, url, timeoutMs = 30000) {
  await page.goto(url, { waitUntil: 'load', timeout: timeoutMs });
  await page.waitForFunction(() => {
    const p = document.getElementById('panel-title');
    return Boolean(p && !p.hidden);
  }, null, { timeout: timeoutMs });
}

export async function injectHarness(page) {
  await page.evaluate((source) => {
    if (typeof window.__startMugenLive !== 'function') {
      // eslint-disable-next-line no-eval
      (0, eval)(source);
    }
  }, HARNESS_SOURCE);
}

async function runHarnessBatch(page, targets, { runId, pose, collection = 'mugen' }) {
  if (!COLLECTIONS[collection]) throw new Error(`unknown collection: ${collection}`);
  await injectHarness(page);
  const result = await page.evaluate(async ({ targets: list, runId: rid, poseMode, col }) => {
    window.__liveRunId = rid;
    if (poseMode) await window.__startMugenPoseLive(list, { collection: col });
    else await window.__startMugenLive(list);
    return {
      rows: (poseMode ? window.__livePoseResults : window.__liveResults) || [],
      errors: window.__liveUploads ? window.__liveUploads.errors || [] : [],
      liveError: window.__liveError || null,
      done: window.__liveProgress ? window.__liveProgress.done : 0,
      total: window.__liveProgress ? window.__liveProgress.total : list.length,
    };
  }, { targets, runId, poseMode: pose, col: collection });
  const label = pose ? `live pose (${collection})` : 'live';
  if (result.liveError) throw new Error(`${label} harness error: ${result.liveError}`);
  if (result.errors.length) throw new Error(`${label} upload errors: ${result.errors.join('; ')}`);
  if (result.done !== targets.length || result.rows.length !== targets.length) {
    throw new Error(`${label} batch incomplete: ${result.rows.length}/${targets.length} rows, done=${result.done}`);
  }
  return result.rows;
}

export async function runBatch(page, targets, { runId = 'live', collection = 'mugen' } = {}) {
  return runHarnessBatch(page, targets, { runId, pose: false, collection });
}

export async function runPoseBatch(page, targets, { runId = 'live-poses', collection = 'mugen' } = {}) {
  return runHarnessBatch(page, targets, { runId, pose: true, collection });
}

function configureBundledBrowserEnv(root) {
  const libs = path.join(root, 'tools', 'browser_libs');
  const libDir = path.join(libs, 'lib');
  if (!fs.existsSync(libDir)) return;
  process.env.LD_LIBRARY_PATH = process.env.LD_LIBRARY_PATH
    ? `${libDir}:${process.env.LD_LIBRARY_PATH}` : libDir;
  const fontsDir = path.join(libs, 'fonts');
  if (fs.existsSync(fontsDir)) {
    const cacheDir = path.join(root, 'build', 'mugen', 'browser_cache');
    fs.mkdirSync(cacheDir, { recursive: true });
    const conf = path.join(cacheDir, 'fonts.conf');
    const esc = (s) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
    fs.writeFileSync(conf, `<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n<fontconfig>\n  <dir>${esc(fontsDir)}</dir>\n  <cachedir>${esc(cacheDir)}</cachedir>\n</fontconfig>\n`);
    process.env.FONTCONFIG_FILE = conf;
  }
}

async function runHarnessLive({ context, page, baseUrl, targets, runId, onRow, pose, collection }) {
  let targetPage = page;
  if (!targetPage && context) targetPage = context.pages()[0] || await context.newPage();
  if (baseUrl) await preparePage(targetPage, baseUrl);
  const rows = pose
    ? await runPoseBatch(targetPage, targets, { runId, collection })
    : await runBatch(targetPage, targets, { runId, collection });
  if (onRow) for (const row of rows) onRow(row);
  return rows;
}

export async function runLive({ context, page, baseUrl, targets, runId = 'live', onRow, collection = 'mugen' }) {
  return runHarnessLive({ context, page, baseUrl, targets, runId, onRow, pose: false, collection });
}

export async function runPoseLive({ context, page, baseUrl, targets, runId = 'live-poses', onRow, collection = 'mugen' }) {
  return runHarnessLive({ context, page, baseUrl, targets, runId, onRow, pose: true, collection });
}

async function cliMain() {
  const raw = process.argv.slice(2);
  const args = {};
  for (let i = 0; i < raw.length; i += 1) {
    const cur = raw[i];
    if (!cur.startsWith('--')) continue;
    const key = cur.slice(2);
    if (key === 'missing' || key === 'all' || key === 'poses') { args[key] = true; continue; }
    args[key] = raw[i + 1];
    i += 1;
  }
  const root = path.resolve(HERE, '..');
  const collection = args.collection || 'mugen';
  if (!COLLECTIONS[collection]) throw new Error(`unknown --collection ${collection}; use mugen, kofa, or sfa`);
  if (!args.poses && collection !== 'mugen') {
    throw new Error('attack live rows are M.U.G.E.N-only; pass --poses for KOFA/SFA3 pose proof');
  }
  let targets;
  if (args['ids-file']) {
    targets = JSON.parse(fs.readFileSync(args['ids-file'], 'utf8'));
  } else if (args.missing || args.all) {
    const cfg = COLLECTIONS[collection];
    if (args.catalog && collection === 'sfa') throw new Error('--catalog is not supported for SFA3');
    const catalogTargets = loadCollectionCatalog(root, collection, args.catalog || null);
    const livePath = args['existing-live'] || path.join(root, cfg.live);
    const existing = args.missing && fs.existsSync(livePath) ? JSON.parse(fs.readFileSync(livePath, 'utf8')) : { results: [] };
    const existingRows = args.poses ? (existing.pose_results || []) : (existing.results || []);
    const have = new Set(existingRows
      .filter((r) => !args.poses || r.verdict === 'MATCH')
      .map((r) => r.fighter));
    targets = catalogTargets
      .filter((c) => args.all || !have.has(c.id))
      .map((c) => ({ id: c.id, name: c.name }));
  } else {
    throw new Error('pass --missing, --all, or --ids-file ids.json');
  }
  if (!targets.length) {
    console.log(args.poses ? 'all requested live pose rows already exist' : 'all requested live rows already exist');
    return;
  }
  if (!args['cdp-url']) configureBundledBrowserEnv(root);
  let chromium;
  try {
    ({ chromium } = await import('playwright'));
  } catch (err) {
    if (err && err.code === 'ERR_MODULE_NOT_FOUND') {
      console.error('Missing playwright. From the repo root run: npm ci && npx playwright install chromium');
      process.exit(1);
    }
    throw err;
  }
  const browser = args['cdp-url']
    ? await chromium.connectOverCDP(args['cdp-url'])
    : await chromium.launch({ headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'] });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    await preparePage(page, args['base-url'] || 'http://127.0.0.1:3000/');
    const rows = args.poses
      ? await runPoseLive({ page, targets, runId: args['run-id'] || 'cli-poses', collection })
      : await runLive({ page, targets, runId: args['run-id'] || 'cli' });
    const cfg = COLLECTIONS[collection];
    const defaultOut = args.poses
      ? cfg.defaultPoseOut
      : (cfg.defaultLiveOut || 'build/mugen/live-new.json');
    const out = args.out || path.join(root, defaultOut);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    fs.writeFileSync(out, JSON.stringify(rows, null, 1));
    console.log(`wrote ${rows.length} ${args.poses ? `live pose (${collection})` : 'live'} rows to ${out}`);
  } finally {
    if (!args['cdp-url']) await browser.close();
  }
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  cliMain().catch((err) => { console.error(err); process.exit(1); });
}
