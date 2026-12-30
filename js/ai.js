// CPU opponent with hit-confirmed normal chains and cancel juggle combos.
// It feeds the same command buffer as a human player: numpad motions are
// translated into real directional inputs relative to the fighter's facing.
// Neutral play walks, blocks, anti-airs, pokes, fires sheet projectiles and
// starts one of several coherent combo routes.

import { commandInputs } from './commands.js';

const BUTTON_FOR = { LP: 'lp', MP: 'mp', HP: 'hp', LK: 'lk', MK: 'mk', HK: 'hk', P: 'hp', K: 'hk' };

const pick = (list) => list[Math.floor(Math.random() * list.length)];

function node(on, moveId, next = null) {
  return { on, moveId, next };
}

// Follow-up graph. Each entry runs only after the previous move connected (or
// was blocked, where allowed), and the engine applies its cancel rules.
const specialSuperFollow = [node('hit', 'superK'), node('hit', 'superP')];
const qcbKFollow = [];
const risingFollow = [];
qcbKFollow.push(
  node('hit', 'superK'),
  node('hit', 'superP'),
  node('hit', 'rising', risingFollow),
  node('hit', 'qcfP', specialSuperFollow),
  node('hit', 'hcfP', specialSuperFollow),
);
risingFollow.push(
  node('hit', 'superK'),
  node('hit', 'superP'),
  node('hit', 'qcbK', qcbKFollow),
  node('hit', 'qcfP', specialSuperFollow),
  node('hit', 'hcfP', specialSuperFollow),
);
const finisher = [
  node('hit', 'superK'),
  node('hit', 'superP'),
  node('hit', 'qcbK', qcbKFollow),
  node('hit', 'qcfP', specialSuperFollow),
  node('hit', 'hcfP', specialSuperFollow),
  node('block', 'qcbK'),
  node('block', 'qcfP'),
];
const hpFollow = finisher;
const mpFollow = [node('hit', 'hp', hpFollow)];
const lpFollow = [node('hit', 'mp', mpFollow), node('hit', 'hp', hpFollow)];
const hkFollow = finisher;
const mkFollow = [node('hit', 'hk', hkFollow)];
const lkFollow = [node('hit', 'mk', mkFollow), node('hit', 'hk', hkFollow)];

const STARTER_FOLLOW = {
  lp: lpFollow,
  lk: lkFollow,
  mp: mpFollow,
  mk: mkFollow,
  hp: hpFollow,
  hk: hkFollow,
  overhead: finisher,
  sweep: finisher,
  rising: risingFollow,
  qcbK: qcbKFollow,
  qcfP: specialSuperFollow,
  hcfP: specialSuperFollow,
  superP: null,
  superK: null,
};

// Translate a move command into per-tick inputs using the commandInputs helper
// so AI and human inputs go through identical motion parsing.
function moveInputs(move, toward) {
  const facingRight = toward === 'right';
  const cmd = move.cmd || {};
  if (cmd.motion && (cmd.motion === '236236' || cmd.motion === '214214' || cmd.motion === '41236' || cmd.motion === '623')) {
    return commandInputs(cmd, facingRight);
  }
  if (cmd.motion) return commandInputs(cmd, facingRight);
  if (cmd.direction) {
    const dir = commandInputs({ direction: cmd.direction, button: cmd.button }, facingRight);
    return dir;
  }
  return commandInputs({ button: cmd.button }, facingRight);
}

function canCancelMimic(nextMove, curMove, atk, self) {
  if (!nextMove || !curMove || curMove.id === nextMove.id) return false;
  if (curMove.type === 'super') return false;
  if (nextMove.cost && self.meter < nextMove.cost) return false;
  if (nextMove.type === 'super') return Boolean(atk.connected) && !atk.blocked;
  if (nextMove.type === 'special') {
    if (curMove.type === 'normal' || curMove.type === 'command') return Boolean(atk.connected || atk.blocked);
    if (curMove.type === 'special') {
      return Boolean(atk.connected) && !atk.blocked && !(curMove.id === 'rising' && nextMove.id === 'rising');
    }
    return false;
  }
  if (curMove.type !== 'normal') return false;
  if (!atk.connected || atk.blocked) return false;
  return (nextMove.chainRank ?? 0) > (curMove.chainRank ?? 0);
}

function conditionMatches(entry, atk) {
  if (entry.on === 'hit') return Boolean(atk.connected) && !atk.blocked;
  if (entry.on === 'block') return Boolean(atk.blocked);
  return Boolean(atk.connected || atk.blocked);
}

export function createAI({ level = 1 } = {}) {
  return {
    level,
    cool: 0,
    block: 0,
    seq: [],
    pending: null,
    tagCool: 0,
  };
}

