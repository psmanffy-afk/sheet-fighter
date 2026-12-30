# Attack-row hitbox audit

Date: 2026-12-17.

This is the class-level closeout of the pose-correctness sweep. It checks every
normal attack-input row across KOFA, M.U.G.E.N and SFA3 against the source
attack definitions, and records the remaining exceptions.

## Scope and criterion

- The roster has 1,775 fighters: 5 SFA3, 1,011 KOFA and 759 M.U.G.E.N.
- Browser attack inputs are `lp`, `mp`, `hp`, `lk`, `mk` and `hk`. The
  KOFA/M.U.G.E.N 13-row schema stores the source normal attacks in three rows:
  `lp` covers LP, `hp` covers MP and HP, and `kick` covers LK, MK and HK. Air
  and chain attacks reuse those same source rows. Each row therefore has one
  catalog source action to check.
- **Criterion for KOFA and M.U.G.E.N:** the catalog row's selected source AIR
  action must exist, render usable SFF frames (the importer's
  `clean_action_frames` rejects absent/blank sprites), and contain at least one
  source `Clsn1` attack hitbox (`Clsn1: N` declarations or `Clsn1Default` boxes).
- **Criterion for SFA3:** the five fighters have no AIR/SFF packs; their
  source sprite rows come from the SFA3 sheets and are audited in
  [`state-audit.md`](state-audit.md) against source clips/video and live browser
  proof. The engine generates all six browser attack inputs from the three
  source normal rows; each generated move must have a non-empty hitbox box
  (`w > 0`, `h > 0`) and valid `hitFrames` inside the animation range.
- `special` is outside the normal-attack criterion. Each pack's special can be
  a projectile, summon or effect move whose AIR action has no `Clsn1`; the
  audit reports those separately instead of treating them as failed normals.

## Method

[`tools/audit_attack_rows.py`](tools/audit_attack_rows.py) reads the source AIR
file for every KOFA/M.U.G.E.N catalog entry using the importer's own pack and AIR
selection (`find_pack_folder` + `choose_pack_files`) and counts `Clsn1` boxes on
the catalog action for `lp`, `hp`, `kick` and `special`. M.U.G.E.N uses the
importer's first duplicate action policy; KOFA uses the KOFA importer's
duplicate action policy. The `sfa` roster check runs the browser attack-row check
against `js/data.js` `SFA_ROSTER`. The tool exits non-zero on any error or any
hitboxless normal row.

`--packs-dir` defaults to `build/mugen/extracted` when it contains extracted
packs; otherwise it falls back to this workspace's extraction cache
`tmpdownloads/newchars/extracted`. In this workspace the local cache is used by
default.

```
python3 tools/audit_attack_rows.py --roster mugen
mugen: checked 759 fighters, 2277 normal rows (lp/hp/kick), errors 0, hitboxless normal rows 0
mugen: special rows without Clsn1 (outside normal-attack scope): 485

python3 tools/audit_attack_rows.py --roster kofa
kofa: checked 1011 fighters, 3033 normal rows (lp/hp/kick), errors 0, hitboxless normal rows 0
kofa: special rows without Clsn1 (outside normal-attack scope): 564

python3 tools/audit_attack_rows.py --roster sfa
sfa: checked 5 fighters, 30 browser attack rows (lp/mp/hp/lk/mk/hk), errors 0, hitboxless normal rows 0
```

An additional full-roster engine check (Node snippet against `js/data.js`
`ROSTER`, covering all six browser inputs on all 1,775 fighters) reports:

```
Roster browser attack check: 1775 fighters, 10650 rows (lp/mp/hp/lk/mk/hk), invalid 0
```

Every generated browser attack move has a positive hitbox box and valid
`hitFrames`; 10,650/10,650 rows pass across the three rosters.

## Results

| Roster | Fighters | Normal source rows checked | Errors | Hitboxless before fixes | Fixed | Hitboxless after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M.U.G.E.N | 759 | 2,277 | 0 | 58 rows / 41 packs | 58 | **0** |
| KOFA | 1,011 | 3,033 | 0 | 23 rows / 15 packs | 23 | **0** |
| SFA3 | 5 | 15 source rows (30 browser rows) | 0 | 0 | 0 | **0** |
| **Total** | **1,775** | **5,310 AIR rows (+15 SFA3 source rows)** | **0** | **81 rows / 56 packs** | **81** | **0** |

