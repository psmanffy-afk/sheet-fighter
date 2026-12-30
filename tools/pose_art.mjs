// Shared pose-artwork helpers: PNG decode, alpha keying, frame normalization,
// near/exact artwork relations, geometry rules and alias schema helpers used
// by the verifier, alias generator and pose-fix generator. Keeping one
// implementation prevents metric and rule drift.

import fs from 'node:fs';
import zlib from 'node:zlib';
import path from 'node:path';
import { createHash } from 'node:crypto';

const POSE_RULES = JSON.parse(fs.readFileSync(new URL('./pose_rules.json', import.meta.url), 'utf8'));
export const POSE_SHOW = POSE_RULES.show;
export const POSE_EXTRA_CONTRACT = POSE_RULES.extra_poses;
export const POSE_NAMES = ['ko', 'win', 'taunt'];
export const POSE_VEC_SIZE = 32;
export const POSE_VEC_LEN = POSE_VEC_SIZE * POSE_VEC_SIZE * 4;
export const POSE_NEAR_THRESHOLD = 8;
export const POSE_NEAR_LIMIT = POSE_NEAR_THRESHOLD * POSE_VEC_LEN;
export const POSE_BG = [18, 22, 28];
// A knockdown silhouette is low and wide compared with the fighter's idle
// stance. The upright check catches near-upright / near-full-height KO finals
// that need either a fallen replacement from the same KO row or an explicit
// no-fallen-row note. Generator and verifier share these boundaries.
export const POSE_FALLEN_MAX_RATIO = 0.70;
export const POSE_FALLEN_MIN_ASPECT = 1.20;
export const POSE_UPRIGHT_MAX_ASPECT = 1.20;
export const POSE_UPRIGHT_MIN_RATIO = 0.70;
export const POSE_UPRIGHT_FULL_HEIGHT_RATIO = 0.95;
export const POSE_NO_FALLEN_RE = /pack has no fallen\/prone row/i;
export const POSE_KEEP_KO_RE = /keeping pack KO action/i;
export const SFA_BASE_ROWS = {
  ken: { ko: 9, win: 10, taunt: 11 },
  dan: { ko: 9, win: 10, taunt: 11 },
  cammy: { ko: 10, win: 11, taunt: 12 },
  karin: { ko: 10, win: 11, taunt: 12 },
  dhalsim: { ko: 11, win: 12, taunt: 12 },
};
// Full source-row map for the five hand-mapped SFA3 sheets. The verifier uses
// this to prove that a pose was not silently moved to a different source row.
export const SFA_POSE_ROWS = {
  ken: { idle: 0, walk: 1, back: 12, jump: 2, lp: 3, hp: 4, kick: 5, special: 6, block: 7, hurt: 8, ko: 9, win: 10, taunt: 11 },
  dan: { idle: 0, walk: 1, back: 12, jump: 2, lp: 3, hp: 4, kick: 5, special: 6, block: 7, hurt: 8, ko: 9, win: 10, taunt: 11 },
  cammy: { idle: 0, walk: 1, back: 2, jump: 3, lp: 4, hp: 5, kick: 6, special: 7, block: 8, hurt: 9, ko: 10, win: 11, taunt: 12 },
  karin: { idle: 0, walk: 1, back: 2, jump: 3, lp: 4, hp: 5, kick: 6, special: 7, block: 8, hurt: 9, ko: 10, win: 11, taunt: 12 },
  dhalsim: { idle: 0, walk: 1, back: 2, jump: 3, lp: 4, hp: 5, kick: 6, special: 7, block: 9, hurt: 10, ko: 11, win: 12, taunt: 12 },
};
// Pose-specific silhouette geometry rules, derived from the real sheet data.
// KO has its own fallen/upright rule above. These bounds assert that the
// remaining pose classes keep a plausible rendered scale and orientation;
// genuine low/wide source animations are recorded as explicit exceptions in
// assets/pose-aliases.json instead of weakening the rule.
export const POSE_GEOMETRY_RULES = {
  walk: { minRatio: 0.55, maxAspect: 3.0 },
  back: { minRatio: 0.55, maxAspect: 3.0 },
  jump: { minRatio: 0.45, maxAspect: 2.5 },
  block: { minRatio: 0.45, maxAspect: 2.0 },
  hurt: { minRatio: 0.55, maxAspect: 2.1 },
  lp: { minRatio: 0.15, maxAspect: 6.0 },
  hp: { minRatio: 0.15, maxAspect: 6.0 },
  kick: { minRatio: 0.15, maxAspect: 6.0 },
  special: { minRatio: 0.15, maxAspect: 6.0 },
  win: { minRatio: 0.10, maxAspect: 6.0 },
  taunt: { minRatio: 0.10, maxAspect: 6.0 },
};
export const POSE_MIN_FRAME_SIDE = 2;

