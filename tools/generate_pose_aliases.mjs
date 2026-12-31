// Generates assets/pose-aliases.json from the roster sheets and source data.
// Genuine source aliases are backed by source evidence: a fallback action, a
// duplicated source row, equal catalog actions, or an exact full-row artwork
// clone. Shared-frame exemptions require exact rendered-frame containment
// (pixel-for-pixel visible artwork) without claiming row reuse: a non-idle
// pose whose frames are all idle frames, or all inside another non-idle pose.
// Approximate lookalike frames are not shared frames. Geometry exceptions are
// explicit and must match a real rule failure. Run with:
//   node tools/generate_pose_aliases.mjs

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROSTER, PURE_PROJECTILE_IDS } from '../js/data.js';
import { EFFECT_ONLY_POSES, SPECIAL_ROW_OVERRIDES, PURE_PROJECTILE_NOTE } from './pose_overrides.mjs';
import {
  POSE_ALIAS_VERSION,
  POSE_SHOW,
  SFA_POSE_ROWS,
  POSE_MIN_FRAME_SIDE,
  decodePNG,
  extractPoseFrame,
  normalizePoseFrameParts,
  poseReferenceHeight,
  poseMedianGeometry,
  poseGeometryRuleFailure,
  posePairOrder,
  poseBaseRow,
  poseCatalogAction,
  poseIsFallbackAction,
  poseAllNear,
  poseAliasKey,
  poseFrameExactKey,
  poseFrameExactSetRelation,
  poseExactRelationName,
} from './pose_art.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const OUT_FILE = path.join(ROOT, 'assets/pose-aliases.json');
const POSE_ORDER = POSE_SHOW;

// Genuine low/wide source animations that fall outside the generic silhouette
// bounds. Each exception is checked against the real rule failure and source
// action; it is not a blanket exemption.
const GEOMETRY_EXCEPTIONS = {
  'kofa-ella': {
    walk: {
      reason: 'source action 20 is a low rolling walk; AIR frames 20,2-20,9 use low Clsn2 boxes',
      sourceAction: 20,
    },
  },
};

const catalog = new Map();
for (const file of ['assets/kofa/index.json', 'assets/mugen/index.json']) {
  const doc = JSON.parse(fs.readFileSync(path.join(ROOT, file), 'utf8'));
  for (const rec of doc.characters) catalog.set(rec.id, rec);
}

function sourceAction(char, pose) {
  return poseCatalogAction(catalog.get(char.id), pose);
}

function isFallbackAction(char, pose) {
  return poseIsFallbackAction(catalog.get(char.id), pose);
}

function makeReader(char) {
  const meta = JSON.parse(fs.readFileSync(path.join(ROOT, char.meta), 'utf8'));
  const png = decodePNG(path.join(ROOT, char.sheet));
  const cache = new Map();
  function row(rowIndex, from, to) {
    const start = from ?? 0;
    const end = Math.min(to ?? meta.rows[rowIndex].frames.length - 1, meta.rows[rowIndex].frames.length - 1);
    const key = `${rowIndex}:${start}:${end}`;
    if (cache.has(key)) return cache.get(key);
    const list = [];
    for (let fi = start; fi <= end; fi += 1) {
      const f = meta.rows[rowIndex].frames[fi];
      const rgba = extractPoseFrame(png, meta, f);
      const { box, vec } = normalizePoseFrameParts(rgba, f.w, f.h);
      const contentKey = poseFrameExactKey(rgba, f.w, f.h);
      list.push({ row: rowIndex, index: fi, frame: f, box, vec, contentKey });
    }
    cache.set(key, list);
    return list;
  }
  return { meta, row };
}

