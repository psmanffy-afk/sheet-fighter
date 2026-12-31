// Match simulation: fighter states, command moves, cancels, juggles, tag teams,
// training dummy behaviour, projectiles, KO/win poses and drawing.
// Runs on a fixed 60 Hz step so hit windows line up with animation frames.
// Command buffer parsing lives in commands.js and follows Ikemen-GO style
// numpad motions. Shake follows Ikemen-GO envShake: a timed impulse with a
// decaying sine envelope, rather than a per-frame random jump.

import { RULES } from './data.js';
import {
  createInputBuffer,
  resetInputBuffer,
  recordInput,
  matchCommand,
  consumePress,
} from './commands.js';
import { drawFrame } from './sprites.js';

export const VIEW_W = 640;
export const VIEW_H = 360;
export const STAGE_W = 1600;

const KO_HOLD_TICKS = 108;
const RUN_AFTER_TICKS = 24;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const sign = (v) => (v < 0 ? -1 : 1);

function overlap(a, b) {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
}

// Cached soft glow sprite and combo-text gradients. Creating a radial gradient
// every frame, or using ctx.shadowBlur / ctx.filter, costs a lot on software
// canvases; both effects are rendered once and reused.
const glowCache = new Map();
function glowSprite(rgb) {
  let sprite = glowCache.get(rgb);
  if (sprite) return sprite;
  const size = 128;
  sprite = document.createElement('canvas');
  sprite.width = size;
  sprite.height = size;
  const g = sprite.getContext('2d');
  const grad = g.createRadialGradient(size / 2, size / 2, 2, size / 2, size / 2, size / 2);
  grad.addColorStop(0, `rgba(${rgb}, 0.9)`);
  grad.addColorStop(0.45, `rgba(${rgb}, 0.38)`);
  grad.addColorStop(1, `rgba(${rgb}, 0)`);
  g.fillStyle = grad;
  g.fillRect(0, 0, size, size);
  glowCache.set(rgb, sprite);
  return sprite;
}
function drawGlow(ctx, cx, cy, w, h, rgb) {
  ctx.drawImage(glowSprite(rgb), cx - w / 2, cy - h / 2, w, h);
}
const comboFillCache = new Map();
function comboTextFill(ctx, hitFont) {
  let cache = comboFillCache.get(ctx);
  if (!cache) {
    cache = new Map();
    comboFillCache.set(ctx, cache);
  }
  let grad = cache.get(hitFont);
  if (!grad) {
    grad = ctx.createLinearGradient(0, -hitFont * 0.8, 0, 4);
    grad.addColorStop(0, '#fffdf2');
    grad.addColorStop(0.52, '#ffe08a');
    grad.addColorStop(1, '#ff8a1f');
    cache.set(hitFont, grad);
  }
  return grad;
}

export class Fighter {
  constructor(char, sprites, x, facing, side, slot = 0) {
    this.char = char;
    this.sprites = sprites;
    this.side = side;
    this.slot = slot;
    this.startX = x;
    this.facing = facing;
    this.reset(x, facing);
  }

  reset(x, facing) {
    this.x = x;
    this.y = 0;
    this.vx = 0;
    this.vy = 0;
    this.facing = facing;
    this.maxHp = RULES.maxHealth;
    this.hp = this.maxHp;
    this.meter = RULES.startMeter;
    this.state = 'idle';
    this.attack = null;
    this.hitstun = 0;
    this.blockstun = 0;
    this.guarding = false;
    this.grounded = true;
    this.combo = 0;
    this.comboT = 0;
    this.comboDamage = 0;
    this.comboPop = 0;
    this.juggleHits = 0;
    this.animName = 'idle';
    this.anim = this.sprites.anims.idle;
    this.animT = 0;
    this.frame = 0;
    this.animDone = false;
    this.flash = 0;
    this.inputBuf = createInputBuffer();
    this.airAttackUsed = false;
    this.tagCooldown = 0;
    this.invuln = 0;
    this.lastHitBy = null;
    this.tauntT = 0;
    this.walkT = 0;
  }

  setAnim(name) {
    const anim = this.sprites.anims[name];
    if (!anim) return;
    this.anim = anim;
    this.animName = name;
    this.animT = 0;
    this.frame = 0;
    this.animDone = false;
  }

  press(input, prev, action) {
    return Boolean(input[action]) && !(prev && prev[action]);
  }

  hurtbox() {
    const height = this.char.bodyHeight;
    return { x: this.x - this.char.bodyWidth / 2, y: this.y - height, w: this.char.bodyWidth, h: height };
  }

  hitbox() {
    if (!this.attack || !this.attack.move.box) return null;
    const b = this.attack.move.box;
    const center = this.x + this.facing * b.cx;
    return { x: center - b.w / 2, y: this.y + b.cy - b.h / 2, w: b.w, h: b.h };
  }
}

export class Match {
  constructor({ stage, roster = null, teams = null, spritesById, mode = 'cpu', training = null, label = '', onMatchEnd = () => {} }) {
    this.stage = stage;
    this.mode = mode;
    this.label = label;
    this.training = mode === 'training'
      ? { dummy: 'idle', refill: true, hitboxes: false, ...(training || {}) }
      : null;
    this.onMatchEnd = onMatchEnd;
    this.roundsToWin = mode === 'training' ? 999 : RULES.roundsToWin;

    const make = (char, x, facing, side, slot) => {
      const sprites = spritesById[char.id];
      if (!sprites) throw new Error(`Missing sprites for ${char.id}`);
      return new Fighter(char, sprites, x, facing, side, slot);
    };
    this.teams = { p1: [], p2: [] };
    if (teams) {
      teams.p1.forEach((char, i) => this.teams.p1.push(make(char, i === 0 ? 620 : 688, 1, 'p1', i)));
      teams.p2.forEach((char, i) => this.teams.p2.push(make(char, i === 0 ? 1010 : 952, -1, 'p2', i)));
    } else {
      const [a, b] = roster;
      this.teams.p1.push(make(a, 620, 1, 'p1', 0));
      this.teams.p2.push(make(b, 1010, -1, 'p2', 0));
    }
    this.active = { p1: 0, p2: 0 };
    this.fighters = [this.teams.p1[0], this.teams.p2[0]];
    this.wins = { p1: 0, p2: 0 };
    this.round = 1;
    this.projectiles = [];
    this.sparks = [];
    this.hitstop = 0;
    this.shakeState = null;
    this.cameraX = 480;
    this.phase = 'intro';
    this.phaseT = 0;
    this.banner = null;
    this.result = null;
    this.timeFrames = RULES.roundSeconds * 60;
    this.timeUp = false;
    this.step = 0;
    this.stats = {
      projectilesSpawned: 0,
      hits: 0,
      blocks: 0,
      tags: 0,
      kos: 0,
      maxCombo: 0,
      juggleHits: 0,
      cancels: 0,
      usedMoves: {},
    };
    this.trainingLog = { lastCombo: 0, lastDamage: 0 };
    if (this.mode === 'training') {
      this.phase = 'fight';
      this.phaseT = 0;
      this.banner = null;
    }
  }

  resetRound() {
    for (const side of ['p1', 'p2']) {
      this.teams[side].forEach((f, i) => {
        f.reset(side === 'p1' ? (i === 0 ? 620 : 688) : (i === 0 ? 1010 : 952), side === 'p1' ? 1 : -1);
      });
      this.active[side] = 0;
    }
    this.fighters = [this.teams.p1[0], this.teams.p2[0]];
    this.projectiles = [];
    this.sparks = [];
    this.hitstop = 0;
    this.shakeState = null;
    this.timeFrames = this.mode === 'training' ? Infinity : RULES.roundSeconds * 60;
    this.timeUp = false;
    if (this.mode === 'training') {
      this.phase = 'fight';
      this.phaseT = 0;
      this.banner = null;
      this.resetTraining();
      return;
    }
    this.phase = 'intro';
    this.phaseT = 0;
    this.banner = { text: `ROUND ${this.round}`, sub: '', tone: 'amber', t: 0 };
    for (const f of this.fighters) {
      f.state = 'intro';
      f.setAnim('intro');
    }
  }

