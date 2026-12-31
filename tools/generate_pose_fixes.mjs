// Generates js/pose-fixes.js from the roster sheets using the exact PNG
// decode, alpha keying, normalization, similarity threshold and silhouette
// geometry shared with tools/verify_movesets.mjs. Run with:
//   node tools/generate_pose_fixes.mjs
// Rerunning the generator reproduces js/pose-fixes.js byte-for-byte.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { KOFA_ROSTER } from '../js/kofa-roster.js';
import { MUGEN_ROSTER } from '../js/mugen-roster.js';
import { EFFECT_ONLY_POSES, EFFECT_ONLY_ROWS, SPECIAL_ROW_OVERRIDES } from './pose_overrides.mjs';
import {
  POSE_SHOW,
  POSE_NEAR_LIMIT,
  decodePNG,
  extractPoseFrame,
  normalizePoseFrameParts,
  poseMaeSumLimited,
  poseReferenceHeight,
  poseGeometry,
  poseIsFallenKnockdown,
  poseIsUprightKO,
  loadPoseFallbackCatalog,
} from './pose_art.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const OUT_FILE = path.join(ROOT, 'js/pose-fixes.js');
const POSE_ORDER = ['ko', 'win', 'taunt'];

// Movement/hurt/block rows are the only non-KO rows considered as a last
// resort when a pack's KO row duplicates idle. Taunt, intro/win and attack
// rows are never substituted for a knockdown.
const KO_FALLBACK_ROWS = [9, 3, 8, 2, 1];
const WIN_ALT_PRIORITY = [12, 8, 9, 7, 4, 5, 6, 1, 2, 3];
const TAUNT_ALT_PRIORITY = [12, 8, 9, 7, 4, 5, 6, 3, 1, 2];

// SFA3 sheets have hand-mapped rows and a few merged source-sheet slices.
// All five SFA pose sets are recorded explicitly; the flat knockdown frames
// are selected for Ken, Dan and Cammy instead of their upright/legs-up finals.
const SFA_POSE_FIXES = {
  ken: {
    ko: [9, 2, 2],
    win: [10, 1, 4],
    taunt: [11, 1, 3],
    reasons: {
      ko: 'flat knockdown frame; trimmed KO row to drop the standing lead-in strip and legs-up final frame',
      win: 'frame 0 duplicates the idle stance; trimmed win to the distinct victory frames',
      taunt: 'trimmed to distinct taunt frames from the sheet row',
    },
  },
  dan: {
    ko: [9, 2, 2],
    win: [10, 0, 3],
    taunt: [11, 1, 2],
    reasons: {
      ko: 'flat knockdown frame; trimmed KO row to drop the standing lead-in strip and legs-up final frame',
      win: 'full victory row held; victory frames are distinct from idle, KO and taunt',
      taunt: 'trimmed to distinct taunt frames from the sheet row',
    },
  },
  cammy: {
    ko: [10, 4, 4],
    win: [11, 1, 4],
    taunt: [12, 1, 5],
    reasons: {
      ko: 'flat knockdown frame; trimmed KO row to drop near-upright/wobble and legs-up frames',
      win: 'trimmed to distinct victory frames from the sheet row',
      taunt: 'trimmed to distinct taunt frames from the sheet row',
    },
  },
  karin: {
    ko: [10, 4, 4],
    win: [11, 0, 6],
    taunt: [12, 4, 7],
    reasons: {
      ko: 'flat knockdown frame held; trimmed raw KO row to the lying pose',
      win: 'full victory row held; victory frames are distinct from idle, KO and taunt',
      taunt: 'trimmed to the distinct taunt sequence frames',
    },
  },
  dhalsim: {
    ko: [11, 0, 4],
    win: [12, 0, 6],
    taunt: [9, 0, 0],
    reasons: {
      ko: 'trimmed after the flat knockdown frame to drop the get-up frames',
      win: 'raw victory row re-sliced into all 7 sprites (sheet has no separate taunt row)',
      taunt: 'raw sheet has no taunt row; using a distinct block/guard pose from the same sheet',
    },
  },
};

