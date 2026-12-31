// Verifies every fighter's move set through the real command parser and match
// engine, KO/win pose holds, intro/crouch/run pose resolution, playback and
// artwork, all 13 atlas pose rows / every frame for valid bounds and non-empty
// pixels, tag switching, training dummy blocking and AI combo/juggle
// behaviour. Run with: node tools/verify_movesets.mjs

import { ROSTER, RULES, MOVE_PRIORITY, PURE_PROJECTILE_IDS } from '../js/data.js';
import { EFFECT_ONLY_POSES, SPECIAL_ROW_OVERRIDES } from './pose_overrides.mjs';
import { Match } from '../js/game.js';
import { createAI, aiInput } from '../js/ai.js';
import { buildBracket, advanceBracketRound } from '../js/bracket.js';
import { commandInputs, MOTIONS } from '../js/commands.js';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  POSE_NAMES,
  POSE_SHOW,
  POSE_EXTRA_CONTRACT,
  POSE_VEC_SIZE,
  POSE_VEC_LEN,
  POSE_NEAR_THRESHOLD,
  POSE_NEAR_LIMIT,
  POSE_NO_FALLEN_RE,
  POSE_KEEP_KO_RE,
  POSE_MIN_FRAME_SIDE,
  POSE_ALIAS_VERSION,
  POSE_ALIAS_KINDS,
  SFA_BASE_ROWS,
  SFA_POSE_ROWS,
  decodePNG,
  extractPoseFrame,
  normalizePoseFrameParts,
  poseReferenceHeight,
  poseMedianGeometry,
  poseGeometryRuleFailure,
  poseGeometry,
  poseIsFallenKnockdown,
  poseIsUprightKO,
  poseMaeSumLimited,
  poseFrameNear,
  poseFrameSetRelation,
  poseFrameExactKey,
  poseFrameExactSetRelation,
  poseExactRelationName,
  posePairOrder,
  posePairKey,
  poseBaseRow,
  poseCatalogAction,
  poseAllNear,
  poseAliasKey,
  emptyPoseAliasKindCounts,
  loadPoseFallbackCatalog,
} from './pose_art.mjs';

const MOVE_IDS = ['lp', 'mp', 'hp', 'lk', 'mk', 'hk', 'overhead', 'sweep', 'rising', 'qcfP', 'qcbK', 'hcfP', 'superP', 'superK'];
const EXTRA_MOVE_ID_RE = /^ex[1-9]\d*$/;
const EXTRA_NAME_FALLBACK_RE = /^(Special|Super) Move( \d+)?$/; // generated fallback names for extra moves
const EXTRA_POSES = JSON.parse(fs.readFileSync(new URL('../assets/extra-poses.json', import.meta.url), 'utf8'));
const EXTRA_POSE_NAMES = [...new Set([...Object.keys(POSE_EXTRA_CONTRACT), ...Object.keys(EXTRA_POSES)])];
const REQUIRED_ANIMS = ['idle', 'walk', 'back', 'jump', 'lp', 'hp', 'kick', 'special', 'block', 'hurt', 'ko', 'win', 'taunt', ...EXTRA_POSE_NAMES];
const failures = [];
const fail = (message) => {
  if (failures.length < 80) failures.push(message);
};

const PROJECT_ROOT = fileURLToPath(new URL('..', import.meta.url));
const poseMetaCache = new Map();
function loadPoseMeta(file) {
  if (!poseMetaCache.has(file)) {
    poseMetaCache.set(file, JSON.parse(fs.readFileSync(path.join(PROJECT_ROOT, file), 'utf8')));
  }
  return poseMetaCache.get(file);
}

// Match production buildAnimations: clamp `to` to the atlas row length and
// slice `from..to`, so mock frame counts equal the frames the game really plays.
function frameCount(char, name, meta = loadPoseMeta(char.meta)) {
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
      fps: spec.fps ?? 12,
      loop: Boolean(spec.loop),
      hold: Boolean(spec.hold),
      holds: Array.isArray(spec.holds) ? [...spec.holds] : null,
      frames: Array.from({ length: count }, () => ({ x: 0, y: 0, w: 32, h: 48, ox: -16, oy: -48 })),
      tweak: { dx: spec.dx ?? 0, dy: spec.dy ?? 0 },
    };
  }
  return { anims, canvas: null };
}

// Use the shipped VANISH stage floor height so pose/move geometry matches the
// current screenpack build (the manifest is owned by tools/import_kof_tm.py).
const stageManifest = JSON.parse(fs.readFileSync(new URL('../assets/kof-tm/stage/vanish.json', import.meta.url), 'utf8'));
if (stageManifest.name !== 'VANISH' || !Number.isFinite(stageManifest.groundY)) {
  throw new Error(`Invalid VANISH stage manifest: ${JSON.stringify({ name: stageManifest.name, groundY: stageManifest.groundY })}`);
}
const stage = { groundY: stageManifest.groundY, draw() {} };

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

// ---------- 1. roster and metadata checks ----------

if (ROSTER.length !== 1789) fail(`roster count ${ROSTER.length} != 1789`);
const counts = { sfa: 0, kofa: 0, mugen: 0 };
for (const char of ROSTER) {
  if (char.collection === 'mugen') counts.mugen += 1;
  else if (char.collection === 'kofa') counts.kofa += 1;
  else counts.sfa += 1;
}
if (counts.sfa !== 5 || counts.kofa !== 1011 || counts.mugen !== 773) {
  fail(`collection counts ${JSON.stringify(counts)} != 5/1011/773`);
}
for (const [name, want] of Object.entries(POSE_EXTRA_CONTRACT)) {
  const tpl = EXTRA_POSES[name];
  if (!tpl || typeof tpl !== 'object') { fail(`extra-poses.json missing ${name}`); continue; }
  if (tpl.base !== want.base) fail(`extra-poses.json ${name} base ${tpl.base} != ${want.base}`);
  if ((tpl.maxFrames ?? null) !== want.maxFrames) fail(`extra-poses.json ${name} maxFrames ${tpl.maxFrames} != ${want.maxFrames}`);
  const wantTemplateFps = want.inheritFps ? null : want.fps;
  if ((tpl.fps ?? null) !== wantTemplateFps) fail(`extra-poses.json ${name} fps ${tpl.fps} != ${wantTemplateFps}`);
  if (Boolean(tpl.loop) !== want.loop) fail(`extra-poses.json ${name} loop ${Boolean(tpl.loop)} != ${want.loop}`);
}
for (const [name, tpl] of Object.entries(EXTRA_POSES)) {
  if (!tpl || typeof tpl !== 'object') { fail(`extra-poses.json ${name} is not an object`); continue; }
  if (!POSE_SHOW.includes(tpl.base)) fail(`extra-poses.json ${name} base ${tpl.base} is not a sheet pose`);
  if (tpl.maxFrames !== undefined && (!Number.isInteger(tpl.maxFrames) || tpl.maxFrames < 1)) {
    fail(`extra-poses.json ${name} maxFrames ${tpl.maxFrames} is not a positive integer`);
  }
  if (tpl.fps !== undefined && !(tpl.fps > 0)) fail(`extra-poses.json ${name} fps ${tpl.fps} is not positive`);
}

let projectileFighters = 0;
let totalMoves = 0;
let totalProjectileMoves = 0;
const projectileIds = [];

for (const char of ROSTER) {
  for (const name of REQUIRED_ANIMS) {
    if (!char.anims[name]) fail(`${char.id}: missing anim ${name}`);
  }
  if (char.anims.win && (char.anims.win.loop !== false || char.anims.win.hold !== true)) {
    fail(`${char.id}: win anim is not held (loop=${char.anims.win.loop}, hold=${char.anims.win.hold})`);
  }
  if (char.anims.ko && (char.anims.ko.loop !== false || char.anims.ko.hold !== true)) {
    fail(`${char.id}: ko anim is not held (loop=${char.anims.ko.loop}, hold=${char.anims.ko.hold})`);
  }
  for (const id of MOVE_IDS) {
    if (!char.moves[id]) fail(`${char.id}: missing move ${id}`);
  }
  const extraList = Array.isArray(char.extraMoveList) ? char.extraMoveList : [];
  const extraIds = extraList.map((info) => info && info.id);
  for (const id of extraIds) {
    if (!EXTRA_MOVE_ID_RE.test(String(id))) fail(`${char.id}: bad extra move id ${id}`);
    if (!char.moves[id]) fail(`${char.id}: extra move ${id} missing from moves`);
    if (extraIds.indexOf(id) !== extraIds.lastIndexOf(id)) fail(`${char.id}: duplicate extra move id ${id}`);
  }
  for (const id of Object.keys(char.moves)) {
    if (!MOVE_IDS.includes(id) && !extraIds.includes(id)) fail(`${char.id}: undeclared move ${id}`);
  }
  const basePriority = MOVE_PRIORITY.filter((id) => char.moves[id]);
  const sortedExtras = extraList.slice().sort((a, b) => (a.priority ?? 99) - (b.priority ?? 99)
    || (parseInt(String(a.id).slice(2), 10) || 0) - (parseInt(String(b.id).slice(2), 10) || 0));
  const insertAt = basePriority.indexOf('overhead');
  const expectedOrder = insertAt < 0
    ? [...basePriority, ...sortedExtras.map((info) => info.id)]
    : [...basePriority.slice(0, insertAt), ...sortedExtras.map((info) => info.id), ...basePriority.slice(insertAt)];
  if (!Array.isArray(char.moveOrder) || JSON.stringify(char.moveOrder) !== JSON.stringify(expectedOrder)) {
    fail(`${char.id}: moveOrder ${JSON.stringify(char.moveOrder)} != ${JSON.stringify(expectedOrder)}`);
  }
  if (Array.isArray(char.moveOrder) && char.moveOrder.length !== Object.keys(char.moves).length) {
    fail(`${char.id}: moveOrder length ${char.moveOrder.length} != move count ${Object.keys(char.moves).length}`);
  }
  if (MOVE_PRIORITY.some((id) => !char.moveOrder?.includes(id))) {
    fail(`${char.id}: moveOrder missing priority ids`);
  }

  let hasProjectile = false;
  const usedAnims = new Set();
  for (const [id, move] of Object.entries(char.moves)) {
    totalMoves += 1;
    if (!move.id || move.id !== id) fail(`${char.id}.${id}: bad id ${move.id}`);
    if (!move.name || !move.input) fail(`${char.id}.${id}: missing name/input`);
    if (!move.cmd || !move.cmd.button) fail(`${char.id}.${id}: missing cmd`);
    if (!char.anims[move.anim]) fail(`${char.id}.${id}: anim ${move.anim} missing`);
    if (!(move.damage > 0) || !(move.hitstun > 0) || !(move.blockstun > 0) || !(move.hitstop > 0)) {
      fail(`${char.id}.${id}: bad damage/stun numbers`);
    }
    if ((move.cost || 0) > RULES.maxMeter) fail(`${char.id}.${id}: cost ${move.cost} > maxMeter`);
    if (move.type === 'super' && move.cost !== RULES.superCost) fail(`${char.id}.${id}: super cost ${move.cost}`);
    if (move.type === 'special' && move.cost !== 0 && move.cost !== RULES.specialCost) {
      fail(`${char.id}.${id}: special cost ${move.cost}`);
    }
    const inputs = commandInputs(move.cmd, true);
    if (!inputs.length) fail(`${char.id}.${id}: no command inputs`);
    if (move.projectile) {
      hasProjectile = true;
      totalProjectileMoves += 1;
      const proj = move.projectile;
      if (!proj.anim || !char.anims[proj.anim]) fail(`${char.id}.${id}: projectile anim ${proj.anim} missing`);
      else usedAnims.add(proj.anim);
      if (!(proj.speed > 0) || !(proj.damage > 0)) fail(`${char.id}.${id}: bad projectile spec`);
      if (move.hitFrames && move.hitFrames.length) fail(`${char.id}.${id}: projectile move has melee hitFrames`);
      if (move.box) fail(`${char.id}.${id}: projectile move has melee box`);
    } else {
      usedAnims.add(move.anim);
      if (!move.box || !(move.box.w > 0) || !(move.box.h > 0)) fail(`${char.id}.${id}: missing melee box`);
      if (!Array.isArray(move.hitFrames) || move.hitFrames.length !== 2) {
        fail(`${char.id}.${id}: bad hitFrames ${JSON.stringify(move.hitFrames)}`);
      } else {
        const [from, to] = move.hitFrames;
        const max = frameCount(char, move.anim) - 1;
        if (from < 0 || to < from || to > max) {
          fail(`${char.id}.${id}: hitFrames ${from}-${to} outside ${move.anim} (0-${max})`);
        }
      }
    }
    if (move.grab && !move.unblockable) fail(`${char.id}.${id}: grab is not unblockable`);
    if (move.launch && !(move.launchVy < 0)) fail(`${char.id}.${id}: launch without negative launchVy`);
  }
  for (const row of ['lp', 'hp', 'kick', 'special']) {
    if (!usedAnims.has(row)) fail(`${char.id}: sheet row ${row} is not used by any move`);
  }
  if (char.anims.fireball && !usedAnims.has('fireball')) fail(`${char.id}: fireball row is not used`);
  if (hasProjectile) {
    const hasExtraProjectile = Object.values(char.extraMoves || {}).some((info) => info && info.projectile)
      || extraList.some((info) => info && info.projectile);
    if (char.sheetProjectile) {
      projectileFighters += 1;
      projectileIds.push(char.id);
      const sheet = char.sheetProjectile;
      for (const id of ['qcfP', 'superP']) {
        const move = char.moves[id];
        if (!move.projectile || move.projectile.anim !== sheet.anim) {
          fail(`${char.id}.${id}: projectile does not use sheet anim ${sheet.anim}`);
        }
      }
    } else if (!hasExtraProjectile) {
      fail(`${char.id}: projectile moves without sheetProjectile metadata or projectile extra`);
    }
  }
}

const extraProjectileIds = ROSTER.filter((char) => Object.values(char.extraMoves || {}).some((info) => info && info.projectile)
  || (Array.isArray(char.extraMoveList) ? char.extraMoveList : []).some((info) => info && info.projectile)).map((char) => char.id).sort();
const expectedProjectileIds = ['dhalsim', ...PURE_PROJECTILE_IDS].sort();
if (JSON.stringify([...projectileIds].sort()) !== JSON.stringify(expectedProjectileIds)) {
  fail(`projectile fighters ${JSON.stringify(projectileIds.sort())} != ${JSON.stringify(expectedProjectileIds)}`);
}
if (projectileFighters !== 1 + PURE_PROJECTILE_IDS.length) {
  fail(`projectile fighter count ${projectileFighters} != ${1 + PURE_PROJECTILE_IDS.length}`);
}