function main() {
  const aliases = {};
  const effective = {};
  const geometryExceptions = {};
  const stats = { rowReuse: 0, sourceAction: 0, sourceArt: 0, idleFrameSharing: 0, frameSharing: 0, fightersWithAliases: 0 };
  const sorted = ROSTER.slice().sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  for (const char of sorted) {
    const reader = makeReader(char);
    const meta = reader.meta;
    const frames = {};
    const eff = {};
    for (const pose of POSE_ORDER) {
      const spec = char.anims[pose];
      const row = spec.row;
      const rowLen = meta.rows[row]?.frames.length ?? 0;
      const from = spec.from ?? 0;
      const to = Math.min(spec.to ?? rowLen - 1, rowLen - 1);
      eff[pose] = [row, from, to];
      frames[pose] = reader.row(row, from, to);
      if (!frames[pose].length) throw new Error(`${char.id}: ${pose} has no frames`);
      for (const f of frames[pose]) {
        if (!f.box || f.box.w < POSE_MIN_FRAME_SIDE || f.box.h < POSE_MIN_FRAME_SIDE) {
          throw new Error(`${char.id}: ${pose} row ${row} frame ${f.index} renders a degenerate ${f.box?.w ?? 0}x${f.box?.h ?? 0} frame`);
        }
      }
    }
    // Pure-projectile packs: the sheet special row is a moving attack, not a
    // character pose. Their special pose uses the hp casting row (same row the
    // game casts with); the runtime anims.special row stays the projectile.
    const pureProjectile = PURE_PROJECTILE_IDS.includes(char.id);
    const specialRowOverride = SPECIAL_ROW_OVERRIDES[char.id]?.special;
    if (pureProjectile) {
      eff.special = [...eff.hp];
      frames.special = reader.row(eff.special[0], eff.special[1], eff.special[2]);
    } else if (specialRowOverride) {
      const len = meta.rows[specialRowOverride.row].frames.length;
      const from = specialRowOverride.from ?? 0;
      const to = specialRowOverride.to ?? len - 1;
      eff.special = [specialRowOverride.row, from, to];
      frames.special = reader.row(eff.special[0], eff.special[1], eff.special[2]);
    }
    effective[char.id] = eff;

    const idleHeight = poseReferenceHeight(frames.idle.filter((f) => f.box).map((f) => f.box.h));
    const exceptionsForFighter = GEOMETRY_EXCEPTIONS[char.id] || {};
    for (const pose of POSE_ORDER) {
      if (pose === 'ko') continue; // KO has its own fallen/upright geometry check.
      const geom = poseMedianGeometry(frames[pose], idleHeight);
      const failure = poseGeometryRuleFailure(pose, geom);
      const exception = exceptionsForFighter[pose];
      if (failure && !exception) {
        throw new Error(`${char.id}: ${pose} geometry failed (${failure}) without a recorded exception`);
      }
      if (!failure && exception) {
        throw new Error(`${char.id}: ${pose} has a stale geometry exception but passes (${geom.ratio.toFixed(2)}/${geom.aspect.toFixed(2)})`);
      }
      if (exception) {
        const action = sourceAction(char, pose);
        if (exception.sourceAction != null && exception.sourceAction !== action) {
          throw new Error(`${char.id}: ${pose} geometry exception sourceAction ${exception.sourceAction} != catalog ${action}`);
        }
        if (!exception.reason || exception.reason.length < 20) {
          throw new Error(`${char.id}: ${pose} geometry exception needs a reason`);
        }
        geometryExceptions[char.id] = geometryExceptions[char.id] || {};
        geometryExceptions[char.id][pose] = {
          reason: exception.reason,
          sourceAction: action,
          failure,
        };
      }
    }

    const list = [];
    const seen = new Set();
    const addAlias = (alias) => {
      const key = poseAliasKey(alias);
      if (seen.has(key)) throw new Error(`${char.id}: duplicate alias ${key}`);
      seen.add(key);
      list.push(alias);
    };

    // Row reuse: any KO/win/taunt pose moved off its base row must name the
    // source pose whose base row it now uses, and prove why the original row
    // was unusable.
    for (const pose of ['special', 'ko', 'win', 'taunt']) {
      const row = eff[pose][0];
      const base = poseBaseRow(char, pose);
      if (row === base) continue;
      const sourcePose = POSE_ORDER.find((p) => poseBaseRow(char, p) === row);
      if (!sourcePose) {
        throw new Error(`${char.id}: ${pose} uses row ${row} which is not any pose base row`);
      }
      const originalRow = base;
      const originalAction = sourceAction(char, pose);
      const sourceActionValue = sourceAction(char, sourcePose);
      const overrideReason = EFFECT_ONLY_POSES[char.id]?.[pose]
        ?? (pose === 'special'
          ? (pureProjectile ? PURE_PROJECTILE_NOTE : SPECIAL_ROW_OVERRIDES[char.id]?.special?.reason)
          : null);
      let evidence = null;
      if (overrideReason) {
        evidence = overrideReason;
      } else if (isFallbackAction(char, pose)) {
        evidence = `original ${pose} row ${originalRow} is fallback`;
      } else if (SFA_POSE_ROWS[char.id]) {
        if (char.id === 'dhalsim' && pose === 'taunt' && originalRow === poseBaseRow(char, 'win')) {
          evidence = `raw sheet has no separate taunt row; row ${originalRow} is win row`;
        }
      } else {
        const originalFrames = reader.row(originalRow, 0, meta.rows[originalRow].frames.length - 1);
        const blockers = [];
        if (pose === 'ko') blockers.push(...frames.idle);
        else if (pose === 'win') blockers.push(...frames.idle, ...frames.ko);
        else blockers.push(...frames.idle, ...frames.ko, ...frames.win);
        if (poseAllNear(originalFrames, blockers)) {
          evidence = pose === 'ko'
            ? `original KO row ${originalRow} duplicates idle artwork`
            : pose === 'win'
              ? `original win row ${originalRow} duplicates idle/KO artwork`
              : `original taunt row ${originalRow} duplicates idle/KO/win artwork`;
        }
      }
      if (!evidence) {
        throw new Error(`${char.id}: ${pose} row ${row} reuses ${sourcePose} row without source evidence`);
      }
      const [a, b] = posePairOrder(pose, sourcePose);
      addAlias({
        poses: [a, b],
        kind: 'row-reuse',
        rows: [eff[a][0], eff[b][0]],
        sourcePose,
        sourceRow: row,
        sourceAction: sourceActionValue,
        originalPose: pose,
        originalRow,
        originalAction,
        evidence: `${evidence}; using ${sourcePose} row ${row}`,
      });
      stats.rowReuse += 1;
    }

    // Pairwise source and artwork relations.
    for (let i = 0; i < POSE_ORDER.length; i += 1) {
      for (let j = i + 1; j < POSE_ORDER.length; j += 1) {
        const a = POSE_ORDER[i];
        const b = POSE_ORDER[j];
        const rowA = eff[a][0];
        const rowB = eff[b][0];
        const actA = sourceAction(char, a);
        const actB = sourceAction(char, b);
        const fallbackA = isFallbackAction(char, a);
        const fallbackB = isFallbackAction(char, b);
        const exact = poseFrameExactSetRelation(frames[a], frames[b]);
        if (rowA !== rowB && !fallbackA && !fallbackB && actA != null && actB != null && actA === actB) {
          addAlias({
            poses: [a, b],
            kind: 'source-action',
            rows: [rowA, rowB],
            actions: [actA, actB],
            evidence: `catalog maps both poses to action ${actA}`,
          });
          stats.sourceAction += 1;
          continue;
        }
        if (rowA === rowB) continue; // covered by row-reuse alias
        if (exact.clone) {
          const relationName = poseExactRelationName(exact);
          const alias = {
            poses: [a, b],
            kind: 'source-art',
            rows: [rowA, rowB],
            actions: [actA, actB],
            relation: relationName,
            frames: [exact.nA, exact.nB],
            evidence: actA != null && actB != null
              ? `source actions ${actA} and ${actB} render the exact same frame set (${relationName})`
              : `rows ${rowA} and ${rowB} render the exact same frame set (${relationName})`,
          };
          const reversePose = [a, b].find((p) => char.anims[p].reverse === true);
          if (reversePose) {
            alias.playback = 'reverse';
            alias.playbackPose = reversePose;
            alias.evidence += `; ${reversePose} anim plays reversed`;
          }
          addAlias(alias);
          stats.sourceArt += 1;
          continue;
        }
        if (a === 'idle' && exact.allBInA) {
          addAlias({
            poses: [a, b],
            kind: 'idle-frame-sharing',
            rows: [rowA, rowB],
            actions: [actA, actB],
            frames: [exact.nA, exact.nB],
            evidence: `all frames of ${b} are exact idle frames (pixel-identical shared frames, not row reuse)`,
          });
          stats.idleFrameSharing += 1;
        } else if (a !== 'idle' && b !== 'idle') {
          if (exact.allAInB) {
            addAlias({
              poses: [a, b],
              kind: 'frame-sharing',
              subsetPose: a,
              supersetPose: b,
              rows: [rowA, rowB],
              actions: [actA, actB],
              frames: [exact.nA, exact.nB],
              evidence: `all frames of ${a} are exact frames of ${b} (pixel-identical shared frames, not row reuse)`,
            });
            stats.frameSharing += 1;
          } else if (exact.allBInA) {
            addAlias({
              poses: [a, b],
              kind: 'frame-sharing',
              subsetPose: b,
              supersetPose: a,
              rows: [rowA, rowB],
              actions: [actA, actB],
              frames: [exact.nA, exact.nB],
              evidence: `all frames of ${b} are exact frames of ${a} (pixel-identical shared frames, not row reuse)`,
            });
            stats.frameSharing += 1;
          }
        }
      }
    }

    if (list.length) {
      list.sort((x, y) => {
        const px = x.poses.join('|');
        const py = y.poses.join('|');
        if (px !== py) return px < py ? -1 : 1;
        if (x.kind !== y.kind) return x.kind < y.kind ? -1 : 1;
        return (x.originalPose || '').localeCompare(y.originalPose || '');
      });
      aliases[char.id] = list;
      stats.fightersWithAliases += 1;
    }
  }

  const out = {
    version: POSE_ALIAS_VERSION,
    aliases,
    geometry_exceptions: geometryExceptions,
    effective,
  };
  fs.writeFileSync(OUT_FILE, `${JSON.stringify(out, null, 1)}\n`);
  console.log(`Pose aliases: ${stats.fightersWithAliases} fighters with aliases; source aliases: row-reuse ${stats.rowReuse}, source-action ${stats.sourceAction}, source-art ${stats.sourceArt}; frame-sharing: idle ${stats.idleFrameSharing}, pose ${stats.frameSharing}; geometry exceptions ${Object.values(geometryExceptions).reduce((n, m) => n + Object.keys(m).length, 0)}; wrote ${path.relative(ROOT, OUT_FILE)}`);
}

main();