  newMatch() {
    this.wins = { p1: 0, p2: 0 };
    this.round = 1;
    this.result = null;
    this.resetRound();
  }

  resetTraining() {
    if (this.mode !== 'training') return;
    this.fighters[0].reset(760, 1);
    this.fighters[1].reset(856, -1);
    this.fighters[0].meter = RULES.maxMeter;
    this.fighters[1].meter = RULES.maxMeter;
    this.fighters[0].hp = RULES.maxHealth;
    this.fighters[1].hp = RULES.maxHealth;
    this.projectiles = [];
    this.sparks = [];
    this.hitstop = 0;
    this.shakeState = null;
    this.phase = 'fight';
    this.phaseT = 0;
    this.banner = null;
    this.trainingLog = { lastCombo: 0, lastDamage: 0 };
  }

  startFight() {
    this.phase = 'fight';
    this.phaseT = 0;
    this.banner = null;
    for (const f of this.fighters) {
      if (f.state !== 'intro') continue;
      f.state = 'idle';
      f.setAnim('idle');
    }
  }

  // ---------- animation ----------

  advanceAnim(f) {
    const anim = f.anim;
    // KO and win poses always play once and hold their final frame for every
    // fighter, even if the source animation was authored as a loop.
    const holdAnim = f.animName === 'win' || f.animName === 'ko' || anim.hold;
    const loop = Boolean(anim.loop) && !holdAnim;
    if (Array.isArray(anim.holds) && anim.holds.length) {
      const totalTicks = anim.holds.reduce((a, b) => a + b, 0);
      f.animT += 1 / 60;
      let tick = Math.floor(f.animT * 60);
      if (tick >= totalTicks) {
        if (loop) {
          f.animT %= totalTicks / 60;
          tick %= totalTicks;
        } else {
          f.animT = totalTicks / 60 - 0.0001;
          f.animDone = true;
          tick = totalTicks - 1;
        }
      }
      let acc = 0;
      let frame = anim.frames.length - 1;
      for (let i = 0; i < anim.holds.length && i < anim.frames.length; i += 1) {
        if (tick < acc + anim.holds[i]) {
          frame = i;
          break;
        }
        acc += anim.holds[i];
      }
      f.frame = clamp(frame, 0, anim.frames.length - 1);
      return;
    }
    const total = anim.frames.length / anim.fps;
    f.animT += 1 / 60;
    if (f.animT >= total) {
      if (loop) {
        f.animT %= total;
      } else {
        f.animT = total - 0.0001;
        f.animDone = true;
      }
    }
    f.frame = clamp(Math.floor(f.animT * anim.fps), 0, anim.frames.length - 1);
  }

  // ---------- screen shake (Ikemen envShake style) ----------

  addShake(amp, dur = 10, freq = 1) {
    const cur = this.shakeState;
    const currentAmp = cur ? cur.amp * (1 - cur.t / cur.dur) : 0;
    if (amp >= currentAmp * 0.85) {
      this.shakeState = { t: 0, dur: Math.max(2, dur), amp, freq, phase: (this.step % 13) * 0.37 };
    }
  }

  updateShake() {
    const s = this.shakeState;
    if (!s) return;
    s.t += 1;
    if (s.t >= s.dur) this.shakeState = null;
  }

  shakeOffset() {
    const out = this._shake || (this._shake = { x: 0, y: 0 });
    const s = this.shakeState;
    if (!s) {
      out.x = 0;
      out.y = 0;
      return out;
    }
    const k = Math.max(0, 1 - s.t / s.dur);
    const p = this.step * 0.82 * s.freq + s.phase;
    out.x = Math.round(Math.sin(p * 1.9) * s.amp * k);
    out.y = Math.round(Math.cos(p * 2.7) * s.amp * 0.62 * k);
    return out;
  }

  // ---------- input & command resolution ----------

  recordInputs(inputs, prevInputs) {
    for (const f of this.fighters) {
      if (!f || f.state === 'ko') continue;
      const foe = this.fighters[0] === f ? this.fighters[1] : this.fighters[0];
      if (foe && f.grounded && ['idle', 'walk', 'back', 'taunt', 'crouch'].includes(f.state) && Math.abs(foe.x - f.x) > 2) {
        f.facing = sign(foe.x - f.x);
      }
      const side = f.side;
      recordInput(f.inputBuf, inputs[side] || {}, f.facing, this.step, (prevInputs && prevInputs[side]) || {});
    }
  }

  canCancel(f, cur, next, { connected, blocked }) {
    if (!next || cur.id === next.id) return false;
    if (cur.type === 'super') return false;
    if (next.cost && f.meter < next.cost) return false;
    if (next.type === 'super') return Boolean(connected) && !blocked;
    if (next.type === 'special') {
      if (cur.type === 'normal' || cur.type === 'command') return connected || blocked;
      // Specials can cancel into another special on hit only (for launch
      // juggles); the rising move cannot chain into itself.
      if (cur.type === 'special') return Boolean(connected) && !blocked && !(cur.id === 'rising' && next.id === 'rising');
      return false;
    }
    if (cur.type !== 'normal') return false;
    if (!connected || blocked) return false;
    return (next.chainRank ?? 0) > (cur.chainRank ?? 0);
  }

  findMoveForInput(f, { cancelFrom = null, connected = false, blocked = false } = {}) {
    const order = f.char.moveOrder || Object.keys(f.char.moves);
    for (const id of order) {
      const move = f.char.moves[id];
      if (!move || !move.cmd) continue;
      if (cancelFrom && id === cancelFrom.id) continue;
      if (move.cost && f.meter < move.cost) continue;
      if (cancelFrom && !this.canCancel(f, cancelFrom, move, { connected, blocked })) continue;
      const matched = matchCommand(f.inputBuf, move.cmd, this.step);
      if (!matched) continue;
      return { id, move, pressTick: matched.tick, button: matched.button };
    }
    return null;
  }

  startAttack(f, id, { pressTick = null, fromInput = false } = {}) {
    const move = f.char.moves[id];
    if (!move) return false;
    if (move.cost && f.meter < move.cost) return false;
    if (!f.sprites.anims[move.anim]) return false;
    if (move.cost) f.meter = Math.max(0, f.meter - move.cost);
    if (fromInput && pressTick != null) consumePress(f.inputBuf, pressTick);
    const canceling = f.state === 'attack' && f.attack;
    if (canceling) this.stats.cancels += 1;
    f.guarding = false;
    f.hitstun = 0;
    f.blockstun = 0;
    f.state = 'attack';
    f.attack = {
      id,
      move,
      connected: false,
      blocked: false,
      spawned: false,
      startTick: this.step,
      lastHitTick: -99,
      hitCount: 0,
    };
    f.setAnim(move.anim);
    f.vx = f.grounded ? 0 : f.vx * 0.85;
    if (move.lunge && f.grounded) f.vx = f.facing * move.lunge;
    this.stats.usedMoves[id] = (this.stats.usedMoves[id] || 0) + 1;
    if (this.training) this.trainingLog.lastMove = id;
    return true;
  }

  startTaunt(f) {
    f.state = 'taunt';
    f.attack = null;
    f.guarding = false;
    f.vx = 0;
    f.tauntT = 0;
    f.setAnim('taunt');
  }

  // ---------- tag team helpers ----------

