// Engine audit for a slice of the roster: every move (base slots and extra
// source moves) must exist, have valid frames, start from its command input
// and connect. Usage: node tools/audit_move_engine.mjs --start 0 --end 300
import { ROSTER, RULES } from '../js/data.js';
import { Match } from '../js/game.js';
import { commandInputs } from '../js/commands.js';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const args = process.argv.slice(2);
function arg(name, fallback) {
  const i = args.indexOf(`--${name}`);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
}
const start = Number(arg('start', '0'));
const end = Number(arg('end', String(ROSTER.length)));
const onlyIds = arg('ids', '') ? new Set(arg('ids', '').split(',').filter(Boolean)) : null;
const failures = [];
const fail = (msg) => { if (failures.length < 200) failures.push(msg); };

const metaCache = new Map();
function loadMeta(file) {
  if (!metaCache.has(file)) metaCache.set(file, JSON.parse(fs.readFileSync(path.join(ROOT, file), 'utf8')));
  return metaCache.get(file);
}
function frameCount(char, name, meta = loadMeta(char.meta)) {
  const spec = char.anims[name] || {};
  if (Array.isArray(spec.holds)) return spec.holds.length;
  const rowDef = spec.extra ? meta?.moveRows?.[spec.row] : meta?.rows?.[spec.row];
  if (rowDef && Array.isArray(rowDef.frames) && rowDef.frames.length) {
    const from = spec.from ?? 0;
    const to = Math.min(spec.to ?? rowDef.frames.length - 1, rowDef.frames.length - 1);
    return Math.max(0, to - from + 1);
  }
  if (spec.to != null) return spec.to - (spec.from ?? 0) + 1;
  if (char.counts && char.counts[name]) return char.counts[name];
  return 8;
}
function makeSprites(char) {
  const anims = {};
  for (const [name, spec] of Object.entries(char.anims)) {
    const count = Math.max(1, frameCount(char, name));
    anims[name] = {
      fps: spec.fps ?? 12, loop: Boolean(spec.loop), hold: Boolean(spec.hold),
      holds: Array.isArray(spec.holds) ? [...spec.holds] : null,
      frames: Array.from({ length: count }, () => ({ x: 0, y: 0, w: 32, h: 48, ox: -16, oy: -48 })),
      tweak: { dx: spec.dx ?? 0, dy: spec.dy ?? 0 },
    };
  }
  return { anims, canvas: null };
}
const stage = { groundY: 640, draw() {} };

function resetFight(match, p1x = 760, p2x = 838) {
  const [p1, p2] = match.fighters;
  p1.reset(p1x, 1);
  p2.reset(p2x, -1);
  p1.meter = RULES.maxMeter;
  p2.meter = 0;
  match.projectiles = [];
  match.sparks = [];
  match.hitstop = 0;
  match.shakeState = null;
  match.phase = 'fight';
  match.phaseT = 0;
  match.timeFrames = RULES.roundSeconds * 60;
  match.timeUp = false;
  match.banner = null;
  match.result = null;
  match.trainingLog = { lastCombo: 0, lastDamage: 0 };
  return [p1, p2];
}
function feed(match, steps, prevRef, onTick = null) {
  for (const step of steps) {
    match.tick({ p1: step, p2: {} }, prevRef.prev);
    prevRef.prev = { p1: step, p2: {} };
    if (onTick && onTick() === false) return false;
  }
  return true;
}
function neutralTicks(match, count, prevRef, onTick = null) {
  for (let i = 0; i < count; i += 1) {
    match.tick({ p1: {}, p2: {} }, prevRef.prev);
    prevRef.prev = { p1: {}, p2: {} };
    if (onTick && onTick() === false) return false;
  }
  return true;
}

let tested = 0;
const testedIds = [];
const hist = {};
for (let index = 0; index < ROSTER.length; index += 1) {
  const char = ROSTER[index];
  if (onlyIds) { if (!onlyIds.has(char.id)) continue; }
  else if (index < start || index >= end) continue;
  testedIds.push(char.id);
  hist[char.moveOrder.length] = (hist[char.moveOrder.length] || 0) + 1;
  const sprites = makeSprites(char);
  const match = new Match({
    stage, roster: [char, char], spritesById: { [char.id]: sprites },
    mode: 'training', training: { dummy: 'idle', refill: false, hitboxes: false },
  });
  match.resetTraining();
  for (const id of char.moveOrder) {
    const move = char.moves[id];
    if (!move) { fail(`${char.id}.${id}: missing move`); continue; }
    if (!char.anims[move.anim]) { fail(`${char.id}.${id}: missing anim ${move.anim}`); continue; }
    if (move.projectile && !char.anims[move.projectile.anim]) fail(`${char.id}.${id}: missing projectile anim`);
    if (!move.projectile) {
      const max = frameCount(char, move.anim) - 1;
      const [hf, ht] = move.hitFrames || [];
      if (!(hf >= 0 && ht >= hf && ht <= max)) fail(`${char.id}.${id}: hitFrames ${hf}-${ht} outside 0-${max}`);
      if (!move.box || !(move.box.w > 0) || !(move.box.h > 0)) fail(`${char.id}.${id}: bad melee box`);
    }
    const [p1, p2] = resetFight(match);
    const prevRef = { prev: { p1: {}, p2: {} } };
    const before = {
      hits: match.stats.hits, blocks: match.stats.blocks,
      projectiles: match.stats.projectilesSpawned, used: match.stats.usedMoves[id] || 0,
    };
    let started = false;
    let connected = false;
    let startedId = null;
    const check = () => {
      if (p1.state === 'attack' && p1.attack && p1.attack.id === id) started = true;
      if (p1.state === 'attack' && p1.attack && startedId == null) startedId = p1.attack.id;
      if ((match.stats.usedMoves[id] || 0) > before.used) started = true;
      if (match.stats.hits > before.hits || match.stats.blocks > before.blocks) connected = true;
      if (move.projectile && match.stats.projectilesSpawned > before.projectiles) connected = true;
      return !(started && connected);
    };
    feed(match, commandInputs(move.cmd, true), prevRef, check);
    if (!(started && connected)) neutralTicks(match, 90, prevRef, check);
    tested += 1;
    if (!started) {
      fail(`${char.id}.${id}: input ${move.input} (${JSON.stringify(move.cmd)}) did not start the move (started ${startedId || 'none'})`);
    } else if (!connected) {
      fail(`${char.id}.${id}: move started but never connected`);
    }
  }
}
console.log(`Engine audit: ${testedIds.length} fighters, ${tested} moves tested, ${failures.length} failure(s)`);
console.log(`Move counts: ${JSON.stringify(Object.fromEntries(Object.entries(hist).sort((a, b) => Number(a[0]) - Number(b[0]))))}`);
for (const message of failures) console.log(`FAIL ${message}`);
process.exit(failures.length ? 1 : 0);
