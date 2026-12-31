import { ROSTER, SFA_ROSTER, KEYMAP, RULES } from './data.js';
import { loadFighterSprites, drawFrame } from './sprites.js';
import { createStage, preloadStageMaps, STAGES } from './stage.js';
import { audio, DBZ_ASSETS } from './audio.js';
import { Match, VIEW_W, VIEW_H } from './game.js';
import { createAI, aiInput } from './ai.js';
import { buildBracket, advanceBracketRound } from './bracket.js';

const canvas = document.getElementById('playfield');
const ctx = canvas.getContext('2d');
ctx.imageSmoothingEnabled = false;

const el = {
  hud: document.getElementById('hud'),
  timer: document.getElementById('timer'),
  modeBadge: document.getElementById('mode-badge'),
  nameP1: document.getElementById('name-p1'),
  nameP2: document.getElementById('name-p2'),
  fillP1: document.getElementById('fill-p1'),
  fillP2: document.getElementById('fill-p2'),
  ghostP1: document.getElementById('ghost-p1'),
  ghostP2: document.getElementById('ghost-p2'),
  meterP1: document.getElementById('meter-p1'),
  meterP2: document.getElementById('meter-p2'),
  pipsP1: document.getElementById('pips-p1'),
  pipsP2: document.getElementById('pips-p2'),
  tagP1: document.getElementById('tag-p1'),
  tagP2: document.getElementById('tag-p2'),
  trainingBar: document.getElementById('training-bar'),
  roster: document.getElementById('roster'),
  rosterSearch: document.getElementById('roster-search'),
  rosterCount: document.getElementById('roster-count'),
  rosterPage: document.getElementById('roster-page'),
  rosterPrev: document.getElementById('roster-prev'),
  rosterNext: document.getElementById('roster-next'),
  selectTurn: document.getElementById('select-turn'),
  titleNote: document.getElementById('title-note'),
  marqueeNote: document.getElementById('marquee-note'),
  loadFill: document.getElementById('loadbar-fill'),
  loadNote: document.getElementById('load-note'),
  errorNote: document.getElementById('error-note'),
  announcer: document.getElementById('announcer'),
  resultHeading: document.getElementById('result-heading'),
  resultNote: document.getElementById('result-note'),
  resultKicker: document.getElementById('result-kicker'),
  fullscreen: document.getElementById('fullscreen-toggle'),
  musicToggle: document.getElementById('music-toggle'),
  musicPrev: document.getElementById('music-prev'),
  musicNext: document.getElementById('music-next'),
  musicNow: document.getElementById('music-now'),
  voicesToggle: document.getElementById('voices-toggle'),
  stageSelect: document.getElementById('stage-select'),
  speedSelect: document.getElementById('speed-select'),
  trackSelect: document.getElementById('track-select'),
  openGallery: document.getElementById('open-gallery'),
  galleryTabs: document.getElementById('gallery-tabs'),
  galleryStage: document.getElementById('gallery-stage'),
  galleryImage: document.getElementById('gallery-image'),
  galleryTitle: document.getElementById('gallery-title'),
  galleryCredit: document.getElementById('gallery-credit'),
  galleryZoom: document.getElementById('gallery-zoom'),
  galleryBack: document.getElementById('gallery-back'),
  moveList: document.getElementById('move-list'),
  bracket: document.getElementById('bracket'),
  bracketKicker: document.getElementById('bracket-kicker'),
  bracketHeading: document.getElementById('bracket-heading'),
  bracketNote: document.getElementById('bracket-note'),
  bracketPrimary: document.getElementById('bracket-primary'),
  bracketNew: document.getElementById('bracket-new'),
  bracketMenu: document.getElementById('bracket-menu'),
};

const PANELS = {
  loading: 'panel-loading',
  error: 'panel-error',
  title: 'panel-title',
  select: 'panel-select',
  pause: 'panel-pause',
  result: 'panel-result',
  bracket: 'panel-bracket',
  gallery: 'panel-gallery',
};

const BY_ID = new Map(ROSTER.map((fighter) => [fighter.id, fighter]));
// Game-speed choices. The simulation always steps at a fixed 60 Hz, so every
// frame-data rule (hit windows, cancels, juggles) stays identical; the setting
// only decides how many simulation ticks run per second of real time.
const SPEED_OPTIONS = [
  { value: 1, label: '1× Classic' },
  { value: 1.25, label: '1.25× Fast' },
  { value: 1.5, label: '1.5× Turbo' },
  { value: 2, label: '2× Lightning' },
];
const DEFAULT_SPEED = 1.5;
const BRACKET_NAMES = ['Quarterfinals', 'Semifinals', 'Final'];
const ROUND_LABELS = ['Quarterfinal', 'Semifinal', 'Final'];

const state = {
  screen: 'loading',
  mode: 'cpu',
  picks: [],
  match: null,
  stage: null,
  sprites: {},
  paused: false,
  prevInputs: { p1: {}, p2: {} },
  ai: createAI(),
  ai2: createAI(),
  ghost: { p1: RULES.maxHealth, p2: RULES.maxHealth },
  keys: new Set(),
  taps: { p1: {}, p2: {} },
  touch: {},
  lastPick: 0,
  rosterPage: 0,
  rosterQuery: '',
  resultTimer: 0,
  lastPhase: '',
  pads: [],
  padPrev: [],
  padAxes: [0, 0],
  padLabel: '',
  training: { dummy: 'idle', refill: true, hitboxes: false },
  tournament: null,
  startToken: 0,
  stageKey: STAGES[0].key,
  galleryIndex: 0,
  galleryZoom: false,
  speed: DEFAULT_SPEED,
};

const padStatus = document.getElementById('pad-status');

const SFA_COUNT = SFA_ROSTER.length;
const KOFA_COUNT = ROSTER.filter((fighter) => fighter.collection === 'kofa').length;
const MUGEN_FIGHTERS = ROSTER.filter((fighter) => fighter.collection === 'mugen');
const MUGEN_COUNT = MUGEN_FIGHTERS.length;
const MUGEN_ARCHIVE_COUNT = new Set(MUGEN_FIGHTERS.map((fighter) => fighter.source && (fighter.source.archive || fighter.source.file)).filter(Boolean)).size;
const MODE_TEXT = 'Solo vs CPU, 2P, Training, Tag Team, Spectator, Tournament and AI Tournament.';

function setScreen(name) {
  const previous = state.screen;
  state.screen = name;
  for (const id of Object.values(PANELS)) {
    const panel = document.getElementById(id);
    if (panel) panel.hidden = true;
  }
  const panelId = PANELS[name];
  if (panelId) document.getElementById(panelId).hidden = false;
  el.hud.hidden = !(name === 'fight' || name === 'pause' || name === 'result');
  updateTrainingBar();
  if (panelId) {
    const first = document.getElementById(panelId).querySelector('button');
    if (first && !first.disabled) first.focus({ preventScroll: true });
  } else if (document.activeElement instanceof HTMLElement) {
    document.activeElement.blur();
  }
  audio.onScreen(previous, name);
}

function announce(text) {
  el.announcer.textContent = text;
}

function paintBackdrop() {
  if (!state.stage) return;
  ctx.clearRect(0, 0, VIEW_W, VIEW_H);
  state.stage.draw(ctx, (state.match ? state.match.cameraX : 420));
}

/* ---------- DBZ assets: maps, music, voices, portrait gallery ---------- */

const GALLERY_TAB_LABELS = {
  kof2002: 'KOF 2002',
  'mvc-select': 'MvC Select',
  'mshvsf-select': 'MSHvSF Select',
  'mshvsf-versus': 'MSHvSF Versus',
};
let stageLoadToken = 0;
const hudCache = {
  fillP1: -1, fillP2: -1, meterP1: -1, meterP2: -1, ghostP1: -1, ghostP2: -1,
  timer: '', low: null, pips: '', benchMode: null, bench: {},
};