function notePrefix(pose, row, from, to) {
  if (from === to) return `${pose} row ${row} frame ${from}: `;
  return `${pose} row ${row} frames ${from}-${to}: `;
}

function makeNote(pose, row, from, to, reason) {
  return `${notePrefix(pose, row, from, to)}${reason}`;
}

function runsOf(indices) {
  const runs = [];
  let cur = [];
  for (const i of indices) {
    if (cur.length && i === cur[cur.length - 1] + 1) cur.push(i);
    else {
      if (cur.length) runs.push(cur);
      cur = [i];
    }
  }
  if (cur.length) runs.push(cur);
  return runs;
}

function makeReader(rec) {
  const meta = JSON.parse(fs.readFileSync(path.join(ROOT, rec.meta), 'utf8'));
  const png = decodePNG(path.join(ROOT, rec.sheet));
  const cache = new Map();
  function row(rowIndex) {
    if (cache.has(rowIndex)) return cache.get(rowIndex);
    const rowMeta = meta.rows[rowIndex];
    const frames = rowMeta ? rowMeta.frames : [];
    const result = frames.map((f, index) => {
      const rgba = extractPoseFrame(png, meta, f);
      const { box, vec } = normalizePoseFrameParts(rgba, f.w, f.h);
      return { index, box, vec, aspect: box ? box.aspect : 0 };
    });
    cache.set(rowIndex, result);
    return result;
  }
  return { meta, row };
}

function frameNear(a, b) {
  if (!a || !b) return false;
  return poseMaeSumLimited(a.vec, b.vec, POSE_NEAR_LIMIT) < POSE_NEAR_LIMIT;
}

function cleanIndices(frames, blockers) {
  const out = [];
  for (const frame of frames) {
    if (!frame.vec) continue;
    let ok = true;
    for (const blocker of blockers) {
      if (frameNear(frame, blocker)) {
        ok = false;
        break;
      }
    }
    if (ok) out.push(frame.index);
  }
  return out;
}

function pickWinRun(clean) {
  const runs = runsOf(clean);
  if (!runs.length) return null;
  return runs.slice().sort((a, b) => {
    if (b.length !== a.length) return b.length - a.length;
    return b[b.length - 1] - a[a.length - 1];
  })[0];
}

function pickTauntRun(clean) {
  const runs = runsOf(clean);
  if (!runs.length) return null;
  return runs.slice().sort((a, b) => {
    if (b.length !== a.length) return b.length - a.length;
    return a[0] - b[0];
  })[0];
}

function selectKoRow10(rowFrames, idleHeight, idleBlockers) {
  const clean = cleanIndices(rowFrames, idleBlockers);
  if (!clean.length) return null;
  const runs = runsOf(clean);
  const fallen = [];
  for (const run of runs) {
    for (const end of run) {
      const geom = poseGeometry(rowFrames[end].box, idleHeight);
      if (poseIsFallenKnockdown(geom)) fallen.push({ run, end, geom });
    }
  }
  if (fallen.length) {
    fallen.sort((a, b) => (
      a.geom.ratio - b.geom.ratio
      || b.geom.aspect - a.geom.aspect
      || b.end - a.end
      || a.run[0] - b.run[0]
    ));
    const best = fallen[0];
    const run = [];
    for (const i of best.run) {
      run.push(i);
      if (i === best.end) break;
    }
    return { run, fallen: true };
  }
  // No fallen frame in the clean KO frames: keep the pack KO action, using
  // the old widest-final-run heuristic to drop stance-identical lead-in.
  const bestRun = runs.slice().sort((a, b) => {
    const aa = rowFrames[a[a.length - 1]].aspect;
    const ba = rowFrames[b[b.length - 1]].aspect;
    if (ba !== aa) return ba - aa;
    if (b.length !== a.length) return b.length - a.length;
    return b[b.length - 1] - a[a.length - 1];
  })[0];
  return { run: bestRun, fallen: false };
}