function queueMove(ai, self, foe, moveId, follow = null) {
  const move = self.char.moves[moveId];
  if (!move) return false;
  if (move.cost && self.meter < move.cost) return false;
  const toward = foe.x >= self.x ? 'right' : 'left';
  const steps = moveInputs(move, toward);
  if (!steps.length) return false;
  ai.seq.push(...steps);
  ai.pending = { moveId, move, follow };
  return true;
}

function queueAndTakeFirst(ai, self, foe, moveId, follow = null) {
  if (!queueMove(ai, self, foe, moveId, follow)) return null;
  return ai.seq.shift();
}

function clearAction(ai) {
  ai.seq.length = 0;
  ai.pending = null;
}

function moveToward(input, toward, away) {
  return { ...input, [toward]: true };
}

export function aiInput(ai, self, foe, match) {
  const input = {};
  if (!match || match.phase !== 'fight' || !foe) return input;
  if (self.state === 'ko' || self.state === 'win') {
    clearAction(ai);
    return input;
  }
  if (foe.state === 'ko') return input;

  const toward = foe.x >= self.x ? 'right' : 'left';
  const away = toward === 'right' ? 'left' : 'right';
  const dist = Math.abs(foe.x - self.x);

  if (self.hitstun > 0 || self.state === 'hurt') {
    clearAction(ai);
    return input;
  }
  if (self.blockstun > 0) {
    ai.seq.length = 0;
    ai.pending = null;
    return { [away]: true };
  }

  // Queued motion inputs keep feeding the command buffer, including during
  // hitstop, so cancels come out on the first frame the engine allows them.
  if (ai.seq.length) return ai.seq.shift();

  // Air neutral: attack once while falling near the opponent.
  if (!self.grounded && self.state !== 'attack') {
    if (!self.airAttackUsed && dist < 142 && foe.y <= 4) {
      return Math.random() < 0.5 ? { hk: true } : { hp: true };
    }
    return input;
  }

  // Track the move we started and hit-confirm cancels / juggle follow-ups.
  if (self.state === 'attack' && self.attack) {
    const atk = self.attack;
    const pending = ai.pending;
    if (pending && pending.moveId === atk.id) {
      if (atk.connected || atk.blocked) {
        if (pending.follow && pending.follow.length) {
          const curMove = atk.move;
          for (const entry of pending.follow) {
            if (!conditionMatches(entry, atk)) continue;
            const nextMove = self.char.moves[entry.moveId];
            if (!nextMove) continue;
            if (!canCancelMimic(nextMove, curMove, atk, self)) continue;
            if (queueMove(ai, self, foe, entry.moveId, entry.next || null)) {
              if (ai.seq.length) return ai.seq.shift();
            }
          }
        }
        // No applicable follow-up right now; wait out the move.
        pending.follow = null;
      }
    }
    return input;
  }

  // No attack is active: drop any stale pending plan.
  if (ai.pending) ai.pending = null;
  if (match.hitstop > 0) return input;

  if (ai.cool > 0) ai.cool -= 1;
  if (ai.tagCool > 0) ai.tagCool -= 1;

  // Tag switch when the active fighter is low or after a short cooldown.
  if (match.mode === 'tag' && self.grounded && self.tagCooldown === 0 && self.invuln === 0) {
    const partner = match.teams[self.side].find((mate) => mate !== self && mate.hp > 0);
    const shouldTag = partner && (
      (self.hp < self.maxHp * 0.34 && partner.hp > self.hp * 1.05)
      || self.hp < self.maxHp * 0.18
      || (self.meter >= 100 && Math.random() < 0.001)
    );
    if (shouldTag) return { tag: true };
  }

  if (ai.block > 0) {
    ai.block -= 1;
    return { [away]: true };
  }

  const levelBlock = Math.min(0.72, 0.34 + ai.level * 0.07);
  // Block incoming projectiles and close attacks when not already committed.
  const shot = match.projectiles.find((p) => p.owner.side !== self.side
    && Math.abs(p.x - self.x) < 250
    && Math.sign(p.vx) === Math.sign(self.x - p.x));
  if (shot && self.grounded) {
    if (Math.random() < 0.74) {
      ai.block = 16 + Math.floor(Math.random() * 10);
      return { [away]: true };
    }
  }
  if (foe.state === 'attack' && dist < 185 && self.grounded) {
    const foeMove = foe.attack && foe.attack.move;
    if (foeMove && foeMove.grab) {
      // Command grabs cannot be blocked: jump away if possible.
      if (Math.random() < 0.35) return { up: true };
    } else if (Math.random() < levelBlock) {
      ai.block = 12 + Math.floor(Math.random() * 9);
      return { [away]: true };
    }
  }

  if (ai.cool > 0) {
    // Keep walking in until normal attacks can reach, instead of poking air.
    if (dist > 100) return moveToward(input, toward, away);
    if (dist < 62) return { [away]: true };
    return input;
  }

  const moves = self.char.moves;
  const special = moves.qcfP;
  const isProjectile = Boolean(special && special.projectile);

  // Anti-air launcher when the opponent is airborne and close.
  if (!foe.grounded && dist < 112 && self.grounded && Math.random() < 0.62) {
    const started = queueAndTakeFirst(ai, self, foe, 'rising', STARTER_FOLLOW.rising);
    if (started) {
      ai.cool = 24 + Math.floor(Math.random() * 12);
      return started;
    }
  }

  // Close range combo starters. Lights need a tighter spacing than heavies.
  if (dist <= 112) {
    const lightOk = dist <= 100;
    const roll = Math.random();
    let moveId = null;
    if (self.meter >= 100 && lightOk && roll < 0.07) moveId = Math.random() < 0.5 ? 'superK' : 'superP';
    else if (lightOk && roll < 0.2) moveId = 'rising';
    else if (lightOk && roll < 0.3) moveId = 'hcfP';
    else if (roll < 0.42) moveId = 'overhead';
    else if (roll < 0.53) moveId = 'sweep';
    else if (lightOk && roll < 0.72) moveId = Math.random() < 0.5 ? 'lp' : 'lk';
    else if (lightOk && roll < 0.86) moveId = Math.random() < 0.5 ? 'mp' : 'mk';
    else moveId = Math.random() < 0.5 ? 'hp' : 'hk';

    const started = queueAndTakeFirst(ai, self, foe, moveId, STARTER_FOLLOW[moveId] || null);
    if (started) {
      ai.cool = 16 + Math.floor(Math.random() * 14);
      return started;
    }
    const poke = queueAndTakeFirst(ai, self, foe, Math.random() < 0.5 ? 'hp' : 'hk', finisher);
    if (poke) {
      ai.cool = 16;
      return poke;
    }
    return input;
  }

  // Mid range pokes, advancing specials and sheet projectiles.
  if (dist <= 232) {
    const roll = Math.random();
    if (isProjectile && dist > 168 && self.meter >= 25 && roll < 0.28) {
      const useSuper = self.meter >= 100 && Math.random() < 0.2;
      const started = queueAndTakeFirst(ai, self, foe, useSuper ? 'superP' : 'qcfP', null);
      if (started) {
        ai.cool = 34 + Math.floor(Math.random() * 16);
        return started;
      }
    }
    if (!isProjectile && dist <= 152 && self.meter >= 25 && roll < 0.26) {
      const specialId = 'qcbK';
      const started = queueAndTakeFirst(ai, self, foe, specialId, STARTER_FOLLOW[specialId] || null);
      if (started) {
        ai.cool = 18 + Math.floor(Math.random() * 12);
        return started;
      }
    }
    if (dist <= 128 && roll < 0.42) {
      const moveId = Math.random() < 0.5 ? 'hp' : 'hk';
      const started = queueAndTakeFirst(ai, self, foe, moveId, STARTER_FOLLOW[moveId] || null);
      if (started) {
        ai.cool = 15 + Math.floor(Math.random() * 10);
        return started;
      }
    }
    if (roll < 0.46 && self.grounded && dist > 150) {
      // Jump in toward the opponent; the air branch attacks on the way down.
      ai.seq.push({ up: true }, { up: true, [toward]: true });
      ai.cool = 28;
      return ai.seq.shift();
    }
    return moveToward(input, toward, away);
  }

  // Far range: projectiles when the sheet has them, otherwise close the gap.
  if (dist > 232) {
    if (isProjectile && self.meter >= (special.cost || 0)) {
      const superMove = moves.superP;
      const useSuper = superMove && self.meter >= 100 && Math.random() < 0.22;
      const moveId = useSuper ? 'superP' : 'qcfP';
      const started = queueAndTakeFirst(ai, self, foe, moveId, null);
      if (started) {
        ai.cool = 42 + Math.floor(Math.random() * 22);
        return started;
      }
    }
    if (self.cool === 0 && self.grounded && dist > 280 && Math.random() < 0.06) {
      ai.seq.push({ up: true, [toward]: true });
      ai.cool = 34;
      return ai.seq.shift();
    }
    if (!isProjectile && dist < 330 && self.meter >= 25 && Math.random() < 0.08) {
      const started = queueAndTakeFirst(ai, self, foe, 'qcfP', STARTER_FOLLOW.qcfP);
      if (started) {
        ai.cool = 26;
        return started;
      }
    }
    return moveToward(input, toward, away);
  }

  return input;
}