The 81 fixed hitboxless rows were replaced through the existing declarative
`ROW_OVERRIDES` mechanism: `tools/import_mugen.py` for M.U.G.E.N and
`tools/import_kofa.py` for KOFA. Every replacement action was checked to exist
in source AIR and contain `Clsn1` before reimport. The importers record each
applied row in `action_overrides`; `tools/verify_mugen_roster.py` and
`tools/verify_kofa_roster.py` verify every configured override was applied and
recorded. No per-character importer special-case code path was added; the
proof-page visual pass below adds declarative `ROW_COMPOSITES` layering.

In addition to the 81 hitboxless rows, two previously hitboxed rows on
`mugen-kof-heidern` were aligned with its CMD buttons: old overrides used
`hp=510` (repeated from lp) and `kick=515`; the updated overrides use
`lp=510, hp=515, kick=520`, matching CMD `x`/`y`/`a` states 510/515/520. All
three source actions contain `Clsn1`.

### Visual proof-page review (2026-12-17)

After the hitbox sweep, the regenerated proof pages were reviewed for
`kofa-anji`, `mugen-svc-anji-kofa`, `mugen-joj-death-13` and all other
overridden attack rows. `kofa-anji` and `mugen-svc-anji-kofa` show clear
punch/kick bodies and needed no change. The review fixed the remaining wrong
or unclear cells:

- **Body under weapon/effect overlay:** `mugen-joj-death-13` (overlay actions
  6029/6030/6002 showed only scythe effects) and `mugen-mvc-anita` (overlay
  actions 20200/20210/20220 showed only weapon/effect frames) now layer the
  source body action under the primary hitbox action through declarative
  `ROW_COMPOSITES`: Death 13 body 200/210/230 and Anita body 200/210/220. The
  catalog records `action_composites`; the verifier checks all 6 rows, and the
  primary actions keep their source `Clsn1` hitboxes.
- **CPS2/Akuma-family punch and kick fixes:** `mugen-cvs-ken-sensei`,
  `mugen-cvs-ken-riot`, `mugen-kof-rugal-shin`, `mugen-mvc-sabretooth`,
  `mugen-mvc-akuma-ex`, `mugen-mvc-akuma-ogre`, `mugen-mvc-akuma-shin`,
  `mugen-mvc-akuma-shin-ex`, `mugen-svc-akuma-gouki`,
  `mugen-svc-akuma-dragoon316`, `mugen-svc-aragon` and
  `mugen-mvc-akuma-cyber-2` had a kick or lunge in the `hp` cell. Their `hp`
  rows now use the source punch action (202; 210 exposed the kick on Cyber 2)
  and their `kick` rows use the source kick action (206; 205 on Sabretooth and
  Dragoon316; 210 on Cyber 2).
- **Wrong or duplicate normal actions:** `mugen-svc-accelerator` kick 10233
  (green orb) -> 230; `mugen-bbb-agito` kick 200 (duplicated lp punch) -> 230;
  `mugen-bbb-burai` kick 200 (duplicated lp punch) -> 410;
  `mugen-kof-todo-dark` kick 206 (back-facing punch) -> 205;
  `mugen-mvc-onslaught-symbiote` lp 6001 (symbiote tendril blob) -> 225;
  `mugen-mvc-spiderman-2099` hp 210 (duplicated kick) -> 202;
  `mugen-svc-aqn` lp/hp/kick = 800/1000/1010 (grab and repeated punch) ->
  1000/1020/1010, with special 1050; `mugen-mb-akiha` hp 220 (duplicated side
  kick) -> 213; `mugen-lb-kaede` kick 200 (duplicated lp sword thrust) -> 209
  (clear high kick); `mugen-ah2-mildred` lp/hp/kick 230/230/230 -> 230/270/280
  (three full-body wing hitbox actions); `mugen-mvc-servbot` hp 440 (duplicated
  kick) -> 620 (Jump Strong Punch); `mugen-mvc-thanos` hp 210 (shared lp
  frames) -> 220 (Stand Hard Punch); `kofa-constans` kick 220 (red starburst)
  -> 235. All replacements exist in the source AIR and contain `Clsn1`.
