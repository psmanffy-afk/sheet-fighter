// Ikemen-GO style input buffer and command matcher.
// Direction history follows numpad notation relative to the fighter's facing:
// 1 = down-back, 2 = down, 3 = down-forward, 4 = back, 5 = neutral,
// 6 = forward, 7 = up-back, 8 = up, 9 = up-forward.
// The matcher accepts optional diagonals and ignores neutral frames, which
// makes quarter-circles, dragon punches and double motions forgiving without
// firing on stale input.

export const ATTACK_BUTTONS = ['lp', 'mp', 'hp', 'lk', 'mk', 'hk'];

export const BUTTON_GROUP = {
  P: ['lp', 'mp', 'hp'],
  K: ['lk', 'mk', 'hk'],
  LP: ['lp'],
  MP: ['mp'],
  HP: ['hp'],
  LK: ['lk'],
  MK: ['mk'],
  HK: ['hk'],
};

// Each motion lists accepted direction sequences. Optional cardinal diagonals
// are covered by extra variants (for example a quarter-circle can pass through
// down-forward or skip straight from down to forward).
const MOTIONS = {
  '6': [['6'], ['3']],
  '2': [['2'], ['1'], ['3']],
  '1': [['1']],
  '3': [['3']],
  '4': [['4']],
  '7': [['7']],
  '8': [['8']],
  '9': [['9']],
  '236': [['2', '3', '6'], ['2', '6']],
  '214': [['2', '1', '4'], ['2', '4']],
  '623': [['6', '2', '3'], ['6', '2', '6', '3']],
  '41236': [
    ['4', '1', '2', '3', '6'],
    ['4', '2', '3', '6'],
    ['4', '1', '2', '6'],
    ['4', '2', '6'],
  ],
  '63214': [
    ['6', '3', '2', '1', '4'],
    ['6', '2', '1', '4'],
    ['6', '3', '2', '4'],
    ['6', '2', '4'],
  ],
  '236236': [['2', '3', '6', '2', '3', '6'], ['2', '6', '2', '6']],
  '214214': [['2', '1', '4', '2', '1', '4'], ['2', '4', '2', '4']],
};

const HISTORY_TICKS = 90;
const END_LAG = 12;
const PRESS_BUFFER = 16;

export function createInputBuffer() {
  return { frames: [], dirs: [], presses: [], lastDir: 5, tick: 0 };
}

export function resetInputBuffer(buf) {
  buf.frames.length = 0;
  buf.dirs.length = 0;
  buf.presses.length = 0;
  buf.lastDir = 5;
}

export function computeNumpad(input, facing) {
  const forward = facing > 0 ? Boolean(input.right) : Boolean(input.left);
  const back = facing > 0 ? Boolean(input.left) : Boolean(input.right);
  const up = Boolean(input.up);
  const down = Boolean(input.down);
  if (down && up) {
    if (forward) return 3;
    if (back) return 1;
    return 2;
  }
  if (down) {
    if (forward) return 3;
    if (back) return 1;
    return 2;
  }
  if (up) {
    if (forward) return 9;
    if (back) return 7;
    return 8;
  }
  if (forward && back) return 5;
  if (forward) return 6;
  if (back) return 4;
  return 5;
}

// Store one fixed 60 Hz tick of input. `prev` is the previous tick's input and
// is used to detect fresh button presses (negative edge presses are not added).
export function recordInput(buf, input, facing, tick, prev = {}) {
  const inp = input || {};
  const dir = computeNumpad(inp, facing);
  buf.tick = tick;
  buf.frames.push(dir);
  if (buf.frames.length > HISTORY_TICKS) buf.frames.shift();
  if (dir !== buf.lastDir) {
    buf.dirs.push({ d: dir, t: tick });
    buf.lastDir = dir;
    while (buf.dirs.length > 48 || (buf.dirs.length && tick - buf.dirs[0].t > HISTORY_TICKS)) {
      buf.dirs.shift();
    }
  }
  for (const button of ATTACK_BUTTONS) {
    if (inp[button] && !prev[button]) {
      buf.presses.push({ b: button, t: tick });
    }
  }
  while (buf.presses.length && tick - buf.presses[0].t > 24) buf.presses.shift();
}

function trimDirs(dirs, pressTick) {
  let end = dirs.length - 1;
  while (end >= 0 && dirs[end].t > pressTick) end -= 1;
  if (end < 0) return [];
  const out = [];
  const from = Math.max(0, end - 47);
  for (let i = from; i <= end; i += 1) {
    const entry = dirs[i];
    if (pressTick - entry.t <= 72 || i === end) out.push(entry);
  }
  return out;
}