  swapToLiving(side, force = false) {
    const team = this.teams[side];
    if (team.length < 2) return false;
    const idx = side === 'p1' ? 0 : 1;
    const cur = this.fighters[idx];
    let next = -1;
    for (let i = 0; i < team.length; i += 1) {
      if (i !== this.active[side] && team[i].hp > 0) {
        next = i;
        break;
      }
    }
    if (next < 0) return false;
    const incoming = team[next];
    cur.attack = null;
    cur.vx = 0;
    cur.tagCooldown = RULES.tagSwitchCooldown;
    cur.state = cur.hp > 0 ? 'idle' : 'ko';
    if (cur.hp > 0) cur.setAnim('idle');
    this.active[side] = next;
    this.fighters[idx] = incoming;
    const foe = this.fighters[idx === 0 ? 1 : 0];
    const shift = force ? 0 : (side === 'p1' ? -34 : 34);
    incoming.x = clamp(cur.x + shift, 70, STAGE_W - 70);
    incoming.y = 0;
    incoming.vx = 0;
    incoming.vy = 0;
    incoming.grounded = true;
    incoming.state = 'idle';
    incoming.attack = null;
    incoming.hitstun = 0;
    incoming.blockstun = 0;
    incoming.guarding = false;
    incoming.airAttackUsed = false;
    incoming.juggleHits = 0;
    incoming.facing = foe && foe.x < incoming.x ? -1 : 1;
    incoming.tagCooldown = RULES.tagSwitchCooldown;
    incoming.invuln = RULES.tagInvuln;
    incoming.setAnim('idle');
    resetInputBuffer(incoming.inputBuf);
    // A tag ends any old combo display; benched fighters do not tick timers.
    for (const f of [cur, incoming]) {
      f.combo = 0;
      f.comboT = 0;
      f.comboDamage = 0;
      f.comboPop = 0;
    }
    return true;
  }

  tryTag(f) {
    if (this.mode !== 'tag') return false;
    const side = f.side;
    if (this.teams[side].length < 2) return false;
    if (this.active[side] !== f.slot) return false;
    if (f.tagCooldown > 0 || f.invuln > 0 || !f.grounded) return false;
    if (['attack', 'hurt', 'ko', 'win', 'block'].includes(f.state)) return false;
    if (f.hitstun > 0 || f.blockstun > 0) return false;
    if (!this.teams[side].some((t, i) => i !== this.active[side] && t.hp > 0)) return false;
    if (!this.swapToLiving(side, false)) return false;
    this.stats.tags += 1;
    this.banner = { text: 'TAG IN!', sub: '', tone: 'amber', t: 0 };
    this.addShake(4, 10, 1);
    this.hitstop = Math.max(this.hitstop, 4);
    return true;
  }

  // ---------- fixed-step update ----------

  tick(inputs, prevInputs) {
    this.step += 1;
    this.phaseT += 1;
    this.updateShake();
    const inP1 = (inputs && inputs.p1) || {};
    let inP2 = (inputs && inputs.p2) || {};
    if (this.training && this.training.dummy === 'block' && this.fighters[1]) {
      // Hold away from P1 so the training dummy guards against any driver.
      inP2 = { [this.fighters[1].facing > 0 ? 'left' : 'right']: true };
    }
    const prev = prevInputs || {};

    if (this.phase === 'intro') {
      this.updateFighter(this.fighters[0], this.fighters[1], {}, {});
      this.updateFighter(this.fighters[1], this.fighters[0], {}, {});
      if (this.phaseT === 55) {
        this.banner = { text: 'FIGHT!', sub: '', tone: 'amber', t: 0 };
      }
      if (this.phaseT > 96) this.startFight();
      this.updateCamera();
      return;
    }

    if (this.phase === 'fight') {
      // Record inputs before hitstop so cancel motions pressed during freeze
      // stay buffered when the action resumes.
      this.recordInputs({ p1: inP1, p2: inP2 }, prev);
    }

    if (this.hitstop > 0) {
      this.hitstop -= 1;
      this.updateSparks();
      this.updateCamera();
      return;
    }

    if (this.phase === 'ko') {
      this.updateFighter(this.fighters[0], this.fighters[1], {}, {});
      this.updateFighter(this.fighters[1], this.fighters[0], {}, {});
      this.updateProjectiles();
      this.updateSparks();
      this.updateCamera();
      if (this.phaseT >= KO_HOLD_TICKS) this.resolveKoPhase();
      return;
    }

    if (this.phase === 'roundEnd') {
      for (const f of this.fighters) this.advanceAnim(f);
      this.updateSparks();
      this.updateCamera();
      if (this.phaseT === 90) {
        this.round += 1;
        this.resetRound();
      }
      return;
    }

    if (this.phase === 'matchEnd') {
      for (const f of this.fighters) this.advanceAnim(f);
      this.updateSparks();
      this.updateCamera();
      return;
    }

    // phase === 'fight'
    const [p1, p2] = this.fighters;
    this.updateFighter(p1, p2, inP1, prev.p1 || {});
    this.updateFighter(p2, p1, inP2, prev.p2 || {});
    this.separate();
    this.updateProjectiles();
    this.updateSparks();
    this.updateCamera();

    if (this.training) {
      this.updateTraining();
      return;
    }
    if (this.phase !== 'fight') return;

    this.timeFrames -= 1;
    if (this.timeFrames <= 0 && !this.timeUp) {
      this.timeUp = true;
      this.finishRound(true);
    }
  }

  updateTraining() {
    const [p1, p2] = this.fighters;
    p1.meter = RULES.maxMeter;
    p2.meter = RULES.maxMeter;
    if (this.training.refill) {
      for (const [f, foe] of [[p1, p2], [p2, p1]]) {
        if (f.hitstun > 0 || f.blockstun > 0 || f.state === 'attack' || f.state === 'hurt') continue;
        if (foe.comboT > 0) continue;
        if (f.hp < f.maxHp) f.hp = Math.min(f.maxHp, f.hp + (f === p2 ? 26 : 18));
      }
    }
    // Keep the dummy from staying stuck in a hurt state once a combo ends.
    if (this.training.dummy !== 'cpu' && p2.hitstun === 0 && p2.blockstun === 0 && p2.state === 'hurt') {
      p2.state = 'idle';
      p2.setAnim('idle');
    }
  }