function updateAudioUi(snapshot) {
  if (el.musicToggle) {
    let label = 'Music: On';
    if (!snapshot.musicOn) label = 'Music: Off';
    else if (!snapshot.unlocked || snapshot.blocked) label = 'Music: Tap';
    el.musicToggle.textContent = label;
    el.musicToggle.setAttribute('aria-pressed', snapshot.musicOn ? 'true' : 'false');
  }
  if (el.voicesToggle) {
    el.voicesToggle.textContent = snapshot.voicesOn ? 'Voices: On' : 'Voices: Off';
    el.voicesToggle.setAttribute('aria-pressed', snapshot.voicesOn ? 'true' : 'false');
  }
  if (el.musicNow) {
    el.musicNow.textContent = snapshot.track ? `Now: ${snapshot.track.title}` : 'No track';
  }
  if (el.trackSelect) {
    const index = snapshot.index >= 0 ? snapshot.index : 0;
    if (Number(el.trackSelect.value) !== index) el.trackSelect.value = String(index);
  }
}

function updateStageMeta(stage) {
  if (!stage) return;
  canvas.setAttribute('aria-label', `Fight stage. Two fighters face each other on ${stage.name}.`);
  const meta = document.querySelector('meta[name="description"]');
  if (meta) {
    meta.setAttribute('content', `A browser arcade fighter built from sprite sheets: SFA3, KOF AllStar KOFA, and M.U.G.E.N archive packs. Best of three rounds on the ${stage.name} stage.`);
  }
}

async function selectStage(key) {
  if (!STAGES.some((stage) => stage.key === key)) return;
  const token = ++stageLoadToken;
  try {
    const stage = await createStage(key);
    if (token !== stageLoadToken) return;
    state.stageKey = key;
    state.stage = stage;
    if (el.stageSelect) el.stageSelect.value = key;
    paintBackdrop();
    updateStageMeta(stage);
    announce(`Map: ${stage.name}`);
  } catch (error) {
    console.error(error);
    if (el.stageSelect) el.stageSelect.value = state.stageKey;
    announce('Could not load that map.');
  }
}

function showGallerySheet(index) {
  if (!DBZ_ASSETS.portraits.length) return;
  const count = DBZ_ASSETS.portraits.length;
  state.galleryIndex = ((index % count) + count) % count;
  const sheet = DBZ_ASSETS.portraits[state.galleryIndex];
  if (el.galleryImage) {
    el.galleryImage.src = sheet.file;
    el.galleryImage.alt = `${sheet.name} sprite sheet`;
  }
  if (el.galleryTitle) el.galleryTitle.textContent = sheet.name;
  if (el.galleryCredit) el.galleryCredit.textContent = sheet.credit;
  if (el.galleryTabs) {
    [...el.galleryTabs.children].forEach((tab, i) => {
      const active = i === state.galleryIndex;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
      tab.tabIndex = active ? 0 : -1;
    });
  }
}

function setGalleryZoom(on) {
  state.galleryZoom = Boolean(on);
  if (el.galleryStage) el.galleryStage.classList.toggle('zoomed', state.galleryZoom);
  if (el.galleryZoom) {
    el.galleryZoom.textContent = state.galleryZoom ? 'Fit' : 'Zoom';
    el.galleryZoom.setAttribute('aria-pressed', state.galleryZoom ? 'true' : 'false');
  }
}

function openGallery(index = 0) {
  setGalleryZoom(false);
  showGallerySheet(index);
  setScreen('gallery');
}

function setupDbzControls() {
  if (el.speedSelect) {
    for (const option of SPEED_OPTIONS) {
      const node = document.createElement('option');
      node.value = String(option.value);
      node.textContent = option.label;
      el.speedSelect.append(node);
    }
    el.speedSelect.value = String(state.speed);
    el.speedSelect.addEventListener('change', () => {
      const value = Number(el.speedSelect.value);
      state.speed = SPEED_OPTIONS.some((option) => option.value === value) ? value : DEFAULT_SPEED;
      announce(`Game speed ${el.speedSelect.selectedOptions[0].textContent}`);
    });
  }
  if (el.stageSelect) {
    for (const stage of STAGES) {
      const option = document.createElement('option');
      option.value = stage.key;
      option.textContent = stage.name;
      el.stageSelect.append(option);
    }
    el.stageSelect.value = state.stageKey;
    el.stageSelect.addEventListener('change', () => selectStage(el.stageSelect.value));
  }
  if (el.trackSelect) {
    for (const track of DBZ_ASSETS.music.tracks) {
      const option = document.createElement('option');
      option.value = String(track.index);
      option.textContent = track.title;
      el.trackSelect.append(option);
    }
    el.trackSelect.addEventListener('change', () => audio.selectTrack(Number(el.trackSelect.value)));
  }
  if (el.galleryTabs) {
    el.galleryTabs.innerHTML = '';
    DBZ_ASSETS.portraits.forEach((sheet, index) => {
      const tab = document.createElement('button');
      tab.type = 'button';
      tab.className = 'chip';
      tab.setAttribute('role', 'tab');
      tab.textContent = GALLERY_TAB_LABELS[sheet.key] || sheet.name;
      tab.title = sheet.name;
      tab.addEventListener('click', () => {
        setGalleryZoom(false);
        showGallerySheet(index);
      });
      el.galleryTabs.append(tab);
    });
    el.galleryTabs.addEventListener('keydown', (event) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      setGalleryZoom(false);
      showGallerySheet(state.galleryIndex + (event.key === 'ArrowRight' ? 1 : -1));
      const next = el.galleryTabs.children[state.galleryIndex];
      if (next) next.focus();
    });
  }
  if (el.galleryImage) el.galleryImage.addEventListener('click', () => setGalleryZoom(!state.galleryZoom));
  if (el.galleryZoom) el.galleryZoom.addEventListener('click', () => setGalleryZoom(!state.galleryZoom));
  if (el.galleryBack) el.galleryBack.addEventListener('click', () => setScreen('title'));
  if (el.openGallery) el.openGallery.addEventListener('click', () => openGallery(0));
  if (el.musicToggle) el.musicToggle.addEventListener('click', () => audio.toggleMusic());
  if (el.musicPrev) el.musicPrev.addEventListener('click', () => audio.stepTrack(-1));
  if (el.musicNext) el.musicNext.addEventListener('click', () => audio.stepTrack(1));
  if (el.voicesToggle) el.voicesToggle.addEventListener('click', () => audio.toggleVoices());

  audio.subscribe(updateAudioUi);

  const skipUnlock = (event) => event.target instanceof Element && Boolean(event.target.closest('#music-toggle'));
  document.addEventListener('pointerdown', (event) => { if (!skipUnlock(event)) audio.unlock(); }, true);
  document.addEventListener('keydown', (event) => { if (!skipUnlock(event)) audio.unlock(); }, true);
}

function updateCombatVoices(match) {
  if (!match) return;
  const fighters = match.fighters;
  for (const f of fighters) {
    // Previous tick values live on the fighter itself: no per-frame object or
    // Map allocation in the hot loop.
    const prevHp = f.voiceHp;
    const prevState = f.voiceState;
    const prevAttack = f.voiceAttack;
    f.voiceHp = f.hp;
    f.voiceState = f.state;
    f.voiceAttack = f.attack;
    if (prevHp === undefined) continue;

    if (f.attack && f.attack !== prevAttack && f.attack.move) {
      const type = f.attack.move.type;
      if (type === 'super') audio.playVoice(f.char.id, 'super');
      else if (type === 'special') audio.playVoice(f.char.id, 'special');
    }
    if (f.hp < prevHp && f.state !== 'block' && f.state !== 'ko') {
      audio.playVoice(f.char.id, 'hurt');
      const foe = fighters[0] === f ? fighters[1] : fighters[0];
      if (foe) audio.playVoice(foe.char.id, 'hit');
    }
    if (f.state === 'ko' && prevState !== 'ko') audio.playVoice(f.char.id, 'defeat');
  }
}

/* ---------- loading ---------- */

