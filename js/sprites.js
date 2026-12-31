// Loads a sprite sheet, knocks out its flat background colour, and turns
// row/frame ranges into animation data with a shared foot pivot per animation.
//
// Performance notes:
// - The colour-key scratch canvas needs willReadFrequently=true for getImageData,
//   but that keeps it CPU-backed. The keyed result is copied into a plain canvas
//   so every fight-frame drawImage is a GPU blit instead of a software copy.
// - Fighters with real source moves (tools/extract_pack_moves.py) carry a second
//   `moveSheet` image; its rows live in `meta.moveRows` and each extra animation
//   keeps its own canvas reference so drawing does not depend on the base sheet.

const sheets = new Map();
const pending = new Map();

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Could not load ${src}`));
    img.src = src;
  });
}

async function loadJSON(src) {
  const res = await fetch(src);
  if (!res.ok) throw new Error(`Could not load ${src}`);
  return res.json();
}

function plainCanvas(source) {
  // Works for both <img> (naturalWidth) and existing canvases (width).
  const canvas = document.createElement('canvas');
  canvas.width = source.naturalWidth || source.width;
  canvas.height = source.naturalHeight || source.height;
  canvas.getContext('2d').drawImage(source, 0, 0);
  return canvas;
}

// Flat colour backgrounds survive the export, so key them out with a soft edge.
function keyOut(img, bg) {
  const width = img.naturalWidth;
  const height = img.naturalHeight;
  const scratch = document.createElement('canvas');
  scratch.width = width;
  scratch.height = height;
  const sctx = scratch.getContext('2d', { willReadFrequently: true });
  sctx.drawImage(img, 0, 0);
  const pixels = sctx.getImageData(0, 0, width, height);
  const d = pixels.data;
  const flat = Array.isArray(bg[0]) ? bg : [bg];
  const bgs = flat.map((entry) => [entry[0], entry[1], entry[2]]);
  for (let i = 0; i < d.length; i += 4) {
    if (d[i + 3] === 0) continue;
    let dist = Infinity;
    for (let k = 0; k < bgs.length; k += 1) {
      const b = bgs[k];
      const dr = d[i] - b[0];
      const dg = d[i + 1] - b[1];
      const db = d[i + 2] - b[2];
      const sum = (dr < 0 ? -dr : dr) + (dg < 0 ? -dg : dg) + (db < 0 ? -db : db);
      if (sum < dist) dist = sum;
    }
    if (dist <= 22) {
      d[i + 3] = 0;
    } else if (dist < 58) {
      d[i + 3] = Math.round(d[i + 3] * ((dist - 22) / 36));
    }
  }
  sctx.putImageData(pixels, 0, 0);
  // Copy into a plain canvas so the browser can keep the sheet on the GPU.
  return plainCanvas(scratch);
}

export function buildAnimations(meta, animMap, overrideCanvas = null) {
  const anims = {};
  for (const [name, spec] of Object.entries(animMap)) {
    const table = spec.extra ? meta.moveRows : meta.rows;
    const row = table && table[spec.row];
    if (!row) throw new Error(`Row ${spec.row} is missing for ${meta.sheet}`);
    const from = spec.from ?? 0;
    const to = Math.min(spec.to ?? row.frames.length - 1, row.frames.length - 1);
    const slice = row.frames.slice(from, to + 1);
    if (!slice.length) throw new Error(`${name} has no frames`);
    const ordered = spec.reverse ? [...slice].reverse() : slice;

    anims[name] = {
      fps: spec.fps ?? 12,
      loop: Boolean(spec.loop),
      hold: Boolean(spec.hold),
      holds: Array.isArray(spec.holds) ? [...spec.holds] : null,
      frames: ordered.map((f) => ({
        x: f.x,
        y: f.y,
        w: f.w,
        h: f.h,
        ox: f.ox ?? -f.w / 2,
        oy: f.oy ?? -f.h,
      })),
      tweak: { dx: spec.dx ?? 0, dy: spec.dy ?? 0 },
      canvas: overrideCanvas,
    };
  }
  return anims;
}

export async function loadFighterSprites(fighter) {
  if (sheets.has(fighter.id)) return sheets.get(fighter.id);
  if (pending.has(fighter.id)) return pending.get(fighter.id);
  const task = (async () => {
    const baseSpecs = {};
    const extraSpecs = {};
    for (const [name, spec] of Object.entries(fighter.anims)) {
      if (spec && spec.extra) extraSpecs[name] = spec;
      else baseSpecs[name] = spec;
    }
    const wantsExtra = Boolean(fighter.moveSheet) && Object.keys(extraSpecs).length > 0;
    const [img, meta, moveImg] = await Promise.all([
      loadImage(fighter.sheet),
      loadJSON(fighter.meta),
      wantsExtra ? loadImage(fighter.moveSheet) : Promise.resolve(null),
    ]);
    let canvas;
    if (meta.alpha) {
      // KOFA atlases and extra-move atlases are already RGBA with transparent
      // backgrounds. Do not key out a colour there: it would erase parts of
      // the sprite palette.
      canvas = plainCanvas(img);
    } else {
      canvas = keyOut(img, meta.bg2 ? [meta.bg, meta.bg2] : meta.bg);
    }
    const anims = buildAnimations(meta, baseSpecs, canvas);
    if (wantsExtra && meta.moveRows) {
      const moveCanvas = plainCanvas(moveImg);
      Object.assign(anims, buildAnimations(meta, extraSpecs, moveCanvas));
    }
    const result = { canvas, anims };
    sheets.set(fighter.id, result);
    return result;
  })();
  pending.set(fighter.id, task);
  try {
    return await task;
  } finally {
    pending.delete(fighter.id);
  }
}

export function drawFrame(ctx, sheet, frame, x, y, scale, facing, alpha = 1) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.imageSmoothingEnabled = scale < 1;
  ctx.translate(x, y);
  ctx.scale(scale * facing, scale);
  ctx.drawImage(sheet, frame.x, frame.y, frame.w, frame.h, frame.ox, frame.oy, frame.w, frame.h);
  ctx.restore();
}