  updateFighter(f, foe, input, prev) {
    if (f.comboT > 0) {
      f.comboT -= 1;
      if (f.comboT === 0) {
        if (this.training && f.side === 'p1' && f.combo > 0) {
          this.trainingLog.lastCombo = f.combo;
          this.trainingLog.lastDamage = f.comboDamage;
        }
        f.combo = 0;
        f.comboDamage = 0;
      }
    }
    if (f.comboPop > 0) f.comboPop -= 1;
    if (f.flash > 0) f.flash -= 1;
    if (f.tagCooldown > 0) f.tagCooldown -= 1;
    if (f.invuln > 0) f.invuln -= 1;

    if (this.phase === 'intro') {
      this.advanceAnim(f);
      return;
    }

    if (f.state === 'ko') {
      // KO pose holds its final frame while the body settles and slides.
      f.vx *= f.grounded ? 0.88 : 0.98;
      this.applyMotion(f);
      this.advanceAnim(f);
      return;
    }

    if (f.state === 'win') {
      f.vx = 0;
      this.advanceAnim(f);
      return;
    }

    if (this.phase !== 'fight') {
      this.advanceAnim(f);
      return;
    }

    if (f.hitstun > 0) {
      f.hitstun -= 1;
      f.state = 'hurt';
      if (f.animName !== 'hurt') f.setAnim('hurt');
      f.guarding = false;
      f.vx *= f.grounded ? 0.84 : 0.99;
      this.advanceAnim(f);
      this.applyMotion(f);
      if (f.grounded && f.hitstun <= 0) {
        f.state = 'idle';
        f.setAnim('idle');
        f.vx = 0;
      }
      return;
    }

    if (f.blockstun > 0) {
      f.blockstun -= 1;
      f.state = 'block';
      if (f.animName !== 'block') f.setAnim('block');
      const back = f.facing > 0 ? 'left' : 'right';
      f.guarding = Boolean(input[back]);
      f.vx *= f.grounded ? 0.78 : 0.95;
      this.advanceAnim(f);
      this.applyMotion(f);
      if (f.blockstun === 0 && f.grounded && f.state === 'block') {
        f.state = 'idle';
        f.setAnim('idle');
      }
      return;
    }

    if (f.state === 'taunt') {
      this.advanceAnim(f);
      f.vx *= 0.7;
      this.applyMotion(f);
      f.tauntT = (f.tauntT || 0) + 1;
      // Hold the finished taunt for at least one second so single-frame taunt
      // poses stay readable on screen instead of flashing past.
      if (f.animDone && f.tauntT >= 60) {
        f.tauntT = 0;
        f.state = 'idle';
        f.setAnim('idle');
      }
      return;
    }

    const toward = foe ? sign(foe.x - f.x) : f.facing;
    if (f.grounded && ['idle', 'walk', 'back', 'crouch'].includes(f.state) && Math.abs(foe.x - f.x) > 2) {
      f.facing = toward;
    }

    if (f.state === 'attack' && f.attack) {
      const atk = f.attack;
      const move = atk.move;
      this.advanceAnim(f);

      if (move.projectile && !atk.spawned) {
        const spawnFrame = move.spawnAt ?? 0;
        if (f.frame >= spawnFrame || f.animDone) {
          atk.spawned = true;
          this.spawnProjectile(f, move.projectile, move);
        }
      }

      if (move.hitFrames && move.hitFrames.length && move.box && !atk.connected) {
        const [activeFrom, activeTo] = move.hitFrames;
        if (f.frame >= activeFrom && f.frame <= activeTo) {
          const box = f.hitbox();
          if (box && foe && foe.state !== 'ko' && foe.invuln <= 0 && overlap(box, foe.hurtbox())) {
            this.resolveHit(f, foe, move, { attack: atk });
          }
        }
      }

      if (this.phase === 'fight' && (atk.connected || atk.blocked) && f.attack === atk) {
        const next = this.findMoveForInput(f, {
          cancelFrom: move,
          connected: atk.connected,
          blocked: atk.blocked,
        });
        if (next && this.startAttack(f, next.id, { pressTick: next.pressTick, fromInput: true })) {
          return;
        }
      }

      if (f.attack === atk) {
        if (f.animDone) {
          f.attack = null;
          if (f.grounded) {
            f.state = 'idle';
            f.setAnim('idle');
            f.vx = 0;
          } else {
            f.state = 'air';
            f.setAnim('jump');
          }
        } else {
          f.vx *= f.grounded ? 0.72 : 0.985;
          this.applyMotion(f);
        }
      }
      return;
    }

    if (!f.grounded) {
      if (!f.airAttackUsed) {
        const found = this.findMoveForInput(f, {});
        if (found && this.startAttack(f, found.id, { pressTick: found.pressTick, fromInput: true })) {
          f.airAttackUsed = true;
          return;
        }
      }
      this.advanceAnim(f);
      this.applyMotion(f);
      return;
    }

    const back = f.facing > 0 ? 'left' : 'right';
    const forward = f.facing > 0 ? 'right' : 'left';
    f.guarding = Boolean(input[back]);

    if (this.training && this.training.dummy === 'block' && f === this.fighters[1] && f.guarding) {
      // Training dummy guards in place instead of walking backwards out of range.
      f.vx = 0;
      if (f.state !== 'block' || f.animName !== 'block') {
        f.state = 'block';
        f.setAnim('block');
      }
      this.applyMotion(f);
      this.advanceAnim(f);
      return;
    }

    if (f.press(input, prev, 'up')) {
      f.vy = f.char.jumpPower;
      f.grounded = false;
      f.y = -1;
      f.state = 'air';
      f.airAttackUsed = false;
      f.setAnim('jump');
      f.vx = (input[forward] ? f.facing : input[back] ? -f.facing : 0) * 2.3;
      this.applyMotion(f);
      return;
    }

    if (f.press(input, prev, 'taunt')) {
      this.startTaunt(f);
      return;
    }

    if (f.press(input, prev, 'tag') || (this.mode === 'tag' && input.tag && !prev.tag)) {
      if (this.tryTag(f)) return;
    }

    const found = this.findMoveForInput(f, {});
    if (found) {
      if (this.startAttack(f, found.id, { pressTick: found.pressTick, fromInput: true })) return;
    }

    if (f.guarding) {
      f.vx = -f.facing * f.char.backSpeed;
      f.state = 'back';
      if (f.animName !== 'back') f.setAnim('back');
    } else if (input[forward]) {
      f.vx = f.facing * f.char.walkSpeed;
      f.state = 'walk';
      if (f.animName !== 'run') {
        if (f.animName !== 'walk') {
          f.walkT = 0;
          f.setAnim('walk');
        }
        f.walkT += 1;
        if (f.walkT > RUN_AFTER_TICKS && f.sprites.anims.run) f.setAnim('run');
      }
    } else if (input.down && !input.up) {
      f.vx *= 0.6;
      f.state = 'crouch';
      if (f.animName !== 'crouch') f.setAnim('crouch');
    } else {
      f.vx *= 0.6;
      if (f.state !== 'idle') {
        f.state = 'idle';
        f.setAnim('idle');
      }
    }
    this.applyMotion(f);
    this.advanceAnim(f);
  }

  applyMotion(f) {
    f.x = clamp(f.x + f.vx, 70, STAGE_W - 70);
    if (!f.grounded) {
      f.y += f.vy;
      f.vy += f.char.gravity;
      if (f.y >= 0) {
        f.y = 0;
        f.vy = 0;
        f.grounded = true;
        f.airAttackUsed = false;
        f.juggleHits = 0;
        if (f.state === 'air') {
          f.state = 'idle';
          f.setAnim('idle');
          f.vx = 0;
        } else if (f.state === 'attack') {
          f.attack = null;
          f.state = 'idle';
          f.setAnim('idle');
          f.vx = 0;
        } else if (f.state === 'hurt') {
          f.hitstun = Math.max(f.hitstun, 8);
          f.vx *= 0.55;
        }
      }
    } else {
      f.y = 0;
    }
  }