async function loadAll() {
  setScreen('loading');
  const total = SFA_ROSTER.length;
  if (el.rosterSearch) {
    el.rosterSearch.placeholder = `Search ${ROSTER.length.toLocaleString()} fighters`;
  }
  if (el.marqueeNote) {
    const archivePart = MUGEN_COUNT
      ? `, plus ${MUGEN_COUNT} M.U.G.E.N fighters from ${MUGEN_ARCHIVE_COUNT} linked archive${MUGEN_ARCHIVE_COUNT === 1 ? '' : 's'}`
      : '';
    el.marqueeNote.textContent = `Street Fighter Alpha 3 and KOF AllStar KOFA sheets${archivePart}. ${ROSTER.length.toLocaleString()} fighters. ${MODE_TEXT}`;
  }
  if (el.titleNote) {
    const mugenPart = MUGEN_COUNT
      ? ` plus ${MUGEN_COUNT} M.U.G.E.N archive pack${MUGEN_COUNT === 1 ? '' : 's'}`
      : '';
    el.titleNote.textContent = `${ROSTER.length.toLocaleString()} fighters. ${SFA_COUNT} SFA3 plus ${KOFA_COUNT.toLocaleString()} KOFA packs${mugenPart}. ${MODE_TEXT} Quarter-circle forward + P: special. Double quarter-circle + attack: super. Pick 1× to 2× game speed on the title screen.`;
  }
  try {
    await Promise.all([
      document.fonts.load('400 48px Anton'),
      document.fonts.ready,
    ]);
    for (let i = 0; i < total; i += 1) {
      const fighter = SFA_ROSTER[i];
      el.loadNote.textContent = `${fighter.name} (${i + 1} of ${total})`;
      el.loadFill.style.width = `${Math.round((i / total) * 92)}%`;
      state.sprites[fighter.id] = await loadFighterSprites(fighter);
    }
    el.loadFill.style.width = '100%';
    state.stage = await createStage(state.stageKey);
    updateStageMeta(state.stage);
    buildRoster();
    paintBackdrop();
    setScreen('title');
    preloadStageMaps().catch((error) => console.warn('Map preload failed', error));
  } catch (error) {
    console.error(error);
    el.errorNote.textContent = `${error.message}. Check that assets/raw and assets/frames exist next to index.html.`;
    setScreen('error');
  }
}

/* ---------- roster select ---------- */

function paintPortrait(canvasEl, fighter) {
  const sprites = state.sprites[fighter.id];
  if (!sprites) return;
  const w = canvasEl.width;
  const h = canvasEl.height;
  const g = canvasEl.getContext('2d');
  g.clearRect(0, 0, w, h);
  g.fillStyle = '#16202b';
  g.fillRect(0, 0, w, h);
  g.fillStyle = '#0f1720';
  g.fillRect(0, h - 12, w, 12);

  const anim = sprites.anims.idle;
  const frame = anim.frames[0];
  const scale = Math.min((w * 0.62) / frame.w, (h * 0.86) / frame.h);
  g.imageSmoothingEnabled = false;
  drawFrame(g, sprites.canvas, frame, w / 2, h - 14, scale, fighter.artFacing || 1);
}

const ROSTER_PAGE_SIZE = 8;
const ROSTER_PAGE_SIZE_SMALL = 4;

function rosterPageSize() {
  const screen = document.getElementById('screen');
  return screen && screen.clientWidth < 560 ? ROSTER_PAGE_SIZE_SMALL : ROSTER_PAGE_SIZE;
}