// 1b. Real source move layer: every extraMoves entry must use a special or
// super slot, an extra anim declared in the roster (moveAnims), a moveRows
// row in the fighter's meta, and an existing move sheet PNG whose pixels
// contain every row frame. Extra anims must all be bound to a move.
const REAL_SLOTS = new Set(['qcbK', 'hcfP', 'rising', 'superP', 'superK']);
const pngSizeCache = new Map();
function pngSize(file) {
  if (!pngSizeCache.has(file)) {
    let size = null;
    try {
      const buf = fs.readFileSync(path.join(PROJECT_ROOT, file));
      if (buf.length >= 24 && buf.toString('latin1', 1, 4) === 'PNG') {
        size = { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
      }
    } catch {
      size = null;
    }
    pngSizeCache.set(file, size);
  }
  return pngSizeCache.get(file);
}
// Safety policy for real move names (mirrors tools/extract_pack_moves.py
// clean_name): display-safe characters, length and display width, no command
// notation, no wrong-codec (mojibake) artifacts. A generic fallback name must
// match its slot exactly; any other name must not look generic.
const NAME_FALLBACK = { sp1: 'Special Move', sp2: 'Special Move 2', sp3: 'Special Move 3', sup1: 'Super Move', sup2: 'Super Move 2' };
const NAME_ALLOWED_RE = /^[\p{L}\p{N}\p{M} '&+!.\-・]+$/u;
const NAME_SANDWICH_RE = /[A-Za-z][\u3041-\u30fa\u3400-\u9fff][A-Za-z]/;
const NAME_LATIN_BEFORE_CJK_RE = /(?<![A-Za-z])([A-Za-z]{2,})(?=[\u3041-\u30fa\u3400-\u9fff])/g;
const NAME_ACCENT_RUN_RE = /[\u00c0-\u00ff]{3,}/;
const NAME_NOTATION_RES = [
  /^s(?:up|p)?\d+$/i,
  /^[a-z]{1,3}\d+$/i,
  /^\d*(?:qcf|qcb|dp|hcf|hcb|charge|236|214|623|41236|63214|2626|2424|360|720)+[a-z0-9]*$/i,
  /^[A-Za-z](?:・[A-Za-z])+$/,
];
function namePolicyProblem(name, animSlot, extra = false) {
  if (typeof name !== 'string' || !name) return 'name is empty';
  if (extra && EXTRA_NAME_FALLBACK_RE.test(name)) return null;
  if (name === NAME_FALLBACK[animSlot]) return null;
  if (/^(Special|Super) Move/.test(name)) return `generic name does not match fallback ${JSON.stringify(NAME_FALLBACK[animSlot])}`;
  const chars = [...name];
  if (chars.length < 2 || chars.length > 26) return `name length ${chars.length} out of range`;
  let width = 0;
  for (const ch of chars) width += /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/.test(ch) ? 2 : 1;
  if (width > 30) return `name display width ${width} > 30`;
  if (/[\ufffd\x00-\x1f\x7f-\x9f]/.test(name)) return 'name has control or replacement characters';
  if (!NAME_ALLOWED_RE.test(name)) return 'name has characters outside the allowed set';
  if (!/^\p{L}/u.test(name)) return 'name does not start with a letter';
  const low = name.toLowerCase();
  const compact = low.replace(/ /g, '');
  const alnum = low.replace(/[^a-z0-9]/g, '');
  if (NAME_NOTATION_RES.some((rx) => rx.test(compact) || rx.test(alnum))) return 'name looks like command notation';
  if (NAME_SANDWICH_RE.test(name)) return 'name has a Latin letter glued to CJK (wrong-codec artifact)';
  if (NAME_ACCENT_RUN_RE.test(name)) return 'name has an accented-letter run (wrong-codec artifact)';
  if (/^[\u00c0-\u00ff]+$/.test(name)) return 'name is only Latin-1 accent letters (wrong-codec artifact)';
  for (const match of name.matchAll(NAME_LATIN_BEFORE_CJK_RE)) {
    const run = match[1];
    if (!/^[A-Z]+$/.test(run) && !['max', 'ex', 'lv', 'ver'].includes(run.toLowerCase())) {
      return `Latin run ${JSON.stringify(run)} glued to CJK (wrong-codec artifact)`;
    }
  }
  return null;
}
let realMoveFighters = 0;
let realMoveMoves = 0;
let realExtraMoves = 0;
let realMoveNamed = 0;
for (const char of ROSTER) {
  const extra = char.extraMoves;
  const castPose = char.sheetProjectile && char.sheetProjectile.pure ? 'hp' : 'special';
  const extraList = Array.isArray(char.extraMoveList) ? char.extraMoveList : [];
  const extraAnims = Object.entries(char.anims).filter(([, spec]) => spec.extra).map(([name]) => name);
  if (!extra && !extraList.length && !extraAnims.length && !char.moveSheet) continue;
  if (!extra) {
    fail(`${char.id}: move layer fields without extraMoves`);
    continue;
  }
  const meta = loadPoseMeta(char.meta);
  const rows = Array.isArray(meta.moveRows) ? meta.moveRows : [];
  if (!rows.length) fail(`${char.id}: extraMoves without meta.moveRows`);
  const sheetSize = char.moveSheet ? pngSize(char.moveSheet) : null;
  if (!sheetSize || !(sheetSize.width > 0) || !(sheetSize.height > 0)) {
    fail(`${char.id}: move sheet ${char.moveSheet} is missing or not a PNG`);
  }
  const entries = Object.entries(extra);
  if (!entries.length) fail(`${char.id}: empty extraMoves`);
  realMoveFighters += 1;
  for (const [slot, info] of entries) {
    realMoveMoves += 1;
    if (!REAL_SLOTS.has(slot)) fail(`${char.id}: extraMoves slot ${slot} is not a special or super slot`);
    const move = char.moves[slot];
    if (!move) {
      fail(`${char.id}.${slot}: extraMoves slot has no move`);
      continue;
    }
    if (info.projectile) {
      if (move.anim !== castPose) fail(`${char.id}.${slot}: projectile move anim ${move.anim} != cast pose ${castPose}`);
      if (!move.projectile || move.projectile.anim !== info.anim) fail(`${char.id}.${slot}: projectile anim does not point at ${info.anim}`);
      if ((move.hitFrames || []).length) fail(`${char.id}.${slot}: projectile move has a melee hit window`);
      if (move.box || move.grab || move.unblockable || move.low || move.overhead || move.knockdown) {
        fail(`${char.id}.${slot}: projectile move keeps melee-only flags`);
      }
      if (move.type !== 'super' && (move.launch || move.launchVy != null || move.shake)) {
        fail(`${char.id}.${slot}: non-super projectile move keeps launch or shake`);
      }
    } else if (move.anim !== info.anim) {
      fail(`${char.id}.${slot}: move anim ${move.anim} != extraMoves anim ${info.anim}`);
    }
    if (move.name !== info.name) fail(`${char.id}.${slot}: move name ${move.name} != ${info.name}`);
    const nameProblem = namePolicyProblem(info.name, info.anim);
    if (nameProblem) fail(`${char.id}.${slot}: ${nameProblem} (${JSON.stringify(info.name)})`);
    else if (info.name !== NAME_FALLBACK[info.anim]) realMoveNamed += 1;
    const spec = char.anims[info.anim];
    if (!spec || !spec.extra) {
      fail(`${char.id}.${slot}: extra anim ${info.anim} is missing or not marked extra`);
      continue;
    }
    if (!char.moveSheet || !info.anim || !char.anims[info.anim]) fail(`${char.id}.${slot}: move layer link is incomplete`);
    if (!move.projectile) {
      const max = frameCount(char, move.anim) - 1;
      const [hf, ht] = move.hitFrames || [];
      if (!(hf >= 0 && ht >= hf && ht <= max)) fail(`${char.id}.${slot}: hitFrames ${hf}-${ht} outside ${move.anim} (0-${max})`);
    }
  }
  for (const info of extraList) {
    realMoveMoves += 1;
    realExtraMoves += 1;
    if (!info || !EXTRA_MOVE_ID_RE.test(String(info.id))) {
      fail(`${char.id}: extra move bad id ${JSON.stringify(info && info.id)}`);
      continue;
    }
    if (info.anim !== info.id) fail(`${char.id}.${info.id}: extra anim ${info.anim} != id`);
    const move = char.moves[info.id];
    if (!move) continue;
    if (info.projectile) {
      if (move.anim !== castPose) fail(`${char.id}.${info.id}: projectile move anim ${move.anim} != cast pose ${castPose}`);
      if (!move.projectile || move.projectile.anim !== info.anim) fail(`${char.id}.${info.id}: projectile anim does not point at ${info.anim}`);
      if ((move.hitFrames || []).length) fail(`${char.id}.${info.id}: projectile move has a melee hit window`);
      if (move.box || move.grab || move.unblockable || move.low || move.overhead || move.knockdown) {
        fail(`${char.id}.${info.id}: projectile move keeps melee-only flags`);
      }
      if (move.type !== 'super' && (move.launch || move.launchVy != null || move.shake)) {
        fail(`${char.id}.${info.id}: non-super projectile move keeps launch or shake`);
      }
    } else if (move.anim !== info.anim) {
      fail(`${char.id}.${info.id}: move anim ${move.anim} != extraMoveList anim ${info.anim}`);
    }
    if (move.name !== info.name) fail(`${char.id}.${info.id}: move name ${move.name} != ${info.name}`);
    if (move.input !== info.input) fail(`${char.id}.${info.id}: move input ${move.input} != ${info.input}`);
    if (move.type !== info.type) fail(`${char.id}.${info.id}: move type ${move.type} != ${info.type}`);
    const wantCost = info.type === 'super' ? RULES.superCost : RULES.specialCost;
    if (move.cost !== wantCost) fail(`${char.id}.${info.id}: cost ${move.cost} != ${wantCost}`);
    if (!move.cmd || JSON.stringify(move.cmd) !== JSON.stringify(info.cmd)) fail(`${char.id}.${info.id}: cmd drift`);
    if (move.cmd && move.cmd.motion && !MOTIONS[move.cmd.motion]) fail(`${char.id}.${info.id}: unsupported motion ${move.cmd.motion}`);
    if (move.cmd && !move.cmd.motion && !['1', '2', '3', '4', '6', '7', '8', '9'].includes(String(move.cmd.direction))) {
      fail(`${char.id}.${info.id}: bad direction ${move.cmd.direction}`);
    }
    const nameProblem = namePolicyProblem(info.name, info.anim, true);
    if (nameProblem) fail(`${char.id}.${info.id}: ${nameProblem} (${JSON.stringify(info.name)})`);
    else if (!EXTRA_NAME_FALLBACK_RE.test(info.name)) realMoveNamed += 1;
    const spec = char.anims[info.anim];
    if (!spec || !spec.extra) {
      fail(`${char.id}.${info.id}: extra anim ${info.anim} is missing or not marked extra`);
      continue;
    }
    if (!char.moveSheet) fail(`${char.id}.${info.id}: move layer has no moveSheet`);
    if (!info.projectile) {
      const max = frameCount(char, move.anim) - 1;
      const [hf, ht] = move.hitFrames || [];
      if (!(hf >= 0 && ht >= hf && ht <= max)) fail(`${char.id}.${info.id}: hitFrames ${hf}-${ht} outside ${move.anim} (0-${max})`);
    }
  }
  for (const animName of extraAnims) {
    const spec = char.anims[animName];
    if (!entries.some(([, info]) => info.anim === animName) && !extraList.some((info) => info.anim === animName)) {
      fail(`${char.id}: extra anim ${animName} is not bound to any move`);
    }
    const row = rows[spec.row];
    if (!row || !Array.isArray(row.frames) || !row.frames.length) {
      fail(`${char.id}: moveRows[${spec.row}] missing for ${animName}`);
      continue;
    }
    const from = spec.from ?? 0;
    const to = Math.min(spec.to ?? row.frames.length - 1, row.frames.length - 1);
    if (from < 0 || to < from || to >= row.frames.length) {
      fail(`${char.id}: ${animName} range ${from}-${to} outside moveRows[${spec.row}] (${row.frames.length} frames)`);
    }
    if (sheetSize) {
      for (const f of row.frames) {
        if (!(f.w > 0) || !(f.h > 0) || f.x < 0 || f.y < 0 || f.x + f.w > sheetSize.width || f.y + f.h > sheetSize.height) {
          fail(`${char.id}: moveRows[${spec.row}] frame outside ${char.moveSheet} (${sheetSize.width}x${sheetSize.height})`);
          break;
        }
      }
    }
  }
}
const moveCounts = ROSTER.map((char) => char.moveOrder.length);
const moveHistogram = {};
for (const n of moveCounts) moveHistogram[n] = (moveHistogram[n] || 0) + 1;
const fightersOverBase = moveCounts.filter((n) => n > MOVE_IDS.length).length;
console.log(`Real moves: ${realMoveFighters} fighters with source moves, ${realMoveMoves} moves bound to extra atlases (${realExtraMoves} extra moves), ${realMoveNamed} with source names`);
console.log(`Metadata: ${ROSTER.length} fighters, ${totalMoves} moves, ${projectileFighters} sheet-projectile fighters, ${extraProjectileIds.length} extra-projectile fighters (${totalProjectileMoves} projectile moves)`);
console.log(`Move spread: min ${Math.min(...moveCounts)}, max ${Math.max(...moveCounts)}, fighters over ${MOVE_IDS.length} moves ${fightersOverBase}, histogram ${JSON.stringify(moveHistogram)}`);
if (!(totalMoves > ROSTER.length * MOVE_IDS.length)) fail(`no extra source moves were added (${totalMoves} <= ${ROSTER.length * MOVE_IDS.length})`);
if (fightersOverBase < 1) fail('no fighter has more moves than the base move set');
if (Math.min(...moveCounts) < MOVE_IDS.length) fail(`a fighter has fewer than ${MOVE_IDS.length} moves`);
for (const char of ROSTER) {
  if (char.collection !== 'sfa' && char.moveOrder.length < MOVE_IDS.length + 1 && char.extraMoveList?.length) {
    fail(`${char.id}: extraMoveList did not raise its move count`);
  }
}

// ---------- 2. every move of every fighter through the real engine ----------

const startedAt = Date.now();
let testedMoves = 0;
let testedCombos = 0;
let testedPoses = 0;
let testedExtras = 0;

for (let index = 0; index < ROSTER.length; index += 1) {
  const char = ROSTER[index];
  const sprites = makeSprites(char);
  const spritesById = { [char.id]: sprites };
  const match = new Match({
    stage,
    roster: [char, char],
    spritesById,
    mode: 'training',
    training: { dummy: 'idle', refill: false, hitboxes: false },
  });
  match.resetTraining();

  // 2a. Every move must start from its directional input and connect.
  for (const id of char.moveOrder) {
    const move = char.moves[id];
    const [p1, p2] = resetFight(match, 760, 838);
    const prevRef = { prev: { p1: {}, p2: {} } };
    const before = {
      hits: match.stats.hits,
      blocks: match.stats.blocks,
      projectiles: match.stats.projectilesSpawned,
      used: match.stats.usedMoves[id] || 0,
    };
    const steps = commandInputs(move.cmd, true);
    let started = false;
    let connected = false;
    const check = () => {
      if (p1.state === 'attack' && p1.attack && p1.attack.id === id) started = true;
      if ((match.stats.usedMoves[id] || 0) > before.used) started = true;
      if (match.stats.hits > before.hits || match.stats.blocks > before.blocks) connected = true;
      if (move.projectile && match.stats.projectilesSpawned > before.projectiles) connected = true;
      return !(started && connected);
    };
    feed(match, steps, prevRef, check);
    if (!(started && connected)) neutralTicks(match, 90, prevRef, check);
    testedMoves += 1;
    if (!started) fail(`${char.id}.${id}: input ${move.input} did not start the move`);
    else if (!connected) fail(`${char.id}.${id}: move started but never connected (projectile=${Boolean(move.projectile)})`);
    if (move.projectile && match.stats.projectilesSpawned <= before.projectiles) {
      fail(`${char.id}.${id}: projectile did not spawn`);
    }
    if (!move.projectile && p2.hp >= p2.maxHp) {
      fail(`${char.id}.${id}: melee move did not damage the dummy`);
    }
  }

  // 2b. Cancel juggle: rising -> qcbK must cancel on hit and add a combo hit.
  {
    const [p1, p2] = resetFight(match, 760, 838);
    const prevRef = { prev: { p1: {}, p2: {} } };
    const beforeCancels = match.stats.cancels;
    const beforeHits = match.stats.hits;
    feed(match, commandInputs(char.moves.rising.cmd, true), prevRef);
    let hitLanded = false;
    neutralTicks(match, 45, prevRef, () => {
      if (match.stats.hits > beforeHits) {
        hitLanded = true;
        return false;
      }
      return true;
    });
    if (!hitLanded) {
      fail(`${char.id}: combo test rising did not hit`);
    } else {
      feed(match, commandInputs(char.moves.qcbK.cmd, true), prevRef);
      neutralTicks(match, 70, prevRef, () => !(match.stats.cancels > beforeCancels && match.stats.hits >= beforeHits + 2));
      if (!(match.stats.cancels > beforeCancels)) fail(`${char.id}: rising -> qcbK did not cancel`);
      if (match.stats.hits < beforeHits + 2) fail(`${char.id}: rising -> qcbK did not add a second hit`);
      if (p1.combo < 2 && match.stats.maxCombo < 2) fail(`${char.id}: combo counter did not reach 2`);
      testedCombos += 1;
    }
  }

  // 2c. KO and win poses: winner holds final win frame, loser holds final KO frame.
  // Training mode keeps HP at 1, so this uses a normal CPU-mode match.
  {
    const koMatch = new Match({ stage, roster: [char, char], spritesById, mode: 'cpu' });
    koMatch.resetRound();
    koMatch.startFight();
    const [p1, p2] = resetFight(koMatch, 760, 838);
    koMatch.wins = { p1: 1, p2: 0 };
    koMatch.round = 1;
    koMatch.result = null;
    p1.meter = RULES.maxMeter;
    p2.hp = 1;
    const prevRef = { prev: { p1: {}, p2: {} } };
    feed(koMatch, [{ hp: true }], prevRef);
    let guard = 0;
    while (koMatch.phase !== 'matchEnd' && guard < 260) {
      neutralTicks(koMatch, 1, prevRef);
      guard += 1;
    }
    if (koMatch.phase !== 'matchEnd') {
      fail(`${char.id}: KO did not end the match (phase ${koMatch.phase}, p2 hp ${p2.hp})`);
    } else {
      neutralTicks(koMatch, 420, prevRef);
      if (!koMatch.result || koMatch.result.winner !== 'p1') fail(`${char.id}: KO result winner ${koMatch.result?.winner}`);
      if (p1.state !== 'win' || p1.animName !== 'win') fail(`${char.id}: winner state ${p1.state}/${p1.animName}`);
      if (!p1.grounded || p1.y !== 0) fail(`${char.id}: winner not grounded (y=${p1.y})`);
      if (!p1.animDone || p1.frame !== p1.anim.frames.length - 1) {
        fail(`${char.id}: win pose did not hold final frame (frame ${p1.frame}/${p1.anim.frames.length - 1}, done=${p1.animDone})`);
      }
      if (p2.state !== 'ko' || p2.animName !== 'ko') fail(`${char.id}: loser state ${p2.state}/${p2.animName}`);
      if (!p2.grounded || p2.y !== 0) fail(`${char.id}: loser not grounded (y=${p2.y})`);
      if (!p2.animDone || p2.frame !== p2.anim.frames.length - 1) {
        fail(`${char.id}: KO pose did not hold final frame (frame ${p2.frame}/${p2.anim.frames.length - 1}, done=${p2.animDone})`);
      }
      testedPoses += 1;
    }
  }

  // 2d. Intro, crouch and run poses through the real engine: intro plays during
  // the round intro then returns to idle, down holds the single crouch frame,
  // and forward walk switches to run after 24 ticks then resets on the next walk.
  {
    testedExtras += 1;
    const introMatch = new Match({ stage, roster: [char, char], spritesById, mode: 'cpu' });
    introMatch.resetRound();
    const [ip1, ip2] = introMatch.fighters;
    if (introMatch.phase !== 'intro' || ip1.state !== 'intro' || ip1.animName !== 'intro'
        || ip2.state !== 'intro' || ip2.animName !== 'intro' || ip1.anim !== sprites.anims.intro) {
      fail(`${char.id}: round start state ${introMatch.phase}/${ip1.state}/${ip1.animName}/${ip2.state}/${ip2.animName}`);
    } else {
      const introPrev = { prev: { p1: {}, p2: {} } };
      neutralTicks(introMatch, 50, introPrev);
      if (introMatch.phase !== 'intro' || ip1.state !== 'intro' || ip1.animName !== 'intro'
          || ip1.frame < 0 || ip1.frame >= ip1.anim.frames.length) {
        fail(`${char.id}: intro pose did not play during round intro (phase ${introMatch.phase}, state ${ip1.state}/${ip1.animName}, frame ${ip1.frame})`);
      }
      neutralTicks(introMatch, 47, introPrev);
      if (introMatch.phase !== 'fight' || ip1.state !== 'idle' || ip1.animName !== 'idle'
          || ip2.state !== 'idle' || ip2.animName !== 'idle') {
        fail(`${char.id}: round intro did not return to idle (phase ${introMatch.phase}, state ${ip1.state}/${ip1.animName})`);
      }
    }

    const [c1] = resetFight(match, 760, 838);
    const crouchPrev = { prev: { p1: {}, p2: {} } };
    feed(match, [{ down: true }], crouchPrev);
    if (c1.state !== 'crouch' || c1.animName !== 'crouch' || c1.anim !== sprites.anims.crouch) {
      fail(`${char.id}: down did not start crouch (state ${c1.state}/${c1.animName})`);
    } else {
      let crouchOk = true;
      for (let i = 0; i < 8; i += 1) {
        feed(match, [{ down: true }], crouchPrev);
        if (c1.state !== 'crouch' || c1.animName !== 'crouch' || c1.frame !== 0) crouchOk = false;
      }
      if (!crouchOk) fail(`${char.id}: crouch did not hold its single frame (state ${c1.state}/${c1.animName}, frame ${c1.frame})`);
      neutralTicks(match, 1, crouchPrev);
      if (c1.state !== 'idle' || c1.animName !== 'idle') {
        fail(`${char.id}: crouch did not return to idle (state ${c1.state}/${c1.animName})`);
      }
    }

    const [r1] = resetFight(match, 300, 1500);
    const runPrev = { prev: { p1: {}, p2: {} } };
    let earlyRun = false;
    for (let tick = 1; tick <= 24; tick += 1) {
      feed(match, [{ right: true }], runPrev);
      if (r1.state !== 'walk' || r1.animName !== 'walk') earlyRun = true;
    }
    if (earlyRun || r1.walkT !== 24) {
      fail(`${char.id}: forward walk did not stay in walk for 24 ticks (walkT ${r1.walkT}, state ${r1.state}/${r1.animName})`);
    }
    feed(match, [{ right: true }], runPrev);
    if (r1.state !== 'walk' || r1.animName !== 'run' || r1.anim !== sprites.anims.run) {
      fail(`${char.id}: run did not start after 24 forward ticks (walkT ${r1.walkT}, state ${r1.state}/${r1.animName})`);
    } else {
      const runFrames = new Set([r1.frame]);
      let runLoopOk = true;
      for (let i = 0; i < 20; i += 1) {
        feed(match, [{ right: true }], runPrev);
        runFrames.add(r1.frame);
        if (r1.state !== 'walk' || r1.animName !== 'run' || r1.animDone) runLoopOk = false;
      }
      const runFrameCount = frameCount(char, 'run');
      if (!runLoopOk || r1.animName !== 'run' || r1.animDone) {
        fail(`${char.id}: run loop ended early (state ${r1.state}/${r1.animName}, done=${r1.animDone})`);
      }
      if (runFrames.size !== runFrameCount) {
        fail(`${char.id}: run played ${runFrames.size}/${runFrameCount} frames while held`);
      }
    }
    neutralTicks(match, 1, runPrev);
    if (r1.state !== 'idle' || r1.animName !== 'idle') {
      fail(`${char.id}: run did not return to idle (state ${r1.state}/${r1.animName})`);
    }
    let walkAgainOk = true;
    for (let tick = 1; tick <= 24; tick += 1) {
      feed(match, [{ right: true }], runPrev);
      if (r1.state !== 'walk' || r1.animName !== 'walk') walkAgainOk = false;
    }
    feed(match, [{ right: true }], runPrev);
    if (!walkAgainOk || r1.animName !== 'run') {
      fail(`${char.id}: run counter did not reset on the next walk (state ${r1.state}/${r1.animName}, walkT ${r1.walkT})`);
    }
  }

  if ((index + 1) % 200 === 0) {
    console.log(`Engine moves: ${index + 1}/${ROSTER.length} fighters (${testedMoves} moves, ${testedCombos} combos, ${testedPoses} KO/win pairs, ${testedExtras} intro/crouch/run suites)`);
  }
}

console.log(`Engine moves: ${testedMoves} move checks, ${testedCombos} cancel-juggle checks, ${testedPoses} KO/win pose checks, ${testedExtras} intro/crouch/run pose checks in ${((Date.now() - startedAt) / 1000).toFixed(1)}s`);

// ---------- 2e. pose artwork: rendered KO/win/taunt frames vs stance ----------
console.log('Pose artwork: decoding atlases and comparing rendered KO/win/taunt frames...');
const poseStartedAt = Date.now();
const poseFallbackCatalog = loadPoseFallbackCatalog(PROJECT_ROOT);
let poseLastSheetPath = null;
let poseLastPng = null;
function loadPoseSheet(file) {
  if (file !== poseLastSheetPath) {
    poseLastPng = decodePNG(path.join(PROJECT_ROOT, file));
    poseLastSheetPath = file;
  }
  return poseLastPng;
}
function buildPoseFrames(meta, png, rowIndex, from, to) {
  const row = meta.rows[rowIndex];
  if (!row) return null;
  const start = from ?? 0;
  const end = Math.min(to ?? row.frames.length - 1, row.frames.length - 1);
  const list = [];
  for (let fi = start; fi <= end; fi += 1) {
    const f = row.frames[fi];
    if (!f) {
      list.push({ row: rowIndex, index: fi, frame: null, vec: null, rect: null, empty: true });
      continue;
    }
    const rgba = extractPoseFrame(png, meta, f);
    const { box, vec } = normalizePoseFrameParts(rgba, f.w, f.h);
    const contentKey = poseFrameExactKey(rgba, f.w, f.h);
    list.push({ row: rowIndex, index: fi, frame: f, box, vec, contentKey, rect: `${f.x},${f.y},${f.w},${f.h}`, empty: vec === null });
  }
  return list;
}

const poseBad = new Set();
const poseNearBad = new Set();
const poseFallbackBad = new Set();
const poseRowBad = new Set();
const poseSharedBad = new Set();
const poseEmptyBad = new Set();
const poseFullRowBad = new Set();
const poseRowReuseFighters = new Set();
const poseRowReusePairs = new Map();
let poseNearFramePairs = 0;
let poseFallbackRows = 0;
let poseFrameComparisons = 0;
let poseNoteCount = 0;
let poseFullRowsChecked = 0;
let poseFullFramesChecked = 0;
let poseFullEmptyFrames = 0;
const poseAltCounts = { ko: 0, win: 0, taunt: 0 };
const poseExtraBad = new Set();
const poseUprightKO = new Set();
const poseUprightJustified = new Set();
const poseFallenKO = new Set();
const poseAltKOExceptions = new Set();
const poseStrictNotesValidated = { changed: 0, alternates: 0 };

const poseAliasDoc = JSON.parse(fs.readFileSync(path.join(PROJECT_ROOT, 'assets/pose-aliases.json'), 'utf8'));
if (poseAliasDoc.version !== POSE_ALIAS_VERSION) fail(`pose-aliases.json version ${poseAliasDoc.version} != ${POSE_ALIAS_VERSION}`);
const poseAliasMap = poseAliasDoc.aliases || {};
const poseGeometryExceptionMap = poseAliasDoc.geometry_exceptions || {};
const poseEffectiveMap = poseAliasDoc.effective || {};
const poseCatalog = new Map();
for (const file of ['assets/kofa/index.json', 'assets/mugen/index.json']) {
  const doc = JSON.parse(fs.readFileSync(path.join(PROJECT_ROOT, file), 'utf8'));
  for (const rec of doc.characters || []) poseCatalog.set(rec.id, rec);
}

// Shared pose-correctness validator used for the whole roster and for the
// negative self-check below. It proves source-row mapping, validates every
// recorded alias against real source/art evidence, requires aliases for every
// clone or idle-only pose, and enforces silhouette geometry rules.
function validatePoseCorrectness(char, meta, png, allFrames, opts = {}) {
  const errors = [];
  const fail = (message) => errors.push(message);
  const aliasList = opts.aliases ?? poseAliasMap[char.id] ?? [];
  const catalogRec = opts.catalogRec !== undefined ? opts.catalogRec : poseCatalog.get(char.id);
  const geometryExceptions = opts.geometryExceptions ?? poseGeometryExceptionMap[char.id] ?? {};
  const effectiveDoc = opts.effectiveDoc !== undefined ? opts.effectiveDoc : poseEffectiveMap[char.id];
  const isSfa = Boolean(SFA_POSE_ROWS[char.id]);
  const baseRow = (pose) => poseBaseRow(char, pose);
  const pureSpecial = !isSfa && PURE_PROJECTILE_IDS.includes(char.id);
  const specialPoseSpec = isSfa
    ? null
    : (pureSpecial
      ? char.anims.hp
      : SPECIAL_ROW_OVERRIDES[char.id]?.special ?? null);
  const animSpec = (pose) => (pose === 'special' && specialPoseSpec ? specialPoseSpec : char.anims[pose]);
  const effRow = (pose) => animSpec(pose)?.row;
  const effRange = (pose) => {
    const spec = animSpec(pose);
    const row = meta.rows[spec.row];
    const len = row?.frames.length ?? 0;
    return [spec.row, spec.from ?? 0, Math.min(spec.to ?? len - 1, len - 1)];
  };

  if (!isSfa) {
    if (!catalogRec) {
      fail(`pose ${char.id}: missing catalog record for source mapping`);
    } else {
      for (const pose of POSE_SHOW) {
        const action = catalogRec.actions?.[pose];
        if (action === undefined) {
          fail(`pose ${char.id}: catalog missing action for ${pose}`);
        } else if (typeof action === 'number') {
          if (!Number.isInteger(action) || action < 0) fail(`pose ${char.id}: catalog action for ${pose} is not a non-negative integer`);
        } else if (typeof action === 'string') {
          if (!action.toLowerCase().includes('fallback')) {
            fail(`pose ${char.id}: catalog action for ${pose} is not an integer or fallback`);
          }
        } else {
          fail(`pose ${char.id}: catalog action for ${pose} is not an integer or fallback`);
        }
        const rowLen = meta.rows[POSE_SHOW.indexOf(pose)]?.frames.length ?? 0;
        if (catalogRec.counts?.[pose] !== rowLen) {
          fail(`pose ${char.id}: catalog count ${pose} ${catalogRec.counts?.[pose]} != meta row ${rowLen}`);
        }
        if (pose === 'special' && effRow(pose) !== baseRow(pose)) {
          const allowedRow = specialPoseSpec?.row;
          if (!allowedRow || effRow(pose) !== allowedRow) {
            fail(`pose ${char.id}: source mapping special uses row ${effRow(pose)} instead of default row ${baseRow(pose)}`);
          }
        } else if (!['ko', 'win', 'taunt'].includes(pose) && effRow(pose) !== baseRow(pose)) {
          fail(`pose ${char.id}: source mapping ${pose} uses row ${effRow(pose)} instead of default row ${baseRow(pose)}`);
        }
      }
    }
  }
  if (!effectiveDoc) {
    fail(`pose ${char.id}: missing effective pose map in assets/pose-aliases.json`);
  } else {
    for (const pose of POSE_SHOW) {
      const want = effRange(pose);
      const got = effectiveDoc[pose];
      if (!Array.isArray(got) || got.length !== 3 || got[0] !== want[0] || got[1] !== want[1] || got[2] !== want[2]) {
        fail(`pose ${char.id}: effective map drift for ${pose} (${JSON.stringify(got)} != ${JSON.stringify(want)})`);
      }
    }
  }

  const pairRelations = new Map();
  const exactPairRelations = new Map();
  for (let i = 0; i < POSE_SHOW.length; i += 1) {
    for (let j = i + 1; j < POSE_SHOW.length; j += 1) {
      const a = POSE_SHOW[i]; const b = POSE_SHOW[j];
      const key = `${a}|${b}`;
      pairRelations.set(key, poseFrameSetRelation(allFrames[a], allFrames[b]));
      exactPairRelations.set(key, poseFrameExactSetRelation(allFrames[a], allFrames[b]));
    }
  }
  const getRel = (a, b) => pairRelations.get(posePairKey(a, b));
  const getExactRel = (a, b) => exactPairRelations.get(posePairKey(a, b));

  const aliasByKey = new Map();
  const aliasRows = new Set();
  const sourceAliasRows = new Set();
  const frameSharingRows = new Set();
  const aliasCounts = emptyPoseAliasKindCounts();
  const rowReuseByOriginal = new Map();
  const sourceActionPairs = new Set();
  const sourceArtPairs = new Set();
  const idleFrameSharingPairs = new Set();
  const frameSharingPairs = new Set();
  for (const alias of aliasList) {
    if (!alias || typeof alias !== 'object') { fail(`pose ${char.id}: malformed alias record`); continue; }
    const kind = alias.kind;
    if (!POSE_ALIAS_KINDS.includes(kind)) { fail(`pose ${char.id}: unknown alias kind ${kind}`); continue; }
    if (!Array.isArray(alias.poses) || alias.poses.length !== 2
        || !alias.poses.every((p) => POSE_SHOW.includes(p)) || alias.poses[0] === alias.poses[1]) {
      fail(`pose ${char.id}: alias ${kind} has invalid poses`);
      continue;
    }
    const [a, b] = posePairOrder(alias.poses[0], alias.poses[1]);
    const key = poseAliasKey(alias);
    if (aliasByKey.has(key)) { fail(`pose ${char.id}: duplicate alias ${key}`); continue; }
    aliasByKey.set(key, alias);
    if (!Array.isArray(alias.rows) || alias.rows.length !== 2
        || alias.rows[0] !== effRow(a) || alias.rows[1] !== effRow(b)) {
      fail(`pose ${char.id}: alias ${kind} ${a}|${b} rows drift`);
      continue;
    }
    if (typeof alias.evidence !== 'string' || alias.evidence.trim().length < 8) {
      fail(`pose ${char.id}: alias ${kind} ${a}|${b} needs evidence`);
    }
    const rel = getRel(a, b);
    const exact = getExactRel(a, b);
    if (kind === 'row-reuse') {
      const op = alias.originalPose; const sp = alias.sourcePose;
      if (![a, b].includes(op) || ![a, b].includes(sp) || op === sp) {
        fail(`pose ${char.id}: row-reuse alias ${a}|${b} has invalid original/source pose`);
        continue;
      }
      if (rowReuseByOriginal.has(op)) { fail(`pose ${char.id}: duplicate row-reuse alias for ${op}`); continue; }
      if (baseRow(op) !== alias.originalRow) fail(`pose ${char.id}: row-reuse ${op} originalRow ${alias.originalRow} != base ${baseRow(op)}`);
      if (baseRow(sp) !== alias.sourceRow) fail(`pose ${char.id}: row-reuse ${op} sourceRow ${alias.sourceRow} != ${sp} base ${baseRow(sp)}`);
      if (effRow(op) !== alias.sourceRow) fail(`pose ${char.id}: row-reuse ${op} effective row ${effRow(op)} != sourceRow ${alias.sourceRow}`);
      if (isSfa) {
        if (alias.sourceAction !== null || alias.originalAction !== null) fail(`pose ${char.id}: SFA row-reuse ${op} actions must be null`);
      } else if (catalogRec) {
        const origAct = catalogRec.actions?.[op];
        const srcAct = catalogRec.actions?.[sp];
        if (typeof origAct === 'string') {
          if (alias.originalAction !== null) fail(`pose ${char.id}: row-reuse ${op} fallback originalAction must be null`);
        } else if (alias.originalAction !== origAct) {
          fail(`pose ${char.id}: row-reuse ${op} originalAction ${alias.originalAction} != catalog ${origAct}`);
        }
        if (typeof srcAct !== 'number' || alias.sourceAction !== srcAct) {
          fail(`pose ${char.id}: row-reuse ${op} sourceAction ${alias.sourceAction} != catalog ${srcAct}`);
        }
      }
      const overrideReason = EFFECT_ONLY_POSES[char.id]?.[op]
        ?? (op === 'special'
          ? (PURE_PROJECTILE_IDS.includes(char.id)
            ? 'projectile-special'
            : SPECIAL_ROW_OVERRIDES[char.id]?.special?.reason)
          : null);
      if (!isSfa && catalogRec && typeof catalogRec.actions?.[op] === 'string') {
        if (!/fallback/i.test(alias.evidence)) fail(`pose ${char.id}: row-reuse ${op} fallback evidence missing`);
      } else if (isSfa) {
        if (!(char.id === 'dhalsim' && op === 'taunt' && alias.originalRow === baseRow('win'))) {
          fail(`pose ${char.id}: SFA row-reuse ${op} lacks source evidence`);
        }
      } else if (op === 'special' && overrideReason) {
        if (!/special row 7|projectile/i.test(alias.evidence)) {
          fail(`pose ${char.id}: row-reuse special->${sp} lacks projectile/portrait evidence`);
        }
      } else if (overrideReason) {
        if (!/effect-only|prop-only|different woman|no fighter body|alternate character/i.test(alias.evidence)) {
          fail(`pose ${char.id}: row-reuse ${op}->${sp} lacks effect-only evidence`);
        }
      } else {
        const origRowFrames = buildPoseFrames(meta, png, alias.originalRow, 0, meta.rows[alias.originalRow]?.frames.length - 1);
        const blockers = [];
        if (op === 'ko') blockers.push(...allFrames.idle);
        else if (op === 'win') blockers.push(...allFrames.idle, ...allFrames.ko);
        else blockers.push(...allFrames.idle, ...allFrames.ko, ...allFrames.win);
        if (!poseAllNear(origRowFrames, blockers)) {
          fail(`pose ${char.id}: row-reuse ${op}->${sp} evidence invalid (original row does not duplicate blockers)`);
        }
      }
      rowReuseByOriginal.set(op, alias);
      aliasRows.add(`${char.id}:${op}`);
      sourceAliasRows.add(`${char.id}:${op}`);
      aliasCounts['row-reuse'] += 1;
    } else if (kind === 'source-action') {
      if (isSfa || !catalogRec) { fail(`pose ${char.id}: source-action alias on SFA/missing catalog`); continue; }
      if (effRow(a) === effRow(b)) { fail(`pose ${char.id}: source-action alias ${a}|${b} uses one row`); continue; }
      const actA = poseCatalogAction(catalogRec, a); const actB = poseCatalogAction(catalogRec, b);
      if (actA == null || actB == null || actA !== actB) fail(`pose ${char.id}: source-action alias ${a}|${b} actions are not equal`);
      if (!Array.isArray(alias.actions) || alias.actions[0] !== actA || alias.actions[1] !== actB) {
        fail(`pose ${char.id}: source-action alias ${a}|${b} action fields drift`);
      }
      sourceActionPairs.add(`${a}|${b}`);
      aliasRows.add(`${char.id}:${a}`); aliasRows.add(`${char.id}:${b}`);
      sourceAliasRows.add(`${char.id}:${a}`); sourceAliasRows.add(`${char.id}:${b}`);
      aliasCounts['source-action'] += 1;
    } else if (kind === 'source-art') {
      const actA = isSfa ? null : poseCatalogAction(catalogRec, a);
      const actB = isSfa ? null : poseCatalogAction(catalogRec, b);
      if (!Array.isArray(alias.actions) || alias.actions[0] !== actA || alias.actions[1] !== actB) {
        fail(`pose ${char.id}: source-art alias ${a}|${b} action fields drift`);
      }
      if (!exact.clone) fail(`pose ${char.id}: source-art alias ${a}|${b} is not an exact full-row clone`);
      const relName = poseExactRelationName(exact);
      if (alias.relation !== relName) fail(`pose ${char.id}: source-art alias ${a}|${b} relation ${alias.relation} != ${relName}`);
      if (!Array.isArray(alias.frames) || alias.frames[0] !== exact.nA || alias.frames[1] !== exact.nB) {
        fail(`pose ${char.id}: source-art alias ${a}|${b} frame counts drift`);
      }
      if (alias.playback !== undefined) {
        if (alias.playback !== 'reverse' || !alias.playbackPose || ![a, b].includes(alias.playbackPose)
            || char.anims[alias.playbackPose]?.reverse !== true) {
          fail(`pose ${char.id}: source-art alias ${a}|${b} playback evidence invalid`);
        }
      }
      sourceArtPairs.add(`${a}|${b}`);
      aliasRows.add(`${char.id}:${a}`); aliasRows.add(`${char.id}:${b}`);
      sourceAliasRows.add(`${char.id}:${a}`); sourceAliasRows.add(`${char.id}:${b}`);
      aliasCounts['source-art'] += 1;
    } else if (kind === 'idle-frame-sharing') {
      if (!(a === 'idle' || b === 'idle')) { fail(`pose ${char.id}: idle-frame-sharing alias ${a}|${b} lacks idle`); continue; }
      const nonIdle = a === 'idle' ? b : a;
      const actIdle = isSfa ? null : poseCatalogAction(catalogRec, 'idle');
      const actPose = isSfa ? null : poseCatalogAction(catalogRec, nonIdle);
      const wantActs = a === 'idle' ? [actIdle, actPose] : [actPose, actIdle];
      if (!Array.isArray(alias.actions) || alias.actions[0] !== wantActs[0] || alias.actions[1] !== wantActs[1]) {
        fail(`pose ${char.id}: idle-frame-sharing alias ${a}|${b} action fields drift`);
      }
      if (exact.clone) fail(`pose ${char.id}: idle-frame-sharing alias ${a}|${b} is a full clone`);
      const allPoseInIdle = a === 'idle' ? exact.allBInA : exact.allAInB;
      if (!allPoseInIdle) fail(`pose ${char.id}: idle-frame-sharing alias ${a}|${b} frames are not exact idle artwork`);
      if (!Array.isArray(alias.frames) || alias.frames[0] !== exact.nA || alias.frames[1] !== exact.nB) {
        fail(`pose ${char.id}: idle-frame-sharing alias ${a}|${b} frame counts drift`);
      }
      idleFrameSharingPairs.add(`${a}|${b}`);
      aliasRows.add(`${char.id}:${nonIdle}`);
      frameSharingRows.add(`${char.id}:${nonIdle}`);
      aliasCounts['idle-frame-sharing'] += 1;
    } else if (kind === 'frame-sharing') {
      if (a === 'idle' || b === 'idle') { fail(`pose ${char.id}: frame-sharing alias ${a}|${b} must not involve idle`); continue; }
      const sp = alias.subsetPose; const op = alias.supersetPose;
      if (![a, b].includes(sp) || ![a, b].includes(op) || sp === op) {
        fail(`pose ${char.id}: frame-sharing alias ${a}|${b} has invalid subset/superset pose`);
        continue;
      }
      const actA = isSfa ? null : poseCatalogAction(catalogRec, a);
      const actB = isSfa ? null : poseCatalogAction(catalogRec, b);
      if (!Array.isArray(alias.actions) || alias.actions[0] !== actA || alias.actions[1] !== actB) {
        fail(`pose ${char.id}: frame-sharing alias ${a}|${b} action fields drift`);
      }
      if (exact.clone) fail(`pose ${char.id}: frame-sharing alias ${a}|${b} is a full clone`);
      const subsetInSuperset = sp === a ? exact.allAInB : exact.allBInA;
      if (!subsetInSuperset) fail(`pose ${char.id}: frame-sharing alias ${a}|${b} frames are not an exact subset`);
      if (!Array.isArray(alias.frames) || alias.frames[0] !== exact.nA || alias.frames[1] !== exact.nB) {
        fail(`pose ${char.id}: frame-sharing alias ${a}|${b} frame counts drift`);
      }
      frameSharingPairs.add(`${a}|${b}|${sp}`);
      aliasRows.add(`${char.id}:${sp}`);
      frameSharingRows.add(`${char.id}:${sp}`);
      aliasCounts['frame-sharing'] += 1;
    }
  }

  for (const pose of POSE_SHOW) {
    const expected = baseRow(pose);
    if (effRow(pose) !== expected) {
      if (!rowReuseByOriginal.has(pose)) {
        fail(`pose ${char.id}: source mapping ${pose} row ${effRow(pose)} != base row ${expected} without recorded row-reuse alias`);
      }
    } else if (rowReuseByOriginal.has(pose)) {
      fail(`pose ${char.id}: stale row-reuse alias for ${pose} on its base row`);
    }
  }

  let partialOverlapPairs = 0;
  for (let i = 0; i < POSE_SHOW.length; i += 1) {
    for (let j = i + 1; j < POSE_SHOW.length; j += 1) {
      const a = POSE_SHOW[i]; const b = POSE_SHOW[j]; const key = `${a}|${b}`;
      const rel = getRel(a, b);
      const exact = getExactRel(a, b);
      const sameRow = effRow(a) === effRow(b);
      const actA = isSfa ? null : poseCatalogAction(catalogRec, a);
      const actB = isSfa ? null : poseCatalogAction(catalogRec, b);
      const sameAction = !sameRow && actA != null && actB != null && actA === actB;
      if (sameAction && !sourceActionPairs.has(key)) {
        fail(`pose ${char.id}: ${a}|${b} share catalog action ${actA} without recorded source-action alias`);
      }
      if (!sameAction && sourceActionPairs.has(key)) {
        fail(`pose ${char.id}: stale source-action alias for ${a}|${b}`);
      }
      const needsSourceArt = !sameRow && !sameAction && exact.clone;
      if (needsSourceArt && !sourceArtPairs.has(key)) {
        fail(`pose ${char.id}: ${a} (row ${effRow(a)}) and ${b} (row ${effRow(b)}) render exact clone artwork without recorded source-art alias`);
      }
      if (!needsSourceArt && sourceArtPairs.has(key)) {
        fail(`pose ${char.id}: stale source-art alias for ${a}|${b}`);
      }
      const needsIdleSubset = a === 'idle' && !sameRow && !sameAction && !exact.clone && exact.allBInA;
      if (needsIdleSubset && !idleFrameSharingPairs.has(key)) {
        fail(`pose ${char.id}: ${b} frames are exact idle artwork without recorded idle-frame-sharing exemption`);
      }
      if (!needsIdleSubset && idleFrameSharingPairs.has(key)) {
        fail(`pose ${char.id}: stale idle-frame-sharing exemption for ${a}|${b}`);
      }
      const subsetSide = a !== 'idle' && b !== 'idle' && !sameRow && !sameAction && !exact.clone
        ? (exact.allAInB ? a : exact.allBInA ? b : null)
        : null;
      const subsetKey = subsetSide ? `${a}|${b}|${subsetSide}` : null;
      if (subsetKey && !frameSharingPairs.has(subsetKey)) {
        fail(`pose ${char.id}: ${subsetSide} frames are an exact subset of ${subsetSide === a ? b : a} without recorded frame-sharing exemption`);
      }
      if (!subsetKey && [...frameSharingPairs].some((k) => k.startsWith(`${a}|${b}|`))) {
        fail(`pose ${char.id}: stale frame-sharing exemption for ${a}|${b}`);
      }
      if (!sameRow && !sameAction && !exact.clone && !needsIdleSubset && !subsetKey && rel.anyNear) partialOverlapPairs += 1;
    }
  }

  const idleHeight = poseReferenceHeight(allFrames.idle.filter((f) => f.box).map((f) => f.box.h));
  const geomExceptions = new Set();
  for (const pose of POSE_SHOW) {
    for (const fr of allFrames[pose]) {
      if (!fr.box || fr.box.w < POSE_MIN_FRAME_SIDE || fr.box.h < POSE_MIN_FRAME_SIDE) {
        fail(`pose ${char.id}: ${pose} row ${fr.row} frame ${fr.index} renders degenerate ${fr.box?.w ?? 0}x${fr.box?.h ?? 0} frame`);
      }
    }
    if (pose === 'ko') continue;
    const geom = poseMedianGeometry(allFrames[pose], idleHeight);
    const failure = poseGeometryRuleFailure(pose, geom);
    const exc = geometryExceptions[pose];
    if (failure && !exc) {
      fail(`pose ${char.id}: ${pose} geometry failed (${failure}) without recorded geometry exception`);
    }
    if (!failure && exc) fail(`pose ${char.id}: stale geometry exception for ${pose}`);
    if (failure && exc) {
      if (typeof exc.reason !== 'string' || exc.reason.length < 20) {
        fail(`pose ${char.id}: ${pose} geometry exception needs a reason`);
      }
      if (!isSfa && catalogRec) {
        const act = poseCatalogAction(catalogRec, pose);
        if (exc.sourceAction !== act) fail(`pose ${char.id}: ${pose} geometry exception sourceAction ${exc.sourceAction} != catalog ${act}`);
      }
      geomExceptions.add(pose);
    }
  }
  for (const pose of Object.keys(geometryExceptions)) {
    if (!POSE_SHOW.includes(pose) || pose === 'ko') fail(`pose ${char.id}: invalid geometry exception pose ${pose}`);
    else if (!geomExceptions.has(pose)) fail(`pose ${char.id}: unvalidated geometry exception pose ${pose}`);
  }

  return {
    errors,
    aliasRows,
    sourceAliasRows,
    frameSharingRows,
    strictRows: POSE_SHOW.length - aliasRows.size,
    geometryExceptionRows: geomExceptions.size,
    aliasCounts,
    partialOverlapPairs,
    aliasCount: aliasList.length,
  };
}

// Validate every derived extra pose in assets/extra-poses.json against its base
// pose: same source row and start frame, capped frame range, inherited fps,
// declared loop flag, no hold flag, and non-empty in-bounds atlas frames.
function validateExtraPoses(char, meta, png) {
  const errors = [];
  const fail = (message) => errors.push(message);
  for (const [name, tpl] of Object.entries(EXTRA_POSES)) {
    const spec = char.anims[name];
    if (!spec) { fail(`extra pose ${char.id}: missing anim ${name}`); continue; }
    const base = char.anims[tpl.base];
    if (!base) { fail(`extra pose ${char.id}: ${name} base ${tpl.base} is missing`); continue; }
    const baseRow = meta.rows[base.row];
    if (!Number.isInteger(base.row) || !baseRow || !Array.isArray(baseRow.frames) || !baseRow.frames.length) {
      fail(`extra pose ${char.id}: ${name} base ${tpl.base} has invalid row ${base.row}`);
      continue;
    }
    const baseFrom = base.from ?? 0;
    const baseTo = Math.min(base.to ?? baseRow.frames.length - 1, baseRow.frames.length - 1);
    let wantTo = baseTo;
    if (tpl.maxFrames) wantTo = Math.min(wantTo, baseFrom + tpl.maxFrames - 1);
    const row = spec.row;
    const rowDef = Number.isInteger(row) ? meta.rows[row] : null;
    if (!rowDef || !Array.isArray(rowDef.frames) || !rowDef.frames.length) {
      fail(`extra pose ${char.id}: ${name} references invalid sheet row ${row}`);
      continue;
    }
    const from = spec.from ?? 0;
    const to = Math.min(spec.to ?? rowDef.frames.length - 1, rowDef.frames.length - 1);
    if (row !== base.row) fail(`extra pose ${char.id}: ${name} row ${row} != ${tpl.base} row ${base.row}`);
    if (from !== baseFrom) fail(`extra pose ${char.id}: ${name} from ${from} != ${tpl.base} from ${baseFrom}`);
    if (to !== wantTo) fail(`extra pose ${char.id}: ${name} to ${to} != expected ${wantTo}`);
    if (!Number.isInteger(from) || from < 0 || from > to) {
      fail(`extra pose ${char.id}: ${name} range ${from}-${to} is invalid`);
    }
    if (spec.to !== undefined && (!Number.isInteger(spec.to) || spec.to < 0 || spec.to < from)) {
      fail(`extra pose ${char.id}: ${name} to ${spec.to} is invalid for from ${from}`);
    }
    const wantFps = POSE_EXTRA_CONTRACT[name]?.fps ?? tpl.fps ?? base.fps;
    if (spec.fps !== wantFps) fail(`extra pose ${char.id}: ${name} fps ${spec.fps} != ${wantFps}`);
    if (Boolean(spec.loop) !== Boolean(tpl.loop)) {
      fail(`extra pose ${char.id}: ${name} loop ${Boolean(spec.loop)} != ${Boolean(tpl.loop)}`);
    }
    if (spec.hold) fail(`extra pose ${char.id}: ${name} must not hold`);
    if (row !== base.row || !Number.isInteger(from) || from < 0 || from > to) continue;
    for (let fi = from; fi <= to; fi += 1) {
      const f = rowDef.frames[fi];
      if (!f || !Number.isInteger(f.x) || !Number.isInteger(f.y)
          || !Number.isInteger(f.w) || !Number.isInteger(f.h) || f.w <= 0 || f.h <= 0) {
        fail(`extra pose ${char.id}: ${name} frame ${fi} has invalid bounds metadata`);
        continue;
      }
      if (f.x < 0 || f.y < 0 || f.x + f.w > meta.width || f.y + f.h > meta.height) {
        fail(`extra pose ${char.id}: ${name} frame ${fi} is outside the ${meta.width}x${meta.height} atlas`);
        continue;
      }
      if (!poseFrameRenderedNonEmpty(png, meta, f)) {
        fail(`extra pose ${char.id}: ${name} row ${row} frame ${fi} renders empty`);
      }
    }
  }
  return errors;
}

function poseFrameRenderedNonEmpty(png, meta, f) {
  if (meta.alpha && png.bpp === 4) {
    const stride = png.stride + 1;
    for (let yy = 0; yy < f.h; yy += 1) {
      const rowOff = (f.y + yy) * stride + 1 + f.x * png.bpp;
      for (let xx = 0; xx < f.w; xx += 1) {
        if (png.raw[rowOff + xx * png.bpp + 3] > 16) return true;
      }
    }
    return false;
  }
  const rgba = extractPoseFrame(png, meta, f);
  for (let p = 3; p < rgba.length; p += 4) {
    if (rgba[p] > 16) return true;
  }
  return false;
}

function poseNoteChoicePrefix(pose, row, from, to) {
  return from === to
    ? `${pose} row ${row} frame ${from}: `
    : `${pose} row ${row} frames ${from}-${to}: `;
}

function poseNoteHasChoice(note, pose, row, from, to) {
  const prefix = poseNoteChoicePrefix(pose, row, from, to);
  return String(note || '').split('|').some((raw) => {
    const segment = raw.trim();
    return segment.startsWith(prefix) && segment.slice(prefix.length).trim().length > 0;
  });
}

function poseNoteSegment(note, pose, row, from, to) {
  const prefix = poseNoteChoicePrefix(pose, row, from, to);
  for (const raw of String(note || '').split('|')) {
    const segment = raw.trim();
    if (segment.startsWith(prefix)) return segment;
  }
  return null;
}

// Prove the strict validator rejects vague row-only or wrong-range notes and
// accepts a canonical pose+row+range note before using it on the roster.
const poseNoteValidatorSelfCheck = !poseNoteHasChoice('row 10 trimmed to frames 0-0', 'ko', 10, 0, 0)
  && !poseNoteHasChoice('ko row 10 frame 1: wrong frame', 'ko', 10, 0, 0)
  && poseNoteHasChoice('ko row 10 frame 0: test reason', 'ko', 10, 0, 0);
if (!poseNoteValidatorSelfCheck) fail('strict pose-note validator self-test failed');

const poseAliasRowsAll = new Set();
const poseSourceAliasRowsAll = new Set();
const poseFrameSharingRowsAll = new Set();
let poseStrictRowsTotal = 0;
let poseGeomExceptionRowsTotal = 0;
const poseAliasCountsTotal = emptyPoseAliasKindCounts();
let posePartialOverlapPairsTotal = 0;
const poseAliasFighters = new Set();
const poseCorrectnessBad = new Set();

for (let index = 0; index < ROSTER.length; index += 1) {
  const char = ROSTER[index];
  const meta = loadPoseMeta(char.meta);
  const png = loadPoseSheet(char.sheet);
  const allFrames = {};
  for (const name of POSE_SHOW) {
    const spec = char.anims[name];
    const list = buildPoseFrames(meta, png, spec.row, spec.from, spec.to);
    if (!list || !list.length) {
      poseBad.add(char.id); poseEmptyBad.add(char.id);
      fail(`pose ${char.id}: ${name} has no frames in row ${spec.row}`);
      allFrames[name] = [];
      continue;
    }
    for (const fr of list) {
      if (fr.empty) {
        poseBad.add(char.id); poseEmptyBad.add(char.id);
        fail(`pose ${char.id}: ${name} row ${spec.row} frame ${fr.index} renders empty`);
      }
    }
    allFrames[name] = list;
  }
  const frames = { ko: allFrames.ko, win: allFrames.win, taunt: allFrames.taunt };
  const stanceRow = char.anims.idle.row;
  const stanceFrames = allFrames.idle.filter((fr) => !fr.empty);
  if (!stanceFrames.length) {
    poseBad.add(char.id); poseEmptyBad.add(char.id);
    fail(`pose ${char.id}: stance row ${stanceRow} has no rendered frames`);
  }
  if (POSE_SHOW.every((name) => allFrames[name]?.length)) {
    const correctness = validatePoseCorrectness(char, meta, png, allFrames);
    if (correctness.errors.length) {
      poseCorrectnessBad.add(char.id);
      poseBad.add(char.id);
      for (const message of correctness.errors) fail(message);
    }
    for (const rowKey of correctness.aliasRows) poseAliasRowsAll.add(rowKey);
    for (const rowKey of correctness.sourceAliasRows) poseSourceAliasRowsAll.add(rowKey);
    for (const rowKey of correctness.frameSharingRows) poseFrameSharingRowsAll.add(rowKey);
    poseStrictRowsTotal += correctness.strictRows;
    poseGeomExceptionRowsTotal += correctness.geometryExceptionRows;
    for (const kind of Object.keys(poseAliasCountsTotal)) poseAliasCountsTotal[kind] += correctness.aliasCounts[kind];
    posePartialOverlapPairsTotal += correctness.partialOverlapPairs;
    if (correctness.aliasCount > 0) poseAliasFighters.add(char.id);
  } else {
    poseCorrectnessBad.add(char.id);
  }

  const extraErrors = validateExtraPoses(char, meta, png);
  if (extraErrors.length) {
    poseExtraBad.add(char.id);
    for (const message of extraErrors) fail(message);
  }

  const fallbackRows = poseFallbackCatalog.get(char.id) || new Set();
  const poseRows = new Map();
  for (const name of POSE_SHOW) {
    const row = char.anims[name]?.row;
    if (!Number.isInteger(row) || row < 0 || row >= POSE_SHOW.length) {
      poseFullRowBad.add(char.id); poseBad.add(char.id);
      fail(`pose ${char.id}: ${name} references invalid sheet row ${row}`);
      continue;
    }
    if (fallbackRows.has(row)) {
      poseFallbackRows += 1; poseFallbackBad.add(char.id); poseBad.add(char.id);
      fail(`pose ${char.id}: ${name} uses fallback row ${row}`);
    }
    if (!poseRows.has(row)) poseRows.set(row, []);
    poseRows.get(row).push(name);
  }
  for (const names of poseRows.values()) {
    if (names.length < 2) continue;
    poseRowReuseFighters.add(char.id);
    for (let i = 0; i < names.length; i += 1) {
      for (let j = i + 1; j < names.length; j += 1) {
        const [a, b] = [names[i], names[j]].sort((x, y) => POSE_SHOW.indexOf(x) - POSE_SHOW.indexOf(y));
        const key = `${a}|${b}`;
        poseRowReusePairs.set(key, (poseRowReusePairs.get(key) || 0) + 1);
      }
    }
  }
  const rowsUsed = new Map();
  for (const name of POSE_NAMES) {
    const row = char.anims[name].row;
    if (rowsUsed.has(row)) {
      poseRowBad.add(char.id); poseBad.add(char.id);
      fail(`pose ${char.id}: ${name} reuses row ${row} already used by ${rowsUsed.get(row)}`);
    } else {
      rowsUsed.set(row, name);
    }
  }

  // Full 13-row artwork check: every row and every frame in the atlas must
  // have valid integer bounds inside the sheet and render at least one pixel.
  if (!Array.isArray(meta.rows) || meta.rows.length !== POSE_SHOW.length
      || meta.width !== png.width || meta.height !== png.height) {
    poseFullRowBad.add(char.id);
    fail(`pose ${char.id}: atlas/meta shape drift (${meta.rows?.length ?? 0} rows, ${meta.width}x${meta.height} vs ${png.width}x${png.height})`);
  } else {
    for (let rowIndex = 0; rowIndex < POSE_SHOW.length; rowIndex += 1) {
      const rowName = POSE_SHOW[rowIndex];
      const rowFrames = meta.rows[rowIndex]?.frames;
      if (!Array.isArray(rowFrames) || !rowFrames.length) {
        poseFullRowBad.add(char.id);
        fail(`pose ${char.id}: sheet row ${rowIndex} (${rowName}) has no frames`);
        continue;
      }
      poseFullRowsChecked += 1;
      for (let fi = 0; fi < rowFrames.length; fi += 1) {
        const f = rowFrames[fi];
        if (!f || !Number.isInteger(f.x) || !Number.isInteger(f.y)
            || !Number.isInteger(f.w) || !Number.isInteger(f.h) || f.w <= 0 || f.h <= 0) {
          poseFullRowBad.add(char.id);
          fail(`pose ${char.id}: row ${rowIndex} (${rowName}) frame ${fi} has invalid bounds metadata`);
          continue;
        }
        if (f.x < 0 || f.y < 0 || f.x + f.w > meta.width || f.y + f.h > meta.height) {
          poseFullRowBad.add(char.id);
          fail(`pose ${char.id}: row ${rowIndex} (${rowName}) frame ${fi} is outside the ${meta.width}x${meta.height} atlas`);
          continue;
        }
        poseFullFramesChecked += 1;
        if (!poseFrameRenderedNonEmpty(png, meta, f)) {
          poseFullRowBad.add(char.id);
          poseFullEmptyFrames += 1;
          fail(`pose ${char.id}: row ${rowIndex} (${rowName}) frame ${fi} renders empty`);
        }
      }
    }
  }

  const rectOwners = new Map();
  let sharedReported = false;
  for (const name of POSE_NAMES) {
    for (const fr of frames[name]) {
      if (!fr.rect) continue;
      const prior = rectOwners.get(fr.rect);
      if (prior && prior.name !== name) {
        poseSharedBad.add(char.id); poseBad.add(char.id);
        if (!sharedReported) {
          fail(`pose ${char.id}: ${name} row ${fr.row} frame ${fr.index} shares atlas region with ${prior.name} row ${prior.row} frame ${prior.index}`);
          sharedReported = true;
        }
      } else if (!prior) {
        rectOwners.set(fr.rect, { name, row: fr.row, index: fr.index });
      }
    }
  }

  const comparisons = [
    ['ko', frames.ko, 'win', frames.win],
    ['ko', frames.ko, 'taunt', frames.taunt],
    ['win', frames.win, 'taunt', frames.taunt],
    ['ko', frames.ko, 'idle', stanceFrames],
    ['win', frames.win, 'idle', stanceFrames],
    ['taunt', frames.taunt, 'idle', stanceFrames],
  ];
  for (const [aName, aFrames, bName, bFrames] of comparisons) {
    let minSum = Infinity;
    let minFa = null;
    let minFb = null;
    let conflicts = 0;
    for (const fa of aFrames) {
      if (!fa.vec) continue;
      for (const fb of bFrames) {
        if (!fb.vec) continue;
        poseFrameComparisons += 1;
        const sum = poseMaeSumLimited(fa.vec, fb.vec, POSE_NEAR_LIMIT);
        if (sum < POSE_NEAR_LIMIT) {
          conflicts += 1;
          if (sum < minSum) { minSum = sum; minFa = fa; minFb = fb; }
        }
      }
    }
    if (conflicts) {
      poseNearFramePairs += conflicts;
      poseNearBad.add(char.id); poseBad.add(char.id);
      const mae = (minSum / POSE_VEC_LEN).toFixed(2);
      fail(`pose ${char.id}: ${aName} (row ${minFa.row} frame ${minFa.index}) and ${bName} (row ${minFb.row} frame ${minFb.index}) artwork is near-identical (MAE ${mae} < ${POSE_NEAR_THRESHOLD}) [${conflicts} frame pair(s)]`);
    }
  }

  const poseNote = char.poseNote ? String(char.poseNote).trim() : '';
  if (poseNote) poseNoteCount += 1;
  const baseRows = SFA_BASE_ROWS[char.id] || { ko: 10, win: 11, taunt: 12 };
  for (const name of POSE_NAMES) {
    const spec = char.anims[name];
    const row = spec.row;
    const rowLength = meta.rows[row]?.frames.length ?? 0;
    const from = spec.from ?? 0;
    const to = Math.min(spec.to ?? rowLength - 1, rowLength - 1);
    if (row !== baseRows[name]) poseAltCounts[name] += 1;
    if (name === 'ko' && row !== baseRows.ko && [0, 4, 5, 6, 7, 11, 12].includes(row)) {
      poseBad.add(char.id);
      fail(`pose ${char.id}: ko uses attack/taunt/win row ${row} instead of a fallen knockdown row`);
    }
    const changedChoice = row !== baseRows[name] || from !== 0 || to !== rowLength - 1;
    if (changedChoice) {
      if (!poseNote) {
        poseBad.add(char.id);
        fail(`pose ${char.id}: ${name} row ${row} frames ${from}-${to} uses a changed pose range without a recorded choice note`);
      } else if (!poseNoteHasChoice(poseNote, name, row, from, to)) {
        poseBad.add(char.id);
        fail(`pose ${char.id}: ${name} row ${row} frames ${from}-${to} note does not identify the chosen row/pose/range (need "${poseNoteChoicePrefix(name, row, from, to)}...")`);
      } else {
        poseStrictNotesValidated.changed += 1;
        if (row !== baseRows[name]) poseStrictNotesValidated.alternates += 1;
      }
    }
  }

  const idleHeight = poseReferenceHeight(
    stanceFrames.filter((fr) => fr.box).map((fr) => fr.box.h),
  );
  const koSpec = char.anims.ko;
  const koRow = koSpec.row;
  const koRowLength = meta.rows[koRow]?.frames.length ?? 0;
  const koFrom = koSpec.from ?? 0;
  const koTo = Math.min(koSpec.to ?? koRowLength - 1, koRowLength - 1);
  const lastKoFrame = frames.ko.length ? frames.ko[frames.ko.length - 1] : null;
  const koGeom = poseGeometry(lastKoFrame?.box || null, idleHeight);
  if (koGeom) {
    const koNoteSegment = poseNoteSegment(poseNote, 'ko', koRow, koFrom, koTo);
    const altNoFallen = koRow !== baseRows.ko && Boolean(koNoteSegment) && POSE_NO_FALLEN_RE.test(koNoteSegment);
    if (altNoFallen) {
      poseAltKOExceptions.add(char.id);
    } else if (poseIsFallenKnockdown(koGeom)) {
      poseFallenKO.add(char.id);
    }
    if (poseIsUprightKO(koGeom)) {
      poseUprightKO.add(char.id);
      if (!koNoteSegment || !POSE_NO_FALLEN_RE.test(koNoteSegment) || !POSE_KEEP_KO_RE.test(koNoteSegment)) {
        poseBad.add(char.id);
        const ratio = koGeom.ratio.toFixed(2);
        const aspect = koGeom.aspect.toFixed(2);
        fail(`pose ${char.id}: ko final frame row ${koRow} frame ${koTo} is still near-upright/near-full-height (height ratio ${ratio}, aspect ${aspect}); select a fallen frame or record "pack has no fallen/prone row; keeping pack KO action" in the ko note`);
      } else {
        poseUprightJustified.add(char.id);
      }
    }
  }

  if ((index + 1) % 250 === 0) {
    console.log(`Pose artwork: ${index + 1}/${ROSTER.length} fighters compared (${((Date.now() - poseStartedAt) / 1000).toFixed(1)}s)`);
  }
}

if (poseFallenKO.has('mugen-mb-ciel')) fail('mugen-mb-ciel is incorrectly counted in the fallen-silhouette KO total');
if (!poseAltKOExceptions.has('mugen-mb-ciel')) fail('mugen-mb-ciel is missing from the no-fallen alternate KO exceptions');
if ([...poseFallenKO].some((id) => poseAltKOExceptions.has(id))) fail('a fighter is counted as both a fallen KO and a no-fallen exception');
if (poseUprightJustified.size !== poseUprightKO.size) {
  fail(`not all upright KO finals have a no-fallen-row note (${poseUprightJustified.size}/${poseUprightKO.size})`);
}
if (poseFullRowsChecked !== ROSTER.length * POSE_SHOW.length) {
  fail(`full-row pose check covered ${poseFullRowsChecked}/${ROSTER.length * POSE_SHOW.length} sheet rows`);
}
if (poseFullRowBad.size) {
  fail(`full-row pose check failed for ${poseFullRowBad.size} fighters`);
}

const poseRosterIds = new Set(ROSTER.map((c) => c.id));
for (const id of Object.keys(poseAliasMap)) {
  if (!poseRosterIds.has(id)) fail(`pose alias registry has unknown fighter ${id}`);
}
for (const id of Object.keys(poseGeometryExceptionMap)) {
  if (!poseRosterIds.has(id)) fail(`pose geometry exceptions have unknown fighter ${id}`);
}
for (const id of Object.keys(poseEffectiveMap)) {
  if (!poseRosterIds.has(id)) fail(`pose effective map has unknown fighter ${id}`);
}

function buildAllPoseFramesFor(char, meta, png) {
  const out = {};
  for (const name of POSE_SHOW) {
    const spec = char.anims[name];
    out[name] = buildPoseFrames(meta, png, spec.row, spec.from, spec.to);
  }
  return out;
}

function effectiveDocFor(char, meta) {
  const out = {};
  for (const name of POSE_SHOW) {
    const spec = char.anims[name];
    const len = meta.rows[spec.row]?.frames.length ?? 0;
    out[name] = [spec.row, spec.from ?? 0, Math.min(spec.to ?? len - 1, len - 1)];
  }
  return out;
}

// Negative self-check: deliberately mis-mapped rows, missing clone aliases,
// wrong alias evidence and missing geometry exceptions must all be rejected by
// the exact validator used for the roster above.
const poseSelfChecks = [];
{
  const ken = ROSTER.find((c) => c.id === 'ken');
  const kenMeta = loadPoseMeta(ken.meta);
  const kenPng = loadPoseSheet(ken.sheet);
  const kenFrames = buildAllPoseFramesFor(ken, kenMeta, kenPng);
  const kenAliases = poseAliasMap.ken || [];
  const kenGeom = poseGeometryExceptionMap.ken || {};
  const badExtraKen = {
    ...ken,
    anims: {
      ...ken.anims,
      crouch: { ...ken.anims.crouch, to: (ken.anims.crouch.from ?? 0) + 1 },
      run: { ...ken.anims.run, loop: false },
    },
  };
  const badExtraErrors = validateExtraPoses(badExtraKen, kenMeta, kenPng);
  poseSelfChecks.push({
    name: 'bad extra crouch range and run loop rejected',
    ok: badExtraErrors.some((e) => /crouch/.test(e)) && badExtraErrors.some((e) => /run/.test(e)),
  });
  const badKen = {
    ...ken,
    anims: { ...ken.anims, taunt: { ...ken.anims.taunt, row: ken.anims.idle.row, from: 0, to: undefined } },
  };
  const badKenFrames = buildAllPoseFramesFor(badKen, kenMeta, kenPng);
  const r1 = validatePoseCorrectness(badKen, kenMeta, kenPng, badKenFrames, {
    aliases: kenAliases, geometryExceptions: kenGeom, effectiveDoc: effectiveDocFor(badKen, kenMeta),
  });
  poseSelfChecks.push({
    name: 'mis-mapped taunt row rejected',
    ok: r1.errors.some((e) => /source mapping|row-reuse|clone artwork|idle artwork/.test(e)),
  });

  const agrail = ROSTER.find((c) => c.id === 'kofa-agrail');
  const agMeta = loadPoseMeta(agrail.meta);
  const agPng = loadPoseSheet(agrail.sheet);
  const badAg = {
    ...agrail,
    anims: {
      ...agrail.anims,
      lp: { ...agrail.anims.lp, row: agrail.anims.hp.row },
      hp: { ...agrail.anims.hp, row: agrail.anims.lp.row },
    },
  };
  const badAgFrames = buildAllPoseFramesFor(badAg, agMeta, agPng);
  const r2 = validatePoseCorrectness(badAg, agMeta, agPng, badAgFrames, {
    aliases: poseAliasMap[agrail.id] || [],
    geometryExceptions: poseGeometryExceptionMap[agrail.id] || {},
    effectiveDoc: effectiveDocFor(badAg, agMeta),
  });
  poseSelfChecks.push({
    name: 'swapped lp/hp source rows rejected',
    ok: r2.errors.some((e) => /source mapping lp|source mapping hp/.test(e)),
  });

  const r3 = validatePoseCorrectness(ken, kenMeta, kenPng, kenFrames, {
    aliases: kenAliases.filter((a) => a.kind !== 'source-art'),
    geometryExceptions: kenGeom,
    effectiveDoc: effectiveDocFor(ken, kenMeta),
  });
  poseSelfChecks.push({
    name: 'missing clone alias rejected',
    ok: r3.errors.some((e) => /clone artwork without recorded source-art alias/.test(e)),
  });

  const badAliases = kenAliases.map((a) => (a.kind === 'source-art'
    ? { ...a, relation: a.relation === 'same' ? 'reverse' : 'same' }
    : a));
  const r4 = validatePoseCorrectness(ken, kenMeta, kenPng, kenFrames, {
    aliases: badAliases, geometryExceptions: kenGeom, effectiveDoc: effectiveDocFor(ken, kenMeta),
  });
  poseSelfChecks.push({
    name: 'wrong alias relation rejected',
    ok: r4.errors.some((e) => /relation/.test(e)),
  });

  const ella = ROSTER.find((c) => c.id === 'kofa-ella');
  const ellaMeta = loadPoseMeta(ella.meta);
  const ellaPng = loadPoseSheet(ella.sheet);
  const ellaFrames = buildAllPoseFramesFor(ella, ellaMeta, ellaPng);
  const r5 = validatePoseCorrectness(ella, ellaMeta, ellaPng, ellaFrames, {
    aliases: poseAliasMap[ella.id] || [], geometryExceptions: {}, effectiveDoc: effectiveDocFor(ella, ellaMeta),
  });
  poseSelfChecks.push({
    name: 'missing geometry exception rejected',
    ok: r5.errors.some((e) => /geometry failed/.test(e)),
  });

  const missingExemptionRejected = (kind, pattern) => {
    const id = Object.keys(poseAliasMap).find((cid) => (poseAliasMap[cid] || []).some((a) => a.kind === kind));
    if (!id) return false;
    const char = ROSTER.find((c) => c.id === id);
    if (!char) return false;
    const meta2 = loadPoseMeta(char.meta);
    const png2 = loadPoseSheet(char.sheet);
    const frames2 = buildAllPoseFramesFor(char, meta2, png2);
    const result = validatePoseCorrectness(char, meta2, png2, frames2, {
      aliases: (poseAliasMap[id] || []).filter((a) => a.kind !== kind),
      geometryExceptions: poseGeometryExceptionMap[id] || {},
      effectiveDoc: effectiveDocFor(char, meta2),
    });
    return result.errors.some((e) => pattern.test(e));
  };
  poseSelfChecks.push({
    name: 'missing frame-sharing exemption rejected',
    ok: missingExemptionRejected('frame-sharing', /without recorded frame-sharing exemption/),
  });
  poseSelfChecks.push({
    name: 'missing idle-frame-sharing exemption rejected',
    ok: missingExemptionRejected('idle-frame-sharing', /without recorded idle-frame-sharing exemption/),
  });

  const agni = ROSTER.find((c) => c.id === 'kofa-agni');
  const agniMeta = loadPoseMeta(agni.meta);
  const agniPng = loadPoseSheet(agni.sheet);
  const agniFrames = buildAllPoseFramesFor(agni, agniMeta, agniPng);
  const agniCatalog = poseCatalog.get(agni.id);
  const agniExact = poseFrameExactSetRelation(agniFrames.hp, agniFrames.taunt);
  const fakeSharing = {
    poses: ['hp', 'taunt'],
    kind: 'frame-sharing',
    subsetPose: 'taunt',
    supersetPose: 'hp',
    rows: [agni.anims.hp.row, agni.anims.taunt.row],
    actions: [poseCatalogAction(agniCatalog, 'hp'), poseCatalogAction(agniCatalog, 'taunt')],
    frames: [agniExact.nA, agniExact.nB],
    evidence: 'approximate near-threshold lookalike frames must not qualify as shared frames',
  };
  const r7 = validatePoseCorrectness(agni, agniMeta, agniPng, agniFrames, {
    aliases: [...(poseAliasMap[agni.id] || []), fakeSharing],
    geometryExceptions: poseGeometryExceptionMap[agni.id] || {},
    effectiveDoc: effectiveDocFor(agni, agniMeta),
  });
  poseSelfChecks.push({
    name: 'approximate-only frame-sharing rejected',
    ok: r7.errors.some((e) => /not an exact subset/.test(e)),
  });

  const agCatalog = poseCatalog.get('kofa-agrail');
  const badCatalog = {
    ...agCatalog,
    actions: { ...agCatalog.actions, lp: null },
  };
  const r8 = validatePoseCorrectness(agrail, agMeta, agPng, buildAllPoseFramesFor(agrail, agMeta, agPng), {
    aliases: poseAliasMap[agrail.id] || [],
    geometryExceptions: poseGeometryExceptionMap[agrail.id] || {},
    effectiveDoc: effectiveDocFor(agrail, agMeta), catalogRec: badCatalog,
  });
  poseSelfChecks.push({
    name: 'malformed catalog action rejected',
    ok: r8.errors.some((e) => /catalog action for lp is not an integer or fallback/.test(e)),
  });
}
const poseSelfCheck = poseSelfChecks.every((c) => c.ok);
if (!poseSelfCheck) {
  fail(`pose correctness self-check failed: ${poseSelfChecks.filter((c) => !c.ok).map((c) => c.name).join(', ')}`);
}

const poseTotalRows = ROSTER.length * POSE_SHOW.length;
const poseAliasRowCount = poseAliasRowsAll.size;
const poseSourceAliasRowCount = poseSourceAliasRowsAll.size;
const poseFrameSharingRowCount = [...poseFrameSharingRowsAll].filter((key) => !poseSourceAliasRowsAll.has(key)).length;
const poseStrictRowCount = poseTotalRows - poseAliasRowCount;
const poseStrictGeometryRows = poseStrictRowCount - poseGeomExceptionRowsTotal;
const poseAliasPairCount = Object.values(poseAliasCountsTotal).reduce((a, b) => a + b, 0);
if (poseSourceAliasRowCount + poseFrameSharingRowCount !== poseAliasRowCount) {
  fail(`pose exemption row split drift ${poseSourceAliasRowCount} + ${poseFrameSharingRowCount} != ${poseAliasRowCount}`);
}
if (poseStrictRowCount !== poseStrictRowsTotal) {
  fail(`pose strict row count drift ${poseStrictRowCount} != ${poseStrictRowsTotal}`);
}
if (poseCorrectnessBad.size) {
  fail(`pose correctness failed for ${poseCorrectnessBad.size} fighters`);
}
const poseExceptionIds = [...poseAltKOExceptions].sort().join(', ') || 'none';
const poseDistinct = ROSTER.length - poseBad.size;
const poseRowReuseSummary = [...poseRowReusePairs.entries()]
  .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  .map(([pair, count]) => `${pair} ${count}`)
  .join(', ');
console.log(`Pose artwork: ${poseDistinct}/${ROSTER.length} fighters with distinct, non-fallback KO/win/taunt artwork; ${poseNearBad.size} fighters near-identical, ${poseFallbackBad.size} fighters using fallback rows, ${poseRowBad.size} fighters reusing pose rows, ${poseSharedBad.size} fighters sharing source frames (${poseNearFramePairs} near-identical frame pairs, ${poseFallbackRows} fallback pose rows, ${poseEmptyBad.size} empty-frame fighters); ${poseFrameComparisons} frame comparisons, MAE threshold ${POSE_NEAR_THRESHOLD.toFixed(1)} on ${POSE_VEC_SIZE}x${POSE_VEC_SIZE} normalized RGBA in ${((Date.now() - poseStartedAt) / 1000).toFixed(1)}s`);
console.log(`Pose full-row artwork: ${poseFullRowsChecked}/${ROSTER.length * POSE_SHOW.length} sheet rows, ${poseFullFramesChecked} frames checked for integer atlas bounds and non-empty pixels; ${poseFullRowBad.size} fighters with full-row failures (${poseFullEmptyFrames} empty frames); row reuse accounted by aliases: ${poseRowReuseFighters.size} fighters map two or more poses to one sheet row${poseRowReuseSummary ? ` (${poseRowReuseSummary})` : ''}`);
console.log(`Pose correctness: ${ROSTER.length - poseCorrectnessBad.size}/${ROSTER.length} fighters, ${poseTotalRows}/${poseTotalRows} pose rows covered (${poseStrictRowCount} artwork-verified rows: ${poseStrictGeometryRows} strict artwork+geometry + ${poseGeomExceptionRowsTotal} geometry-exception; ${poseSourceAliasRowCount} source-alias rows + ${poseFrameSharingRowCount} frame-sharing rows = ${poseAliasRowCount} recorded artwork-reuse exemptions; 0 integrity-only rows); aliases: ${poseAliasFighters.size} fighters / ${poseAliasPairCount} pairs (source aliases: row-reuse ${poseAliasCountsTotal['row-reuse']}, source-action ${poseAliasCountsTotal['source-action']}, source-art ${poseAliasCountsTotal['source-art']}; frame-sharing: idle ${poseAliasCountsTotal['idle-frame-sharing']}, pose ${poseAliasCountsTotal['frame-sharing']}); partial frame overlaps reported: ${posePartialOverlapPairsTotal} pairs; negative self-check ${poseSelfCheck ? 'PASS' : 'FAIL'} (${poseSelfChecks.map((c) => `${c.name}:${c.ok ? 'ok' : 'FAIL'}`).join('; ')})`);
console.log(`Pose extras: ${ROSTER.length - poseExtraBad.size}/${ROSTER.length} fighters resolve ${EXTRA_POSE_NAMES.join('/')} from assets/extra-poses.json (${ROSTER.length * EXTRA_POSE_NAMES.length} extra poses) with matching base rows/ranges, fps, loop flags and non-empty in-bounds frames; ${poseExtraBad.size} failed`);
console.log(`Pose choices: ${poseNoteCount} fighters with recorded pose notes; alternate rows used: KO ${poseAltCounts.ko}, win ${poseAltCounts.win}, taunt ${poseAltCounts.taunt}`);
console.log(`Pose note validation: strict validator self-test ${poseNoteValidatorSelfCheck ? 'PASS' : 'FAIL'}; validated ${poseStrictNotesValidated.changed} changed pose choices (${poseStrictNotesValidated.alternates} alternate rows) with exact pose+row+frame-range notes; ${poseUprightJustified.size} upright-KO no-fallen notes validated`);
console.log(`Pose knockdowns: ${poseFallenKO.size} fighters end KO on a low/wide fallen silhouette from their KO row; ${poseAltKOExceptions.size} documented no-fallen alternate KO exception(s): ${poseExceptionIds}; ${poseUprightKO.size} near-upright/near-full-height KO finals found, ${poseUprightJustified.size} justified with an explicit no-fallen-row note`);

// ---------- 3. global mechanics: double KO, tag, training, taunt hold, tournament ----------

{
  const a = ROSTER.find((f) => f.id === 'ken');
  const b = ROSTER.find((f) => f.id === 'kofa-another-iori');
  const spritesById = { [a.id]: makeSprites(a), [b.id]: makeSprites(b) };
  const match = new Match({ stage, roster: [a, b], spritesById, mode: 'cpu' });
  match.resetRound();
  match.startFight();
  match.fighters[0].hp = 0;
  match.fighters[1].hp = 0;
  match.phase = 'ko';
  match.finishRound(false);
  if (match.phase !== 'roundEnd' || match.banner?.text !== 'DOUBLE K.O.') {
    fail(`double KO: phase ${match.phase}, banner ${match.banner?.text}`);
  }
  if (match.wins.p1 !== 0 || match.wins.p2 !== 0) fail('double KO awarded a round win');
  if (match.fighters.some((f) => f.state === 'win')) fail('double KO gave someone a win pose');
  match.round = 5;
  match.finishRound(false);
  if (match.phase !== 'matchEnd' || match.result?.winner !== 'draw') {
    fail(`double KO round 5: phase ${match.phase}, result ${match.result?.winner}`);
  }
}

for (const tauntId of ['ken', 'dhalsim', 'kofa-shadow']) {
  const a = ROSTER.find((f) => f.id === tauntId);
  const b = ROSTER.find((f) => f.id === 'kofa-another-iori');
  const spritesById = { [a.id]: makeSprites(a), [b.id]: makeSprites(b) };
  const match = new Match({ stage, roster: [a, b], spritesById, mode: 'cpu' });
  match.resetRound();
  match.startFight();
  const [p1] = resetFight(match, 760, 838);
  const prevRef = { prev: { p1: {}, p2: {} } };
  feed(match, [{ taunt: true }], prevRef);
  if (p1.state !== 'taunt') {
    fail(`taunt input did not start ${tauntId} taunt (state ${p1.state})`);
  }
  let tauntTicksHeld = 0;
  for (let tick = 0; tick < 59; tick += 1) {
    neutralTicks(match, 1, prevRef);
    if (p1.state === 'taunt') tauntTicksHeld += 1;
  }
  const tauntAt59 = { state: p1.state, tauntT: p1.tauntT, animDone: p1.animDone };
  if (p1.state !== 'taunt') {
    fail(`taunt minimum hold ended early for ${tauntId} at tick ${p1.tauntT} (state ${p1.state})`);
  }
  if (!p1.animDone) fail(`taunt hold test animation was not finished before 60 ticks for ${tauntId}`);
  neutralTicks(match, 1, prevRef);
  if (p1.state !== 'idle' || p1.animName !== 'idle') {
    fail(`taunt did not return to idle after 60 ticks for ${tauntId} (state ${p1.state}/${p1.animName}, t=${p1.tauntT})`);
  }
  console.log(`Taunt hold: ${p1.char.id} via taunt input stayed in taunt for ${tauntTicksHeld}/59 ticks (state=${tauntAt59.state}, tauntT=${tauntAt59.tauntT}, animDone=${tauntAt59.animDone}); tick 60 state=${p1.state}/${p1.animName}, tauntT=${p1.tauntT}`);
}

{
  const a = ROSTER.find((f) => f.id === 'ken');
  const b = ROSTER.find((f) => f.id === 'kofa-another-iori');
  const spritesById = { [a.id]: makeSprites(a), [b.id]: makeSprites(b) };
  const match = new Match({ stage, roster: [a, b], spritesById, mode: 'tournament' });
  match.resetRound();
  match.startFight();
  const [p1, p2] = resetFight(match, 760, 838);
  match.wins = { p1: 1, p2: 0 };
  match.round = 1;
  match.result = null;
  p1.meter = RULES.maxMeter;
  p2.hp = 1;
  const prevRef = { prev: { p1: {}, p2: {} } };
  feed(match, [{ hp: true }], prevRef);
  let guard = 0;
  while (match.phase !== 'matchEnd' && guard < 260) {
    neutralTicks(match, 1, prevRef);
    guard += 1;
  }
  if (match.phase !== 'matchEnd') {
    fail(`tournament match did not finish (phase ${match.phase}, p2 hp ${p2.hp})`);
  } else {
    if (match.result?.winner !== 'p1' || match.result?.mode !== 'tournament') {
      fail(`tournament result ${JSON.stringify(match.result)}`);
    }
    if (match.banner?.text !== 'PLAYER 1 WINS') {
      fail(`tournament winner banner ${match.banner?.text}`);
    }
  }
  console.log(`Tournament mode: phase=${match.phase}, winner=${match.result?.winner}, mode=${match.result?.mode}, banner=${match.banner?.text}, simulatedTicks=${guard}`);
}

{
  const ids = ['ken', 'dan', 'cammy', 'karin', 'dhalsim', 'kofa-another-iori', 'kofa-cham-cham', 'kofa-shadow'];
  if (ids.some((id) => !ROSTER.some((f) => f.id === id))) fail('bracket flow test uses a missing roster fighter');
  const bracket = buildBracket('player', ids, ids[0]);
  const sizes = bracket.rounds.map((round) => round.length);
  if (sizes.join('/') !== '4/2/1' || bracket.entrants.length !== 8 || bracket.playerId !== ids[0]) {
    fail(`bracket shape invalid: sizes=${sizes.join('/')}, entrants=${bracket.entrants.length}, player=${bracket.playerId}`);
  }
  const rejectedIncomplete = advanceBracketRound(bracket, 0);
  if (rejectedIncomplete !== false || bracket.rounds[1].some((m) => m.a || m.b || m.winner)) {
    fail('bracket advanced with an incomplete round');
  }
  bracket.rounds[0].forEach((m, i) => { m.winner = i % 2 === 0 ? m.a : m.b; });
  if (!advanceBracketRound(bracket, 0)) fail('bracket failed to advance round 0');
  for (let i = 0; i < bracket.rounds[1].length; i += 1) {
    const next = bracket.rounds[1][i];
    if (next.a !== bracket.rounds[0][i * 2].winner || next.b !== bracket.rounds[0][i * 2 + 1].winner) {
      fail(`bracket round 1 match ${i} did not receive both round 0 winners`);
    }
  }
  bracket.rounds[1].forEach((m) => { m.winner = m.b; });
  if (!advanceBracketRound(bracket, 1)) fail('bracket failed to advance round 1');
  const final = bracket.rounds[2][0];
  if (final.a !== bracket.rounds[1][0].winner || final.b !== bracket.rounds[1][1].winner) {
    fail('bracket final did not receive both semifinal winners');
  }
  final.winner = final.a;
  if (!advanceBracketRound(bracket, 2)) fail('bracket failed to crown a champion');
  if (bracket.champion !== final.a) fail(`bracket champion ${bracket.champion} != ${final.a}`);
  console.log(`Bracket flow: 8 entrants -> ${sizes.join('/')} matches; incomplete round rejected=${rejectedIncomplete === false}; winners propagated=true; champion=${bracket.champion}; kind=${bracket.kind}`);
}

{
  const chars = ['ken', 'dhalsim', 'kofa-another-iori', 'kofa-cham-cham'].map((id) => ROSTER.find((f) => f.id === id));
  const spritesById = Object.fromEntries(chars.map((c) => [c.id, makeSprites(c)]));
  const teams = { p1: [chars[0], chars[1]], p2: [chars[2], chars[3]] };
  const match = new Match({ stage, teams, spritesById, mode: 'tag' });
  match.resetRound();
  match.startFight();
  const prevRef = { prev: { p1: {}, p2: {} } };
  feed(match, [{ tag: true }], prevRef);
  if (match.active.p1 !== 1 || match.fighters[0] !== match.teams.p1[1] || match.fighters[0].char.id !== 'dhalsim') {
    fail(`tag switch failed: active ${match.active.p1}, fighter ${match.fighters[0].char.id}`);
  }
  if (match.stats.tags !== 1) fail(`tag stat ${match.stats.tags} != 1`);

  const tickInput = (inputs) => {
    match.tick(inputs, prevRef.prev);
    prevRef.prev = inputs;
  };

  // Tag-in invulnerability must reject an opponent attack until it expires.
  match.fighters[1].x = 800;
  const hpBefore = match.fighters[0].hp;
  tickInput({ p1: {}, p2: { lp: true } });
  neutralTicks(match, 12, prevRef);
  if (match.fighters[0].hp !== hpBefore) {
    fail(`tag-in invulnerability did not block damage (${hpBefore} -> ${match.fighters[0].hp})`);
  }
  neutralTicks(match, 50, prevRef);
  const taggedIn = match.fighters[0];
  taggedIn.x = 726;
  taggedIn.hp = taggedIn.maxHp;
  taggedIn.hitstun = 0;
  taggedIn.blockstun = 0;
  taggedIn.invuln = 0;
  taggedIn.state = 'idle';
  taggedIn.setAnim('idle');
  match.fighters[1].x = 800;
  match.fighters[1].hp = match.fighters[1].maxHp;
  match.fighters[1].hitstun = 0;
  match.fighters[1].state = 'idle';
  match.fighters[1].setAnim('idle');
  const hpBefore2 = taggedIn.hp;
  tickInput({ p1: {}, p2: { lp: true } });
  neutralTicks(match, 14, prevRef);
  if (!(taggedIn.hp < hpBefore2)) fail('tag-in fighter was still invulnerable after invulnerability expired');

  // A tag must clear combo/flame state on the outgoing and incoming fighter.
  neutralTicks(match, 50, prevRef);
  taggedIn.hitstun = 0;
  taggedIn.blockstun = 0;
  taggedIn.state = 'idle';
  taggedIn.setAnim('idle');
  taggedIn.tagCooldown = 0;
  taggedIn.invuln = 0;
  taggedIn.combo = 2;
  taggedIn.comboT = 50;
  taggedIn.comboDamage = 120;
  taggedIn.comboPop = 8;
  match.fighters[1].combo = 1;
  match.fighters[1].comboT = 40;
  tickInput({ p1: { tag: true }, p2: {} });
  if (match.active.p1 !== 0 || match.fighters[0].char.id !== 'ken') {
    fail(`second tag switch failed: active ${match.active.p1}, fighter ${match.fighters[0].char.id}`);
  }
  if (taggedIn.combo !== 0 || taggedIn.comboT !== 0 || taggedIn.comboPop !== 0) {
    fail('tagged-out fighter kept stale combo flame state');
  }
  if (match.fighters[0].combo !== 0 || match.fighters[0].comboT !== 0) {
    fail('tagged-in fighter kept stale combo state');
  }

  // KO the active fighter: the living partner must auto-swap in.
  match.hitstop = 0;
  match.knockOut(match.fighters[0]);
  neutralTicks(match, 112, prevRef);
  if (match.phase !== 'fight' || match.active.p1 !== 1 || match.fighters[0] !== match.teams.p1[1]) {
    fail(`tag KO auto-switch failed: phase ${match.phase}, active ${match.active.p1}, fighter ${match.fighters[0].char.id}`);
  }
  // Wipe out the whole P1 team: P2 must take the round.
  match.teams.p1.forEach((f) => { f.hp = 0; });
  match.fighters[0].hp = 0;
  match.hitstop = 0;
  match.knockOut(match.fighters[0]);
  neutralTicks(match, 112, prevRef);
  if (match.phase !== 'roundEnd' || match.wins.p2 !== 1) {
    fail(`tag team wipe failed: phase ${match.phase}, wins ${JSON.stringify(match.wins)}`);
  }
}

{
  const a = ROSTER.find((f) => f.id === 'ken');
  const b = ROSTER.find((f) => f.id === 'kofa-another-iori');
  const spritesById = { [a.id]: makeSprites(a), [b.id]: makeSprites(b) };
  const match = new Match({ stage, roster: [a, b], spritesById, mode: 'training', training: { dummy: 'block', refill: true, hitboxes: false } });
  match.resetTraining();
  match.fighters[0].x = 760;
  match.fighters[1].x = 838;
  const prevRef = { prev: { p1: {}, p2: {} } };
  feed(match, [{ hp: true }], prevRef);
  neutralTicks(match, 100, prevRef);
  if (match.stats.blocks < 1) fail('training block dummy did not block');
  if (match.fighters[1].hp !== match.fighters[1].maxHp) fail(`training refill did not restore dummy hp (${match.fighters[1].hp})`);
  if (match.timeLeft() !== Infinity) fail('training timer is not infinite');
  if (match.fighters[0].meter !== RULES.maxMeter) fail('training meter is not full');
}

// ---------- 4. AI combos, juggles, projectiles and tag matches ----------

function mulberry32(seed) {
  let a = seed >>> 0;
  return function rand() {
    a += 0x6D2B79F5;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const originalRandom = Math.random;
Math.random = mulberry32(0xC0FFEE);

let aiSamples = 0;
let aiComboSamples = 0;
let aiJuggleSamples = 0;
let aiProjectileSamples = 0;
const aiSampleIds = new Set();
for (let index = 0; index < ROSTER.length; index += 43) aiSampleIds.add(ROSTER[index].id);
for (const id of ['dhalsim', ...PURE_PROJECTILE_IDS]) aiSampleIds.add(id);
for (const sampleId of aiSampleIds) {
  const char = ROSTER.find((f) => f.id === sampleId);
  const sprites = makeSprites(char);
  const match = new Match({
    stage,
    roster: [char, char],
    spritesById: { [char.id]: sprites },
    mode: 'training',
    training: { dummy: 'idle', refill: false, hitboxes: false },
  });
  match.resetTraining();
  match.fighters[0].x = 760;
  match.fighters[1].x = 852;
  match.fighters[0].meter = 50;
  const ai = createAI();
  let prev = { p1: {}, p2: {} };
  for (let tick = 0; tick < 60 * 15 && match.phase === 'fight'; tick += 1) {
    const p1 = aiInput(ai, match.fighters[0], match.fighters[1], match);
    match.tick({ p1, p2: {} }, prev);
    prev = { p1, p2: {} };
  }
  aiSamples += 1;
  if (match.stats.maxCombo >= 2) aiComboSamples += 1;
  if (match.stats.juggleHits > 0) aiJuggleSamples += 1;
  if (match.stats.projectilesSpawned > 0) aiProjectileSamples += 1;
  if (match.stats.hits < 1) fail(`AI sample ${char.id}: no hits in 15s`);
  if (match.stats.cancels < 1) fail(`AI sample ${char.id}: no cancels in 15s`);
  if (match.stats.maxCombo < 2) fail(`AI sample ${char.id}: max combo ${match.stats.maxCombo} < 2`);
}
if (aiComboSamples !== aiSamples) fail(`AI combo samples ${aiComboSamples}/${aiSamples}`);
if (aiJuggleSamples < 1) fail('AI samples produced no juggle hits');
if (aiProjectileSamples < 1) fail('AI samples produced no projectile attacks');

// Full AI vs AI matches (spectator style) and a tag match.
let aiMatches = 0;
for (let m = 0; m < 6; m += 1) {
  const a = ROSTER[Math.floor(Math.random() * ROSTER.length)];
  const b = ROSTER[Math.floor(Math.random() * ROSTER.length)];
  const spritesById = { [a.id]: makeSprites(a), [b.id]: makeSprites(b) };
  const match = new Match({ stage, roster: [a, b], spritesById, mode: 'spectator' });
  match.resetRound();
  const aiA = createAI();
  const aiB = createAI();
  let prev = { p1: {}, p2: {} };
  // The engine replays a drawn round until one side has two wins or round 5
  // ends in a draw, so five full time-out rounds must fit in the budget.
  for (let tick = 0; tick < 60 * 360 && match.phase !== 'matchEnd'; tick += 1) {
    let p1 = {};
    let p2 = {};
    if (match.phase === 'fight') {
      p1 = aiInput(aiA, match.fighters[0], match.fighters[1], match);
      p2 = aiInput(aiB, match.fighters[1], match.fighters[0], match);
    }
    match.tick({ p1, p2 }, prev);
    prev = { p1, p2 };
  }
  aiMatches += 1;
  if (match.phase !== 'matchEnd') fail(`AI match ${a.id} vs ${b.id} did not finish`);
  if (match.stats.hits < 1) fail(`AI match ${a.id} vs ${b.id} had no hits`);
  if (match.stats.kos < 1) fail(`AI match ${a.id} vs ${b.id} had no KOs`);
  if (match.result && !['p1', 'p2', 'draw'].includes(match.result.winner)) fail(`AI match bad result ${match.result.winner}`);
}

{
  const ids = ['ken', 'dhalsim', 'kofa-another-iori', 'kofa-cham-cham'];
  const chars = ids.map((id) => ROSTER.find((f) => f.id === id));
  const spritesById = Object.fromEntries(chars.map((c) => [c.id, makeSprites(c)]));
  const teams = { p1: [chars[0], chars[1]], p2: [chars[2], chars[3]] };
  const match = new Match({ stage, teams, spritesById, mode: 'tag' });
  match.resetRound();
  const aiA = createAI();
  const aiB = createAI();
  let prev = { p1: {}, p2: {} };
  for (let tick = 0; tick < 60 * 330 && match.phase !== 'matchEnd'; tick += 1) {
    let p1 = {};
    let p2 = {};
    if (match.phase === 'fight') {
      p1 = aiInput(aiA, match.fighters[0], match.fighters[1], match);
      p2 = aiInput(aiB, match.fighters[1], match.fighters[0], match);
    }
    match.tick({ p1, p2 }, prev);
    prev = { p1, p2 };
  }
  if (match.stats.tags < 1) fail('AI tag match had no tag switches');
  if (match.stats.hits < 1) fail('AI tag match had no hits');
  if (match.phase !== 'matchEnd') {
    fail(`AI tag match did not finish (phase ${match.phase}, round ${match.round}, wins ${JSON.stringify(match.wins)}, time ${match.timeFrames}, tags ${match.stats.tags}, hits ${match.stats.hits})`);
  }
}

Math.random = originalRandom;

console.log(`AI: ${aiSamples} samples (${aiComboSamples} combos, ${aiJuggleSamples} juggle samples, ${aiProjectileSamples} projectile samples), ${aiMatches} full AI matches, 1 AI tag match`);

if (failures.length) {
  console.error(`FAIL: ${failures.length} issue(s)`);
  for (const message of failures) console.error(` - ${message}`);
  process.exit(1);
}
console.log(`PASS: ${ROSTER.length} fighters, ${testedMoves} move checks, ${testedCombos} cancel juggles, ${testedPoses} KO/win pose pairs, ${testedExtras} intro/crouch/run pose checks, ${ROSTER.length - poseExtraBad.size}/${ROSTER.length} fighters with valid intro/crouch/run artwork (${ROSTER.length * EXTRA_POSE_NAMES.length} extra poses), ${ROSTER.length} distinct non-fallback KO/win/taunt pose artworks, ${poseFullRowsChecked} full 13-row pose rows / ${poseFullFramesChecked} frames verified non-empty and in bounds, ${poseTotalRows}/${poseTotalRows} pose rows covered by strict artwork/geometry or recorded artwork-reuse exemption (${poseStrictRowCount} artwork-verified: ${poseStrictGeometryRows} strict artwork+geometry + ${poseGeomExceptionRowsTotal} geometry-exception; ${poseSourceAliasRowCount} source-alias rows + ${poseFrameSharingRowCount} frame-sharing rows = ${poseAliasRowCount} exemptions; 0 integrity-only), pose negative self-check PASS, tag/training/tournament/double-KO/taunt-hold checks, AI combos and juggles.`);