- **Proof frame picks:** `FRAME_PICKS` now picks packed frame 1 for
  `mugen-mvc-magneto` hp, frame 6 for `mugen-kof-rugal-shin` kick, frame 0 for
  `mugen-mvc-anita` kick, frame 3 for `mugen-lb-kaede` kick, frames 5/5/1 for
  `mugen-ah2-mildred` lp/hp/kick, frame 3 for `mugen-mvc-servbot` hp, frame 1
  for `mugen-mvc-servbot` kick, frame 3 for `mugen-mvc-thanos` hp, and frame 4
  for `kofa-cyborg-n02` kick (KOFA gained the same `FRAME_PICKS` mechanism and
  verifier validation). Both proof generators share
  `frame_pick_local()` in `tools/pose_proof.py`; it rejects picks outside the
  packed row or effective alias range, and the stale out-of-range
  `mugen-kof-orochi` win pick was removed.
- **Source-limited shared cell:** `mugen-mb-ciel` lp/hp both use action 2100.
  Its AIR has only two distinct body-attack `Clsn1` animations usable for normal
  rows (2100 and 2200); action 100 is `RUN_FWD` run/dash data with `Clsn1`
  boxes (not an attack animation), and action 2300 is the special. CNS names
  2100/2200 as special moves (`聖典バンカー`, `第七聖典・原罪救済 判定`), so
  the lp/hp share is a genuine source limitation; both cells clearly show the
  body and horizontal gunblade slash. `mugen-lb-kaede` kick now uses distinct
  action 209. `mugen-ah2-mildred` lp/hp/kick use distinct actions 230/270/280
  with different `Clsn1` boxes and `FRAME_PICKS` 5/5/1; hp/kick still share
  pixel-identical sprite frames (source-art alias) but render different poses.

The current override registry is therefore 174 M.U.G.E.N rows across 110
packs (15 new rows and 21 changed actions in this visual pass, plus 6
composited rows) and 24 KOFA rows across 15 packs (1 new row in this pass).
The hitboxless-row table above counts only the 81 default hitboxless fixes.

### Anji (the reported case)

`kofa-anji` and `mugen-svc-anji-kofa` both mapped `lp`/`hp` to action 205 (a
15-frame `190,*` animation with `Clsn1 = 0`) and `kick` to action 220 (12
frames, `Clsn1 = 0`). The pack's CMD/CNS maps `x` to state 300, `z` to state
310 and `a` to state 330:

| Row | Old action | New action | Source state / move | AIR Clsn1 | AIR Clsn2 |
| --- | ---: | ---: | --- | ---: | ---: |
| lp | 205 | **300** | state 300, `Soco Leve em Pe` (4 frames) | 1 box (1 frame) | 28 |
| hp | 205 | **320** | state 310, `Soco Forte em Pe` (5 frames) | 1 box (1 frame) | 17 |
| kick | 220 | **340** | state 330, `Chute Leve em Pe` (5 frames) | 1 box (1 frame) | 16 |

`kofa-anji` and `mugen-svc-anji-kofa` now both catalog actions
`{lp: 300, hp: 320, kick: 340}`, and the audit reports `Clsn1 = 1` for all
three rows in both packs.

### M.U.G.E.N Death 13 (source-limited body rows, usable helper attack clips)

`mugen-joj-death-13` body actions 200/210/230 have no `Clsn1`. Its actual
normal-attack HitDefs are in helper states 201/211/231 spawned by states
200/210/230, and those helper states use source animations 6029/6030/6002,
which carry the attack hitboxes:

| Row | Body action (no Clsn1) | New action | Source helper state | Frames | Clsn1 boxes | Clsn1 frames |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| lp | 200 (1 frame) | **6029** | state 201 | 12 | 53 | 12 |
| hp | 210 (6 frames) | **6030** | state 211 | 25 | 123 | 23 |
| kick | 230 (6 frames) | **6002** | state 231 | 12 | 54 | 12 |

AIR actions 240, 400, 410, 430 and 440 also declare `Clsn1`, but their frames
reference sprites that are absent from the pack's SFF; `clean_action_frames`
rejects them, so they are not usable. The new override rows therefore map to
the real helper attack clips and render their frames.

The separate source-limited **block** exception on `mugen-joj-death-13`
remains unchanged and is not an attack-row exception: AIR block actions
150-152 reference sprite groups 120-122 that are absent from its SFF, so its
`block` row stays action 40 (one static sprite `0,8`) recorded as exact
idle-frame sharing.

### Packs changed by the attack-hitbox sweep