function filteredRoster() {
  const query = state.rosterQuery.trim().toLowerCase();
  if (!query) return ROSTER;
  const terms = query.split(/\s+/).filter(Boolean);
  return ROSTER.filter((fighter) => {
    const source = fighter.source || {};
    const haystack = `${fighter.name} ${fighter.id} ${fighter.folder || ''} ${source.file || ''} ${fighter.origin || ''} ${fighter.tagline || ''}`.toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}

function renderRoster() {
  const list = filteredRoster();
  const pageSize = rosterPageSize();
  const pages = Math.max(1, Math.ceil(list.length / pageSize));
  state.rosterPage = Math.min(Math.max(0, state.rosterPage), pages - 1);
  const start = state.rosterPage * pageSize;
  const page = list.slice(start, start + pageSize);
  el.roster.innerHTML = '';

  if (!page.length) {
    const empty = document.createElement('p');
    empty.className = 'roster-empty';
    empty.textContent = `No fighter matches "${state.rosterQuery.trim()}".`;
    el.roster.append(empty);
  }

  for (const fighter of page) {
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'fighter-card';
    card.dataset.id = fighter.id;
    card.setAttribute('aria-label', `Pick ${fighter.name}`);

    let portrait;
    if (fighter.portrait) {
      portrait = document.createElement('img');
      portrait.className = 'portrait';
      portrait.src = fighter.portrait;
      portrait.alt = '';
      portrait.loading = 'lazy';
      portrait.decoding = 'async';
      portrait.setAttribute('aria-hidden', 'true');
    } else {
      portrait = document.createElement('canvas');
      portrait.className = 'portrait';
      portrait.width = 260;
      portrait.height = 150;
      portrait.setAttribute('aria-hidden', 'true');
    }

    const name = document.createElement('span');
    name.className = 'card-name';
    name.textContent = fighter.name;

    const tag = document.createElement('span');
    tag.className = 'card-tag';
    tag.textContent = fighter.tagline;

    const origin = document.createElement('span');
    origin.className = 'card-origin';
    origin.textContent = fighter.origin;

    card.append(portrait, name, tag, origin);
    card.addEventListener('click', () => chooseFighter(fighter.id));
    el.roster.append(card);
    if (!fighter.portrait) paintPortrait(portrait, fighter);
  }

  const shownStart = list.length ? start + 1 : 0;
  const shownEnd = Math.min(list.length, start + pageSize);
  if (el.rosterCount) {
    el.rosterCount.textContent = `${shownStart}-${shownEnd} of ${list.length.toLocaleString()}${state.rosterQuery.trim() ? ' matching' : ' fighters'}`;
  }
  if (el.rosterPage) el.rosterPage.textContent = `Page ${state.rosterPage + 1} / ${pages}`;
  if (el.rosterPrev) el.rosterPrev.disabled = state.rosterPage === 0;
  if (el.rosterNext) el.rosterNext.disabled = state.rosterPage >= pages - 1;
  updateSelectCopy();
}

function buildRoster() {
  renderRoster();
}

function pickConfig(mode) {
  switch (mode) {
    case 'cpu':
      return { total: 2, labels: ['Player 1', 'CPU picking'], autoCpu: true, unique: false };
    case 'training':
      return { total: 2, labels: ['Player 1', 'Dummy fighter'], unique: false };
    case 'tag':
      return { total: 2, labels: ['Tag Team: fighter 1', 'Tag Team: partner 2'], unique: true, autoTagCpu: true };
    case 'spectator':
      return { total: 2, labels: ['Spectator corner 1', 'Spectator corner 2'], unique: false };
    case 'tournament':
      return { total: 1, labels: ['Your tournament fighter'], unique: false };
    case '2p':
    default:
      return { total: 2, labels: ['Player 1', 'Player 2'], unique: false };
  }
}

function updateSelectCopy() {
  const cfg = pickConfig(state.mode);
  const index = Math.min(state.picks.length, cfg.labels.length - 1);
  let label = cfg.labels[index];
  if (state.picks.length >= cfg.total) label = cfg.doneLabel || label;
  if (state.mode === 'cpu' && state.picks.length === 1) label = 'CPU picking';
  if (state.mode === 'tag' && state.picks.length === 2) label = 'CPU team picking';
  el.selectTurn.textContent = label;
  document.querySelectorAll('.fighter-card').forEach((card) => {
    card.classList.toggle('chosen', state.picks.includes(card.dataset.id));
  });
}

function startSelect(mode) {
  window.clearTimeout(state.resultTimer);
  state.mode = mode;
  state.picks = [];
  state.match = null;
  state.paused = false;
  state.tournament = null;
  state.rosterPage = 0;
  state.rosterQuery = '';
  state.startToken += 1;
  if (el.rosterSearch) el.rosterSearch.value = '';
  renderRoster();
  setScreen('select');
  announce(`${mode} selection. Choose a fighter.`);
}

function randomDistinctFighters(count, exclude = []) {
  const excluded = new Set(exclude);
  const pool = ROSTER.filter((fighter) => !excluded.has(fighter.id));
  const chosen = [];
  while (chosen.length < count && pool.length) {
    const index = Math.floor(Math.random() * pool.length);
    chosen.push(pool.splice(index, 1)[0]);
  }
  return chosen;
}

function chooseFighter(id) {
  if (state.screen !== 'select') return;
  const now = performance.now();
  if (now - state.lastPick < 100) return;
  state.lastPick = now;
  const cfg = pickConfig(state.mode);
  if (state.picks.length >= cfg.total) return;
  if (cfg.unique && state.picks.includes(id)) return;
  state.picks.push(id);
  updateSelectCopy();

  if (state.mode === 'cpu' && state.picks.length === 1) {
    el.selectTurn.textContent = 'CPU picking';
    const picksRef = state.picks;
    const choice = randomDistinctFighters(1, [id])[0];
    window.setTimeout(() => {
      if (state.screen !== 'select' || state.picks !== picksRef || picksRef.length !== 1) return;
      picksRef.push(choice.id);
      finishSelection();
    }, 320);
    return;
  }
  if (state.mode === 'tag' && state.picks.length === 2) {
    el.selectTurn.textContent = 'CPU team picking';
    const picksRef = state.picks;
    window.setTimeout(() => {
      if (state.screen !== 'select' || state.picks !== picksRef || picksRef.length !== 2) return;
      const cpu = randomDistinctFighters(2, picksRef);
      const teams = {
        p1: picksRef.map((pid) => BY_ID.get(pid)),
        p2: cpu,
      };
      beginMatch({ teams, mode: 'tag' });
    }, 320);
    return;
  }
  if (state.picks.length >= cfg.total) finishSelection();
}

function finishSelection() {
  const picksRef = state.picks;
  if (state.mode === 'tournament') {
    startPlayerTournament(picksRef[0]);
    return;
  }
  const roster = picksRef.map((id) => BY_ID.get(id));
  beginMatch({ roster, mode: state.mode });
}

/* ---------- match ---------- */

async function ensureFighterSprites(fighter) {
  if (!fighter || state.sprites[fighter.id]) return;
  state.sprites[fighter.id] = await loadFighterSprites(fighter);
}

async function ensureSpritesFor(chars) {
  const missing = chars.filter((fighter) => !state.sprites[fighter.id]);
  if (!missing.length) return;
  announce(`Loading ${missing.map((fighter) => fighter.name).join(' and ')}`);
  // Load both fighters at the same time; js/sprites.js de-duplicates a mirror
  // match through its pending map.
  await Promise.all(missing.map(async (fighter) => {
    if (!state.sprites[fighter.id]) state.sprites[fighter.id] = await loadFighterSprites(fighter);
  }));
}

function setMatchHudNames(roster = null) {
  if (!state.match) return;
  el.nameP1.textContent = state.match.fighters[0].char.name;
  el.nameP2.textContent = state.match.fighters[1].char.name;
}

async function beginMatch({ roster = null, teams = null, mode = 'cpu', label = '' }) {
  const token = ++state.startToken;
  const chars = teams ? [...teams.p1, ...teams.p2] : roster;
  if (!chars || chars.some((fighter) => !fighter)) return;
  const missing = chars.filter((fighter) => !state.sprites[fighter.id]);
  if (missing.length) {
    el.loadNote.textContent = `Loading ${missing.map((fighter) => fighter.name).join(' and ')}`;
    el.loadFill.style.width = '80%';
    setScreen('loading');
  }
  try {
    await ensureSpritesFor(chars);
  } catch (error) {
    console.error(error);
    el.errorNote.textContent = `${error.message}. Check that the fighter atlas exists next to index.html.`;
    setScreen('error');
    return;
  }
  if (token !== state.startToken) return;
  window.clearTimeout(state.resultTimer);
  state.match = new Match({
    stage: state.stage,
    roster: teams ? null : roster,
    teams,
    spritesById: state.sprites,
    mode,
    training: state.training,
    label,
    onMatchEnd: handleMatchEnd,
  });
  state.match.resetRound();
  state.prevInputs = { p1: {}, p2: {} };
  state.taps = { p1: {}, p2: {} };
  state.ai = createAI();
  state.ai2 = createAI();
  state.ghost = { p1: RULES.maxHealth, p2: RULES.maxHealth };
  state.lastPhase = state.match.phase;
  state.paused = false;
  setMatchHudNames();
  renderMoveList();
  setScreen('fight');
  updateTrainingBar();
  announce(state.match.mode === 'training' ? 'Training.' : state.match.mode === 'spectator' ? 'Spectator match.' : 'Round 1. Fight.');
}

function showResultPanel(result) {
  if (!state.match || state.match.result !== result) return;
  const p1Name = state.match.fighters[0].char.name;
  const p2Name = state.match.fighters[1].char.name;
  const tag = state.match.mode === 'tag';
  el.resultKicker.textContent = tag ? 'Tag Team result' : 'Match result';
  if (result.winner === 'draw') {
    el.resultHeading.textContent = 'Draw game';
  } else {
    const winnerName = result.winner === 'p1' ? p1Name : p2Name;
    el.resultHeading.textContent = tag ? `${result.winner === 'p1' ? 'Team 1' : 'Team 2'} takes the match` : `${winnerName} takes the match`;
  }
  el.resultNote.textContent = tag
    ? `Team 1 ${result.wins.p1} - ${result.wins.p2} Team 2`
    : `${p1Name} ${result.wins.p1} - ${result.wins.p2} ${p2Name}`;
  setScreen('result');
  announce(el.resultHeading.textContent);
}

function handleMatchEnd(result) {
  window.clearTimeout(state.resultTimer);
  if (state.match && state.match.mode === 'tournament' && state.tournament) {
    state.resultTimer = window.setTimeout(() => {
      if (!state.match || state.match.result !== result) return;
      onPlayerTournamentResult(result);
    }, 800);
    return;
  }
  state.resultTimer = window.setTimeout(() => showResultPanel(result), 900);
}

function rematch() {
  if (!state.match) return;
  window.clearTimeout(state.resultTimer);
  if (state.match.mode === 'training') {
    state.match.resetTraining();
  } else {
    state.match.newMatch();
  }
  state.prevInputs = { p1: {}, p2: {} };
  state.taps = { p1: {}, p2: {} };
  state.ai = createAI();
  state.ai2 = createAI();
  state.ghost = { p1: RULES.maxHealth, p2: RULES.maxHealth };
  state.paused = false;
  setMatchHudNames();
  setScreen('fight');
  updateTrainingBar();
}

/* ---------- training controls & move list ---------- */

function updateTrainingBar() {
  if (!el.trainingBar) return;
  const active = Boolean(state.match && state.match.mode === 'training' && state.screen === 'fight');
  el.trainingBar.hidden = !active;
  if (!active) return;
  const training = state.match.training;
  el.trainingBar.querySelectorAll('[data-dummy]').forEach((button) => {
    button.classList.toggle('active', button.dataset.dummy === training.dummy);
    button.setAttribute('aria-pressed', button.dataset.dummy === training.dummy ? 'true' : 'false');
  });
  const hitButton = el.trainingBar.querySelector('[data-action="hitboxes"]');
  if (hitButton) hitButton.textContent = `Hitboxes: ${training.hitboxes ? 'On' : 'Off'}`;
}

function resetTrainingMatch() {
  if (!state.match || state.match.mode !== 'training') return;
  state.match.resetTraining();
  state.prevInputs = { p1: {}, p2: {} };
  state.taps = { p1: {}, p2: {} };
  state.ghost = { p1: RULES.maxHealth, p2: RULES.maxHealth };
  state.paused = false;
  setScreen('fight');
  updateTrainingBar();
}

function moveTag(move) {
  const tags = [];
  if (move.projectile) tags.push('projectile');
  if (move.grab && !move.projectile) tags.push('unblockable grab');
  if (move.launch && !move.grab) tags.push('launcher');
  if (move.type === 'super') tags.push(`${move.cost} meter`);
  else if (move.cost) tags.push(`${move.cost} meter`);
  return tags.join(', ');
}

function renderMoveList() {
  if (!el.moveList) return;
  el.moveList.innerHTML = '';
  const fighter = state.match ? state.match.fighters[0].char : null;
  if (!fighter) return;
  const order = fighter.moveOrder || Object.keys(fighter.moves);
  for (const id of order) {
    const move = fighter.moves[id];
    if (!move) continue;
    const row = document.createElement('div');
    row.className = `move-row${move.type === 'super' ? ' super' : move.projectile ? ' projectile' : ''}`;
    const input = document.createElement('span');
    input.className = 'move-input';
    input.textContent = move.input || move.cmd?.button || id;
    const name = document.createElement('span');
    name.className = 'move-name';
    const tag = moveTag(move);
    name.textContent = `${move.name || id}${tag ? ` (${tag})` : ''}`;
    row.append(input, name);
    el.moveList.append(row);
  }
  const extra = document.createElement('p');
  extra.className = 'move-extra';
  extra.textContent = state.match.mode === 'tag'
    ? 'Tag partner: Q (P1) / 8 (P2) or the Tag touch button. Taunt: T / 7.'
    : 'Hold back to block. Taunt: T (P1) / 7 (P2). Cancels: normals chain on hit; specials cancel into supers on hit; launchers chain into juggles on hit.';
  const slotMoves = fighter.extraMoves ? Object.keys(fighter.extraMoves).length : 0;
  const extraMoves = fighter.extraMoveList ? fighter.extraMoveList.length : 0;
  const sourceMoves = slotMoves + extraMoves;
  if (sourceMoves) {
    extra.textContent += ` ${sourceMoves} move${sourceMoves === 1 ? '' : 's'} use real animations from this fighter's source pack (${order.length} moves listed).`;
  }
  el.moveList.append(extra);
}

/* ---------- tournament / AI tournament ---------- */

function bracketName(id) {
  return BY_ID.get(id)?.name || 'TBD';
}

function createBracket(kind, playerId = null) {
  let entrants;
  if (kind === 'player' && playerId) {
    entrants = [playerId, ...randomDistinctFighters(7, [playerId]).map((f) => f.id)];
  } else {
    entrants = randomDistinctFighters(8).map((f) => f.id);
  }
  return buildBracket(kind, entrants, playerId);
}

async function simulateHeadless(idA, idB) {
  const a = BY_ID.get(idA);
  const b = BY_ID.get(idB);
  if (!a || !b) return Math.random() < 0.5 ? idA : idB;
  await ensureSpritesFor([a, b]);
  let result = null;
  const match = new Match({
    stage: state.stage,
    roster: [a, b],
    spritesById: state.sprites,
    mode: 'spectator',
    onMatchEnd: (r) => { result = r; },
  });
  match.resetRound();
  const aiA = createAI();
  const aiB = createAI();
  let prev = { p1: {}, p2: {} };
  const maxSteps = 60 * 330;
  let steps = 0;
  while (match.phase !== 'matchEnd' && steps < maxSteps) {
    let p1 = {};
    let p2 = {};
    if (match.phase === 'fight') {
      p1 = aiInput(aiA, match.fighters[0], match.fighters[1], match);
      p2 = aiInput(aiB, match.fighters[1], match.fighters[0], match);
    }
    match.tick({ p1, p2 }, prev);
    prev = { p1, p2 };
    steps += 1;
  }
  if (result && (result.winner === 'p1' || result.winner === 'p2')) {
    return result.winner === 'p1' ? idA : idB;
  }
  const [fa, fb] = match.fighters;
  if (fa.hp !== fb.hp) return fa.hp > fb.hp ? idA : idB;
  return Math.random() < 0.5 ? idA : idB;
}

async function runRoundOtherMatches(t, rIdx) {
  const round = t.rounds[rIdx];
  for (const match of round) {
    if (state.tournament !== t) return;
    if (match.winner || !match.a || !match.b) continue;
    const isPlayerMatch = t.kind === 'player' && (match.a === t.playerId || match.b === t.playerId);
    if (isPlayerMatch) continue;
    const winner = await simulateHeadless(match.a, match.b);
    if (state.tournament !== t) return;
    match.winner = winner;
  }
  advanceBracketRound(t, rIdx);
}

function playerTournamentMatch(t) {
  if (!t || t.kind !== 'player') return null;
  const round = t.rounds[t.roundIndex];
  if (!round) return null;
  return round.find((match) => (match.a === t.playerId || match.b === t.playerId) && !match.winner) || null;
}

async function preparePlayerRound(t) {
  t.busy = true;
  renderBracket();
  await runRoundOtherMatches(t, t.roundIndex);
  if (state.tournament !== t) return;
  t.busy = false;
  renderBracket();
}

function renderBracket() {
  const t = state.tournament;
  if (!t || !el.bracket) return;
  el.bracket.innerHTML = '';
  const isPlayer = t.kind === 'player';
  el.bracketKicker.textContent = isPlayer ? 'Tournament bracket' : 'AI Tournament';
  if (t.champion) {
    el.bracketHeading.textContent = isPlayer && t.champion === t.playerId ? 'You are champion' : isPlayer ? 'Tournament over' : 'AI champion';
  } else if (t.busy) {
    el.bracketHeading.textContent = 'Simulating matches';
  } else {
    el.bracketHeading.textContent = BRACKET_NAMES[t.roundIndex] || 'Bracket';
  }

  if (t.busy) {
    el.bracketNote.textContent = 'The CPU is playing the other matches in this round.';
  } else if (t.champion) {
    el.bracketNote.textContent = `${bracketName(t.champion)} wins the bracket.${isPlayer && t.champion === t.playerId ? ' Your fighter took the title.' : ''}`;
  } else if (isPlayer && t.eliminated) {
    el.bracketNote.textContent = 'You were eliminated. The rest of the bracket has been simulated.';
  } else if (isPlayer) {
    const match = playerTournamentMatch(t);
    if (match) {
      const opponentId = match.a === t.playerId ? match.b : match.a;
      el.bracketNote.textContent = `Next: ${ROUND_LABELS[t.roundIndex]} vs ${bracketName(opponentId)}.`;
    }
  } else {
    el.bracketNote.textContent = 'Run each round and watch the bracket fill in.';
  }

  for (let r = 0; r < t.rounds.length; r += 1) {
    const col = document.createElement('div');
    col.className = 'bracket-col';
    const head = document.createElement('h3');
    head.textContent = BRACKET_NAMES[r];
    col.append(head);
    for (const match of t.rounds[r]) {
      const box = document.createElement('div');
      box.className = 'bracket-match';
      for (const slotKey of ['a', 'b']) {
        const id = match[slotKey];
        const slot = document.createElement('div');
        slot.className = 'bracket-slot';
        if (!id) slot.classList.add('empty');
        if (id && match.winner === id) slot.classList.add('winner');
        if (id && isPlayer && id === t.playerId) slot.classList.add('player');
        slot.textContent = id ? bracketName(id) : 'TBD';
        box.append(slot);
      }
      col.append(box);
    }
    el.bracket.append(col);
  }
  const champ = document.createElement('p');
  champ.className = 'bracket-champ';
  champ.textContent = t.champion ? `Champion: ${bracketName(t.champion)}` : `Champion: ${t.busy ? 'simulating…' : 'TBD'}`;
  el.bracket.append(champ);

  if (el.bracketPrimary) {
    el.bracketPrimary.disabled = t.busy;
    if (t.busy) {
      el.bracketPrimary.textContent = 'Simulating…';
    } else if (isPlayer) {
      if (t.champion || t.eliminated) el.bracketPrimary.textContent = 'New tournament';
      else el.bracketPrimary.textContent = `Play ${ROUND_LABELS[t.roundIndex]}`;
    } else if (t.champion) {
      el.bracketPrimary.textContent = 'Watch final';
    } else {
      el.bracketPrimary.textContent = `Run ${BRACKET_NAMES[t.roundIndex]}`;
    }
  }
  if (el.bracketNew) {
    el.bracketNew.textContent = isPlayer ? 'Change fighter' : 'New AI bracket';
    el.bracketNew.disabled = Boolean(t.busy);
  }
}

function showBracket() {
  state.paused = false;
  setMatchHudNames();
  setScreen('bracket');
  renderBracket();
}

async function startPlayerTournament(playerId) {
  const player = BY_ID.get(playerId);
  if (!player) return;
  state.mode = 'tournament';
  state.picks = [playerId];
  state.match = null;
  state.startToken += 1;
  state.tournament = createBracket('player', playerId);
  showBracket();
  await preparePlayerRound(state.tournament);
}

async function startPlayerTournamentMatch() {
  const t = state.tournament;
  if (!t || t.kind !== 'player' || t.busy || t.champion || t.eliminated) return;
  const match = playerTournamentMatch(t);
  if (!match) return;
  const opponentId = match.a === t.playerId ? match.b : match.a;
  const player = BY_ID.get(t.playerId);
  const opponent = BY_ID.get(opponentId);
  if (!player || !opponent) return;
  await beginMatch({ roster: [player, opponent], mode: 'tournament', label: ROUND_LABELS[t.roundIndex] || '' });
}

async function onPlayerTournamentResult(result) {
  const t = state.tournament;
  if (!t || t.kind !== 'player') return;
  const match = playerTournamentMatch(t);
  if (!match) return;
  const playerWon = result.winner === 'p1';
  const playerId = t.playerId;
  if (playerWon) {
    match.winner = match.a === playerId ? match.a : match.b;
  } else {
    match.winner = match.a === playerId ? match.b : match.a;
    t.eliminated = true;
  }
  advanceBracketRound(t, t.roundIndex);

  if (!t.eliminated) {
    if (t.champion) {
      t.finalists = { a: t.rounds[2][0].a, b: t.rounds[2][0].b };
      showBracket();
      return;
    }
    t.roundIndex += 1;
    await preparePlayerRound(t);
    if (state.tournament !== t) return;
    showBracket();
    return;
  }

  // Player is out: simulate the rest of the bracket to crown a champion.
  t.busy = true;
  renderBracket();
  await runRoundOtherMatches(t, t.roundIndex);
  while (state.tournament === t && !t.champion && t.roundIndex < t.rounds.length - 1) {
    t.roundIndex += 1;
    await runRoundOtherMatches(t, t.roundIndex);
  }
  if (state.tournament !== t) return;
  if (!t.champion) {
    const finalMatch = t.rounds[2][0];
    t.champion = finalMatch.winner || finalMatch.a;
  }
  t.finalists = { a: t.rounds[2][0].a, b: t.rounds[2][0].b };
  t.busy = false;
  showBracket();
}

function startAiTournament() {
  window.clearTimeout(state.resultTimer);
  state.startToken += 1;
  state.mode = 'ai-tournament';
  state.picks = [];
  state.match = null;
  state.paused = false;
  state.tournament = createBracket('ai');
  showBracket();
}

async function runNextAiRound() {
  const t = state.tournament;
  if (!t || t.kind !== 'ai' || t.busy || t.champion) return;
  t.busy = true;
  renderBracket();
  await runRoundOtherMatches(t, t.roundIndex);
  if (state.tournament !== t) return;
  if (!t.champion) t.roundIndex += 1;
  if (t.champion) t.finalists = { a: t.rounds[2][0].a, b: t.rounds[2][0].b };
  t.busy = false;
  renderBracket();
}

async function watchTournamentFinal() {
  const t = state.tournament;
  if (!t || !t.finalists) return;
  const a = BY_ID.get(t.finalists.a);
  const b = BY_ID.get(t.finalists.b);
  if (!a || !b) return;
  const finalists = { ...t.finalists };
  state.mode = 'spectator';
  await beginMatch({ roster: [a, b], mode: 'spectator', label: 'Final replay' });
  state.tournament = t;
  state.finalistsWatch = finalists;
}

function tournamentPrimary() {
  const t = state.tournament;
  if (!t || t.busy) return;
  if (t.kind === 'player') {
    if (t.champion || t.eliminated) startSelect('tournament');
    else startPlayerTournamentMatch();
  } else if (t.champion) {
    watchTournamentFinal();
  } else {
    runNextAiRound();
  }
}

function tournamentNew() {
  const t = state.tournament;
  if (!t || t.kind === 'player') startSelect('tournament');
  else startAiTournament();
}

/* ---------- input ---------- */

function readKeys(map) {
  const input = {};
  for (const [action, codes] of Object.entries(map)) {
    input[action] = codes.some((code) => state.keys.has(code));
  }
  return input;
}

// Standard gamepad layout: A = light punch, B = medium punch, X = light kick,
// Y = medium kick, LT = hard punch, RT = hard kick. D-pad (12-15) or the left
// stick moves, L3/R3 tags, Select taunts, and Start pauses.
function readPad(pad) {
  if (!pad) return null;
  const btn = (i) => {
    const button = pad.buttons[i];
    return Boolean(button && (button.pressed || (typeof button.value === 'number' && button.value > 0.35)));
  };
  const ax = pad.axes[0] || 0;
  const ay = pad.axes[1] || 0;
  return {
    left: ax < -0.4 || btn(14),
    right: ax > 0.4 || btn(15),
    up: ay < -0.5 || btn(12),
    down: ay > 0.5 || btn(13),
    lp: btn(0),
    mp: btn(1),
    hp: btn(6),
    lk: btn(2),
    mk: btn(3),
    hk: btn(7),
    taunt: btn(8),
    tag: btn(10) || btn(11),
  };
}

function listPads() {
  if (!navigator.getGamepads) return [];
  const found = navigator.getGamepads();
  const pads = [];
  for (let i = 0; i < found.length; i += 1) {
    if (found[i]) pads.push(found[i]);
  }
  return pads;
}

function updatePadStatus(pads) {
  if (!padStatus) return;
  const label = pads.length
    ? pads.map((pad, i) => `Pad ${i + 1} ready: ${String(pad.id || 'controller').slice(0, 32)}`).join('  |  ')
    : 'Add a controller and press a button.';
  if (label === state.padLabel) return;
  state.padLabel = label;
  padStatus.textContent = label;
}

function handlePadMenu(edge, stick = { x: 0, y: 0 }) {
  const panel = document.querySelector('.panel:not([hidden])');
  if (!panel) return;
  const buttons = [...panel.querySelectorAll('button:not([disabled])')];
  if (!buttons.length) return;
  const index = buttons.indexOf(document.activeElement);
  if (edge(0) || edge(9)) {
    const target = index >= 0 ? buttons[index] : buttons[0];
    target.click();
    return;
  }
  const prevButton = edge(14) || edge(12) || stick.x < 0 || stick.y < 0;
  const nextButton = edge(15) || edge(13) || stick.x > 0 || stick.y > 0;
  if (prevButton) {
    buttons[index <= 0 ? buttons.length - 1 : index - 1].focus();
  } else if (nextButton) {
    buttons[index + 1 >= buttons.length ? 0 : index + 1].focus();
  } else if (edge(1)) {
    if (state.screen === 'pause') resumeGame();
    else if (state.screen === 'select') document.getElementById('select-back').click();
    else if (state.screen === 'gallery') setScreen('title');
  }
}

function pollPads() {
  const pads = listPads();
  state.pads = pads;
  // The status line is cached (no DOM write unless the pad list changes), so
  // pads can be polled every frame without dropping short taps between polls.
  updatePadStatus(pads);
  const primary = pads[0];
  if (!primary) {
    state.padPrev = [];
    state.padAxes = [0, 0];
    return;
  }
  const now = Array.from(primary.buttons, (button) => Boolean(button && button.pressed));
  const prev = state.padPrev;
  const edge = (i) => Boolean(now[i]) && !prev[i];
  // The left stick mirrors the d-pad on menus. One step per push, not per frame.
  const ax = primary.axes[0] || 0;
  const ay = primary.axes[1] || 0;
  const push = (value, before) => (Math.abs(value) > 0.6 && Math.abs(before) <= 0.6 ? Math.sign(value) : 0);
  const stick = { x: push(ax, state.padAxes[0]), y: push(ay, state.padAxes[1]) };
  state.padAxes = [ax, ay];
  if (state.screen === 'fight') {
    if (edge(9)) pauseGame();
  } else {
    handlePadMenu(edge, stick);
  }
  state.padPrev = now;
}

function mergePad(input, pad) {
  if (!pad) return input;
  for (const [action, active] of Object.entries(pad)) {
    if (active) input[action] = true;
  }
  return input;
}

// A tap shorter than one frame would otherwise vanish before simulate() polls
// the keys, so keydown latches the action once and the next frame consumes it.
function noteTap(code) {
  for (const side of ['p1', 'p2']) {
    for (const [action, codes] of Object.entries(KEYMAP[side])) {
      if (codes.includes(code)) state.taps[side][action] = true;
    }
  }
}

function takeTaps(side, input) {
  for (const [action, active] of Object.entries(state.taps[side])) {
    if (active) input[action] = true;
  }
  state.taps[side] = {};
  return input;
}

function playerOneInput() {
  const input = mergePad(readKeys(KEYMAP.p1), readPad(state.pads[0]));
  for (const [action, active] of Object.entries(state.touch)) {
    if (active) input[action] = true;
  }
  return takeTaps('p1', input);
}

function playerTwoInput() {
  return takeTaps('p2', mergePad(readKeys(KEYMAP.p2), readPad(state.pads[1])));
}

function dummyBlockInput(fighter, foe) {
  // Hold away from the opponent to guard. Fighter 2 faces left at spawn, so
  // its back is the right key; use facing to keep it correct after swaps.
  const away = fighter.facing > 0 ? 'left' : 'right';
  return { [away]: true };
}

function simulate() {
  const match = state.match;
  if (!match) return;
  const [p1F, p2F] = match.fighters;
  const mode = match.mode;
  let p1;
  let p2;
  if (mode === 'spectator') {
    p1 = aiInput(state.ai, p1F, p2F, match);
    p2 = aiInput(state.ai2, p2F, p1F, match);
  } else if (mode === 'training') {
    p1 = playerOneInput();
    const dummy = match.training.dummy;
    if (dummy === 'cpu') p2 = aiInput(state.ai2, p2F, p1F, match);
    else if (dummy === 'block') p2 = dummyBlockInput(p2F, p1F);
    else p2 = {};
  } else if (mode === 'tag') {
    p1 = playerOneInput();
    p2 = aiInput(state.ai2, p2F, p1F, match);
  } else if (mode === 'cpu' || mode === 'tournament') {
    p1 = playerOneInput();
    p2 = aiInput(state.ai2, p2F, p1F, match);
  } else {
    p1 = playerOneInput();
    p2 = playerTwoInput();
  }
  match.tick({ p1, p2 }, state.prevInputs);
  state.prevInputs = { p1, p2 };
}

function modeLabel(match) {
  if (!match) return '';
  switch (match.mode) {
    case 'cpu': return 'SOLO CPU';
    case '2p': return '2 PLAYER';
    case 'training': return 'TRAINING';
    case 'tag': return 'TAG TEAM';
    case 'spectator': return 'SPECTATOR · AI VS AI';
    case 'tournament': {
      const label = state.tournament ? ROUND_LABELS[state.tournament.roundIndex] : match.label;
      return `TOURNAMENT${label ? ` · ${label.toUpperCase()}` : ''}`;
    }
    default: return match.mode.toUpperCase();
  }
}

function setBarWidth(node, key, pct) {
  if (!node) return;
  const value = Math.round(pct * 10) / 10;
  if (hudCache[key] === value) return;
  hudCache[key] = value;
  node.style.width = `${value}%`;
}

function updateTagBench(match) {
  const sides = ['p1', 'p2'];
  const els = [el.tagP1, el.tagP2];
  sides.forEach((side, index) => {
    const bench = els[index];
    if (!bench) return;
    const team = match.teams[side];
    if (!team || team.length < 2) {
      if (hudCache.bench[side] !== 'hidden') {
        hudCache.bench[side] = 'hidden';
        bench.hidden = true;
      }
      return;
    }
    const active = match.fighters[index];
    const partner = team.find((fighter) => fighter !== active) || team[0];
    const pct = Math.max(0, Math.round((partner.hp / partner.maxHp) * 100));
    const key = `${bench.hidden ? 'h' : 's'}|${partner.char.name}|${pct}|${partner.hp > 0 ? 1 : 0}`;
    if (hudCache.bench[side] === key) return;
    hudCache.bench[side] = key;
    bench.hidden = false;
    if (!bench._nameEl) bench._nameEl = bench.querySelector('.tag-bench-name');
    if (!bench._fillEl) bench._fillEl = bench.querySelector('.tag-bench-bar i');
    if (bench._nameEl) bench._nameEl.textContent = `TAG ${partner.char.name} · ${partner.hp > 0 ? `${pct}%` : 'KO'}`;
    if (bench._fillEl) bench._fillEl.style.width = `${pct}%`;
  });
}

function updateHud(match) {
  const [a, b] = match.fighters;
  // Tag switches swap the active fighter, so refresh names when they change.
  if (el.nameP1.textContent !== a.char.name) el.nameP1.textContent = a.char.name;
  if (el.nameP2.textContent !== b.char.name) el.nameP2.textContent = b.char.name;

  // DOM writes are cached: the old loop rewrote every bar width each frame,
  // which forces style recalculation 60+ times a second for no visual change.
  const hpA = (a.hp / RULES.maxHealth) * 100;
  const hpB = (b.hp / RULES.maxHealth) * 100;
  setBarWidth(el.fillP1, 'fillP1', hpA);
  setBarWidth(el.fillP2, 'fillP2', hpB);
  setBarWidth(el.meterP1, 'meterP1', a.meter);
  setBarWidth(el.meterP2, 'meterP2', b.meter);

  if (Math.abs(hpA - state.ghost.p1) > 0.05) state.ghost.p1 += (hpA - state.ghost.p1) * 0.12;
  else state.ghost.p1 = hpA;
  if (Math.abs(hpB - state.ghost.p2) > 0.05) state.ghost.p2 += (hpB - state.ghost.p2) * 0.12;
  else state.ghost.p2 = hpB;
  setBarWidth(el.ghostP1, 'ghostP1', Math.max(hpA, state.ghost.p1));
  setBarWidth(el.ghostP2, 'ghostP2', Math.max(hpB, state.ghost.p2));

  const seconds = match.timeLeft();
  const timerText = match.mode === 'training' ? '∞' : String(seconds).padStart(2, '0');
  if (hudCache.timer !== timerText) {
    hudCache.timer = timerText;
    el.timer.textContent = timerText;
  }
  const low = match.mode !== 'training' && seconds <= 10;
  if (hudCache.low !== low) {
    hudCache.low = low;
    el.timer.classList.toggle('low', low);
  }
  if (el.modeBadge) {
    const label = modeLabel(match);
    if (el.modeBadge.textContent !== label) el.modeBadge.textContent = label;
  }
  if (match.mode === 'tag') {
    hudCache.benchMode = 'tag';
    updateTagBench(match);
  } else if (hudCache.benchMode !== 'none') {
    hudCache.benchMode = 'none';
    if (el.tagP1) el.tagP1.hidden = true;
    if (el.tagP2) el.tagP2.hidden = true;
    hudCache.bench = {};
  }

  const pipKey = `${match.wins.p1}|${match.wins.p2}`;
  if (hudCache.pips !== pipKey) {
    hudCache.pips = pipKey;
    [el.pipsP1, el.pipsP2].forEach((group, i) => {
      const wins = i === 0 ? match.wins.p1 : match.wins.p2;
      [...group.children].forEach((pip, j) => pip.classList.toggle('on', j < wins));
    });
  }

  if (match.phase !== state.lastPhase) {
    if (match.phase === 'ko') announce('Knock out.');
    if (match.phase === 'roundEnd') announce(match.banner ? match.banner.text : 'Round over.');
    if (match.phase === 'matchEnd') {
      announce(match.banner ? match.banner.text : 'Match over.');
      const winnerSide = match.result && match.result.winner;
      if (winnerSide === 'p1' || winnerSide === 'p2') {
        const winner = match.fighters.find((f) => f.side === winnerSide) || match.fighters[winnerSide === 'p1' ? 0 : 1];
        if (winner) audio.playVoice(winner.char.id, 'win');
      }
    }
    state.lastPhase = match.phase;
  }
}

function pauseGame() {
  if (!state.match || state.screen !== 'fight') return;
  state.paused = true;
  renderMoveList();
  updateTrainingBar();
  setScreen('pause');
}

function resumeGame() {
  if (state.screen !== 'pause') return;
  state.paused = false;
  setScreen('fight');
  updateTrainingBar();
}

document.addEventListener('keydown', (event) => {
  const typing = event.target instanceof HTMLElement
    && (event.target.matches('input, textarea, select') || event.target.isContentEditable);
  const fullscreenKey = event.code === 'KeyF' || (event.key || '').toLowerCase() === 'f';
  if (fullscreenKey && !event.repeat && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault();
    toggleFullscreen();
    return;
  }
  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Space'].includes(event.code) && state.screen === 'fight') {
    event.preventDefault();
  }
  if (event.code === 'Escape') {
    if (state.screen === 'fight') pauseGame();
    else if (state.screen === 'pause') resumeGame();
    else if (state.screen === 'gallery') setScreen('title');
    return;
  }
  if (!typing && !event.repeat && state.screen === 'fight' && state.match && state.match.mode === 'training') {
    if (event.code === 'KeyR') {
      event.preventDefault();
      resetTrainingMatch();
      return;
    }
    if (event.code === 'KeyH') {
      event.preventDefault();
      state.match.training.hitboxes = !state.match.training.hitboxes;
      updateTrainingBar();
      return;
    }
  }
  if (state.screen === 'select' && (event.code === 'ArrowLeft' || event.code === 'ArrowRight')) {
    // Let the caret move inside the search field; only move card focus outside it.
    if (event.target === el.rosterSearch) return;
    const cards = [...document.querySelectorAll('.fighter-card')];
    if (!cards.length) return;
    const index = cards.indexOf(document.activeElement);
    const right = event.code === 'ArrowRight';
    let next;
    if (index < 0) next = right ? 0 : cards.length - 1;
    else next = (index + (right ? 1 : -1) + cards.length) % cards.length;
    cards[next].focus();
    event.preventDefault();
    return;
  }
  if (!event.repeat) noteTap(event.code);
  state.keys.add(event.code);
});

document.addEventListener('keyup', (event) => {
  state.keys.delete(event.code);
});

window.addEventListener('blur', () => {
  state.keys.clear();
  if (state.screen === 'fight') pauseGame();
});

document.addEventListener('visibilitychange', () => {
  if (document.hidden && state.screen === 'fight') pauseGame();
});

/* ---------- touch ---------- */

document.querySelectorAll('#touch .key').forEach((button) => {
  const code = button.dataset.code;
  const press = (event) => {
    event.preventDefault();
    state.touch[code] = true;
    button.classList.add('active');
  };
  const release = () => {
    state.touch[code] = false;
    button.classList.remove('active');
  };
  button.addEventListener('pointerdown', press);
  button.addEventListener('pointerup', release);
  button.addEventListener('pointerleave', release);
  button.addEventListener('pointercancel', release);
});

/* ---------- fullscreen ---------- */

function fullscreenElement() {
  return document.fullscreenElement || document.webkitFullscreenElement || null;
}

function updateFullscreenButton() {
  if (!el.fullscreen) return;
  const active = Boolean(fullscreenElement());
  el.fullscreen.textContent = active ? 'Exit fullscreen' : 'Fullscreen';
  el.fullscreen.setAttribute('aria-label', active ? 'Exit fullscreen' : 'Enter fullscreen');
  el.fullscreen.setAttribute('aria-pressed', active ? 'true' : 'false');
}

async function toggleFullscreen() {
  try {
    if (fullscreenElement()) {
      const exit = document.exitFullscreen || document.webkitExitFullscreen;
      if (exit) await exit.call(document);
    } else {
      const root = document.documentElement;
      const request = root.requestFullscreen || root.webkitRequestFullscreen;
      if (request) await request.call(root);
    }
  } catch (error) {
    console.warn('Fullscreen is not available here.', error);
  }
  updateFullscreenButton();
  if (state.screen === 'select') renderRoster();
}

function handleFullscreenChange() {
  updateFullscreenButton();
  if (state.screen === 'select') renderRoster();
}

if (el.fullscreen) el.fullscreen.addEventListener('click', toggleFullscreen);
document.addEventListener('fullscreenchange', handleFullscreenChange);
document.addEventListener('webkitfullscreenchange', handleFullscreenChange);
updateFullscreenButton();

/* ---------- buttons ---------- */

if (el.rosterSearch) {
  el.rosterSearch.addEventListener('input', () => {
    state.rosterQuery = el.rosterSearch.value;
    state.rosterPage = 0;
    renderRoster();
  });
  el.rosterSearch.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      const first = el.roster.querySelector('.fighter-card');
      if (first) first.click();
    }
  });
}
if (el.rosterPrev) {
  el.rosterPrev.addEventListener('click', () => {
    if (state.rosterPage > 0) {
      state.rosterPage -= 1;
      renderRoster();
    }
  });
}
if (el.rosterNext) {
  el.rosterNext.addEventListener('click', () => {
    const pages = Math.max(1, Math.ceil(filteredRoster().length / rosterPageSize()));
    if (state.rosterPage < pages - 1) {
      state.rosterPage += 1;
      renderRoster();
    }
  });
}
window.addEventListener('resize', () => {
  if (state.screen === 'select') renderRoster();
});

