// Music and voice director for the Google Drive DBZ asset pack.
// Music is a single playlist with context themes: title, select, and fight.
// Voice lines play on mapped DBZ roster fighters.
import manifest from '../assets/dbz/manifest.json' with { type: 'json' };

const MUSIC_VOLUME = 0.34;
const VOICE_VOLUME = 0.62;
const MAX_VOICES = 3;

const VOICE_FALLBACKS = {
  super: ['charge', 'attack', 'quote'],
  special: ['attack', 'quote', 'charge'],
  hit: ['hit', 'attack'],
  hurt: ['hurt'],
  defeat: ['defeat', 'hurt'],
  win: ['quote', 'attack'],
};

const VOICE_GAP_MS = {
  super: 900,
  special: 650,
  hit: 260,
  hurt: 380,
  defeat: 800,
  win: 900,
};

class AudioDirector {
  constructor() {
    this.tracks = manifest.music.tracks;
    this.packs = manifest.voicePacks;
    this.fighterVoices = manifest.fighterVoices;
    this.listeners = new Set();

    this.music = new Audio();
    this.music.preload = 'auto';
    this.music.volume = MUSIC_VOLUME;
    this.music.addEventListener('ended', () => this.handleEnded());
    this.music.addEventListener('playing', () => {
      if (this.blocked) {
        this.blocked = false;
        this.emit();
      }
    });
    this.music.addEventListener('pause', () => this.emit());

    this.index = -1;
    this.context = 'loading';
    this.musicOn = true;
    this.voicesOn = true;
    this.unlocked = false;
    this.blocked = false;
    this.battleCursor = -1;
    this.voiceCursor = new Map();
    this.lastVoice = new Map();
    this.activeVoices = new Set();
  }

  subscribe(listener) {
    this.listeners.add(listener);
    listener(this.snapshot());
    return () => this.listeners.delete(listener);
  }

  emit() {
    const snapshot = this.snapshot();
    for (const listener of this.listeners) listener(snapshot);
  }

  snapshot() {
    return {
      index: this.index,
      track: this.tracks[this.index] || null,
      musicOn: this.musicOn,
      voicesOn: this.voicesOn,
      unlocked: this.unlocked,
      blocked: this.blocked,
      context: this.context,
    };
  }

  /* ---------- music ---------- */

  unlock() {
    if (this.unlocked) {
      if (this.musicOn) this.playMusic();
      return;
    }
    this.unlocked = true;
    if (this.index < 0) this.enterContext('title');
    else if (this.musicOn) this.playMusic();
    this.emit();
  }

  onScreen(previous, next) {
    if (!next || next === previous) return;
    if (next === 'title' && this.context !== 'title') this.enterContext('title');
    else if (next === 'select' && this.context !== 'select') this.enterContext('select');
    else if (next === 'fight' && previous !== 'pause' && this.context !== 'fight') this.enterContext('fight');
  }

  enterContext(context) {
    this.context = context;
    if (context === 'title') {
      this.loadTrack(manifest.music.titleTrack, { restart: true });
    } else if (context === 'select') {
      this.loadTrack(manifest.music.versusTrack, { restart: true });
    } else if (context === 'fight') {
      const battles = manifest.music.battleTracks;
      this.battleCursor = (this.battleCursor + 1) % battles.length;
      this.loadTrack(battles[this.battleCursor], { restart: true });
    }
  }

  loadTrack(index, { restart = false } = {}) {
    const track = this.tracks[index];
    if (!track) return;
    const changed = this.index !== index || !this.music.src.endsWith(track.file);
    this.index = index;
    if (changed) {
      this.music.src = track.file;
    } else if (restart) {
      try { this.music.currentTime = 0; } catch { /* not loaded yet */ }
    }
    this.emit();
    if (this.unlocked && this.musicOn) this.playMusic();
  }

  playMusic() {
    if (!this.musicOn || this.index < 0) return;
    let promise;
    try {
      promise = this.music.play();
    } catch {
      this.blocked = true;
      this.emit();
      return;
    }
    if (promise && typeof promise.catch === 'function') {
      promise.catch((error) => {
        if (error && error.name === 'AbortError') return;
        this.blocked = true;
        this.emit();
      });
    }
  }

  handleEnded() {
    if (!this.musicOn) return;
    const track = this.tracks[this.index];
    if (this.context === 'title' && track && track.role === 'title') {
      try { this.music.currentTime = 0; } catch { /* ignore */ }
      this.playMusic();
      return;
    }
    if (this.context === 'select' && track && track.role === 'versus') {
      try { this.music.currentTime = 0; } catch { /* ignore */ }
      this.playMusic();
      return;
    }
    this.selectTrack((this.index + 1) % this.tracks.length);
  }

  selectTrack(index) {
    const next = Number(index);
    if (!Number.isInteger(next) || !this.tracks[next]) return;
    this.loadTrack(next, { restart: true });
  }

  stepTrack(delta) {
    if (!this.tracks.length) return;
    const base = this.index < 0 ? 0 : this.index;
    this.selectTrack((base + delta + this.tracks.length) % this.tracks.length);
  }

  toggleMusic() {
    if (!this.unlocked) {
      this.musicOn = true;
      this.unlocked = true;
      if (this.index < 0) this.enterContext('title');
      else this.playMusic();
      this.emit();
      return;
    }
    if (this.musicOn) {
      this.musicOn = false;
      this.music.pause();
    } else {
      this.musicOn = true;
      this.playMusic();
    }
    this.emit();
  }

  /* ---------- voice lines ---------- */

  setVoicesOn(on) {
    this.voicesOn = Boolean(on);
    if (!this.voicesOn) {
      for (const voice of this.activeVoices) {
        try { voice.pause(); } catch { /* ignore */ }
      }
      this.activeVoices.clear();
    }
    this.emit();
  }

  toggleVoices() {
    this.setVoicesOn(!this.voicesOn);
  }

  pickVoiceFile(fighterId, kind) {
    const packId = this.fighterVoices[fighterId];
    const pack = packId ? this.packs[packId] : null;
    if (!pack) return null;
    const order = VOICE_FALLBACKS[kind] || [kind];
    for (const category of order) {
      const files = pack.files[category];
      if (!files || !files.length) continue;
      const key = `${packId}:${category}`;
      const cursor = this.voiceCursor.get(key) || 0;
      this.voiceCursor.set(key, (cursor + 1) % files.length);
      return { pack, file: files[cursor] };
    }
    return null;
  }

  playVoice(fighterId, kind = 'special') {
    if (!this.voicesOn || !this.unlocked) return false;
    const picked = this.pickVoiceFile(fighterId, kind);
    if (!picked) return false;
    const now = performance.now();
    const key = `${fighterId}:${kind}`;
    const gap = VOICE_GAP_MS[kind] ?? 300;
    if (now - (this.lastVoice.get(key) ?? -Infinity) < gap) return false;
    if (this.activeVoices.size >= MAX_VOICES) return false;
    this.lastVoice.set(key, now);

    const voice = new Audio(`${picked.pack.dir}/${picked.file}`);
    voice.preload = 'auto';
    voice.volume = VOICE_VOLUME;
    this.activeVoices.add(voice);
    const cleanup = () => { this.activeVoices.delete(voice); };
    voice.addEventListener('ended', cleanup, { once: true });
    voice.addEventListener('error', cleanup, { once: true });
    let promise;
    try {
      promise = voice.play();
    } catch {
      cleanup();
      return false;
    }
    if (promise && typeof promise.catch === 'function') promise.catch(cleanup);
    return true;
  }
}

export const audio = new AudioDirector();
export const DBZ_ASSETS = manifest;