// Shared pose-alias schema and mapping rules used by both the alias generator
// and the roster validator. Keep these lists and helpers in one place so the
// two tools cannot drift.
export const POSE_ALIAS_VERSION = POSE_RULES.alias_version;
export const POSE_SOURCE_ALIAS_KINDS = POSE_RULES.source_alias_kinds;
export const POSE_FRAME_SHARING_KINDS = POSE_RULES.frame_sharing_kinds;
export const POSE_ALIAS_KINDS = [...POSE_SOURCE_ALIAS_KINDS, ...POSE_FRAME_SHARING_KINDS];

export function emptyPoseAliasKindCounts() {
  return Object.fromEntries(POSE_ALIAS_KINDS.map((kind) => [kind, 0]));
}

export function posePairOrder(a, b) {
  return POSE_SHOW.indexOf(a) <= POSE_SHOW.indexOf(b) ? [a, b] : [b, a];
}

export function posePairKey(a, b) {
  const [x, y] = posePairOrder(a, b);
  return `${x}|${y}`;
}

export function poseAliasKey(alias) {
  const [a, b] = posePairOrder(alias.poses[0], alias.poses[1]);
  return `${alias.kind}:${a}|${b}:${alias.originalPose || ''}`;
}

export function poseBaseRow(char, pose) {
  const map = SFA_POSE_ROWS[char.id];
  return map ? map[pose] : POSE_SHOW.indexOf(pose);
}

export function poseCatalogAction(rec, pose) {
  const value = rec?.actions?.[pose];
  return typeof value === 'number' ? value : null;
}

export function poseIsFallbackAction(rec, pose) {
  return typeof rec?.actions?.[pose] === 'string';
}

export function poseAllNear(frames, blockers) {
  if (!frames.length || !blockers.length) return false;
  return frames.every((f) => f.vec && blockers.some((b) => b.vec && poseFrameNear(f, b)));
}

export function decodePNG(file) {
  const buf = fs.readFileSync(file);
  if (buf.length < 33 || buf.readUInt32BE(0) !== 0x89504e47 || buf.readUInt32BE(4) !== 0x0d0a1a0a) {
    throw new Error(`not a PNG: ${file}`);
  }
  let off = 8;
  let width = 0; let height = 0; let bitDepth = 0; let colorType = 0; let interlace = 0;
  const idats = [];
  while (off + 8 <= buf.length) {
    const len = buf.readUInt32BE(off);
    const type = buf.toString('ascii', off + 4, off + 8);
    const data = buf.subarray(off + 8, off + 8 + len);
    if (type === 'IHDR') {
      width = data.readUInt32BE(0); height = data.readUInt32BE(4);
      bitDepth = data[8]; colorType = data[9]; interlace = data[12];
    } else if (type === 'IDAT') idats.push(data);
    else if (type === 'IEND') break;
    off += 12 + len;
  }
  if (bitDepth !== 8 || interlace !== 0 || (colorType !== 2 && colorType !== 6)) {
    throw new Error(`unsupported PNG format in ${file} (depth=${bitDepth}, color=${colorType}, interlace=${interlace})`);
  }
  const bpp = colorType === 6 ? 4 : 3;
  const stride = width * bpp;
  const raw = zlib.inflateSync(Buffer.concat(idats));
  if (raw.length !== (stride + 1) * height) {
    throw new Error(`bad PNG payload in ${file}: ${raw.length} != ${(stride + 1) * height}`);
  }
  for (let y = 0; y < height; y += 1) {
    const ro = y * (stride + 1);
    const ft = raw[ro];
    const row = ro + 1;
    if (ft === 0) continue;
    const prev = row - (stride + 1);
    for (let x = 0; x < stride; x += 1) {
      const a = x >= bpp ? raw[row + x - bpp] : 0;
      const b = y > 0 ? raw[prev + x] : 0;
      const c = y > 0 && x >= bpp ? raw[prev + x - bpp] : 0;
      let v = raw[row + x];
      if (ft === 1) v += a;
      else if (ft === 2) v += b;
      else if (ft === 3) v += (a + b) >> 1;
      else if (ft === 4) {
        const p = a + b - c;
        const pa = Math.abs(p - a); const pb = Math.abs(p - b); const pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : (pb <= pc ? b : c);
      } else throw new Error(`bad PNG filter ${ft} in ${file}`);
      raw[row + x] = v & 255;
    }
  }
  return { width, height, bpp, stride, raw };
}