document.getElementById('start-solo').addEventListener('click', () => startSelect('cpu'));
document.getElementById('start-twin').addEventListener('click', () => startSelect('2p'));
document.getElementById('start-training').addEventListener('click', () => startSelect('training'));
document.getElementById('start-tag').addEventListener('click', () => startSelect('tag'));
document.getElementById('start-spectator').addEventListener('click', () => startSelect('spectator'));
document.getElementById('start-tournament').addEventListener('click', () => startSelect('tournament'));
document.getElementById('start-ai-tournament').addEventListener('click', () => startAiTournament());

document.getElementById('select-back').addEventListener('click', () => {
  state.picks = [];
  state.startToken += 1;
  setScreen('title');
});
document.getElementById('resume').addEventListener('click', resumeGame);
document.getElementById('restart-round').addEventListener('click', () => {
  if (!state.match) return;
  if (state.match.mode === 'training') {
    resetTrainingMatch();
    return;
  }
  state.match.resetRound();
  state.prevInputs = { p1: {}, p2: {} };
  state.taps = { p1: {}, p2: {} };
  state.ghost = { p1: RULES.maxHealth, p2: RULES.maxHealth };
  state.ai = createAI();
  state.ai2 = createAI();
  state.paused = false;
  setScreen('fight');
});
document.getElementById('to-select').addEventListener('click', () => {
  window.clearTimeout(state.resultTimer);
  state.picks = [];
  state.match = null;
  state.paused = false;
  state.tournament = null;
  state.startToken += 1;
  if (state.mode === 'tournament' || state.mode === 'ai-tournament') state.mode = 'cpu';
  updateSelectCopy();
  setScreen('select');
});
document.getElementById('to-menu').addEventListener('click', () => {
  window.clearTimeout(state.resultTimer);
  state.match = null;
  state.paused = false;
  state.tournament = null;
  state.startToken += 1;
  paintBackdrop();
  setScreen('title');
});
document.getElementById('rematch').addEventListener('click', rematch);
document.getElementById('result-select').addEventListener('click', () => {
  window.clearTimeout(state.resultTimer);
  state.picks = [];
  state.match = null;
  state.startToken += 1;
  if (state.mode === 'tournament') state.mode = 'cpu';
  updateSelectCopy();
  setScreen('select');
});
document.getElementById('retry-load').addEventListener('click', () => window.location.reload());