function selectKoFallback(reader, idleBlockers, idleHeight, fallbackRows) {
  const candidates = [];
  for (let order = 0; order < KO_FALLBACK_ROWS.length; order += 1) {
    const rowIndex = KO_FALLBACK_ROWS[order];
    if (fallbackRows.has(rowIndex) || rowIndex === 0) continue;
    const frames = reader.row(rowIndex);
    if (!frames.length) continue;
    const clean = cleanIndices(frames, idleBlockers);
    if (!clean.length) continue;
    for (const run of runsOf(clean)) {
      for (const end of run) {
        const geom = poseGeometry(frames[end].box, idleHeight);
        const fallen = poseIsFallenKnockdown(geom);
        candidates.push({
          order,
          rowIndex,
          run,
          end,
          geom,
          fallen,
        });
      }
    }
  }
  if (!candidates.length) return null;
  candidates.sort((a, b) => {
    if (a.fallen !== b.fallen) return a.fallen ? -1 : 1;
    if (a.fallen && b.fallen) {
      const d = a.geom.ratio - b.geom.ratio || b.geom.aspect - a.geom.aspect;
      if (d) return d;
    }
    if (a.order !== b.order) return a.order - b.order;
    if (b.run.length !== a.run.length) return b.run.length - a.run.length;
    return b.end - a.end;
  });
  const best = candidates[0];
  const run = [];
  for (const i of best.run) {
    run.push(i);
    if (i === best.end) break;
  }
  return { rowIndex: best.rowIndex, run };
}