export function extractPoseFrame(png, meta, f) {
  if (f.x < 0 || f.y < 0 || f.x + f.w > png.width || f.y + f.h > png.height) {
    throw new Error(`frame ${f.x},${f.y} ${f.w}x${f.h} outside ${png.width}x${png.height}`);
  }
  const out = new Uint8Array(f.w * f.h * 4);
  const keyed = !meta.alpha;
  const bgs = meta.bg2 ? [meta.bg, meta.bg2] : [meta.bg];
  for (let yy = 0; yy < f.h; yy += 1) {
    const srcRowOff = (f.y + yy) * (png.stride + 1) + 1 + f.x * png.bpp;
    const dstRowOff = yy * f.w * 4;
    for (let xx = 0; xx < f.w; xx += 1) {
      const si = srcRowOff + xx * png.bpp;
      const di = dstRowOff + xx * 4;
      const r = png.raw[si]; const g = png.raw[si + 1]; const b = png.raw[si + 2];
      let a = png.bpp === 4 ? png.raw[si + 3] : 255;
      if (keyed) {
        let dist = Infinity;
        for (const bg of bgs) {
          dist = Math.min(dist, Math.abs(r - bg[0]) + Math.abs(g - bg[1]) + Math.abs(b - bg[2]));
        }
        if (dist <= 22) a = 0;
        else if (dist < 58) a = Math.round((a * (dist - 22)) / 36);
      }
      out[di] = r; out[di + 1] = g; out[di + 2] = b; out[di + 3] = a;
    }
  }
  return out;
}

export function poseReferenceHeight(heights) {
  const valid = heights.filter((h) => Number.isFinite(h) && h > 0);
  if (!valid.length) return 1;
  const max = Math.max(...valid);
  const floor = Math.max(4, max * 0.25);
  const strong = valid.filter((h) => h >= floor).sort((a, b) => a - b);
  const list = strong.length ? strong : valid.sort((a, b) => a - b);
  const mid = list.length >> 1;
  return list.length % 2 ? list[mid] : (list[mid - 1] + list[mid]) / 2;
}

export function poseGeometry(box, idleHeight) {
  if (!box || !idleHeight || !box.h) return null;
  return { ratio: box.h / idleHeight, aspect: box.w / box.h, w: box.w, h: box.h };
}

export function poseIsFallenKnockdown(geom) {
  return Boolean(geom) && geom.ratio <= POSE_FALLEN_MAX_RATIO && geom.aspect >= POSE_FALLEN_MIN_ASPECT;
}

export function poseIsUprightKO(geom) {
  return Boolean(geom) && ((geom.aspect < POSE_UPRIGHT_MAX_ASPECT && geom.ratio >= POSE_UPRIGHT_MIN_RATIO) || geom.ratio >= POSE_UPRIGHT_FULL_HEIGHT_RATIO);
}

export function poseMedianGeometry(frames, idleHeight) {
  const boxes = frames.map((f) => f.box).filter(Boolean);
  if (!boxes.length || !idleHeight) return null;
  const ratios = boxes.map((b) => b.h / idleHeight).sort((a, b) => a - b);
  const aspects = boxes.map((b) => b.aspect).sort((a, b) => a - b);
  const median = (list) => {
    const mid = list.length >> 1;
    return list.length % 2 ? list[mid] : (list[mid - 1] + list[mid]) / 2;
  };
  return { ratio: median(ratios), aspect: median(aspects), n: boxes.length };
}