if (el.trainingBar) {
  el.trainingBar.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button || !state.match || state.match.mode !== 'training') return;
    if (button.dataset.dummy) {
      state.match.training.dummy = button.dataset.dummy;
      state.training.dummy = button.dataset.dummy;
      updateTrainingBar();
    } else if (button.dataset.action === 'hitboxes') {
      state.match.training.hitboxes = !state.match.training.hitboxes;
      state.training.hitboxes = state.match.training.hitboxes;
      updateTrainingBar();
    } else if (button.dataset.action === 'reset') {
      resetTrainingMatch();
    }
    button.blur();
  });
}

if (el.bracketPrimary) el.bracketPrimary.addEventListener('click', tournamentPrimary);
if (el.bracketNew) el.bracketNew.addEventListener('click', tournamentNew);
if (el.bracketMenu) {
  el.bracketMenu.addEventListener('click', () => {
    state.match = null;
    state.tournament = null;
    state.paused = false;
    state.startToken += 1;
    paintBackdrop();
    setScreen('title');
  });
}

/* ---------- loop ---------- */

let last = performance.now();
let acc = 0;

function frame(now) {
  const dt = Math.min(0.08, (now - last) / 1000);
  last = now;
  pollPads();

  const match = state.match;
  if (match) {
    if (!state.paused && state.screen === 'fight') {
      // Fixed 60 Hz simulation ticks, scaled by the chosen game speed. Extra
      // ticks per rendered frame make the whole fight faster without touching
      // any frame-data rule (hit windows, cancels, juggles stay identical).
      acc += dt * state.speed;
      let steps = 0;
      while (acc >= 1 / 60 && steps < 8) {
        simulate();
        acc -= 1 / 60;
        steps += 1;
      }
      if (acc >= 1 / 60) acc = 0;
      updateCombatVoices(match);
      updateHud(match);
    }
    ctx.clearRect(0, 0, VIEW_W, VIEW_H);
    match.draw(ctx);
  }

  requestAnimationFrame(frame);
}

setupDbzControls();
requestAnimationFrame(frame);
loadAll();
