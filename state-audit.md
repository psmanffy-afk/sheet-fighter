# SFA3 roster verification

Date: 2026-12-14. This replaces the earlier state-row audit, which said “I did
not watch video” and had stale row labels.

> 2026-12-15 update: 1,011 KOFA packs were added beside these five SFA3
> fighters. Their audit is in [`kofa-audit.md`](kofa-audit.md). The SFA3 rows
> and evidence below are unchanged; `SFA_ROSTER` holds the five entries
> described here, and the combined `ROSTER` appends the KOFA entries.
>
> 2026-12-16 update: 759 M.U.G.E.N packs were added; the combined `ROSTER` is
> now 1,775 fighters (5 SFA3 + 1,011 KOFA + 759 M.U.G.E.N). Full pose-correctness
> coverage is in [`tools/MUGEN_PIPELINE.md`](tools/MUGEN_PIPELINE.md): the five
> SFA3 fighters account for 65 rows = 60 strict artwork+geometry rows + 5
> source-alias rows (3 alias pairs: `dan` and `ken` walk/back clones, `dhalsim`
> taunt row reuse), with 0 integrity-only rows.

## Roster from the code

`js/data.js` exports `SFA_ROSTER` (re-exported into the combined `ROSTER`) with
five playable SFA3 fighters: **KEN**, **DAN**, **CAMMY**, **KARIN**, **DHALSIM**.
Within this SFA3 subset there is no hidden sixth roster entry. The four-button
build maps Light, Heavy, Kick and Special to one standing normal/special per
fighter; it is a reduction of the SFA3 six-button movelist. The first 16 move
rows below are the previous audit rows and are unchanged; the four Dhalsim
rows are appended.

Evidence is in `shots/sfa/evidence/`; the list of pages, GIFs and the Dreamcast
video is in [`SOURCES.md`](shots/sfa/evidence/SOURCES.md). The animated GIFs
were watched in motion, not just read as move names. The live proof was made in
the browser with a 2P match; the HUD (`#fill-p1`, `#fill-p2`, `#meter-p1`,
`#meter-p2`) was read before and after every attack. The raw log is
[`live-results.json`](shots/sfa/live-results.json).

## Per-fighter, per-move comparison

“Source frames” is the original-game startup/active/recovery count.
“Build has” is the current row, animated sprite range, active sprite frames,
source-timed hold array, and balance damage/meter. “Live proof” is the measured
browser result; each pose link is the contact pose, not the startup. Dhalsim's
special link is the fireball in flight because the move is a projectile.
`PASS` means the source pose/row and source timing via holds agree with the
build, and the live damage/meter equal `js/data.js`. **17 rows are full PASS;
the three existing multi-hit source specials are `PASS (timing)`.** Their
source strong/medium versions are multi-hit and this build's special is a
one-hit reduction, which is disclosed in each row. Dhalsim's Yoga Fire has no
printed hit-count column; “1 hit” is inferred from the single fireball, so it
is a full PASS, not a timing-only row.
**0 rows are PARTIAL; 20/20 pass the timing and pose verification.**