function firstMatch(relevant, seq, endIdx, pressTick, gapMax, window) {
  let pos = seq.length - 1;
  let nextT = relevant[endIdx].t;
  let earliest = nextT;
  for (let j = endIdx; j >= 0 && pos >= 0; j -= 1) {
    const entry = relevant[j];
    if (pressTick - entry.t > window) break;
    if (entry.d !== Number(seq[pos])) continue;
    if (pos < seq.length - 1 && nextT - entry.t > gapMax) return false;
    nextT = entry.t;
    earliest = entry.t;
    pos -= 1;
  }
  return pos < 0 && pressTick - earliest <= window;
}

export function matchMotion(dirs, pressTick, motion) {
  const variants = MOTIONS[motion];
  if (!variants) return false;
  const relevant = trimDirs(dirs, pressTick);
  if (!relevant.length) return false;
  for (const seq of variants) {
    const gapMax = seq.length > 4 ? 20 : 16;
    const window = seq.length > 4 ? 64 : 40;
    const finalDir = Number(seq[seq.length - 1]);
    let endIdx = -1;
    for (let i = relevant.length - 1; i >= 0; i -= 1) {
      const entry = relevant[i];
      if (pressTick - entry.t > END_LAG) break;
      if (entry.d === finalDir) {
        endIdx = i;
        break;
      }
    }
    if (endIdx < 0) continue;
    if (firstMatch(relevant, seq, endIdx, pressTick, gapMax, window)) return true;
  }
  return false;
}

// Direction at the time of the press, looking back a few frames so a tap of
// forward or down still counts while the button goes down on the next tick.
export function directionAt(dirs, tick, direction) {
  const wanted = MOTIONS[direction];
  if (!wanted) return false;
  let end = dirs.length - 1;
  while (end >= 0 && dirs[end].t > tick) end -= 1;
  if (end < 0) return false;
  let entry = dirs[end];
  if (entry.d === 5) {
    // A tap of forward or down followed by a quick release still counts.
    if (end === 0 || tick - entry.t > 6) return false;
    entry = dirs[end - 1];
    if (entry.d === 5) return false;
  }
  return wanted.some((seq) => seq.some((dir) => Number(dir) === entry.d));
}

// Returns null or { button, tick } when a move command is ready. The caller
// consumes the press after the move starts so one press cannot start two moves.
export function matchCommand(buf, cmd, nowTick = buf.tick) {
  if (!cmd) return null;
  const allowed = cmd.button ? BUTTON_GROUP[cmd.button] : null;
  if (!allowed) return null;
  let chosen = null;
  for (let i = buf.presses.length - 1; i >= 0; i -= 1) {
    const press = buf.presses[i];
    if (press.t > nowTick || nowTick - press.t > PRESS_BUFFER) continue;
    if (!allowed.includes(press.b)) continue;
    if (cmd.motion && !matchMotion(buf.dirs, press.t, cmd.motion)) continue;
    if (cmd.direction && !directionAt(buf.dirs, press.t, cmd.direction)) continue;
    chosen = press;
    break;
  }
  return chosen ? { button: chosen.b, tick: chosen.t } : null;
}

export function consumePress(buf, tick) {
  buf.presses = buf.presses.filter((press) => press.t > tick);
}

export function bufferPressedButtons(buf, nowTick, maxAge = PRESS_BUFFER) {
  const found = [];
  for (const press of buf.presses) {
    if (press.t <= nowTick && nowTick - press.t <= maxAge && !found.includes(press.b)) {
      found.push(press.b);
    }
  }
  return found;
}

// Human-readable key sequence for a command, used by tests and move lists.
// `facingRight` picks left/right key names relative to the fighter's facing.
export function commandInputs(cmd, facingRight = true) {
  const seq = [];
  const forward = facingRight ? 'right' : 'left';
  const back = facingRight ? 'left' : 'right';
  const dir = (d) => {
    switch (String(d)) {
      case '1': return { down: true, [back]: true };
      case '2': return { down: true };
      case '3': return { down: true, [forward]: true };
      case '4': return { [back]: true };
      case '6': return { [forward]: true };
      case '7': return { up: true, [back]: true };
      case '8': return { up: true };
      case '9': return { up: true, [forward]: true };
      default: return {};
    }
  };
  let digits = [];
  if (cmd.motion === '236236') digits = ['2', '3', '6', '2', '3', '6'];
  else if (cmd.motion === '214214') digits = ['2', '1', '4', '2', '1', '4'];
  else if (cmd.motion === '41236') digits = ['4', '1', '2', '3', '6'];
  else if (cmd.motion === '623') digits = ['6', '2', '3'];
  else if (cmd.motion) digits = String(cmd.motion).split('');
  else if (cmd.direction) digits = [String(cmd.direction)];
  for (const d of digits) {
    seq.push(dir(d));
  }
  const buttons = BUTTON_GROUP[cmd.button] || [];
  const button = buttons[0];
  if (button) {
    if (seq.length) seq[seq.length - 1] = { ...seq[seq.length - 1], [button]: true };
    else seq.push({ [button]: true });
  }
  return seq;
}

export { MOTIONS };