  resolveHit(attacker, defender, move, { attack = null } = {}) {
    if (defender.invuln > 0) return;
    const fromRight = attacker.x < defender.x;
    const dirPush = fromRight ? 1 : -1;
    const sparkX = (attacker.x + defender.x) / 2 + (fromRight ? 6 : -6);
    const sparkY = defender.y - (move.box ? -move.box.cy * 0.86 : 96);
    const canBlock = !move.unblockable && !move.grab
      && defender.guarding && defender.grounded
      && defender.state !== 'attack' && defender.state !== 'hurt';

    if (canBlock) {
      const chip = Math.max(1, Math.round(move.damage * RULES.chipFactor));
      defender.hp = Math.max(1, defender.hp - chip);
      defender.blockstun = Math.max(8, move.blockstun || 12);
      defender.state = 'block';
      defender.setAnim('block');
      defender.vx = dirPush * (move.type === 'super' ? 4.0 : 2.5);
      defender.meter = clamp(defender.meter + 4, 0, RULES.maxMeter);
      attacker.meter = clamp(attacker.meter + Math.max(1, Math.round((move.meter || 4) * 0.5)), 0, RULES.maxMeter);
      attacker.vx = -dirPush * 1.2;
      this.hitstop = Math.max(this.hitstop, Math.min(5, move.hitstop || 4));
      this.sparks.push({ x: sparkX, y: sparkY, t: 0, life: 12, kind: 'block' });
      this.addShake(1.5 + (move.type === 'super' ? 3 : 0), 6, 1.2);
      if (attack) attack.blocked = true;
      this.stats.blocks += 1;
      return;
    }

    const prevCombo = attacker.comboT > 0 ? attacker.combo : 0;
    const combo = prevCombo + 1;
    const scale = Math.max(0.55, 1 - 0.08 * prevCombo);
    const damage = Math.max(1, Math.round(move.damage * scale));
    const airborne = !defender.grounded;
    const juggling = airborne || Boolean(move.launch || move.grab || move.knockdown);

    defender.hp = this.training
      ? Math.max(1, defender.hp - damage)
      : Math.max(0, defender.hp - damage);
    defender.state = 'hurt';
    defender.hitstun = move.hitstun || 16;
    defender.setAnim('hurt');
    defender.flash = 5;
    defender.guarding = false;
    defender.combo = 0;
    defender.comboT = 0;
    defender.comboDamage = 0;
    defender.lastHitBy = attacker.side;
    resetInputBuffer(defender.inputBuf);

    const wantsLaunch = Boolean(move.launch || move.grab || move.knockdown);
    const atJuggleCap = defender.juggleHits >= RULES.maxJuggle;
    if (wantsLaunch || airborne) {
      if (atJuggleCap && airborne) {
        // Juggle limit reached: keep the hit, but drop the victim to the floor.
        defender.hitstun = Math.min(defender.hitstun, 10);
        defender.vx = dirPush * 4.2;
        defender.vy = Math.max(defender.vy, 2.4);
      } else {
        defender.juggleHits += 1;
        this.stats.juggleHits += 1;
        if (defender.grounded) {
          defender.grounded = false;
          defender.y = -1;
          defender.airAttackUsed = false;
        }
        const vy = move.launchVy ?? (move.knockdown ? -4.0 : -3.0);
        defender.vy = move.grab ? vy : Math.min(defender.vy, vy);
        const push = move.grab ? 4.4 : move.type === 'super' ? 4.6 : move.type === 'special' ? 3.6 : move.damage >= 80 ? 3.2 : 2.3;
        defender.vx = dirPush * push;
        if (attack) attack.connected = true;
        if (attack) attack.lastHitTick = this.step;
      }
    } else if (!airborne) {
      const push = move.type === 'super' ? 4.4 : move.type === 'special' ? 3.4 : move.damage >= 80 ? 3.0 : 2.1;
      defender.vx = dirPush * push;
      if (attack) attack.connected = true;
      if (attack) attack.lastHitTick = this.step;
    } else if (!atJuggleCap) {
      // Air normal on an airborne target: pop slightly so the juggle continues.
      defender.juggleHits += 1;
      this.stats.juggleHits += 1;
      defender.vy = Math.min(defender.vy, -2.8);
      const push = 2.2;
      defender.vx = dirPush * push;
      if (attack) attack.connected = true;
      if (attack) attack.lastHitTick = this.step;
    }
    if (juggling && attack) attack.connected = true;

    attacker.combo = combo;
    attacker.comboT = 78;
    attacker.comboDamage += damage;
    attacker.comboPop = 8;
    this.stats.maxCombo = Math.max(this.stats.maxCombo, combo);
    this.stats.hits += 1;

    defender.meter = clamp(defender.meter + 5, 0, RULES.maxMeter);
    attacker.meter = clamp(attacker.meter + (move.meter || 0), 0, RULES.maxMeter);

    this.hitstop = Math.max(this.hitstop, move.hitstop || 5);
    const shakeAmp = move.shake ?? (move.type === 'super' ? 11 : move.type === 'special' ? 6 : move.damage >= 80 ? 4 : 2.2);
    this.addShake(shakeAmp, move.type === 'super' ? 24 : move.type === 'special' ? 14 : 9, 1);
    this.sparks.push({
      x: sparkX,
      y: sparkY,
      t: 0,
      life: move.type === 'super' ? 24 : 16,
      kind: move.type === 'super' ? 'super' : 'hit',
    });

    if (defender.hp <= 0 && !this.training) this.knockOut(defender);
  }

  knockOut(f) {
    if (f.state === 'ko') return;
    f.hp = 0;
    f.state = 'ko';
    f.hitstun = 0;
    f.blockstun = 0;
    f.attack = null;
    f.guarding = false;
    resetInputBuffer(f.inputBuf);
    f.setAnim('ko');
    f.vx = f.grounded ? -f.facing * 1.8 : sign(f.vx || 1) * 2.2;
    this.stats.kos += 1;
    if (f.grounded) f.vy = 0;
    if (this.phase === 'fight') {
      this.phase = 'ko';
      this.phaseT = 0;
      this.banner = { text: 'K.O.', sub: '', tone: 'red', t: 0 };
      this.hitstop = Math.max(this.hitstop, 10);
      this.addShake(12, 26, 1);
    } else {
      this.addShake(9, 20, 1);
    }
  }

  resolveKoPhase() {
    if (this.mode === 'tag') {
      const alive1 = this.teams.p1.some((f) => f.hp > 0);
      const alive2 = this.teams.p2.some((f) => f.hp > 0);
      if (alive1 && alive2) {
        if (this.fighters[0].hp <= 0) this.swapToLiving('p1');
        if (this.fighters[1].hp <= 0) this.swapToLiving('p2');
        this.phase = 'fight';
        this.phaseT = 0;
        this.banner = { text: 'TAG IN!', sub: '', tone: 'amber', t: 0 };
        this.hitstop = 6;
        this.addShake(4, 12, 1);
        return;
      }
    }
    this.finishRound(false);
  }

  // ---------- projectiles ----------

  spawnProjectile(f, spec, move = null) {
    if (!spec) return null;
    const anim = spec.anim ? f.sprites.anims[spec.anim] : null;
    if (!anim || !anim.frames.length) return null;
    const frames = anim.frames;
    const maxDim = Math.max(1, ...frames.map((fr) => Math.max(fr.w, fr.h)));
    const baseScale = (spec.scale ?? 1.2) * f.char.scale;
    const drawScale = Math.max(baseScale, (spec.forceSize ?? 0) / maxDim);
    const w = Math.max(26, Math.round(frames[0].w * drawScale * 0.82));
    const h = Math.max(26, Math.round(frames[0].h * drawScale * 0.82));
    const spawnX = f.x + f.facing * Math.max(36, f.char.bodyWidth * 0.95);
    const spawnY = -(f.char.bodyHeight * 0.68);
    const projectile = {
      owner: f,
      x: spawnX,
      y: spawnY,
      vx: f.facing * spec.speed,
      w,
      h,
      damage: spec.damage,
      hitstun: spec.hitstun ?? 22,
      blockstun: spec.blockstun ?? 14,
      hitstop: spec.hitstop ?? 6,
      meterOnHit: spec.meterOnHit ?? 0,
      anim,
      canvas: anim.canvas || f.sprites.canvas,
      drawScale,
      facing: f.facing,
      art: f.char.artFacing || 1,
      t: 0,
      life: 190,
      type: move ? move.type : 'special',
      launch: Boolean(move && move.launch && move.type === 'super'),
      launchVy: move && move.launchVy != null ? move.launchVy : -6.0,
      shake: move ? move.shake : undefined,
    };
    this.projectiles.push(projectile);
    this.stats.projectilesSpawned += 1;
    if (this.training) this.trainingLog.lastProjectile = spec.anim;
    return projectile;
  }

  updateProjectiles() {
    const alive = [];
    for (const p of this.projectiles) {
      p.x += p.vx;
      p.t += 1;
      p.life -= 1;
      if (p.life <= 0 || p.x < -100 || p.x > STAGE_W + 100) continue;
      const box = { x: p.x - p.w / 2, y: p.y - p.h / 2, w: p.w, h: p.h };

      let dead = false;
      for (const other of this.projectiles) {
        if (other === p || other.owner.side === p.owner.side || other.life <= 0) continue;
        const obox = { x: other.x - other.w / 2, y: other.y - other.h / 2, w: other.w, h: other.h };
        if (overlap(box, obox)) {
          p.life = 0;
          other.life = 0;
          this.sparks.push({ x: p.x, y: p.y, t: 0, life: 18, kind: 'hit' });
          this.addShake(3, 8, 1.2);
          dead = true;
          break;
        }
      }
      if (dead) continue;

      const foe = this.fighters.find((f) => f.side !== p.owner.side);
      if (foe && foe.state !== 'ko' && foe.invuln <= 0 && overlap(box, foe.hurtbox())) {
        this.resolveProjectileHit(p, foe);
        continue;
      }
      alive.push(p);
    }
    this.projectiles = alive;
  }