| Character | Move | Original-game evidence (source + specific clip/page) | Expected pose / source frames | Build has (row, anim, active, holds, damage/meter) | Live proof | Verdict | Fix applied |
| --- | --- | --- | --- | --- | --- | --- | --- |
| KEN | Light / JAB | SuperCombo [SFA3 Ken](https://wiki.supercombo.gg/w/Street_Fighter_Alpha_3/Ken) standing normals; TFG `ken_ken-sfa-lp.gif` (lead-arm jab) | Standing lead jab; source `JAB` row, 4 sprites, **3/4/7** | row 3 `JAB`, anim 0-3, active [1,1], holds [3,4,3,4] (14 ticks), 44 dmg / +6 | 44 dmg, +6; [pose](shots/sfa/live/ken_lp_pose.png) · [hit](shots/sfa/live/ken_lp_hit.png) | PASS | Added the guard/startup frame and source holds; active moved [0,0] → [1,1] |
| KEN | Heavy / STRONG | SuperCombo Ken standing normals; TFG `ken_ken-sfa-mp.gif` (straight strong) | Standing straight; source `STRONG / FIERCE` row, 6 sprites, **far Strong 5/6/21** | row 4 `STRONG / FIERCE`, anim 0-5, active [2,2], holds [2,3,6,7,7,7] (32 ticks), 84 dmg / +9 | 84 dmg, +9; [pose](shots/sfa/live/ken_hp_pose.png) · [hit](shots/sfa/live/ken_hp_hit.png) | PASS | Source holds reproduce 5/6/21; active [2,4] → [2,2] |
| KEN | Kick / SHORT | SuperCombo Ken standing normals; TFG `ken_ken-sfa-lk.gif` (short kick) | Standing short kick, not the close strong punch; source `SHORT` row, 6 sprites, **6/4/10** | row 5 `SHORT`, anim 1-4, active [1,2], holds [6,2,2,10] (20 ticks), 72 dmg / +8 | 72 dmg, +8; [pose](shots/sfa/live/ken_kick_pose.png) · [hit](shots/sfa/live/ken_kick_hit.png) | PASS | Replaced `CLOSE STRONG` with `SHORT`; source holds reproduce 6/4/10 |
| KEN | Special / SHOURYUU KEN | [All About ZERO3 PDF p.37](shots/sfa/evidence/aaz3/ken_special_p37.png) (book p.35), strong Shoryuken; Fandom `ShoryukenAlpha.gif` / `KenDP.gif`; TFG `ken3_ken-shoryu.gif` | Rising Shoryuken; strong **3/26/39**, air 10–65; source **3-hit**, 7 sprites | row 6 `SHOURYUU KEN`, anim 0-6, active [2,4], holds [1,2,8,9,9,19,20] (68 ticks), 140 dmg / −50, build 1 hit | 140 dmg, −50 (meter 53→3); special adds 1 hit (HUD 4 = 3 normals + 1 special); [pose](shots/sfa/live/ken_special_pose.png) · [hit](shots/sfa/live/ken_special_hit.png) | PASS (timing) | Source holds for strong 3/26/39; source 3-hit vs build 1-hit disclosed; active [2,4] kept |
| DAN | Light / JAB | SuperCombo [SFA3 Dan](https://wiki.supercombo.gg/w/Street_Fighter_Alpha_3/Dan) Jab 3/4/7; TFG `dan_dan-sfa-jab.gif` | Standing lead jab; source `JAB` row, 3 sprites, **3/4/7** | row 3 `JAB`, 3 manual frames, anim 0-2, active [1,1], holds [3,4,7] (14 ticks), 42 dmg / +6 | 42 dmg, +6; [pose](shots/sfa/live/dan_lp_pose.png) · [hit](shots/sfa/live/dan_lp_hit.png) | PASS | Added the guard/startup frame; manual boxes separate guard and punch; active [1,1] |
| DAN | Heavy / STRONG | SuperCombo Dan Strong 4/8/11; TFG `dan_dan-sfa-strong.gif` (body blow) | Standing body blow; source `STRONG` row, 5 sprites, **4/8/11** | row 4 `STRONG`, 4 manual frames, anim 0-3, active [1,1], holds [4,8,6,5] (23 ticks), 82 dmg / +9 | 82 dmg, +9; [pose](shots/sfa/live/dan_hp_pose.png) · [hit](shots/sfa/live/dan_hp_hit.png) | PASS | Added the guard/startup frame; manual box starts on the body blow; source holds |
| DAN | Kick / SHORT | SuperCombo Dan Short 6/6/8; TFG `dan_dan-sfa-short.gif` (knee) | Standing knee; source `SHORT` row, 3 sprites, **6/6/8** | row 5 `SHORT`, anim 0-2, active [1,1], holds [6,6,8] (20 ticks), 70 dmg / +8 | 70 dmg, +8; [pose](shots/sfa/live/dan_kick_pose.png) · [hit](shots/sfa/live/dan_kick_hit.png) | PASS | Removed the `*Forward Only` side kick; added guard/startup and source holds |
| DAN | Special / KORYUU KEN | [All About ZERO3 PDF p.113](shots/sfa/evidence/aaz3/dan_special_p113.png) (book p.110), strong Koryuken; Fandom `Dan-koryuken1.gif` / `Dan-sc-shoryuken.gif` | Rising Koryuken; strong **5/23/43**, air 11–60; source **3-hit**, 5 sprites | row 6 `KORYUU KEN`, anim 1-4, active [1,2], holds [5,12,11,43] (71 ticks), 136 dmg / −50, build 1 hit | 136 dmg, −50 (meter 53→3); special adds 1 hit (HUD 4 = 3 normals + 1 special); [pose](shots/sfa/live/dan_special_pose.png) · [hit](shots/sfa/live/dan_special_hit.png) | PASS (timing) | Source holds for strong 5/23/43; source 3-hit vs build 1-hit disclosed; active [1,2] kept |
| CAMMY | Light / JAB | SuperCombo [SFA3 Cammy](https://wiki.supercombo.gg/w/Street_Fighter_Alpha_3/Cammy) close Jab 3/4/8, far Jab 4/4/8; TFG `cammy_cammy-lp.gif` | Standing lead jab; source `JAB` row, 5 sprites, **far 4/4/8** (close 3/4/8) | row 4 `JAB`, anim 0-3, active [1,2], holds [4,2,2,8] (16 ticks), 42 dmg / +6 | 42 dmg, +6; [pose](shots/sfa/live/cammy_lp_pose.png) · [hit](shots/sfa/live/cammy_lp_hit.png) | PASS | Corrected the old JAB/STRONG overlap; removed empty final frame; source holds (far) |
| CAMMY | Heavy / STRONG | SuperCombo Cammy close Strong 4/4/16, far Strong 6/4/11; TFG `cammy_cammy-mp.gif` | Standing straight; source `STRONG` row, 6 sprites, **close 4/4/16** | row 5 `STRONG`, anim 1-5, active [1,2], holds [4,2,2,8,8] (24 ticks), 80 dmg / +9 | 80 dmg, +9; [pose](shots/sfa/live/cammy_hp_pose.png) · [hit](shots/sfa/live/cammy_hp_hit.png) | PASS | Re-extracted from the STRONG row; source holds (close), two punch frames active |
| CAMMY | Kick / SHORT | TFG `cammy_cammy-lk.gif` (high kick); SuperCombo Cammy close Short 3/6/6, far Short 4/2/16 | Standing high kick; source `SHORT` row, 4 sprites, **far 4/2/16** | row 6 `SHORT`, anim 1-3, active [1,1], holds [4,2,16] (22 ticks), 68 dmg / +8 | 68 dmg, +8; [pose](shots/sfa/live/cammy_kick_pose.png) · [hit](shots/sfa/live/cammy_kick_hit.png) | PASS | Active [1,2] → [1,1] (knee startup, high kick contact); source holds (far) |
| CAMMY | Special / SPIRAL ARROW | [All About ZERO3 PDF p.183](shots/sfa/evidence/aaz3/cammy_special_p183.png) (book p.180), medium Spiral Arrow; Fandom `Cammy_spiral_arrow.gif`; TFG `cammy3_cammy-cannondrill.gif` | Horizontal Spiral Arrow; medium **8/25/21**, air 14–33; source **2-hit**, 6 sprites | row 7 `SPIRAL ARROW`, anim 0-6, active [3,5], holds [4,2,2,9,8,8,21] (54 ticks), 132 dmg / −50, build 1 hit | 132 dmg, −50 (meter 53→3); special adds 1 hit (HUD 4 = 3 normals + 1 special); [pose](shots/sfa/live/cammy_special_pose.png) · [hit](shots/sfa/live/cammy_special_hit.png) | PASS (timing) | Source holds for medium 8/25/21; source 2-hit vs build 1-hit disclosed; frame 6 duplicate recovery hold; active [3,5] kept |
| KARIN | Light / JAB | SuperCombo [SFA3 Karin](https://wiki.supercombo.gg/w/Street_Fighter_Alpha_3/Karin) Jab 3/3/8; TFG `karin_karin-sfa3-lp.gif` | Standing lead jab; source `JAB` row, 5 sprites, **3/3/8** | row 4 `JAB`, anim 0-3, active [1,2], holds [3,2,1,8] (14 ticks), 43 dmg / +6 | 43 dmg, +6; [pose](shots/sfa/live/karin_lp_pose.png) · [hit](shots/sfa/live/karin_lp_hit.png) | PASS | Corrected row from `STRONG` to `JAB`; removed empty final frame; source holds |
| KARIN | Heavy / STRONG | SuperCombo Karin Strong 5/6/11; TFG `karin_karin-sfa3-mp.gif`; still `karin_strong.png` | Standing Strong **kick** (leg extension); source `STRONG` row, 7 sprites, **5/6/11** | row 5 `STRONG`, anim 0-5, active [1,3], holds [5,2,2,2,5,6] (22 ticks), 83 dmg / +9 | 83 dmg, +9; [pose](shots/sfa/live/karin_hp_pose.png) · [hit](shots/sfa/live/karin_hp_hit.png) | PASS | Corrected row from `FIERCE` to `STRONG`; manual boxes keep the leg/head and drop adjacent limbs; source holds |
| KARIN | Kick / SHORT | SuperCombo Karin Short 5/5/15; TFG `karin_karin-sfa3-lk.gif` | Standing side kick; source `SHORT` row, 6 sprites, **5/5/15** | row 6 `SHORT`, anim 1-4, active [1,2], holds [5,2,3,15] (25 ticks), 71 dmg / +8 | 71 dmg, +8; [pose](shots/sfa/live/karin_kick_pose.png) · [hit](shots/sfa/live/karin_kick_hit.png) | PASS | Prior fix from `FORWARD`; manual boxes, source holds and active frames rechecked |
| KARIN | Special / HOU SHOU | SuperCombo Karin Hou Shou (startup 10/11/12, active 8, recovery 36/40/46) and `karin_HS_1..11.png`; Fandom `Karin-chistrk.gif` | Raised-palm Hou Shou; 11-frame source sequence, **Jab 10/8/36** | row 7 `HOU SHOU`, 11 frames, anim 0-10, active [5,7], holds [2,2,2,2,2,3,2,3,12,12,12] (54 ticks), 135 dmg / −50 | 135 dmg, −50 (meter 53→3); [pose](shots/sfa/live/karin_special_pose.png) · [hit](shots/sfa/live/karin_special_hit.png) | PASS | Prior fix from `RESSEN CHOU`; 13→11 frames; source holds reproduce 10/8/36; active window on the palm |
| DHALSIM | Light / FAR JAB | SuperCombo [SFA3 Dhalsim](https://wiki.supercombo.gg/w/Street_Fighter_Alpha_3/Dhalsim), Far Standing Jab A/V **3/9/10** (X 4/4/10) | Standing far jab; source `JAB` row, 4 sprites, **3/9/10** | row 4 `JAB`, anim 0-3, active [2,2] (9 ticks), holds [2,1,9,10] (22 ticks), 44 dmg / +6 | 44 dmg, +6; [pose](shots/sfa/live/dhalsim_lp_pose.png) · [hit](shots/sfa/live/dhalsim_lp_hit.png) | PASS | Added Dhalsim row; guard/startup first sprite; source holds and live hit |
| DHALSIM | Heavy / STRETCHED STRONG | SuperCombo SFA3 Dhalsim, Far 5MP **10/4/15**; sheet label `STRETCHED STRONG` | Standing far straight, full arm stretch; source `STRETCHED STRONG` row, 6 sprites, **10/4/15** | row 5 `STRETCHED STRONG`, anim 0-5, active [3,3] (4 ticks), holds [4,4,2,4,7,8] (29 ticks), 84 dmg / +9 | 84 dmg, +9; [pose](shots/sfa/live/dhalsim_hp_pose.png) · [hit](shots/sfa/live/dhalsim_hp_hit.png) | PASS | Rebuilt the 6-frame row so the full stretch is one pose; active [3,3]; source holds |
| DHALSIM | Kick / STRETCHED SHORT | SuperCombo SFA3 Dhalsim, Far 5LK **8/4/12**; sheet label `STRETCHED SHORT` | Standing far short, full leg stretch; source `STRETCHED SHORT` row, 6 sprites, **8/4/12** | row 6 `STRETCHED SHORT`, anim 0-5, active [3,3] (4 ticks), holds [3,3,2,4,6,6] (24 ticks), 72 dmg / +8 | 72 dmg, +8; [pose](shots/sfa/live/dhalsim_kick_pose.png) · [hit](shots/sfa/live/dhalsim_kick_hit.png) | PASS | Rebuilt the 6-frame row so the full leg stretch is one pose; active [3,3]; source holds |
| DHALSIM | Special / YOGA FIRE | [All About ZERO3 PDF p.121](shots/sfa/evidence/aaz3/dhalsim_p121.png) (book p.118), strong Yoga Fire; p.121 prints timing **13/1/47** and damage **12~1**, but **no hit-count column**; “1 hit” is inferred from the single fireball, not printed | Fireball at chest; source `YOGA FIRE` row, 4 sprites, **13/1/47**, projectile | row 7 `YOGA FIRE`, anim 0-3, active [2,2] (1 tick spawn frame), holds [10,3,1,47] (61 ticks), 134 dmg / −50, build 1 projectile hit | 134 dmg, −50 (meter 53→3); [pose with fireball](shots/sfa/live/dhalsim_special_pose.png) · [hit](shots/sfa/live/dhalsim_special_hit.png) | PASS | New `fireball` row 8 (8 frames) and `spawnAt:2` projectile; source 1-hit is inferred, not printed; build 1 projectile hit; no reduction |

Every live damage/meter value equals `js/data.js`: all five specials spent 50
meter (53→3) and the normals gained +6/+9/+8. Dhalsim's measured rows are 44,
84, 72 and 134 damage with meter +6, +9, +8 and −50. The screenshots show the
pose capture and the landed hit/HUD. Context captures for the fifth slot are
[select](shots/sfa/live/dhalsim_select.png), [idle](shots/sfa/live/dhalsim_idle.png)
and the [53-meter special-before frame](shots/sfa/live/dhalsim_special_before.png).
The per-fighter proof sheets are
[Ken](shots/sfa/live_attacks_ken.png), [Dan](shots/sfa/live_attacks_dan.png),
[Cammy](shots/sfa/live_attacks_cammy.png), [Karin](shots/sfa/live_attacks_karin.png),
[Dhalsim](shots/sfa/live_attacks_dhalsim.png); the combined pose grid is
[live_attacks_all.png](shots/sfa/live_attacks_all.png). The four special proofs
with pose, landed hit and meter are [here](shots/sfa/live_specials.png).
Dhalsim's [special pose](shots/sfa/live/dhalsim_special_pose.png) shows the
fireball in flight; the [hit](shots/sfa/live/dhalsim_special_hit.png) shows the
HUD after the 53→3 spend.

### Source timing, including the specials

The normal counts are from the SuperCombo SFA3 pages listed in
[`SOURCES.md`](shots/sfa/evidence/SOURCES.md). Dhalsim's Far Standing Jab
(A/V **3/9/10**), Far 5MP (**10/4/15**) and Far 5LK (**8/4/12**) come from the
SuperCombo Dhalsim page. The three existing special counts were not published in
the SuperCombo special-move descriptions, [StrategyWiki's SFA3 Moves
page](https://strategywiki.org/wiki/Street_Fighter_Alpha_3/Moves), or a
[FightAholics](https://www.fightaholics.com/) SFA3 special table. The counts
used here are from the scanned official guide:

- **All About Street Fighter ZERO3**, Internet Archive item
  [`All_About_Street_Fighter_ZERO3_Hight_Quality`](https://archive.org/details/All_About_Street_Fighter_ZERO3_Hight_Quality).
  - Ken PDF p.37 (book p.35), strong Shoryuken: **3/26/39**; air 10–65;
    source **3-hit**.
  - Dan PDF p.113 (book p.110), strong Koryuken: **5/23/43**; air 11–60;
    source **3-hit**.
  - Cammy PDF p.183 (book p.180), medium Spiral Arrow: **8/25/21**; air 14–33;
    source **2-hit**. The strong Spiral Arrow is the two-hit 8/6+19/24 version;
    the build’s single-hit special uses the medium row.
  - Dhalsim PDF p.121 (book p.118), strong Yoga Fire: **13/1/47**; one damage
    entry, damage chart **12~1**, no printed hit-count column (single projectile,
    treated as 1-hit). The build uses 134 balance damage and a 72×72 projectile;
    the source damage number is not reproduced.

The build's one-hit special resolves a single hit for the three existing
multi-hit specials, not the source 3/3/2-hit sequences. That is a disclosed
hit-count reduction; the startup/active/recovery counts, poses and one-hit
damage/meter are verified. Those three rows are therefore `PASS (timing)`, not
a claim to reproduce the source hit sequence. Dhalsim's source special is
a single projectile with one damage entry, treated as 1-hit, so his row is a
full PASS with no hit-count reduction.

Local page copies are in [`shots/sfa/evidence/aaz3/`](shots/sfa/evidence/aaz3/README.md).
The guide is a Japanese scan; the numbers are read from the printed time charts,
not from an OCR guess. The prior public-page search is recorded in
[`SOURCES.md`](shots/sfa/evidence/SOURCES.md).

### What the frame holds mean

`js/data.js` stores a `holds` array for all **20** source-timed moves. `js/game.js`
advances these animations on the fixed 60 Hz tick, not on `fps`: the array
distributes the source startup, active and recovery ticks over the row’s sprite
frames. For example, Ken’s Jab is [3,4,3,4] = 3 startup, 4 active, 7 recovery;
Ken’s strong Shoryuken is [1,2,8,9,9,19,20] = 3/26/39; Dhalsim’s Yoga Fire is
[10,3,1,47] = 13 startup, 1 active and 47 recovery ticks. The active `hitFrames`
hold the source contact tick count. The live proof was recaptured after every
hold change.

Cammy’s Spiral Arrow source row has 6 sprites. Its last drill sprite is repeated
as a derived frame 6 so the 21-frame recovery has a sprite to hold; this is a
hold of the same pose, not a new drawing. The frame JSON now has 7 frames for
that row. The three existing special active windows reproduce the source active
counts; the build resolves one hit, not the source 3/3/2-hit sequences. The
hit-count reduction is separate from the timing match. Dhalsim's special is a
separate projectile path rather than a one-hit melee contact.

## Per-character state audit

The 13-state row captures are rebuilt from the corrected frame JSON:
[Ken](shots/sfa/states-ken.png) · [Dan](shots/sfa/states-dan.png) ·
[Cammy](shots/sfa/states-cammy.png) · [Karin](shots/sfa/states-karin.png) ·
[Dhalsim](shots/sfa/states-dhalsim.png).
[`state-logs.json`](shots/sfa/state-logs.json) has 65 row-audit entries (13 per
fighter) with the row, source label, animated range and source sheet. The sheets
remove the source green key so the sprites sit on the dark audit panel; the game
removes the same key at runtime. They are row-audit captures, not live game
screenshots; the live proof is the 20 attack captures above. Dhalsim's frame 8
`fireball` row is a projectile effect, not one of the 13 fighter states; the
live special proof captures it in flight.

| State | Ken | Dan | Cammy | Karin |
| --- | --- | --- | --- | --- |
| idle | 0 `STANCE` | 0 `STANCE` | 0 `STANCE` | 0 `STANCE` |
| walk | 1 `WALK FORWARD` | 1 `WALK FORWARD` | 1 `WALK FORWARD` | 1 `WALK FORWARD` |
| back | 12 walk row, reversed | 12 walk row, reversed | 2 `WALK BACKWARD` | 2 `WALK BACKWARD` |
| jump | 2 `FORWARD JUMP` | 2 `JUMP` | 3 `JUMP` | 3 `JUMP` |
| lp | 3 `JAB` | 3 `JAB` | 4 `JAB` | 4 `JAB` |
| hp | 4 `STRONG / FIERCE` | 4 `STRONG` | 5 `STRONG` | 5 `STRONG` |
| kick | 5 `SHORT` | 5 `SHORT` | 6 `SHORT` | 6 `SHORT` |
| special | 6 `SHOURYUU KEN` | 6 `KORYUU KEN` | 7 `SPIRAL ARROW` | 7 `HOU SHOU` |
| block | 7 `GUARD` | 7 `GUARD` | 8 `GUARD` | 8 `GUARD` |
| hurt | 8 `HIGH HIT` | 8 `HIGH HIT` | 9 `HIGH HIT` | 9 `HEAD HIT` |
| ko | 9 `KNOCKED DOWN` | 9 `KNOCKED DOWN` | 10 `KNOCKED DOWN` | 10 `KNOCKED DOWN` |
| win | 10 `VICTORY 1` | 10 `VICTORY 2` | 11 `VICTORY 1` | 11 `VICTORY 2` |
| taunt | 11 `VICTORY 2` (no taunt row) | 11 `JUMP TAUNT` | 12 `TAUNT / INTRO 2` | 12 `INTRO 1 / TAUNT / VICTORY 1` |

The fifth column is kept separate so the original 13-state table stays intact:

| State | Dhalsim |
| --- | --- |
| idle | 0 `STANCE` |
| walk | 1 `WALK FORWARD` |
| back | 2 `WALK BACKWARD` |
| jump | 3 `FORWARD JUMP` |
| lp | 4 `JAB` |
| hp | 5 `STRETCHED STRONG` |
| kick | 6 `STRETCHED SHORT` |
| special | 7 `YOGA FIRE` |
| block | 9 `GUARD` |
| hurt | 10 `HIGH HIT` |
| ko | 11 `KNOCKED DOWN` |
| win | 12 `VICTORY 1` |
| taunt | 12 `VICTORY 1` (shared; no taunt row) |

The corrected state mistakes from the old audit:

- Karin’s first five rows were shifted: the old idle was `WALK FORWARD`, the old
  walk was `WALK BACKWARD`, the old back was `JAB`, the old lp was `STRONG`, and
  the old hp was `FIERCE`. They now read `STANCE`, `WALK FORWARD`, `WALK
  BACKWARD`, `JAB`, `STRONG`.
- Ken’s kick was the `CLOSE STRONG` row, not `SHORT`. It now uses `SHORT`.
- Dan’s hp extraction overlapped the JAB and started on a guard; the kick
  extraction included the `*Forward Only` side kick. Both now use the punch /
  Short-knee frames.
- Cammy’s hurt was `KNOCKED DOWN` and her ko was `KO GET UP`; they now use
  `HIGH HIT` and `KNOCKED DOWN`. Her hp no longer overlaps the JAB row.
- Karin’s special is the 11-frame `HOU SHOU` row, not the 13-frame extraction
  that split crouched poses.
- Dhalsim’s HP/kick first extraction split the long limb into separate boxes
  and cut the full stretch. The 6-frame rows now keep the guard, wind-up, reach,
  full stretch, retract and end guard as separate source poses; the full stretch
  is one box and is the active frame.

Known state limitations, not hidden:

- Ken has no `TAUNT` row in this sheet; the mapped taunt uses `VICTORY 2`. Dan’s
  taunt is `JUMP TAUNT`. Ken’s jump row is `FORWARD JUMP`, not a neutral jump.
- Ken and Dan have no separately drawn `WALK BACKWARD` row; `back` is row 12,
  a reversed copy of the walk row. Cammy, Karin and Dhalsim have real back rows.
  The reversed row is a duplicate, not a separately drawn source state.
- Dhalsim has no `TAUNT` row in this sheet; the mapped taunt reuses `VICTORY 1`.
  His frame 8 `fireball` row is an effect strip, not a fighter state and not one
  of the 13 state rows; the live special pose shows it in flight.
- The state sheets are raw-row captures, not live game screenshots. This is the
  remaining difference from the old `states-karin.png`; the live attack proof is
  separate and complete for all 20 moves.

## Fix log

- `tools/extract_labeled_rows.py`: component-aware frame grouping; full-height
  boxes; manual boxes for the split Dan LP/HP, Karin LP/HP/kick and Cammy
  LP/HP/kick/special rows; manual left-edge repairs for Ken LP/HP; added the
  `back` row 12 for Ken and Dan so the JSON has all 13 rows. Dan LP/HP now
  include the guard/startup frame so the source 3/4/7 and 4/8/11 counts have a
  frame to start on. Cammy’s Spiral Arrow gets one derived final-frame hold for
  the source recovery. Added the Dhalsim action map plus 6-frame manual boxes
  for `STRETCHED STRONG` and `STRETCHED SHORT`; the `fireball` strip is split
  into 8 equal source frames.
- `assets/frames/*.json`: rebuilt. All five fighters now have 13 state rows;
  Dhalsim’s HP/kick rows have 6 frames each and his split fireball row has 8.
  Karin’s special is 11 frames; Cammy’s Spiral Arrow row has 7 frames (6 source
  sprites plus the recovery hold); Karin’s first five rows are the correct
  labels; Cammy’s hurt/ko are the correct rows.
- `js/data.js`: five SFA3 roster entries (now `SFA_ROSTER`). Dhalsim adds rows 0–12, the 8-frame
  `fireball` projectile animation, source holds and a 50-cost projectile
  special. `holds` now covers all **20** moves, including Dhalsim 3/9/10,
  10/4/15, 8/4/12 and 13/1/47; the prior 16 are unchanged.
- `js/sprites.js`: carries `spec.holds` into every built animation, including
  Dhalsim’s `fireball` row.
- `js/game.js`: `advanceAnim` uses a 60 Hz tick accumulator and the hold array,
  so the verified moves reproduce the source startup/active/recovery counts.
  Projectiles record `meterOnHit`; Dhalsim’s fireball uses `spawnAt:2` and 0
  meter on hit, keeping the measured HUD spend at 53→3.
- `shots/sfa/states-*.png` and `state-logs.json`: regenerated from the corrected
  JSON (65 row entries, 13 per fighter). `tools/make_state_sheets.py` is the
  generator. Dhalsim’s HP/kick full-stretch poses are now whole boxes.
- `shots/sfa/live/*`: 40 proof screenshots (20 pose captures + 20 landed hits)
  from five 2P matches. Dhalsim also has select/idle and a special-before frame
  for the 53-meter context. The four specials are
  [live_specials.png](shots/sfa/live_specials.png); the full HUD records are in
  [`live-results.json`](shots/sfa/live-results.json). The proof sheets are
  generated by `tools/make_live_sheets.py`.
- `shots/sfa/live-results-baseline.json` freezes the 16 pre-existing live rows
  at this closeout. `tools/verify_live_results.py` compares them with the current
  file and checks the four Dhalsim rows use the normal-entry schema. It passes.
  No earlier Git baseline existed, so this prevents future drift rather than
  reconstructing a pre-closeout diff.
- `shots/sfa/evidence/aaz3/`: local copies of the four official-guide timing
  pages, including `dhalsim_p121.png`, plus the page mapping in `README.md`.
- Reproduce the derived artifacts from the repo root with
  `./tools/bootstrap.sh dhalsim` (or `all`). The bootstrap creates
  `.venv-tools`, installs the pinned `tools/requirements.txt`, and runs the
  extractor, state-sheet and live-sheet scripts. A clean run from those pins
  regenerated the Dhalsim frame JSON byte-for-byte here (same SHA-256) and
  rebuilt the 65 state logs and proof sheets.
- `shots/sfa/evidence/`: source files copied, including the SuperCombo frame
  captures, TFG/Fandom animated GIFs and the 6:01 Dreamcast match video.

## Open items / honest limits

- **20 PASS (17 full, 3 timing-only), 0 PARTIAL.** All 20 moves have cited
  source timing and build holds that satisfy the counts. The three existing
  specials are multi-hit in the source (Ken strong 3, Dan strong 3, Cammy
  medium 2); the build’s one-hit special reduces them to one hit. Timing, pose
  and one-hit damage/meter are verified; the source hit sequence is not
  reproduced. This is the one disclosed build limit left in those three
  specials. Dhalsim’s Yoga Fire has no printed hit-count column; “1 hit” is
  inferred from the single fireball. The build resolves one projectile hit, so
  there is no hit-count reduction.
- The official guide’s Special-move charts use the **strong** Shoryuken for Ken,
  **strong** Koryuken for Dan, **medium** Spiral Arrow for Cammy, and **strong**
  Yoga Fire for Dhalsim. These are the variants that match the build’s one
  special and single-hit damage model; the other strengths are not implemented.
- The build is a four-button reduction. Heavy uses the `STRONG` row (Ken’s row
  is `STRONG / FIERCE`); it is not a claim to reproduce the six-button SFA3 HP
  normal, crouch normals, air normals, throws or the full special/super list.
  Dhalsim’s normals are the **far** variants; close normals and command normals
  are not separate buttons here.
- The actual footage is the TFG/Fandom animated GIFs for the original four
  fighters plus the Dreamcast match video for Karin. Dhalsim has no separate
  GIF or match video in this pass; his source poses are the labeled TSR sheet,
  his timing is the guide p.121 chart, and his hit/meter proof is the live 2P
  capture. YouTube downloads were blocked here.
- The guide’s Yoga Fire damage chart reads **12~1**; the build uses 134 balance
  damage on a 1000-health bar. That is a balance value, not a claim to reproduce
  the guide’s damage number.
- The per-character state audit is a row capture, not a live 13-state capture.
  It uses the corrected frame JSON and covers all 13 state rows; the live proof
  covers all 20 attacks. Dhalsim’s 8-frame fireball effect row is shown in the
  live special pose, not in the 13 state rows.
- The SFA3 roster subset is five: Ken, Dan, Cammy, Karin and Dhalsim. There
  is no hidden sixth SFA3 slot, and the original 16 audit rows still carry their
  prior PASS verdicts. The full browser roster adds 1,011 verified KOFA packs;
  see [`kofa-audit.md`](kofa-audit.md).
- The four Dhalsim live rows use the older normal-entry schema. The original
  16 rows keep their prior fields, including the extra source fields on three
  specials, because this pass was required not to change them. A fully uniform
  20-row schema would require rewriting those legacy rows.