export function poseGeometryRuleFailure(pose, geom) {
  const rule = POSE_GEOMETRY_RULES[pose];
  if (!rule || !geom) return null;
  if (geom.ratio < rule.minRatio) {
    return `median height ratio ${geom.ratio.toFixed(2)} < ${rule.minRatio}`;
  }
  if (geom.aspect > rule.maxAspect) {
    return `median aspect ${geom.aspect.toFixed(2)} > ${rule.maxAspect}`;
  }
  return null;
}

export function poseFrameNear(a, b) {
  return Boolean(a && b && a.vec && b.vec)
    && poseMaeSumLimited(a.vec, b.vec, POSE_NEAR_LIMIT) < POSE_NEAR_LIMIT;
}

export function poseFrameSetRelation(aFrames, bFrames) {
  const A = (aFrames || []).filter((f) => f && f.vec);
  const B = (bFrames || []).filter((f) => f && f.vec);
  const aNear = new Array(A.length).fill(false);
  const bNear = new Array(B.length).fill(false);
  let pairs = 0;
  for (let ai = 0; ai < A.length; ai += 1) {
    for (let bi = 0; bi < B.length; bi += 1) {
      if (poseFrameNear(A[ai], B[bi])) {
        pairs += 1;
        aNear[ai] = true;
        bNear[bi] = true;
      }
    }
  }
  const allANear = A.length > 0 && aNear.every(Boolean);
  const allBNear = B.length > 0 && bNear.every(Boolean);
  const sameOrder = A.length === B.length && A.length > 0
    && A.every((fa, k) => poseFrameNear(fa, B[k]));
  const reverseOrder = A.length === B.length && A.length > 0
    && A.every((fa, k) => poseFrameNear(fa, B[B.length - 1 - k]));
  return {
    nA: A.length,
    nB: B.length,
    pairs,
    anyNear: pairs > 0,
    allANear,
    allBNear,
    clone: allANear && allBNear,
    sameOrder,
    reverseOrder,
  };
}

// Exact rendered-frame identity: hash the visible pixels after trimming the
// transparent border. Different atlas padding therefore still counts as the
// same shared frame, while approximate (near-threshold) lookalikes do not.
export function poseFrameExactKey(rgba, w, h) {
  const box = poseFrameBox(rgba, w, h);
  if (!box) return null;
  const hash = createHash('sha256');
  hash.update(`${box.w}x${box.h}:`);
  const rowBuf = new Uint8Array(box.w * 4);
  for (let y = box.y; y < box.y + box.h; y += 1) {
    const start = (y * w + box.x) * 4;
    for (let i = 0; i < rowBuf.length; i += 4) {
      const a = rgba[start + i + 3];
      if (a === 0) {
        rowBuf[i] = 0; rowBuf[i + 1] = 0; rowBuf[i + 2] = 0; rowBuf[i + 3] = 0;
      } else {
        rowBuf[i] = rgba[start + i]; rowBuf[i + 1] = rgba[start + i + 1];
        rowBuf[i + 2] = rgba[start + i + 2]; rowBuf[i + 3] = a;
      }
    }
    hash.update(rowBuf);
  }
  return hash.digest('hex');
}

export function poseFrameExactSetRelation(aFrames, bFrames) {
  const A = (aFrames || []).filter((f) => f && f.contentKey);
  const B = (bFrames || []).filter((f) => f && f.contentKey);
  const aKeys = new Set(A.map((f) => f.contentKey));
  const bKeys = new Set(B.map((f) => f.contentKey));
  const allAInB = A.length > 0 && A.every((f) => bKeys.has(f.contentKey));
  const allBInA = B.length > 0 && B.every((f) => aKeys.has(f.contentKey));
  const sameOrder = A.length === B.length && A.length > 0
    && A.every((f, k) => f.contentKey === B[k].contentKey);
  const reverseOrder = A.length === B.length && A.length > 0
    && A.every((f, k) => f.contentKey === B[B.length - 1 - k].contentKey);
  return {
    nA: A.length,
    nB: B.length,
    allAInB,
    allBInA,
    clone: allAInB && allBInA,
    sameOrder,
    reverseOrder,
  };
}

