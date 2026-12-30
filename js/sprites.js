// Loads a sprite sheet, knocks out its flat background colour, and turns
// row/frame ranges into animation data with a shared foot pivot per animation.

const sheets = new Map();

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

// Flat colour backgrounds survive the export, so key them out with a soft edge.
function keyOut(img, bg) {
  const canvas = document.createElement('canvas');
  canvas.width = img.naturalWidth;
  canvas.height = img.naturalHeight;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const d = pixels.data;
  const bgs = Array.isArray(bg[0]) ? bg : [bg];
  for (let i = 0; i < d.length; i += 4) {
    let dist = Infinity;
    for (const [br, bg_, bb] of bgs) {
      dist = Math.min(dist, Math.abs(d[i] - br) + Math.abs(d[i + 1] - bg_) + Math.abs(d[i + 2] - bb));
    }
    if (dist <= 22) {
      d[i + 3] = 0;
    } else if (dist < 58) {
      d[i + 3] = Math.round(d[i + 3] * ((dist - 22) / 36));
    }
  }
  ctx.putImageData(pixels, 0, 0);
  return canvas;
}

export function buildAnimations(meta, animMap) {
  const anims = {};
  for (const [name, spec] of Object.entries(animMap)) {
    const row = meta.rows[spec.row];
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
    };
  }
  return anims;
}

export async function loadFighterSprites(fighter) {
  if (sheets.has(fighter.id)) return sheets.get(fighter.id);
  const [img, meta] = await Promise.all([
    loadImage(fighter.sheet),
    loadJSON(fighter.meta),
  ]);
  let canvas;
  if (meta.alpha) {
    // KOFA atlases are already RGBA with transparent backgrounds. Do not key
    // out a colour there: it would erase parts of the sprite palette.
    canvas = document.createElement('canvas');
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    canvas.getContext('2d').drawImage(img, 0, 0);
  } else {
    canvas = keyOut(img, meta.bg2 ? [meta.bg, meta.bg2] : meta.bg);
  }
  const result = { canvas, anims: buildAnimations(meta, fighter.anims) };
  sheets.set(fighter.id, result);
  return result;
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
