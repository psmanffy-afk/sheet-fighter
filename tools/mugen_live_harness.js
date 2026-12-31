// Live browser harness for roster rows (M.U.G.E.N, KOFA and SFA3).
// Injected into the running preview page via DevTools; call:
//   window.__startMugenLive([{id, name}, ...])
// It selects each fighter through the real roster search and card click,
// skips the intro with Match.startFight(), checks the idle pose, presses all
// six normal keys (each must start its expected attack), then enters QCF+HP and
// double-QCF+HP as real KeyboardEvents (each must hit for 134/235 damage and
// spend 50/100 meter). Three 640x360 canvas JPEGs per fighter are uploaded.
//
// Live pose proof is separate: call
//   window.__startMugenPoseLive([{id, name}, ...], {collection: 'mugen'|'kofa'|'sfa'})
// It selects each fighter through the same roster UI, then checks the round
// intro, a real KeyS crouch, and a real KeyD walk->run transition. A canvas
// drawImage probe records the actual source rect of every rendered player-one
// frame, and a tick probe records state/anim/frame/walkT. It uploads
// intro/crouch/run JPEGs plus pose rows with the observed frames.
(() => {
  const COLLECTIONS = {
    mugen: { shotDir: 'shots/mugen/live', prefix: 'mugen-live' },
    kofa: { shotDir: 'shots/kofa/live', prefix: 'kofa-live' },
    sfa: { shotDir: 'shots/sfa/live', prefix: 'sfa-live' },
  };
  let ACTIVE_COLLECTION = 'mugen';
  function collectionConfig() {
    const cfg = COLLECTIONS[ACTIVE_COLLECTION];
    if (!cfg) throw new Error(`unknown collection: ${ACTIVE_COLLECTION}`);
    return cfg;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const raf2 = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const kd = (code) => document.dispatchEvent(new KeyboardEvent('keydown', { code, key: code, bubbles: true, cancelable: true }));
  const ku = (code) => document.dispatchEvent(new KeyboardEvent('keyup', { code, key: code, bubbles: true, cancelable: true }));
  const ALL_KEYS = ['KeyA', 'KeyD', 'KeyW', 'KeyS', 'KeyJ', 'KeyK', 'KeyL', 'KeyU', 'KeyI', 'KeyO', 'KeyT'];
  const releaseAll = () => { for (const code of ALL_KEYS) ku(code); };
  const NORMAL_KEYS = { lp: 'KeyJ', mp: 'KeyK', hp: 'KeyL', lk: 'KeyU', mk: 'KeyI', hk: 'KeyO' };
  let EXTRA_SPEC = null;

  // Shared derived-pose contract (also read by tools/pose_proof.py and the
  // Python live-proof verifier): base, maxFrames, effective fps, loop.
  async function loadExtraSpec() {
    if (EXTRA_SPEC) return EXTRA_SPEC;
    const res = await fetch('/tools/pose_rules.json', { cache: 'no-store' });
    if (!res.ok) throw new Error(`pose rules fetch HTTP ${res.status}`);
    const rules = await res.json();
    EXTRA_SPEC = rules.extra_poses;
    if (!EXTRA_SPEC) throw new Error('pose rules missing extra_poses');
    return EXTRA_SPEC;
  }

  function extraSpec(name) {
    const spec = EXTRA_SPEC && EXTRA_SPEC[name];
    if (!spec) throw new Error(`extra pose spec missing: ${name}`);
    return spec;
  }

  async function uploadData(name, blob) {
    window.__liveUploads.pending += 1;
    try {
      const res = await fetch(`/__relay?name=${encodeURIComponent(name)}&offset=0&truncate=1&collection=${encodeURIComponent(ACTIVE_COLLECTION)}`, { method: 'POST', body: blob });
      if (!res.ok) throw new Error(`upload ${name} HTTP ${res.status}`);
      window.__liveUploads.done += 1;
    } catch (err) {
      window.__liveUploads.errors.push(`${name}: ${err.message}`);
      throw err;
    } finally {
      window.__liveUploads.pending -= 1;
    }
  }

  async function uploadShot(id, kind, canvas) {
    const cfg = collectionConfig();
    const dataUrl = canvas.toDataURL('image/jpeg', 0.82);
    const blob = await (await fetch(dataUrl)).blob();
    await uploadData(`${cfg.prefix}_${id}_${kind}.jpg`, blob);
    return `${cfg.shotDir}/${cfg.prefix}_${id}_${kind}.jpg`;
  }

  async function uploadJson(name, value) {
    await uploadData(name, new Blob([JSON.stringify(value)], { type: 'application/json' }));
  }

  function uniqueDraws(draws) {
    const seen = new Set();
    const out = [];
    for (const d of draws) {
      const key = `${d.anim}|${d.frame}|${d.rect.join(',')}`;
      if (!seen.has(key)) {
        seen.add(key);
        out.push(d);
      }
    }
    return out;
  }

  function openProbe(m, p1, canvas) {
    const probe = {
      match: m,
      p1,
      canvas,
      sheet: p1.sprites ? p1.sprites.canvas : null,
      draws: [],
      ticks: [],
      recording: true,
    };
    window.__poseProbe = probe;
    return probe;
  }

  function closeProbe(probe) {
    if (probe) probe.recording = false;
    if (window.__poseProbe === probe) window.__poseProbe = null;
  }

  async function waitFor(predicate, timeoutMs, label) {
    const t0 = performance.now();
    while (performance.now() - t0 < timeoutMs) {
      if (predicate()) return;
      await new Promise((r) => requestAnimationFrame(r));
    }
    throw new Error(`timeout waiting for ${label}`);
  }

  async function ensureGameHooks() {
    const game = await import('/js/game.js');
    if (!game.Match.prototype.__livePatched) {
      const origTick = game.Match.prototype.tick;
      game.Match.prototype.tick = function patchedTick(...args) {
        window.__lastMatch = this;
        const out = origTick.apply(this, args);
        const probe = window.__poseProbe;
        if (probe && probe.recording && this === probe.match) {
          const f = probe.p1;
          probe.ticks.push({
            step: this.step,
            phase: this.phase,
            state: f.state,
            anim: f.animName,
            frame: f.frame,
            walkT: f.walkT,
            animDone: Boolean(f.animDone),
          });
        }
        return out;
      };
      game.Match.prototype.__livePatched = true;
    }
    if (!CanvasRenderingContext2D.prototype.__liveDrawPatched) {
      const proto = CanvasRenderingContext2D.prototype;
      const origDraw = proto.drawImage;
      proto.drawImage = function patchedDrawImage(...args) {
        const probe = window.__poseProbe;
        if (probe && probe.recording && this.canvas === probe.canvas
          && args[0] === probe.sheet && args.length >= 9) {
          const p1 = probe.p1;
          const anim = p1.anim;
          const frame = anim && anim.frames && anim.frames[p1.frame];
          if (frame && args[1] === frame.x && args[2] === frame.y
            && args[3] === frame.w && args[4] === frame.h) {
            const tr = this.getTransform();
            const dx = p1.x - probe.match.cameraX;
            if (Math.abs(tr.e - dx) < 36) {
              probe.draws.push({
                anim: p1.animName,
                frame: p1.frame,
                rect: [frame.x, frame.y, frame.w, frame.h],
              });
            }
          }
        }
        return origDraw.apply(this, args);
      };
      proto.__liveDrawPatched = true;
    }
  }

  function resetDuel(m, p1x, p2x, meter = 100) {
    m.resetRound();
    m.startFight();
    m.hitstop = 0;
    m.shake = 0;
    m.sparks = [];
    m.projectiles = [];
    m.banner = null;
    const p1 = m.fighters[0];
    const p2 = m.fighters[1];
    p1.x = p1x;
    p1.y = 0;
    p1.vx = 0;
    p1.vy = 0;
    p1.facing = 1;
    p1.hp = 1000;
    p1.meter = meter;
    p1.state = 'idle';
    p1.attack = null;
    p1.hitstun = 0;
    p1.blockstun = 0;
    p1.guarding = false;
    p1.grounded = true;
    p1.flash = 0;
    p1.combo = 0;
    p1.comboT = 0;
    p1.dirHistory = [];
    p1.setAnim('idle');
    p2.x = p2x;
    p2.y = 0;
    p2.vx = 0;
    p2.vy = 0;
    p2.facing = -1;
    p2.hp = 1000;
    p2.meter = 0;
    // A frozen long-hitstun dummy takes hits; KO state is excluded from the
    // current engine's hit collision and would make every damage check 0.
    p2.state = 'hurt';
    p2.attack = null;
    p2.hitstun = 9999;
    p2.blockstun = 0;
    p2.guarding = false;
    p2.grounded = true;
    p2.flash = 0;
    p2.setAnim('hurt');
    return { p1, p2 };
  }

  async function findCard(id) {
    for (let page = 0; page < 80; page += 1) {
      const cards = [...document.querySelectorAll('.fighter-card')];
      const card = cards.find((c) => c.dataset.id === id);
      if (card) return card;
      const next = document.getElementById('roster-next');
      if (!next || next.disabled) break;
      next.click();
      await sleep(15);
    }
    return null;
  }

  async function selectFighter(id, prevMatch) {
    const toSelect = document.getElementById('to-select');
    toSelect.click();
    await sleep(20);
    if (document.getElementById('panel-select').hidden) throw new Error('select panel hidden');
    const input = document.getElementById('roster-search');
    input.value = id;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    await sleep(10);
    const card = await findCard(id);
    if (!card) throw new Error(`card not found for ${id}`);
    const found = true;
    card.click();
    // Pick the same fighter for both sides before the CPU auto-pick fires:
    // the app debounces picks for 100 ms and its CPU timer is 320 ms.
    await sleep(160);
    const card2 = await findCard(id);
    if (!card2) throw new Error(`card disappeared for ${id}`);
    card2.click();
    const started = performance.now();
    while (performance.now() - started < 12000) {
      await sleep(12);
      const err = document.getElementById('panel-error');
      if (err && !err.hidden) throw new Error(`app error panel: ${document.getElementById('error-note').textContent}`);
      const m = window.__lastMatch;
      if (m && m !== prevMatch && m.fighters[0].char.id === id && m.fighters[1].char.id === id) {
        return { found, clicked: true, p1_match: true, match: m };
      }
    }
    throw new Error(`match did not start for ${id}`);
  }

  async function takePose(m, id, name, canvas) {
    const { p1 } = resetDuel(m, 600, 980, 100);
    const sprites = p1.sprites;
    const loaded = Boolean(sprites && sprites.canvas && sprites.canvas.width > 0
      && sprites.anims && sprites.anims.idle && sprites.anims.idle.frames.length > 0);
    await sleep(80);
    const t0 = p1.animT;
    const f0 = p1.frame;
    await sleep(85);
    const t1 = p1.animT;
    const f1 = p1.frame;
    const frameCount = loaded ? sprites.anims.idle.frames.length : 0;
    // A source idle can be a single static pose; animated is only true when
    // there are at least two frames and the live animation clock/frame moves.
    const animated = frameCount > 1 ? ((t1 !== t0) || (f1 !== f0)) : false;
    const hud = document.getElementById('name-p1').textContent.trim();
    const hudName = hud === name;
    await raf2();
    const shot = await uploadShot(id, 'pose', canvas);
    return { sprite_loaded: loaded, animated, frame_count: frameCount, hud_name: hudName, shot };
  }

  async function testNormal(m, code, expected) {
    const { p1 } = resetDuel(m, 880, 980, 100);
    await sleep(10);
    kd(code);
    let seen = false;
    const t0 = performance.now();
    while (performance.now() - t0 < 260) {
      await sleep(6);
      if (p1.attack && (p1.attack.id === expected || p1.attack.move?.id === expected)) { seen = true; break; }
    }
    ku(code);
    await sleep(5);
    releaseAll();
    return seen;
  }

  async function testMotion(m, kind, canvas, id) {
    const inputLabel = kind === 'special' ? '236+HP' : '236236+HP';
    let last = null;
    const moveId = kind === 'special' ? 'qcfP' : 'superP';
    const expectedMove = m.fighters[0].char.moves[moveId];
    const expectedCost = expectedMove?.cost ?? 0;
    const expectedDamage = expectedMove?.damage ?? 0;
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const { p1, p2 } = resetDuel(m, 880, 980, 100);
      await sleep(30);
      const hpBefore = p2.hp;
      const meterBefore = p1.meter;
      let attackName = null;
      if (kind === 'special') {
        kd('KeyS'); await sleep(35);
        kd('KeyD'); await sleep(35);
        ku('KeyS'); await sleep(35);
        kd('KeyL');
      } else {
        kd('KeyS'); await sleep(30);
        kd('KeyD'); await sleep(30);
        ku('KeyS'); await sleep(30);
        ku('KeyD'); await sleep(30);
        kd('KeyS'); await sleep(30);
        kd('KeyD'); await sleep(30);
        ku('KeyS'); await sleep(30);
        kd('KeyL');
      }
      const pressT = performance.now();
      let shotPromise = null;
      const attackKind = (atk) => (atk ? (atk.move?.type || atk.id) : null);
      while (performance.now() - pressT < 320) {
        if (!attackName && p1.attack) attackName = attackKind(p1.attack);
        if (shotPromise === null && p1.state === 'attack') {
          await raf2();
          shotPromise = uploadShot(id, kind, canvas);
        }
        if (p1.attack) break;
        await sleep(6);
      }
      if (!attackName && p1.attack) attackName = attackKind(p1.attack);
      ku('KeyL'); ku('KeyD'); ku('KeyS');
      if (shotPromise === null) {
        await raf2();
        shotPromise = uploadShot(id, kind, canvas);
      }
      const shot = await shotPromise;
      const hitT = performance.now();
      while (performance.now() - hitT < 900 && p2.hp >= hpBefore) await sleep(10);
      releaseAll();
      const meterAfter = p1.meter;
      const damage = Math.max(0, hpBefore - p2.hp);
      last = {
        input: inputLabel,
        triggered: attackName === kind,
        attack: attackName || 'none',
        meter_before: meterBefore,
        meter_after: meterAfter,
        cost: meterBefore - meterAfter,
        damage,
        shot,
      };
      const ok = last.triggered && attackName === kind
        && meterAfter === meterBefore - expectedCost
        && last.cost === expectedCost
        && damage === expectedDamage;
      if (ok) {
        await sleep(30);
        return last;
      }
      await sleep(60);
    }
    return last;
  }

  async function runOne(target, canvas) {
    const prevMatch = window.__lastMatch || null;
    const sel = await selectFighter(target.id, prevMatch);
    const m = sel.match;
    const pose = await takePose(m, target.id, target.name, canvas);
    const normals = {};
    for (const [move, code] of Object.entries(NORMAL_KEYS)) {
      normals[move] = await testNormal(m, code, move);
    }
    const special = await testMotion(m, 'special', canvas, target.id);
    const superMove = await testMotion(m, 'super', canvas, target.id);
    const liveMoves = m.fighters[0].char.moves;
    const specialSpec = liveMoves.qcfP;
    const superSpec = liveMoves.superP;
    const ok = sel.found && sel.clicked && sel.p1_match
      && pose.sprite_loaded && pose.hud_name && pose.frame_count >= 1
      && (pose.frame_count <= 1 || pose.animated)
      && Object.keys(normals).length === 6 && Object.values(normals).every(Boolean)
      && special.triggered && special.attack === 'special'
      && special.meter_before === 100 && special.meter_after === 100 - specialSpec.cost
      && special.cost === specialSpec.cost && special.damage === specialSpec.damage
      && superMove.triggered && superMove.attack === 'super'
      && superMove.meter_before === 100 && superMove.meter_after === 100 - superSpec.cost
      && superMove.cost === superSpec.cost && superMove.damage === superSpec.damage;
    return {
      fighter: target.id,
      name: target.name,
      balance_epoch: 'current-2026-12-16',
      select: { found: sel.found, clicked: sel.clicked, p1_match: sel.p1_match },
      pose,
      normals,
      special,
      super: superMove,
      verdict: ok ? 'MATCH' : 'FAIL',
    };
  }

  async function captureIntro(m, target, canvas) {
    const p1 = m.fighters[0];
    const sprites = p1.sprites;
    const anim = sprites && sprites.anims ? sprites.anims.intro : null;
    const spriteLoaded = Boolean(sprites && sprites.canvas && sprites.canvas.width > 0
      && anim && anim.frames && anim.frames.length > 0);
    const startedInIntro = m.phase === 'intro' && p1.state === 'intro' && p1.animName === 'intro';
    const probe = openProbe(m, p1, canvas);
    try {
      releaseAll();
      m.resetRound();
      const phase = m.phase;
      const state = p1.state;
      const animName = p1.animName;
      const animRef = p1.anim;
      await waitFor(() => probe.ticks.length >= 10 && probe.draws.some((d) => d.anim === 'intro'),
        1500, 'intro frame draw');
      await waitFor(() => probe.ticks.length >= 12, 500, 'intro ticks');
      const ticks = probe.ticks.slice();
      const draws = uniqueDraws(probe.draws.filter((d) => d.anim === 'intro'));
      const frameCount = anim ? anim.frames.length : 0;
      const spec = extraSpec('intro');
      const winFrames = sprites && sprites.anims && sprites.anims.win ? sprites.anims.win.frames.length : 0;
      const expectedFrameCount = spec.maxFrames ? Math.min(spec.maxFrames, winFrames) : winFrames;
      const animOk = Boolean(anim && animRef === anim && p1.anim === anim);
      const ticksOk = ticks.length >= 10 && ticks.every((t) => t.phase === 'intro' && t.state === 'intro'
        && t.anim === 'intro' && t.frame >= 0 && t.frame < frameCount);
      const timingOk = Boolean(anim && anim.fps === spec.fps && Boolean(anim.loop) === Boolean(spec.loop));
      const drawsOk = draws.length > 0 && draws.every((d) => d.anim === 'intro' && anim
        && d.frame >= 0 && d.frame < frameCount
        && d.rect[0] === anim.frames[d.frame].x && d.rect[1] === anim.frames[d.frame].y
        && d.rect[2] === anim.frames[d.frame].w && d.rect[3] === anim.frames[d.frame].h);
      await raf2();
      const shot = await uploadShot(target.id, 'intro', canvas);
      const stillIntro = m.phase === 'intro' && p1.state === 'intro' && p1.animName === 'intro';
      m.startFight();
      await raf2();
      const returnedIdle = p1.state === 'idle' && p1.animName === 'idle';
      const ok = spriteLoaded && startedInIntro && animOk && phase === 'intro' && state === 'intro'
        && animName === 'intro' && frameCount >= 1 && frameCount === expectedFrameCount
        && ticksOk && timingOk && drawsOk && stillIntro && returnedIdle;
      return {
        phase, state, anim: animName, started_in_intro: startedInIntro,
        sprite_loaded: spriteLoaded, frame_count: frameCount,
        fps: anim ? anim.fps : null, loop: anim ? Boolean(anim.loop) : null,
        ticks_observed: ticks.length, drawn: draws,
        still_intro_at_shot: stillIntro, returned_idle: returnedIdle, shot, ok,
      };
    } finally {
      closeProbe(probe);
      releaseAll();
    }
  }

  async function captureCrouch(m, target, canvas) {
    const { p1 } = resetDuel(m, 560, 1080, 100);
    releaseAll();
    const sprites = p1.sprites;
    const anim = sprites && sprites.anims ? sprites.anims.crouch : null;
    const spriteLoaded = Boolean(sprites && sprites.canvas && sprites.canvas.width > 0
      && anim && anim.frames && anim.frames.length > 0);
    const probe = openProbe(m, p1, canvas);
    try {
      kd('KeyS');
      await waitFor(() => p1.state === 'crouch' && p1.animName === 'crouch', 800, 'crouch state');
      const state = p1.state;
      const animName = p1.animName;
      const frame = p1.frame;
      const animOk = Boolean(anim && p1.anim === anim);
      const holdStart = probe.ticks.length;
      await waitFor(() => probe.ticks.length >= holdStart + 8, 800, 'crouch hold');
      const crouchTicks = probe.ticks.slice(holdStart);
      const heldSingle = crouchTicks.length >= 6 && crouchTicks.every((t) => t.phase === 'fight'
        && t.state === 'crouch' && t.anim === 'crouch' && t.frame === 0);
      const frameCount = anim ? anim.frames.length : 0;
      const spec = extraSpec('crouch');
      const blockFrames = sprites && sprites.anims && sprites.anims.block ? sprites.anims.block.frames.length : 0;
      const expectedFrameCount = spec.maxFrames ? Math.min(spec.maxFrames, blockFrames) : blockFrames;
      const timingOk = Boolean(anim && anim.fps === spec.fps && Boolean(anim.loop) === Boolean(spec.loop));
      const draws = uniqueDraws(probe.draws.filter((d) => d.anim === 'crouch'));
      const drawsOk = draws.length > 0 && draws.every((d) => d.anim === 'crouch' && anim
        && d.frame === 0
        && d.rect[0] === anim.frames[0].x && d.rect[1] === anim.frames[0].y
        && d.rect[2] === anim.frames[0].w && d.rect[3] === anim.frames[0].h);
      await raf2();
      const shot = await uploadShot(target.id, 'crouch', canvas);
      const stillCrouch = p1.state === 'crouch' && p1.animName === 'crouch' && p1.frame === 0;
      ku('KeyS');
      await waitFor(() => p1.state === 'idle' && p1.animName === 'idle', 800, 'crouch release');
      await raf2();
      const returnedIdle = p1.state === 'idle' && p1.animName === 'idle';
      const ok = spriteLoaded && animOk && state === 'crouch' && animName === 'crouch'
        && frame === 0 && frameCount === expectedFrameCount && expectedFrameCount >= 1
        && timingOk && heldSingle && drawsOk && stillCrouch && returnedIdle;
      return {
        state, anim: animName, sprite_loaded: spriteLoaded, frame, frame_count: frameCount,
        fps: anim ? anim.fps : null, loop: anim ? Boolean(anim.loop) : null,
        held_single_frame: heldSingle, ticks_held: crouchTicks.length, drawn: draws,
        still_crouch_at_shot: stillCrouch, returned_idle: returnedIdle, shot, ok,
      };
    } finally {
      ku('KeyS');
      closeProbe(probe);
      releaseAll();
    }
  }

  async function captureRun(m, target, canvas) {
    const { p1 } = resetDuel(m, 560, 1080, 100);
    releaseAll();
    const sprites = p1.sprites;
    const anim = sprites && sprites.anims ? sprites.anims.run : null;
    const walkAnim = sprites && sprites.anims ? sprites.anims.walk : null;
    const spriteLoaded = Boolean(sprites && sprites.canvas && sprites.canvas.width > 0
      && anim && anim.frames && anim.frames.length > 0);
    const frameCount = anim ? anim.frames.length : 0;
    const probe = openProbe(m, p1, canvas);
    try {
      kd('KeyD');
      await waitFor(() => probe.ticks.some((t) => t.anim === 'run'), 1800, 'run start');
      const runAnimRef = p1.anim;
      await waitFor(() => {
        if (!frameCount) return false;
        const frames = new Set(probe.draws.filter((d) => d.anim === 'run').map((d) => d.frame));
        return frames.size >= frameCount;
      }, 1500, 'run frames drawn');
      await waitFor(() => {
        const runTicks = probe.ticks.filter((t) => t.anim === 'run');
        if (!frameCount || runTicks.length < 2) return false;
        const firstLast = runTicks.findIndex((t) => t.frame === frameCount - 1);
        return firstLast >= 0 && runTicks.slice(firstLast + 1).some((t) => t.frame === 0);
      }, 1500, 'run loop wrap');
      await raf2();
      const shot = await uploadShot(target.id, 'run', canvas);
      const stillRunning = p1.state === 'walk' && p1.animName === 'run' && p1.anim === anim;
      ku('KeyD');
      await waitFor(() => p1.state === 'idle' && p1.animName === 'idle', 800, 'run release');
      await raf2();
      const ticks = probe.ticks.slice();
      const walkSeq = ticks.filter((t) => t.state === 'walk' && t.anim === 'walk').map((t) => t.walkT);
      const runTicks = ticks.filter((t) => t.anim === 'run');
      const firstRunWalkT = runTicks.length ? runTicks[0].walkT : null;
      const walkOk = walkSeq.length >= 1 && walkSeq.every((v, i) => v === i + 1);
      const spec = extraSpec('run');
      const walkFrames = walkAnim ? walkAnim.frames.length : 0;
      const expectedFrameCount = spec.maxFrames ? Math.min(spec.maxFrames, walkFrames) : walkFrames;
      const draws = uniqueDraws(probe.draws.filter((d) => d.anim === 'run'));
      const framesSeen = [...new Set(runTicks.map((t) => t.frame))].sort((a, b) => a - b);
      const drawnFrames = [...new Set(draws.map((d) => d.frame))].sort((a, b) => a - b);
      const expectedFrames = Array.from({ length: frameCount }, (_, i) => i);
      const allFrames = frameCount >= 1 && framesSeen.length === frameCount
        && drawnFrames.length === frameCount
        && expectedFrames.every((v, i) => framesSeen[i] === v && drawnFrames[i] === v);
      const loopOk = runTicks.length > 0 && runTicks.every((t) => t.state === 'walk' && !t.animDone
        && t.frame >= 0 && t.frame < frameCount);
      const drawsOk = draws.length > 0 && draws.every((d) => d.anim === 'run' && anim
        && d.frame >= 0 && d.frame < frameCount
        && d.rect[0] === anim.frames[d.frame].x && d.rect[1] === anim.frames[d.frame].y
        && d.rect[2] === anim.frames[d.frame].w && d.rect[3] === anim.frames[d.frame].h);
      const animOk = Boolean(anim && walkAnim && runAnimRef === anim && p1.sprites === sprites
        && anim.fps === spec.fps && Boolean(anim.loop) === Boolean(spec.loop));
      const returnedIdle = p1.state === 'idle' && p1.animName === 'idle';
      const ok = spriteLoaded && animOk && Boolean(walkAnim && walkAnim.frames.length >= 1)
        && expectedFrameCount >= 1 && frameCount === expectedFrameCount
        && walkOk && firstRunWalkT === walkSeq.length + 1 && allFrames && loopOk && drawsOk
        && stillRunning && returnedIdle;
      return {
        state: 'walk', anim: 'run', sprite_loaded: spriteLoaded, frame_count: frameCount,
        fps: anim ? anim.fps : null, loop: anim ? Boolean(anim.loop) : null,
        walk_ticks: walkSeq.length, first_run_walk_t: firstRunWalkT,
        frames_seen: framesSeen, loop_ok: loopOk, drawn: draws,
        still_running_at_shot: stillRunning, returned_idle: returnedIdle, shot, ok,
      };
    } finally {
      ku('KeyD');
      closeProbe(probe);
      releaseAll();
    }
  }

  async function runOnePose(target, canvas) {
    const prevMatch = window.__lastMatch || null;
    const sel = await selectFighter(target.id, prevMatch);
    const m = sel.match;
    const intro = await captureIntro(m, target, canvas);
    const crouch = await captureCrouch(m, target, canvas);
    const run = await captureRun(m, target, canvas);
    const ok = sel.found && sel.clicked && sel.p1_match && intro.ok && crouch.ok && run.ok;
    return {
      fighter: target.id,
      name: target.name,
      select: { found: sel.found, clicked: sel.clicked, p1_match: sel.p1_match },
      intro,
      crouch,
      run,
      verdict: ok ? 'MATCH' : 'FAIL',
    };
  }

  async function runLiveBatch(targets, { resultsKey, runOneRow, kind, loadPoseSpecs, collection = 'mugen' }) {
    if (!COLLECTIONS[collection]) throw new Error(`unknown collection: ${collection}`);
    ACTIVE_COLLECTION = collection;
    window.__liveStarted = performance.now();
    window.__liveDone = false;
    window.__liveError = null;
    window.__liveUploads = { pending: 0, done: 0, errors: [] };
    window[resultsKey] = [];
    window.__liveProgress = { done: 0, total: targets.length, current: '', phase: 'boot', errors: [], verdicts: {} };
    try {
      if (loadPoseSpecs) await loadExtraSpec();
      // Patch Match.prototype.tick (and the pose draw probe) once per page.
      await ensureGameHooks();
      const waitTitle = performance.now();
      while (performance.now() - waitTitle < 15000) {
        const panel = document.getElementById('panel-title');
        if (panel && !panel.hidden) break;
        const err = document.getElementById('panel-error');
        if (err && !err.hidden) throw new Error(`load error: ${document.getElementById('error-note').textContent}`);
        await sleep(50);
      }
      releaseAll();
      const canvas = document.getElementById('playfield');
      const runId = (window.__liveRunId || 'new').replace(/[^A-Za-z0-9_.-]/g, '_');
      const relayPrefix = collectionConfig().prefix;
      for (let i = 0; i < targets.length; i += 1) {
        const target = targets[i];
        const prog = window.__liveProgress;
        prog.current = target.id;
        prog.phase = 'select';
        try {
          const row = await runOneRow(target, canvas);
          window[resultsKey].push(row);
          prog.verdicts[row.verdict] = (prog.verdicts[row.verdict] || 0) + 1;
        } catch (err) {
          prog.errors.push(`${target.id}: ${err.message}`);
          window[resultsKey].push({
            fighter: target.id, name: target.name,
            select: { found: false, clicked: false, p1_match: false },
            verdict: 'ERROR', error: err.message,
          });
          prog.verdicts.ERROR = (prog.verdicts.ERROR || 0) + 1;
        }
        prog.done = i + 1;
        prog.phase = 'next';
        releaseAll();
        if (prog.done % 5 === 0 || prog.done === targets.length) {
          await uploadJson(`${relayPrefix}-${kind}-${runId}.partial.json`, window[resultsKey]);
        }
        await sleep(20);
      }
      await uploadJson(`${relayPrefix}-${kind}-${runId}.json`, window[resultsKey]);
      window.__liveDone = true;
    } catch (err) {
      window.__liveError = `${err && err.stack ? err.stack : err}`;
      window.__liveDone = true;
    }
  }

  window.__startMugenPoseLive = async function startMugenPoseLive(targets, options = {}) {
    await runLiveBatch(targets, {
      resultsKey: '__livePoseResults', runOneRow: runOnePose, kind: 'poses', loadPoseSpecs: true,
      collection: options.collection || 'mugen',
    });
  };

  window.__startMugenLive = async function startMugenLive(targets) {
    await runLiveBatch(targets, {
      resultsKey: '__liveResults', runOneRow: runOne, kind: 'results', loadPoseSpecs: false,
    });
  };
})();