export function poseExactRelationName(rel) {
  if (rel.sameOrder) return 'same';
  if (rel.reverseOrder) return 'reverse';
  return 'unordered';
}

export function poseFrameBox(rgba, w, h) {
  let minX = w; let minY = h; let maxX = -1; let maxY = -1;
  for (let y = 0; y < h; y += 1) {
    const row = y * w * 4;
    for (let x = 0; x < w; x += 1) {
      if (rgba[row + x * 4 + 3] > 16) {
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
      }
    }
  }
  if (maxX < 0) return null;
  const tw = maxX - minX + 1;
  const th = maxY - minY + 1;
  return { x: minX, y: minY, w: tw, h: th, aspect: tw / th };
}

export function normalizePoseFrame(rgba, w, h) {
  return normalizePoseFrameParts(rgba, w, h).vec;
}

export function normalizePoseFrameParts(rgba, w, h) {
  const box = poseFrameBox(rgba, w, h);
  if (!box) return { box: null, vec: null };
  const { x: minX, y: minY, w: tw, h: th } = box;
  const sc = Math.min(POSE_VEC_SIZE / tw, POSE_VEC_SIZE / th);
  const nw = Math.max(1, Math.round(tw * sc));
  const nh = Math.max(1, Math.round(th * sc));
  const ox = (POSE_VEC_SIZE - nw) >> 1;
  const oy = (POSE_VEC_SIZE - nh) >> 1;
  const vec = new Float32Array(POSE_VEC_LEN);
  for (let ty = 0; ty < nh; ty += 1) {
    const sy0 = (ty * th) / nh;
    const sy1 = ((ty + 1) * th) / nh;
    const yStart = Math.floor(sy0);
    const yEnd = Math.ceil(sy1);
    for (let tx = 0; tx < nw; tx += 1) {
      const sx0 = (tx * tw) / nw;
      const sx1 = ((tx + 1) * tw) / nw;
      const xStart = Math.floor(sx0);
      const xEnd = Math.ceil(sx1);
      let wsum = 0; let rsum = 0; let gsum = 0; let bsum = 0; let asum = 0;
      for (let sy = yStart; sy < yEnd; sy += 1) {
        const wy = Math.min(sy + 1, sy1) - Math.max(sy, sy0);
        if (wy <= 0) continue;
        const py = minY + sy;
        for (let sx = xStart; sx < xEnd; sx += 1) {
          const wx = Math.min(sx + 1, sx1) - Math.max(sx, sx0);
          if (wx <= 0) continue;
          const wgt = wx * wy;
          const idx = (py * w + minX + sx) * 4;
          const a = rgba[idx + 3] / 255;
          rsum += rgba[idx] * a * wgt;
          gsum += rgba[idx + 1] * a * wgt;
          bsum += rgba[idx + 2] * a * wgt;
          asum += a * wgt;
          wsum += wgt;
        }
      }
      const alpha = asum / wsum;
      const inv = 1 - alpha;
      const base = ((oy + ty) * POSE_VEC_SIZE + (ox + tx)) * 4;
      vec[base] = rsum / wsum + POSE_BG[0] * inv;
      vec[base + 1] = gsum / wsum + POSE_BG[1] * inv;
      vec[base + 2] = bsum / wsum + POSE_BG[2] * inv;
      vec[base + 3] = alpha * 255;
    }
  }
  return { box, vec };
}

export function poseMaeSumLimited(a, b, limit) {
  let sum = 0;
  for (let i = 0; i < POSE_VEC_LEN; i += 1) {
    const d = a[i] - b[i];
    sum += d < 0 ? -d : d;
    if (sum >= limit) return limit;
  }
  return sum;
}

export function loadPoseFallbackCatalog(root) {
  const map = new Map();
  for (const file of ['assets/kofa/index.json', 'assets/mugen/index.json']) {
    const catalog = JSON.parse(fs.readFileSync(path.join(root, file), 'utf8'));
    for (const entry of catalog.characters || []) {
      const rows = new Set();
      for (const [action, value] of Object.entries(entry.actions || {})) {
        if (typeof value === 'string' && value.toLowerCase().includes('fallback')) {
          const row = POSE_SHOW.indexOf(action);
          if (row >= 0) rows.add(row);
        }
      }
      map.set(entry.id, rows);
    }
  }
  return map;
}