  resolveProjectileHit(p, foe) {
    if (foe.invuln > 0) return;
    const fromRight = p.vx < 0;
    const dirPush = fromRight ? 1 : -1;
    const canBlock = foe.guarding && foe.grounded && foe.state !== 'attack' && foe.state !== 'hurt';
    if (canBlock) {
      foe.hp = Math.max(1, foe.hp - Math.max(1, Math.round(p.damage * RULES.chipFactor)));
      foe.blockstun = Math.max(8, p.blockstun);
      foe.state = 'block';
      foe.setAnim('block');
      foe.vx = dirPush * 2.8;
      foe.meter = clamp(foe.meter + 4, 0, RULES.maxMeter);
      this.sparks.push({ x: p.x, y: p.y, t: 0, life: 12, kind: 'block' });
      this.hitstop = Math.max(this.hitstop, Math.min(4, p.hitstop));
      this.addShake(1.8, 6, 1.2);
      this.stats.blocks += 1;
      return;
    }

    const prevCombo = p.owner.comboT > 0 ? p.owner.combo : 0;
    const combo = prevCombo + 1;
    const scale = Math.max(0.55, 1 - 0.08 * prevCombo);
    const damage = Math.max(1, Math.round(p.damage * scale));
    foe.hp = this.training ? Math.max(1, foe.hp - damage) : Math.max(0, foe.hp - damage);
    foe.state = 'hurt';
    foe.hitstun = p.hitstun;
    foe.setAnim('hurt');
    foe.flash = 5;
    foe.guarding = false;
    foe.combo = 0;
    foe.comboT = 0;
    foe.comboDamage = 0;
    foe.lastHitBy = p.owner.side;
    resetInputBuffer(foe.inputBuf);

    const canJuggle = p.launch && foe.juggleHits < RULES.maxJuggle;
    if (canJuggle) {
      foe.juggleHits += 1;
      this.stats.juggleHits += 1;
      if (foe.grounded) {
        foe.grounded = false;
        foe.y = -1;
        foe.airAttackUsed = false;
      }
      foe.vy = Math.min(foe.vy, p.launchVy);
      foe.vx = dirPush * 4.2;
    } else {
      foe.vx = dirPush * (p.type === 'super' ? 4.4 : 3.4);
    }

    p.owner.combo = combo;
    p.owner.comboT = 78;
    p.owner.comboDamage += damage;
    p.owner.comboPop = 8;
    this.stats.maxCombo = Math.max(this.stats.maxCombo, combo);
    this.stats.hits += 1;
    foe.meter = clamp(foe.meter + 5, 0, RULES.maxMeter);
    p.owner.meter = clamp(p.owner.meter + p.meterOnHit, 0, RULES.maxMeter);
    this.hitstop = Math.max(this.hitstop, p.hitstop);
    this.addShake(p.shake ?? (p.type === 'super' ? 10 : 5.5), p.type === 'super' ? 20 : 10, 1);
    this.sparks.push({ x: p.x, y: p.y, t: 0, life: p.type === 'super' ? 24 : 18, kind: p.type === 'super' ? 'super' : 'hit' });
    if (foe.hp <= 0 && !this.training) this.knockOut(foe);
  }

  // ---------- round flow ----------

  enterWinPose(winner) {
    winner.attack = null;
    winner.hitstun = 0;
    winner.blockstun = 0;
    winner.guarding = false;
    winner.vx = 0;
    winner.vy = 0;
    winner.y = 0;
    winner.grounded = true;
    winner.state = 'win';
    winner.setAnim('win');
    const foe = this.fighters.find((f) => f.side !== winner.side);
    if (foe) winner.facing = foe.x >= winner.x ? 1 : -1;
    else winner.facing = winner.side === 'p1' ? 1 : -1;
  }

  ensureWinnerActive(side) {
    const idx = side === 'p1' ? 0 : 1;
    if (this.fighters[idx].hp <= 0) this.swapToLiving(side, true);
    return this.fighters[idx];
  }

  finishRound(timeUp = false) {
    if (this.phase === 'matchEnd') return;
    let winner = null;
    let draw = false;

    if (this.mode === 'tag') {
      const alive1 = this.teams.p1.some((f) => f.hp > 0);
      const alive2 = this.teams.p2.some((f) => f.hp > 0);
      if (!timeUp) {
        if (alive1 && !alive2) winner = this.ensureWinnerActive('p1');
        else if (!alive1 && alive2) winner = this.ensureWinnerActive('p2');
        else if (!alive1 && !alive2) draw = true;
        else {
          // Both teams still have a living fighter (should be rare here).
          if (this.fighters[0].hp <= 0) this.swapToLiving('p1', true);
          if (this.fighters[1].hp <= 0) this.swapToLiving('p2', true);
          this.phase = 'fight';
          this.phaseT = 0;
          this.banner = { text: 'TAG IN!', sub: '', tone: 'amber', t: 0 };
          return;
        }
      } else {
        const total = (side) => this.teams[side].reduce((sum, f) => sum + Math.max(0, f.hp), 0);
        const t1 = total('p1');
        const t2 = total('p2');
        if (t1 > t2) winner = this.ensureWinnerActive('p1');
        else if (t2 > t1) winner = this.ensureWinnerActive('p2');
        else draw = true;
      }
    } else {
      const [a, b] = this.fighters;
      if (timeUp) {
        if (a.hp > b.hp) winner = a;
        else if (b.hp > a.hp) winner = b;
        else draw = true;
      } else if (a.hp <= 0 && b.hp <= 0) {
        draw = true;
      } else if (a.hp <= 0) {
        winner = b;
      } else if (b.hp <= 0) {
        winner = a;
      } else {
        winner = a.hp >= b.hp ? a : b;
      }
    }

    const doubleKo = !timeUp && this.mode !== 'tag'
      && this.fighters[0].hp <= 0 && this.fighters[1].hp <= 0;

    if (winner) {
      this.wins[winner.side] += 1;
      this.enterWinPose(winner);
    } else {
      draw = true;
    }

    const tone = winner ? (winner.side === 'p1' ? 'amber' : 'red') : 'bone';
    this.banner = {
      text: doubleKo ? 'DOUBLE K.O.' : winner ? `${winner.char.name} TAKES ROUND ${this.round}` : timeUp ? 'TIME UP - DRAW' : 'DRAW',
      sub: doubleKo ? 'BOTH DOWN' : timeUp ? 'TIME UP' : '',
      tone,
      t: 0,
    };

    const p1Won = this.wins.p1 >= this.roundsToWin;
    const p2Won = this.wins.p2 >= this.roundsToWin;
    if (p1Won || p2Won) {
      const winSide = p1Won ? 'p1' : 'p2';
      const matchWinner = winner || this.ensureWinnerActive(winSide);
      this.enterWinPose(matchWinner);
      this.phase = 'matchEnd';
      this.phaseT = 0;
      this.timeUp = timeUp;
      this.result = { winner: winSide, wins: { ...this.wins }, rounds: this.round, mode: this.mode };
      this.banner = {
        text: winSide === 'p1' ? 'PLAYER 1 WINS' : (this.mode === 'cpu' || this.mode === 'tournament') ? 'YOU LOSE' : 'PLAYER 2 WINS',
        sub: `${this.wins.p1} - ${this.wins.p2}`,
        tone: winSide === 'p1' ? 'amber' : 'red',
        t: 0,
      };
      this.onMatchEnd(this.result);
      return;
    }

    if (draw && this.round >= 5) {
      this.phase = 'matchEnd';
      this.phaseT = 0;
      this.result = { winner: 'draw', wins: { ...this.wins }, rounds: this.round, mode: this.mode };
      this.banner = { text: 'DRAW MATCH', sub: `${this.wins.p1} - ${this.wins.p2}`, tone: 'bone', t: 0 };
      this.onMatchEnd(this.result);
      return;
    }

    this.phase = 'roundEnd';
    this.phaseT = 0;
  }

  separate() {
    const [a, b] = this.fighters;
    if (!a || !b || a.state === 'ko' || b.state === 'ko') return;
    if (!a.grounded || !b.grounded) return;
    const minDist = (a.char.pushWidth + b.char.pushWidth) / 2;
    const dx = b.x - a.x;
    const dist = Math.abs(dx);
    if (dist < minDist && dist > 0.01) {
      const push = (minDist - dist) / 2;
      const dir = sign(dx);
      a.x = clamp(a.x - dir * push, 70, STAGE_W - 70);
      b.x = clamp(b.x + dir * push, 70, STAGE_W - 70);
    }
  }