function solveKofaMugen(rec, fallbackRows) {
  const reader = makeReader(rec);
  const meta = reader.meta;
  const poses = {};
  const reasons = {};

  // Rows that are not character poses (e.g. a special row that is a super
  // portrait) must not be chosen as alternate win/taunt rows either.
  const avoidAltRows = SPECIAL_ROW_OVERRIDES[rec.id] ? new Set([7]) : new Set();

  const idleFrames = reader.row(0);
  const idleBlockers = idleFrames.filter((f) => f.vec);
  const idleHeight = poseReferenceHeight(
    idleFrames.filter((f) => f.box).map((f) => f.box.h),
  );

  // ---- KO ----
  let koRow;
  let koRun;
  if (!fallbackRows.has(10) && reader.row(10).length) {
    const selected = selectKoRow10(reader.row(10), idleHeight, idleBlockers);
    if (selected) {
      koRow = 10;
      koRun = selected.run;
      const rowFrames = reader.row(10);
      const from = koRun[0];
      const to = koRun[koRun.length - 1];
      const fullLast = rowFrames.length - 1;
      const trimmed = from !== 0 || to !== fullLast;
      const finalGeom = poseGeometry(rowFrames[to].box, idleHeight);
      const rawLastGeom = poseGeometry(rowFrames[fullLast].box, idleHeight);
      const fallen = poseIsFallenKnockdown(finalGeom);
      const upright = poseIsUprightKO(finalGeom);
      if (fallen && trimmed) {
        if (!poseIsFallenKnockdown(rawLastGeom)) {
          reasons.ko = `selected fallen knockdown silhouette; trimmed to drop non-fallen final frame${fullLast === to ? '' : `s (raw final frame ${fullLast})`}`;
        } else {
          reasons.ko = 'trimmed to hold the clearest fallen knockdown frame';
        }
      } else if (upright) {
        const trimPart = trimmed
          ? `trimmed to drop stance-identical frames; `
          : '';
        reasons.ko = `${trimPart}pack has no fallen/prone row; keeping pack KO action`;
      } else if (trimmed) {
        reasons.ko = 'trimmed to drop stance-identical frames';
      }
    }
  }
  if (!koRow) {
    const alt = selectKoFallback(reader, idleBlockers, idleHeight, fallbackRows);
    if (!alt) throw new Error(`${rec.id}: no clean KO candidate`);
    koRow = alt.rowIndex;
    koRun = alt.run;
    const label = POSE_SHOW[koRow];
    reasons.ko = `pack has no fallen/prone row and KO row 10 duplicates idle; using low ${label} pose as the only distinct non-attack low silhouette`;
  }
  const usedRows = new Set([koRow]);
  poses.ko = [koRow, koRun[0], koRun[koRun.length - 1]];
  const koBlockers = koRun.map((i) => reader.row(koRow)[i]);

  // ---- WIN ----
  let winRow = null;
  let winRun = null;
  const winOverride = EFFECT_ONLY_POSES[rec.id]?.win;
  const winBlockers = idleBlockers.concat(koBlockers);
  const winAttempts = [];
  const forcedWinRow = EFFECT_ONLY_ROWS[rec.id]?.win;
  if (forcedWinRow != null) {
    if (!fallbackRows.has(forcedWinRow) && !usedRows.has(forcedWinRow) && reader.row(forcedWinRow).length) winAttempts.push(forcedWinRow);
  } else {
    if (!winOverride && !fallbackRows.has(11) && !usedRows.has(11) && reader.row(11).length) winAttempts.push(11);
    for (const r of WIN_ALT_PRIORITY) {
      if (r === 0 || r === 11 || usedRows.has(r) || fallbackRows.has(r) || avoidAltRows.has(r) || !reader.row(r).length) continue;
      winAttempts.push(r);
    }
  }
  for (const r of winAttempts) {
    const frames = reader.row(r);
    const clean = cleanIndices(frames, winBlockers);
    if (!clean.length) continue;
    const run = pickWinRun(clean);
    winRow = r;
    winRun = run;
    const from = run[0];
    const to = run[run.length - 1];
    if (r === 11) {
      if (from !== 0 || to !== frames.length - 1) {
        reasons.win = 'trimmed to drop idle/KO-identical frames';
      }
    } else {
      const label = POSE_SHOW[r];
      const why = winOverride
        ? winOverride
        : fallbackRows.has(11)
          ? 'win row 11 is fallback'
          : 'win row 11 duplicates idle/KO artwork';
      reasons.win = winOverride ? `${why} (using ${label} row ${r})` : `${why}; using distinct ${label} pose from same sheet`;
    }
    break;
  }
  if (winRow === null) throw new Error(`${rec.id}: no clean win candidate`);
  usedRows.add(winRow);
  poses.win = [winRow, winRun[0], winRun[winRun.length - 1]];
  const winBlockersSelected = winRun.map((i) => reader.row(winRow)[i]);

  // ---- TAUNT ----
  let tauntRow = null;
  let tauntRun = null;
  const tauntOverride = EFFECT_ONLY_POSES[rec.id]?.taunt;
  const tauntBlockers = idleBlockers.concat(koBlockers, winBlockersSelected);
  const tauntAttempts = [];
  const forcedTauntRow = EFFECT_ONLY_ROWS[rec.id]?.taunt;
  if (forcedTauntRow != null) {
    tauntAttempts.push(forcedTauntRow);
  } else {
    for (const r of TAUNT_ALT_PRIORITY) {
      if (r === 12 && tauntOverride) continue;
      tauntAttempts.push(r);
    }
  }
  for (const r of tauntAttempts) {
    if (r === 0 || usedRows.has(r) || fallbackRows.has(r) || avoidAltRows.has(r) || !reader.row(r).length) continue;
    const frames = reader.row(r);
    const clean = cleanIndices(frames, tauntBlockers);
    if (!clean.length) continue;
    const run = pickTauntRun(clean);
    tauntRow = r;
    tauntRun = run;
    const from = run[0];
    const to = run[run.length - 1];
    if (r === 12) {
      if (from !== 0 || to !== frames.length - 1) {
        reasons.taunt = 'trimmed to drop idle/KO/win-identical frames';
      }
    } else {
      const label = POSE_SHOW[r];
      const why = tauntOverride
        ? tauntOverride
        : fallbackRows.has(12)
          ? 'taunt row 12 is fallback'
          : 'taunt row 12 duplicates win/idle artwork';
      reasons.taunt = tauntOverride ? `${why} (using ${label} row ${r})` : `${why}; using distinct ${label} pose from same sheet`;
    }
    break;
  }
  if (tauntRow === null) throw new Error(`${rec.id}: no clean taunt candidate`);
  poses.taunt = [tauntRow, tauntRun[0], tauntRun[tauntRun.length - 1]];

  const notes = [];
  for (const pose of POSE_ORDER) {
    const [row, from, to] = poses[pose];
    if (reasons[pose]) {
      notes.push(makeNote(pose, row, from, to, reasons[pose]));
    }
  }
  const entry = {};
  const base = { ko: [10, 0, meta.rows[10].frames.length - 1], win: [11, 0, meta.rows[11].frames.length - 1], taunt: [12, 0, meta.rows[12].frames.length - 1] };
  for (const pose of POSE_ORDER) {
    if (JSON.stringify(poses[pose]) !== JSON.stringify(base[pose])) entry[pose] = poses[pose];
  }
  if (notes.length) entry.note = notes.join(' | ');
  if (!entry.note && !entry.ko && !entry.win && !entry.taunt) return null;
  return entry;
}

