// Stages: the layered VANISH graveyard from the KOF TM Special Ver Final
// screenpack, plus the six Google Drive map GIFs from assets/dbz/maps.
import manifest from '../assets/dbz/manifest.json' with { type: 'json' };

const STAGE_W = 1600;
const VIEW_W = 640;
const VIEW_H = 360;

const VANISH_STAGE = {
  key: 'vanish',
  name: 'VANISH Graveyard',
  source: 'KOF TM Special Ver Final',
  file: null,
};

const MAP_STAGES = manifest.maps.map((map) => ({
  key: map.key,
  name: map.name,
  source: 'Google Drive map',
  file: map.file,
}));

export const STAGES = [VANISH_STAGE, ...MAP_STAGES];
const STAGE_BY_KEY = new Map(STAGES.map((stage) => [stage.key, stage]));

const STAGE_MANIFEST = 'assets/kof-tm/stage/vanish.json';
const STAGE_BASE = 'assets/kof-tm/stage/';
const mapImages = new Map();

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Could not load stage image ${src}`));
    img.src = src;
  });
}

function loadMapImage(src) {
  if (!mapImages.has(src)) mapImages.set(src, loadImage(src));
  return mapImages.get(src);
}

function seededRandom(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

export async function preloadStageMaps() {
  await Promise.all(MAP_STAGES.map((stage) => loadMapImage(stage.file)));
}

async function createVanishStage() {
  const meta = await (await fetch(STAGE_MANIFEST)).json();
  const loaded = await Promise.all(meta.images.map((file) => loadImage(STAGE_BASE + file)));
  const images = Object.fromEntries(meta.images.map((file, i) => [file, loaded[i]]));

  const rand = seededRandom(0x56414e49);
  const pick = (list) => list[Math.floor(rand() * list.length)];
  const feathers = Array.from({ length: 9 }, () => ({
    image: pick(meta.feathers),
    x: rand() * 800 - 80,
    y: rand() * 420,
    speed: 12 + rand() * 16,
    sway: 10 + rand() * 22,
    phase: rand() * Math.PI * 2,
    scale: 0.34 + rand() * 0.22,
    alpha: 0.16 + rand() * 0.16,
  }));
  const embers = Array.from({ length: 20 }, () => ({
    image: pick(meta.embers),
    x: rand() * 680 - 20,
    y: rand() * 380,
    speed: 5 + rand() * 11,
    phase: rand() * Math.PI * 2,
    scale: 0.45 + rand() * 0.75,
    alpha: 0.2 + rand() * 0.45,
  }));
  const motes = Array.from({ length: 9 }, () => ({
    image: pick(meta.motes),
    x: rand() * 680 - 20,
    y: rand() * 360,
    speed: 3 + rand() * 6,
    phase: rand() * Math.PI * 2,
    scale: 0.4 + rand() * 0.55,
    alpha: 0.12 + rand() * 0.22,
  }));

  return {
    key: VANISH_STAGE.key,
    name: VANISH_STAGE.name,
    width: STAGE_W,
    groundY: meta.groundY,
    draw(ctx, cameraX) {
      const t = performance.now() / 1000;
      const scale = meta.scale;
      const cam = (cameraX - meta.cameraCenter) * meta.cameraFactor;
      ctx.fillStyle = '#07060f';
      ctx.fillRect(0, 0, VIEW_W, VIEW_H);

      for (const layer of meta.layers) {
        const img = images[layer.image];
        const x = 320 + (layer.relX - cam * layer.delta[0]) * scale;
        const y = (layer.relY - cam * layer.delta[1]) * scale + meta.offsetY;
        ctx.drawImage(img, x, y, img.naturalWidth * scale, img.naturalHeight * scale);
      }

      ctx.save();
      for (const f of feathers) {
        const img = images[f.image];
        const x = ((f.x + Math.sin(t * 0.55 + f.phase) * f.sway - cam * 0.3 + 80) % 800) - 80;
        const y = ((f.y + t * f.speed) % 420) - 40;
        const w = img.naturalWidth * f.scale * scale;
        const h = img.naturalHeight * f.scale * scale;
        ctx.globalAlpha = f.alpha;
        ctx.save();
        ctx.translate(x, y + h / 2);
        ctx.rotate(Math.sin(t * 0.4 + f.phase) * 0.16);
        ctx.drawImage(img, -w / 2, -h / 2, w, h);
        ctx.restore();
      }
      ctx.restore();

      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (const m of motes) {
        const img = images[m.image];
        const x = ((m.x + Math.sin(t * 0.3 + m.phase) * 26 - cam * 0.2 + 20) % 680) - 20;
        const y = (m.y - t * m.speed + 380) % 360;
        const w = img.naturalWidth * m.scale * scale;
        const h = img.naturalHeight * m.scale * scale;
        ctx.globalAlpha = m.alpha * (0.65 + 0.35 * Math.sin(t * 1.4 + m.phase));
        ctx.drawImage(img, x, y, w, h);
      }
      for (const e of embers) {
        const img = images[e.image];
        const x = ((e.x + Math.sin(t * 0.5 + e.phase) * 16 - cam * 0.35 + 20) % 680) - 20;
        const y = ((e.y - t * e.speed + 380) % 380) - 8;
        const w = img.naturalWidth * e.scale * scale;
        const h = img.naturalHeight * e.scale * scale;
        ctx.globalAlpha = e.alpha * (0.6 + 0.4 * Math.sin(t * 2.2 + e.phase));
        ctx.drawImage(img, x, y, w, h);
      }
      ctx.restore();
      ctx.globalAlpha = 1;
    },
  };
}

async function createMapStage(def) {
  const img = await loadMapImage(def.file);
  const drawHeight = VIEW_H;
  const drawWidth = Math.round(img.naturalWidth * (drawHeight / img.naturalHeight));
  const travel = Math.max(0, drawWidth - VIEW_W);
  let shade = null;

  return {
    key: def.key,
    name: def.name,
    width: STAGE_W,
    groundY: 326,
    draw(ctx, cameraX) {
      const pan = Math.max(0, Math.min(1, cameraX / (STAGE_W - VIEW_W)));
      const x = -Math.round(travel * pan);
      ctx.fillStyle = '#07060f';
      ctx.fillRect(0, 0, VIEW_W, VIEW_H);
      ctx.drawImage(img, x, 0, drawWidth, drawHeight);

      // Keep the HUD and the fighters readable over bright skies. The gradient
      // is built once per stage instead of once per frame.
      if (!shade) {
        shade = ctx.createLinearGradient(0, 0, 0, VIEW_H);
        shade.addColorStop(0, 'rgba(4, 8, 16, 0.34)');
        shade.addColorStop(0.22, 'rgba(4, 8, 16, 0)');
        shade.addColorStop(0.76, 'rgba(4, 8, 16, 0)');
        shade.addColorStop(1, 'rgba(4, 8, 16, 0.26)');
      }
      ctx.save();
      ctx.fillStyle = shade;
      ctx.fillRect(0, 0, VIEW_W, VIEW_H);
      ctx.restore();
    },
  };
}

export async function createStage(key = 'vanish') {
  const def = STAGE_BY_KEY.get(key) || VANISH_STAGE;
  if (def.key === 'vanish') return createVanishStage();
  return createMapStage(def);
}