  updateCamera() {
    const [a, b] = this.fighters;
    const target = clamp((a.x + b.x) / 2 - VIEW_W / 2, 0, STAGE_W - VIEW_W);
    this.cameraX += (target - this.cameraX) * 0.16;
  }

  updateSparks() {
    const sparks = this.sparks;
    let write = 0;
    for (let read = 0; read < sparks.length; read += 1) {
      const spark = sparks[read];
      spark.t += 1;
      if (spark.t < spark.life) sparks[write++] = spark;
    }
    sparks.length = write;
  }

  timeLeft() {
    if (this.mode === 'training') return Infinity;
    return Math.max(0, Math.ceil(this.timeFrames / 60));
  }

  // ---------- drawing ----------

  drawFighter(ctx, f, cameraX) {
    const frame = f.anim.frames[f.frame] || f.anim.frames[0];
    const sx = f.x - cameraX;
    const groundY = this.stage.groundY;
    const scale = f.char.scale;

    const shadowAlpha = f.y < 0 ? 0.16 : 0.3;
    const shadowScale = f.y < 0 ? 0.7 : 1;
    ctx.fillStyle = `rgba(4, 8, 12, ${shadowAlpha})`;
    ctx.beginPath();
    ctx.ellipse(sx, groundY + 2, 34 * shadowScale, 7 * shadowScale, 0, 0, Math.PI * 2);
    ctx.fill();

    const feetY = groundY + f.y;
    const tweak = f.anim.tweak;
    const art = f.char.artFacing || 1;
    const sheet = f.anim.canvas || f.sprites.canvas;
    const px = sx + f.facing * tweak.dx;
    const py = feetY + tweak.dy;
    const baseAlpha = f.invuln > 0 ? 0.7 + 0.3 * Math.sin(this.step * 0.9) : 1;
    drawFrame(ctx, sheet, frame, px, py, scale, f.facing * art, baseAlpha);
    if (f.flash > 0) {
      // Hit flash: one additive re-draw at low alpha instead of ctx.filter,
      // which runs a slow full-sprite filter pass on software canvases.
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      drawFrame(ctx, sheet, frame, px, py, scale, f.facing * art, Math.min(0.8, 0.2 * f.flash));
      ctx.restore();
    }

    if (f.animName === 'block') {
      ctx.save();
      ctx.strokeStyle = 'rgba(140, 214, 255, 0.75)';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(sx + f.facing * 16, feetY - 70, 42, -1.25, 1.25);
      ctx.stroke();
      ctx.strokeStyle = 'rgba(140, 214, 255, 0.25)';
      ctx.lineWidth = 7;
      ctx.stroke();
      ctx.restore();
    }

    if (f.state === 'win') {
      ctx.save();
      ctx.globalAlpha = 0.55 + 0.3 * Math.sin(this.step * 0.12);
      drawGlow(ctx, sx, feetY - f.char.bodyHeight * 0.6, 230, 230, '255, 196, 80');
      ctx.restore();
    }

    const markerColor = f.side === 'p1' ? '#ffb020' : '#e0483c';
    ctx.fillStyle = markerColor;
    ctx.beginPath();
    const markerY = feetY - f.char.bodyHeight - 16;
    ctx.moveTo(sx - 6, markerY - 7);
    ctx.lineTo(sx + 6, markerY - 7);
    ctx.lineTo(sx, markerY + 2);
    ctx.closePath();
    ctx.fill();

    if (f.combo >= 2 && f.comboT > 0) {
      this.drawComboFlame(ctx, f, sx, feetY);
    }
  }

