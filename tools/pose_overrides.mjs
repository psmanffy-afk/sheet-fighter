// Explicit pose overrides for rows that cannot be a character pose.
//
// Found by the full-roster visual pose review (every proof page cell and every
// atlas row). A projectile, energy blast, prop or emote with no fighter body is
// a moving attack or effect, not a pose: the pose must use a character row.
//
// EFFECT_ONLY_POSES: the base row holds only effects (or a different character)
// in every frame. generate_pose_fixes.mjs skips that row and picks a distinct
// character row from the same sheet; generate_pose_aliases.mjs records the
// row-reuse alias with this reason as evidence.
export const EFFECT_ONLY_POSES = {
  'kofa-chizuru-maki': {
    taunt: 'taunt row 12 is effect-only (yellow squares, sparkles and a white oval, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-corpse': {
    taunt: 'taunt row 12 is effect-only (dark red shadow and glowing orb, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-daemon-goro': {
    taunt: 'taunt row 12 is effect-only (straw burst, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-eater-of-souls': {
    taunt: 'taunt row 12 is effect-only (white/purple spectral wisps, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-eric': {
    taunt: 'taunt row 12 is prop-only (a motorcycle with no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-exile': {
    taunt: 'taunt row 12 is effect-only (white/purple spectral wisps, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-galford': {
    taunt: 'taunt row 12 is effect-only (mostly empty frames with tiny lightning sparks, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-geki': {
    win: 'win row 11 is effect-only (white smoke puffs, no fighter body); using an alternate character pose from the same sheet',
    taunt: 'taunt row 12 is effect-only (white smoke puffs, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-god-orochi': {
    win: 'win row 11 is effect-only (blue/white energy columns, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-goodman': {
    taunt: 'taunt row 12 is effect-only (orange flame column, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-gorimaru-jr': {
    taunt: 'taunt row 12 shows a different woman character in frames 0-4 and a black silhouette in frame 5, not Gorimaru Jr; using an alternate character pose from the same sheet',
  },
  'kofa-jaeson-roots': {
    taunt: 'taunt row 12 is effect-only (red hearts, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-lauren': {
    taunt: 'taunt row 12 is effect-only (purple starburst explosion, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-marco-rodriguez': {
    taunt: 'taunt row 12 is effect-only (yellow/white flame wisps, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-mintechi': {
    taunt: 'taunt row 12 is effect-only (13x14 blue/white orb, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-naruto': {
    taunt: 'taunt row 12 is smoke and a different woman character after trimming the idle-identical frames (no Naruto body in the taunt range); using an alternate character pose from the same sheet',
  },
  'kofa-skrull': {
    taunt: 'taunt row 12 only keeps the orange chicken prop after trimming (no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-vesper': {
    taunt: 'taunt row 12 is effect-only (cape/wing-shaped shape with no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-orochi-kyo-sp': {
    win: 'win row 11 is effect-only (red flame wisps and a white flame shape, no fighter body); using an alternate character pose from the same sheet',
  },
  'kofa-xiangfei': {
    win: 'win row 11 is prop-only (crossed swords with no fighter body); using an alternate character pose from the same sheet',
  },
  'mugen-mvc-onslaught-symbiote': {
    taunt: 'taunt row 12 duplicates idle/win and the special row is the super portrait; using an alternate character pose from the same sheet',
  },
};

// EFFECT_ONLY_ROWS: explicit replacement row for an EFFECT_ONLY_POSES entry
// when the first clean alternate row the generator would pick is also an
// effect/prop row (verified by looking at every frame of the raw row).
export const EFFECT_ONLY_ROWS = {
  'kofa-geki': { win: 9, taunt: 8 },
  'kofa-orochi-kyo-sp': { win: 8 },
};

// SPECIAL_ROW_OVERRIDES: the fighter keeps every sheet row, but the "special"
// pose proof/effective map uses a different row. generate_pose_aliases.mjs
// applies the override to assets/pose-aliases.json (effective map) and records
// the row-reuse alias with this reason as evidence. Runtime anims.special stays
// on its sheet row so the existing move frame data is unchanged;
// generate_pose_fixes.mjs only skips row 7 when it picks alternate rows.
export const SPECIAL_ROW_OVERRIDES = {
  'mugen-mvc-onslaught-symbiote': {
    special: {
      row: 5,
      from: 0,
      to: null,
      reason: 'special row 7 is the super portrait animation (action 500), not a character pose; using the hp row as the special pose',
    },
  },
};

// Packs whose whole special row is a projectile/effect animation (no fighter
// body). js/data.js lists their ids in PURE_PROJECTILE_IDS: the game spawns
// that row as the moving projectile and casts with the hp/kick rows. Their
// "special" proof pose uses the hp casting row, so the proof does not show a
// projectile as a character pose.
export const PURE_PROJECTILE_NOTE = 'special row 7 is a projectile/effect-only animation (a moving attack, not a character pose); engine spawns it as the projectile and uses the hp row as the casting pose';