function solveSfa(id) {
  const spec = SFA_POSE_FIXES[id];
  if (!spec) return null;
  const entry = {};
  const notes = [];
  for (const pose of POSE_ORDER) {
    const range = spec[pose];
    const reason = spec.reasons[pose];
    if (!range || !reason) throw new Error(`SFA ${id}: incomplete ${pose} pose fix`);
    entry[pose] = range;
    notes.push(makeNote(pose, range[0], range[1], range[2], reason));
  }
  entry.note = notes.join(' | ');
  return entry;
}

function formatEntry(id, entry) {
  const parts = [];
  for (const pose of POSE_ORDER) {
    if (entry[pose]) parts.push(`${JSON.stringify(pose)}: [${entry[pose].join(', ')}]`);
  }
  parts.push(`"note": ${JSON.stringify(entry.note)}`);
  return `  ${JSON.stringify(id)}: {${parts.join(', ')}}`;
}

function main() {
  const startedAt = Date.now();
  const fallbackCatalog = loadPoseFallbackCatalog(ROOT);
  const fixes = new Map();
  for (const id of ['ken', 'dan', 'cammy', 'karin', 'dhalsim']) {
    fixes.set(id, solveSfa(id));
  }

  const all = [
    ...KOFA_ROSTER.map((rec) => ({ rec, collection: 'kofa' })),
    ...MUGEN_ROSTER.map((rec) => ({ rec, collection: 'mugen' })),
  ];
  let done = 0;
  for (const { rec } of all) {
    const fallbackRows = fallbackCatalog.get(rec.id) || new Set();
    const entry = solveKofaMugen(rec, fallbackRows);
    if (entry) fixes.set(rec.id, entry);
    done += 1;
    if (done % 200 === 0) {
      console.log(`Pose fixes: ${done}/${all.length} fighters scanned (${((Date.now() - startedAt) / 1000).toFixed(1)}s)`);
    }
  }

  const ids = [...fixes.keys()].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const lines = [
    '// Generated pose artwork fixes: each selected row/frame range comes from that',
    '// fighter\'s own sheet so KO, win and taunt source frames stay distinct from each',
    '// other and from the stance row. The note records every fallback/alternate choice.',
    'export const POSE_FIXES = {',
  ];
  for (const id of ids) lines.push(`${formatEntry(id, fixes.get(id))},`);
  lines.push('};');
  fs.writeFileSync(OUT_FILE, `${lines.join('\n')}\n`);
  const poseNotes = ids.filter((id) => fixes.get(id).note).length;
  console.log(`Pose fixes: wrote ${ids.length} entries (${poseNotes} with notes) to js/pose-fixes.js in ${((Date.now() - startedAt) / 1000).toFixed(1)}s`);
}

main();