  // Procedural combo flame above the attacker's head. Its height, width and
  // hit number grow with the combo count, with a short pop on every new hit.
  drawComboFlame(ctx, f, sx, feetY) {
    const n = f.combo;
    if (n < 2) return;
    const pop = 1 + (f.comboPop > 0 ? f.comboPop * 0.024 : 0);
    const size = Math.min(82, (20 + Math.min(n, 20) * 2.8) * pop);
    const baseY = feetY - f.char.bodyHeight - 18;
    const width = size * 0.86;
    const t = this.step * 0.19 + f.x * 0.01;

    const flameLayer = (w, h, phase, fill) => {
      const sway = Math.sin(phase) * w * 0.2;
      const sway2 = Math.cos(phase * 1.63) * w * 0.14;
      ctx.beginPath();
      ctx.moveTo(sx - w * 0.5, baseY);
      ctx.bezierCurveTo(sx - w * 0.76, baseY - h * 0.3, sx - w * 0.3 + sway2, baseY - h * 0.48, sx - w * 0.2 + sway, baseY - h * 0.76);
      ctx.bezierCurveTo(sx - w * 0.08 + sway, baseY - h * 0.62, sx + w * 0.01, baseY - h * 0.86, sx + sway * 0.85, baseY - h);
      ctx.bezierCurveTo(sx + w * 0.1 + sway * 0.5, baseY - h * 0.8, sx + w * 0.18, baseY - h * 0.62, sx + w * 0.3 + sway2, baseY - h * 0.66);
      ctx.bezierCurveTo(sx + w * 0.36 + sway2, baseY - h * 0.46, sx + w * 0.76, baseY - h * 0.26, sx + w * 0.5, baseY);
      ctx.quadraticCurveTo(sx, baseY + w * 0.2, sx - w * 0.5, baseY);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    };

    ctx.save();
    drawGlow(ctx, sx, baseY - size * 0.72, width * 2.3, size * 2.7, '255, 112, 20');
    flameLayer(width * 1.08, size * 1.92, t, 'rgba(255, 92, 18, 0.94)');
    flameLayer(width * 0.78, size * 1.52, t + 1.3, 'rgba(255, 169, 32, 0.96)');
    flameLayer(width * 0.46, size * 1.06, t + 2.6, 'rgba(255, 246, 198, 0.96)');

    // Embers rising from the flame; more embers as the combo climbs.
    const embers = Math.min(8, 2 + Math.floor(n / 2));
    for (let i = 0; i < embers; i += 1) {
      const life = ((this.step * 1.35 + i * 17) % 44) / 44;
      const ex = sx + Math.sin(i * 2.1 + t + life * 3) * width * (0.35 + 0.4 * i / Math.max(1, embers));
      const ey = baseY - size * (0.55 + i * 0.1) - life * size * 1.15;
      ctx.globalAlpha = (1 - life) * 0.9;
      ctx.fillStyle = i % 2 ? '#ffd166' : '#ff7a1c';
      ctx.beginPath();
      ctx.arc(ex, ey, 2 + (i % 3), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    const hitFont = Math.round(Math.min(46, 24 + n * 1.7) * (f.comboPop > 0 ? 1 + f.comboPop * 0.018 : 1));
    const textY = baseY - size * 0.86;
    ctx.translate(sx, textY);
    ctx.textAlign = 'center';
    ctx.font = `400 ${hitFont}px Anton, Impact, sans-serif`;
    ctx.lineWidth = Math.max(4, hitFont * 0.16);
    ctx.strokeStyle = 'rgba(14, 7, 3, 0.95)';
    ctx.strokeText(String(n), 0, 0);
    ctx.fillStyle = comboTextFill(ctx, hitFont);
    ctx.fillText(String(n), 0, 0);
    ctx.font = '400 13px Anton, Impact, sans-serif';
    ctx.lineWidth = 3;
    ctx.strokeStyle = 'rgba(14, 7, 3, 0.95)';
    const label = n === 1 ? 'HIT' : 'HITS';
    ctx.strokeText(label, 0, 13);
    ctx.fillStyle = '#ffe9b0';
    ctx.fillText(label, 0, 13);
    ctx.restore();
  }

  drawProjectile(ctx, p, cameraX) {
    if (!p.anim || !p.anim.frames.length) return;
    const sx = p.x - cameraX;
    const sy = this.stage.groundY + p.y;
    const frameIndex = Math.floor((p.t * p.anim.fps) / 60) % p.anim.frames.length;
    const frame = p.anim.frames[frameIndex];
    const drawW = frame.w * p.drawScale;
    const drawH = frame.h * p.drawScale;
    ctx.save();
    // Cached soft glow and short trail behind the projectile art.
    const glowSpan = Math.max(drawW, drawH);
    drawGlow(ctx, sx, sy, glowSpan * 1.9, glowSpan * 1.4, p.type === 'super' ? '255, 214, 130' : '255, 150, 60');
    for (let i = 1; i <= 3; i += 1) {
      const tailX = sx - Math.sign(p.vx) * i * 12;
      ctx.globalAlpha = 0.2 - i * 0.045;
      ctx.fillStyle = '#ffb020';
      ctx.beginPath();
      ctx.ellipse(tailX, sy + Math.sin(p.t * 0.4 + i) * 3, drawW * 0.3, drawH * 0.26, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    ctx.translate(sx, sy);
    ctx.scale(p.facing, 1);
    ctx.imageSmoothingEnabled = p.drawScale < 1;
    ctx.drawImage(
      p.canvas || p.owner.sprites.canvas,
      frame.x, frame.y, frame.w, frame.h,
      -drawW / 2, -drawH / 2, drawW, drawH,
    );
    ctx.restore();
  }

  drawSparks(ctx, cameraX) {
    for (const s of this.sparks) {
      const p = s.t / s.life;
      const x = s.x - cameraX;
      const y = this.stage.groundY + s.y;
      const size = s.kind === 'super' ? 18 + p * 42 : s.kind === 'hit' ? 10 + p * 26 : 8 + p * 14;
      ctx.save();
      ctx.globalAlpha = 1 - p;
      if (s.kind === 'hit' || s.kind === 'super') {
        ctx.fillStyle = s.kind === 'super' ? '#fff3c4' : '#fff6d8';
        ctx.beginPath();
        for (let i = 0; i < 8; i += 1) {
          const angle = (i / 8) * Math.PI * 2;
          const r = i % 2 ? size * 0.45 : size;
          ctx.lineTo(x + Math.cos(angle) * r, y + Math.sin(angle) * r);
        }
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = s.kind === 'super' ? 'rgba(255, 96, 36, 0.9)' : 'rgba(255, 176, 32, 0.8)';
        ctx.beginPath();
        ctx.arc(x, y, size * 0.45, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.strokeStyle = '#8cd6ff';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(x, y, size, -0.9, 0.9);
        ctx.stroke();
      }
      ctx.restore();
    }
  }

  drawHitboxes(ctx, cameraX) {
    for (const f of this.fighters) {
      const hurt = f.hurtbox();
      ctx.save();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = 'rgba(96, 235, 140, 0.9)';
      ctx.fillStyle = 'rgba(96, 235, 140, 0.12)';
      ctx.fillRect(hurt.x - cameraX, this.stage.groundY + hurt.y, hurt.w, hurt.h);
      ctx.strokeRect(hurt.x - cameraX, this.stage.groundY + hurt.y, hurt.w, hurt.h);
      const pb = { x: f.x - f.char.pushWidth / 2, y: f.y - f.char.bodyHeight, w: f.char.pushWidth, h: f.char.bodyHeight };
      ctx.strokeStyle = 'rgba(110, 190, 255, 0.8)';
      ctx.strokeRect(pb.x - cameraX, this.stage.groundY + pb.y, pb.w, pb.h);
      if (f.state === 'attack' && f.attack && f.attack.move.box) {
        const [activeFrom, activeTo] = f.attack.move.hitFrames || [0, 0];
        const active = f.frame >= activeFrom && f.frame <= activeTo;
        const box = f.hitbox();
        if (box) {
          ctx.strokeStyle = active ? 'rgba(255, 70, 70, 0.95)' : 'rgba(255, 170, 70, 0.55)';
          ctx.fillStyle = active ? 'rgba(255, 70, 70, 0.22)' : 'rgba(255, 170, 70, 0.08)';
          ctx.fillRect(box.x - cameraX, this.stage.groundY + box.y, box.w, box.h);
          ctx.strokeRect(box.x - cameraX, this.stage.groundY + box.y, box.w, box.h);
        }
      }
      ctx.restore();
    }
  }

  drawTrainingOverlay(ctx) {
    if (!this.training) return;
    const [p1, p2] = this.fighters;
    ctx.save();
    ctx.font = '400 15px Anton, Impact, sans-serif';
    ctx.textAlign = 'left';
    const combo = p1.comboT > 0 ? p1.combo : this.trainingLog.lastCombo || 0;
    const dmg = p1.comboT > 0 ? p1.comboDamage : this.trainingLog.lastDamage || 0;
    const lines = [
      `TRAINING  ·  DUMMY: ${this.training.dummy.toUpperCase()}  ·  HITBOXES: ${this.training.hitboxes ? 'ON' : 'OFF'}`,
      `COMBO ${combo}   DAMAGE ${dmg}   DUMMY HP ${Math.round(p2.hp)} / ${p2.maxHp}   METER ${Math.round(p1.meter)}`,
    ];
    ctx.fillStyle = 'rgba(8, 12, 18, 0.68)';
    ctx.fillRect(10, VIEW_H - 48, VIEW_W - 20, 40);
    ctx.fillStyle = '#ffe9b0';
    ctx.fillText(lines[0], 18, VIEW_H - 31);
    ctx.fillStyle = '#9fe6ff';
    ctx.fillText(lines[1], 18, VIEW_H - 14);
    ctx.restore();
  }

  drawBanner(ctx) {
    if (!this.banner) return;
    const b = this.banner;
    b.t += 1;
    if (this.phase === 'fight' && (b.text === 'FIGHT!' || b.text === 'TAG IN!') && b.t > 45) {
      this.banner = null;
      return;
    }
    const color = b.tone === 'red' ? '#e0483c' : b.tone === 'bone' ? '#f4efe4' : '#ffb020';
    ctx.save();
    ctx.textAlign = 'center';
    let fontSize = 52;
    ctx.font = `400 ${fontSize}px Anton, Impact, sans-serif`;
    const width = ctx.measureText(b.text).width;
    if (width > VIEW_W - 80) {
      fontSize = Math.max(26, Math.floor(fontSize * (VIEW_W - 80) / width));
      ctx.font = `400 ${fontSize}px Anton, Impact, sans-serif`;
    }
    const boxWidth = Math.min(VIEW_W - 24, ctx.measureText(b.text).width + 52);
    const y = 150;
    ctx.fillStyle = 'rgba(8, 10, 14, 0.78)';
    ctx.fillRect(VIEW_W / 2 - boxWidth / 2, y - 52, boxWidth, b.sub ? 88 : 70);
    ctx.lineWidth = 6;
    ctx.strokeStyle = 'rgba(8, 10, 14, 0.9)';
    ctx.strokeText(b.text, VIEW_W / 2, y);
    ctx.fillStyle = color;
    ctx.fillText(b.text, VIEW_W / 2, y);
    if (b.sub) {
      ctx.font = '400 20px Anton, Impact, sans-serif';
      ctx.fillStyle = '#f4efe4';
      ctx.fillText(b.sub, VIEW_W / 2, y + 28);
    }
    ctx.restore();
  }

  draw(ctx) {
    const off = this.shakeOffset();
    const cameraX = Math.round(this.cameraX + off.x);
    this.stage.draw(ctx, cameraX);
    ctx.save();
    ctx.translate(0, off.y);
    const [first, second] = this.fighters;
    if (first.y <= second.y) {
      this.drawFighter(ctx, first, cameraX);
      this.drawFighter(ctx, second, cameraX);
    } else {
      this.drawFighter(ctx, second, cameraX);
      this.drawFighter(ctx, first, cameraX);
    }
    for (const p of this.projectiles) this.drawProjectile(ctx, p, cameraX);
    this.drawSparks(ctx, cameraX);
    if (this.training && this.training.hitboxes) this.drawHitboxes(ctx, cameraX);
    ctx.restore();
    this.drawTrainingOverlay(ctx);
    this.drawBanner(ctx);
  }
}