- M.U.G.E.N (41 packs, 58 hitboxless rows fixed; `mugen-kof-heidern` also has
  the two aligned rows noted above):
  `mugen-mvc-magneto`, `mugen-mvc-servbot`, `mugen-mvc-megaman-x`,
  `mugen-mvc-megaman`, `mugen-lb-kaede`, `mugen-joj-judgement`,
  `mugen-joj-mariah`, `mugen-cvs-queen-bee`, `mugen-kof-heidern`,
  `mugen-joj-kakyoin`, `mugen-bbb-burai`, `mugen-cvs-urien`,
  `mugen-ah2-heart`, `mugen-ah2-mildred`, `mugen-kof-rugal-omega`,
  `mugen-mb-akiha`, `mugen-mb-ciel`, `mugen-mb-tohno-nanaya`,
  `mugen-mvc-anita`, `mugen-mvc-blackheart`, `mugen-mvc-capt-america-ex`,
  `mugen-mvc-chunli-chaos`, `mugen-mvc-cyclops`, `mugen-mvc-cyclops-ex`,
  `mugen-mvc-elecman`, `mugen-mvc-gladiator`, `mugen-mvc-iceman-mm`,
  `mugen-mvc-magnetman`, `mugen-mvc-metalman`,
  `mugen-mvc-onslaught-symbiote`, `mugen-mvc-sentinel-ex`,
  `mugen-mvc-spiderman-2099`, `mugen-mvc-war-machine-mega`,
  `mugen-mvc-zangief-mech`, `mugen-mvd-superman`, `mugen-bbb-agito`,
  `mugen-svc-aqn`, `mugen-svc-accelerator`, `mugen-svc-anji-kofa`,
  `mugen-mvc-cutman`, `mugen-joj-death-13`.
- KOFA (15 packs, 23 rows):
  `kofa-ai`, `kofa-anji`, `kofa-anonym`, `kofa-bobby-ologun`,
  `kofa-catwoman`, `kofa-constans`, `kofa-cyber-woo`, `kofa-cyborg-n02`,
  `kofa-fio`, `kofa-jin-kazama`, `kofa-johann`, `kofa-mina`, `kofa-mudman`,
  `kofa-psyqhical`, `kofa-valmer-rugal`.

The visual proof-page pass and follow-up fixes reimported 25 M.U.G.E.N packs
and `kofa-constans`; proof-only frame picks also changed the cells for
`mugen-mvc-magneto`, `mugen-mvc-anita` and `kofa-cyborg-n02`. Every per-row
action choice is declared in the `ROW_OVERRIDES` tables and the body-under-overlay
rows in `ROW_COMPOSITES`; representative source evidence is in the Anji,
Death 13 and visual-review sections above and in the importer comments. The audit tool above reproduces the current post-fix
checks; the pre-fix counts in the table came from the same audit run before the
overrides were applied.

## Remaining exceptions

- **Normal attack rows:** none. All 5,310 KOFA/M.U.G.E.N `lp`/`hp`/`kick` rows
  and all 30 SFA3 browser normal attack rows map to actions/moves with attack
  hitboxes. No source-limited normal-attack exception was needed.
- **Special rows:** outside the normal-attack criterion; 485 M.U.G.E.N and 564
  KOFA special actions have no `Clsn1` (projectile/summon/effect specials).
- **Unrelated block exception:** `mugen-joj-death-13` block action 40 remains
  documented above and in `tools/MUGEN_PIPELINE.md`.

## Verification

- `python3 tools/audit_attack_rows.py --roster mugen`
  → 759 fighters / 2,277 normal rows checked, 0 errors, 0 hitboxless.
- `python3 tools/audit_attack_rows.py --roster kofa`
  → 1,011 fighters / 3,033 normal rows checked, 0 errors, 0 hitboxless.
- `python3 tools/audit_attack_rows.py --roster sfa`
  → 5 fighters / 30 browser rows checked, 0 errors, 0 hitboxless.
- `verify_movesets.mjs`, `verify_kofa_roster.py`, `verify_mugen_roster.py`
  and `verify_live_results.py` all exit 0; exact regenerated counts are in
  `tools/MUGEN_PIPELINE.md` and `kofa-audit.md`.
- `node tools/generate_pose_aliases.mjs` rerun produces the same
  `assets/pose-aliases.json` SHA-256:
  `cf31e6bbd219d1d7a4a57867743befa879c928bac1609816f96f31f5a6bd5d4b`.
