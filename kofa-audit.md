# KOFA roster verification

Date: 2026-12-15 (updated 2026-12-17 for the pose-correctness review, exact frame-sharing rules, jump action 41 reimport, attack-hitbox audit, and visual proof-page pass).

## Source

- Shared folder: [KOF Anthology / KOFA Google Drive folder](https://drive.google.com/drive/folders/1tIaGyicJyOceZ0wBE2BZHAYOSjNeict6?usp=sharing).
- Manifest: [`tools/kofa_drive.json`](tools/kofa_drive.json) lists all **1,011** `.zip` packs across the 21 letter folders (`A` through `XYZ`). The source folder totals about 6.85 GB.
- Each pack is a M.U.G.E.N character bundle (`.def`, `.air`, `.sff`, `.cns`/`.cmd`, sounds, palettes), not a flat sprite sheet.

Two Drive archives (`li-sima-kofa.zip` and `lien-kofa.zip`) have random bytes over their first local entries while the central directory and later entries are intact. Intact copies of the same two packs were recovered from the author's public MEGA mirror (`KOFA-Chars-Pack`, decrypted with MEGA AES-CTR) and stored in [`tools/kofa_local/`](tools/kofa_local). Both pass `zipfile.testzip()`. The importer prefers these local copies by filename; the other 1,009 packs stream from Drive.

## Import method

[`tools/import_kofa.py`](tools/import_kofa.py) converts each pack to one RGBA atlas, one metadata file and one 260x144 portrait:

- Output: `assets/kofa/{sheets,meta,portraits}/kofa-*.png|json`, plus the generated catalogue `assets/kofa/index.json`, `js/kofa-roster.js` and an empty `assets/kofa/failures.json`.
- M.U.G.E.N formats read: AIR action tables; SFF v1 PCX sprites and shared palettes; SFF v2 palettes and raw, RLE8, RLE5, LZ5 and PNG sprites.
- SFF v1 shared-palette rule follows the format: `samePalette` is the single byte at subheader offset 18; only sprites that own a palette refresh it. Reading it as a 16-bit value corrupted palettes where the comment byte at offset 19 was non-zero (fixed on `kofa-sinobu` and the other SFF v1 packs).
- SFF v2 LZ5/RLE5 decoders were added for `kofa-jun-lee` and similar packs; SFF v1 axes are read as signed 16-bit values.
- Frames are cropped to their non-transparent bounds and keep AIR/SFF axis offsets as per-frame `ox`/`oy`. Atlas pixels are already RGBA, so `js/sprites.js` skips colour keying when `meta.alpha` is true.
- Lazy loading: only the five SFA3 fighters preload; a KOFA atlas is fetched when a fight starts. Roster select uses 8 cards per page, 4 columns, search and Prev/Next paging.

### Action mapping and CNS resolution

`idle=0`, `walk=20`, `back=21`, `jump=41` (42/43/40 fallback; 40 is the one-frame jump-start crouch, 41+ are the airborne animations), `lp=200`, `hp=210`, `kick=220/230`, `special=1000–1999` fallback, `block=150`, `hurt=5000`, `ko=5100`, `win=180/181`, `taunt=195`. Each row has a small candidate chain for packs that use alternate action numbers.

Some packs number their AIR actions differently from their CNS states. The importer now reads every `.cns`, `.st` and `.cmd` file in the pack, builds a `[Statedef N]` table with constant `anim = ...` values (including both branches of simple `ifelse(...)` expressions) and constant `ChangeState` redirects, and resolves the standard state slots:

| Row | State slots tried |
| --- | --- |
| lp | 200, 205, 211, 201, 202, 203 |
| hp | 210, 215, 211, 216, 205, 212, 213 |
| kick | 220, 230, 231, 225, 235, 236, 240, 245, 246, 250, 430, 440 |
| special | 1000, 1100, 1050, 1200, 1400, 1600, 2000, 2100, 2200, 3000, 3100, 3900, 4000, 500, 501, 503, 504, 505, 6000, 6100, 6500, 7000 |
| win | 180, 181, 182, 183, 184, 190, 170 |
| taunt | 195 |

- Pass 1 selects the direct AIR mapping for every row. If the pack has at least one fallback row, pass 2 realigns `lp`, `hp` and `kick` through the CNS state table; packs with no fallback keep their direct mappings. This fixes packs whose AIR action numbers are shuffled relative to their states without changing packs that already had complete direct mappings; the later explicit `ROW_OVERRIDES` table handles the remaining hitboxless normal rows.
- `special`, `win` and `taunt` keep their direct AIR mapping when it works, and only use CNS states when no AIR candidate works. This preserves already-verified special/win/taunt poses.
- The two-pass policy is deterministic, so a full importer run reproduces the current action mappings, CNS provenance and fallback reasons rather than changing untouched packs' poses.
- `idle`, `walk`, `back`, `jump`, `block`, `hurt` and `ko` keep their direct AIR mapping.
- `ROW_OVERRIDES` in `tools/import_kofa.py` is a declarative table applied after direct/CNS selection: **24 normal rows across 15 packs** use a same-character body attack action. The attack-hitbox sweep added 23 rows whose default action had no `Clsn1` hitbox (for example `kofa-anji` lp/hp/kick = 300/320/340); the proof-page visual pass added `kofa-constans` kick 235 (the old action 220 showed only a red starburst effect). Each applied override is recorded as `action_overrides[row] = action` in the catalogue, metadata and generated JS roster; `tools/verify_kofa_roster.py` checks every configured override was applied and recorded. `FRAME_PICKS` in `tools/make_kofa_sheets.py` selects a cleaner proof frame where needed (`kofa-cyborg-n02` kick packed frame 4); the verifier validates every pick is in range.
- Every row resolved through CNS records `cns_actions[row] = {state, anim}` in the catalogue, metadata and generated JS roster.
- Every remaining fallback records a specific `fallback_reasons[row]` string in the catalogue, metadata and generated JS roster.

The 37 packs that had fallback rows were reimported with `--force`; the final two-pass policy reproduces their action mappings, CNS provenance and fallback reasons exactly (verified below). **46 of the 47 fallback rows now load a real pack animation.** The one remaining fallback is `kofa-raiden-mk` `taunt`:

> `no CNS Statedef for taunt state(s) [195]; AIR candidate action(s) [195] have no usable frames`

That pack's AIR action 195 points at sprites `6000,0`–`6000,3`, which do not decode from its SFF. Its CMD defines no taunt trigger, and its CNS has no `[Statedef 195]`; states 190–199 are intro/victory sequences, not a taunt. The row therefore stays an explicit idle fallback.

## Coverage

| Row | Genuine mapped | Fallback | Total |
| --- | ---: | ---: | ---: |
| idle, walk, back, jump, block, hurt, ko | 1,011 each | 0 | 7,077 |
| lp | 1,011 | 0 | 1,011 |
| hp | 1,011 | 0 | 1,011 |
| kick | 1,011 | 0 | 1,011 |
| special | 1,011 | 0 | 1,011 |
| win | 1,011 | 0 | 1,011 |
| taunt | 1,010 | 1 | 1,011 |
| **All rows** | **13,142** | **1** | **13,143** |

37 packs carry `cns_actions` provenance for **122 rows** (36 lp, 37 hp, 37 kick, 5 special, 4 win, 3 taunt), and 15 packs carry `action_overrides` for **24 normal attack rows**. The remaining 959 packs keep their previously verified direct AIR mappings. The total atlas frame count is **75,006**. Jump actions now use action 41 on 1,010 of 1,011 packs; `kofa-kyo-forgetten` keeps action 40 because it is the only usable jump action in that pack. Moving jump off the one-frame action 40 added **4,647** jump frames across the roster. The attack-hitbox row overrides changed 23 normal-row actions on 15 packs, net **-16 frames** (75,021 → 75,005). The proof-page visual pass then changed `kofa-constans` kick 220 → 235 (**+1 frame**: 75,005 → 75,006) and added a proof frame pick for `kofa-cyborg-n02` kick. `tools/import_kofa.py` filters rendered bbox <=1x1 placeholder frames in `clean_action_frames`; `kofa-hibiki` has 9 real idle frames and 5 jump frames (81 total).

Pose review (2026-12-17): shared-frame exemptions now require pixel-identical visible frames (transparent borders trimmed), not near-threshold lookalikes. A targeted audit of 103 of the then-current 170 KOFA frame-sharing pairs across 69 raw AIR packs found 93 with overlapping AIR sprite references and 10 exact pixel copies under different sprite IDs; no mis-mapped frame-sharing row remained. The only non-primary subset actions are `kofa-apollo` kick action 250 (a real kick candidate whose frames are reused in special 1000) and `kofa-gaara` kick action 205 (the pack's CNS kick state, sharing frames with hp 202 and idle). A follow-up class-level attack-hitbox sweep (see [`attack-audit.md`](attack-audit.md)) checked all **3,033 KOFA normal attack rows** (lp/hp/kick) against source AIR `Clsn1` definitions and fixed **23 hitboxless rows across 15 packs** through `ROW_OVERRIDES`; **0 hitboxless KOFA normal attack rows remain**. `kofa-anji` lp 205 (a non-attack 190,* clip with no `Clsn1`) now uses action 300 (state 300, `Soco Leve em Pe`, 1 `Clsn1` box), hp uses 320 and kick uses 340; the matching `mugen-svc-anji-kofa` rows use the same actions.

## Checks

  - `python3 tools/verify_kofa_roster.py` → **PASS: 1011/1011 KOFA packs; 13/13 rows each; 75006 frames; 13143 first-frame checks (13 rows x 1011 packs); 1 fallback row (1 pack) with recorded reasons; 122 CNS-resolved rows; 24 explicit action overrides; JS roster matches; all links valid**.
  - The same run prints **PROOF: 57/57 pages; 16 columns each (13 atlas rows + intro/crouch/run derived); 16176 cells artwork-checked vs effective atlas frames and outlined by status; 13143 rows: 12226 strict, 787 source alias, 128 frame sharing, 1 geometry exception, 1 fallback, 0 integrity-only; 916 exemptions = 788 source-alias + 128 frame-sharing rows (684 pairs); +3033 derived cells mirror base status**.
  - Pose-correctness coverage from `verify_movesets.mjs` (all 1,775 fighters, alias schema version 3): 23,075/23,075 rows covered = 21,576 strict artwork+geometry rows + 1 geometry-exception row (`kofa-ella` walk) + 1,278 source-alias rows + 220 frame-sharing rows (= 1,498 recorded artwork-reuse exemptions) + 0 integrity-only rows; 21,577 artwork-verified rows in total. Across the full roster there are 744 fighters / 1,143 exemption pairs = 859 source aliases (row-reuse 394, source-action 43, source-art 422) + 284 frame-sharing pairs (idle-frame-sharing 16, frame-sharing 268); KOFA alone has 447 fighters / 684 pairs (516 source aliases: row-reuse 233, source-action 14, source-art 269; plus 168 frame-sharing pairs: idle 5, pose 163) and 916 exemptions = 788 source-alias + 128 frame-sharing rows. All nine negative self-checks pass.
  - Checks manifest/catalog parity (including source filename and folder per pack), decodes `js/kofa-roster.js` and compares every record with `assets/kofa/index.json`, checks unique Drive IDs and fighter IDs, verifies every atlas/meta/portrait exists and the meta entry matches the catalogue, checks 13 rows per fighter, counts and action keys, every frame rectangle inside each RGBA atlas, finite numeric `ox`/`oy` on every frame, and a non-blank pixel crop for the first frame of **all 13 rows** (13,143 checks).
  - Checks `assets/kofa/index.json` is canonical JSON and `js/kofa-roster.js` is the exact generated file: the file bytes equal the header plus compact JSON of the catalogue records. This is stronger than parsed equality.
  - Checks `shots/kofa/pose-index.json` matches the catalogue order, page/row layout, summary counts, per-cell status and selected `frame_index` list; every one of the 57 proof pages is 2650×1682 (18 px legend strip + 16 columns × 18 row slots); every proof page has the legend strip; every one of the 16,176 proof cells (13,143 atlas cells + 3,033 derived `intro`/`crouch`/`run` cells) is non-blank, pixel-matched to the fitted effective atlas frame from the shared `proof_cell_frame()` selection, and has the expected status outline on all four corners (green `(60,170,95)` strict, amber `(230,170,50)` source alias, purple `(180,110,220)` frame sharing, blue `(70,150,235)` geometry exception, red `(150,55,55)` fallback); the effective alias ranges match the catalog rows, derived ranges match their base pose range/cap, and derived statuses mirror the base pose status. The proof layout and status helpers are shared from `tools/make_kofa_sheets.py` and `tools/pose_proof.py`, so generators and verifiers use one definition.
  - Checks every fallback row has a non-empty recorded reason and no non-fallback row has a reason; checks every `cns_actions` entry has integer state/anim and matches the row's action; checks every configured `ROW_OVERRIDES` entry was applied and recorded in `action_overrides`, and that every `action_overrides` entry matches the catalog action and has no fallback reason. It also validates every `FRAME_PICKS` entry against the packed row and effective alias range, and recomputes each proof cell from the selected packed frame through the shared `frame_pick_local()` helper in `tools/pose_proof.py`.
  - **All 13 rows are frame-decoded and pixel-checked at their first frame; no row is structural-only.** Frames after the first are structural-only: the verifier checks their atlas rectangle, origin and count, not their pixels. The verifier reads the generated RGBA atlases; it does not re-decode the original SFF/AIR files. Source decoding is done by the importer, and the proof sheets render the resulting atlas frames.
- A full forced reimport over all **1,011 packs** (8 workers, 335.9s) completed with **0 failures** after the jump action 41 priority was added. It produced 1,010 packs with jump action 41 and one with action 40 (`kofa-kyo-forgetten`), kept the 122 CNS-resolved rows and the single `kofa-raiden-mk` taunt fallback, and regenerated all atlases, catalogue entries and `js/kofa-roster.js`. The earlier read-only dry-run audit (340.8s, 0 diffs in `actions`, `cns_actions` and `fallback_reasons`) covered the previous action-40 mapping; that run was the jump-stage baseline. For the attack-hitbox sweep, the 15 packs with hitboxless normal rows were reimported with `--force` after adding `ROW_OVERRIDES`, then the alias registry, proof pages, catalogue and `js/kofa-roster.js` were regenerated. The visual proof-page pass then reimported `kofa-constans` with kick action 235 and regenerated the same outputs. `tools/audit_attack_rows.py --roster kofa` reports 1,011/1,011 fighters and 3,033/3,033 normal rows checked, 0 errors, 0 hitboxless rows.
- [`tools/import_kofa.py`](tools/import_kofa.py) exits non-zero when any pack fails, and `assets/kofa/failures.json` is empty.
- [`tools/make_kofa_sheets.py`](tools/make_kofa_sheets.py) rebuilt **57 pose-proof pages** in [`shots/kofa/`](shots/kofa) (`poses-001.png` … `poses-057.png`, index in `pose-index.json`). Each full page has 18 character rows; the last page has 3. Every page has a top legend strip with the exact status counts and **all 16 pose columns**: the 13 atlas rows (`idle`, `walk`, `back`, `jump`, `lp`, `hp`, `kick`, `special`, `block`, `hurt`, `ko`, `win`, `taunt`) plus derived `intro`, `crouch`, and `run` columns: **16,176 pose cells** = 13,143 atlas cells + 3,033 derived cells showing effective pose art from the atlases. Derived cells show a frame from their base pose row/range (`intro` = win, `crouch` = block first frame, `run` = first up to 4 walk frames) and mirror the base pose status (for example `kofa-raiden-mk` run shows walk art with label `run→r1 · a20 · A`). Remapped alias rows show the effective source art (for example `kofa-raiden-mk` taunt shows block row 8 with label `taunt→r8 · a150 · F`). Every cell has a status outline: green strict, amber source alias, purple frame sharing, blue geometry exception, red fallback. Page summary: 12,226 strict, 787 source alias, 128 frame sharing, 1 geometry exception, 1 fallback, 0 integrity-only; 916 exemptions = 788 source-alias + 128 frame-sharing rows; 684 exemption pairs.
- Visual review after the 13-row regeneration covered pages 003, 006, 014, 025, 041, 043, 044, 052 and 055 (162 fighters, 2,106 cells), including `ANGRY JOE`, `ELEMENT`, `BILL`, `KALL SU`, `RIN KAGAMINE`, `ROUGE`, `TJUKEY`, `TROUBLEMAN`, `YUNFEI`, `RAIDEN MK`, `RALF 94`, and the marked fallback cell ([crop](shots/kofa/fallback-cell-check.png)). A dedicated [`resolved-fallback-check.png`](shots/kofa/resolved-fallback-check.png) contact sheet shows all 47 formerly-fallback rows (46 resolved poses plus the one marked fallback) with their state→anim source. Two normal-remap contact sheets ([1](shots/kofa/normal-remap-check-1.png), [2](shots/kofa/normal-remap-check-2.png)) show all 71 `lp`/`hp`/`kick` rows whose action changed, with old→new action and state→anim source. For the 2026-12-17 re-render, regenerated jump cells for `kofa-alfred`, `kofa-agrail`, `kofa-alice`, `kofa-bill` and `kofa-gaara` were visually spot-checked and show the new airborne jump art. The visual proof-page pass spot-checked `kofa-anji`, `kofa-constans`, `kofa-cyborg-n02` and the other KOFA override rows; the regenerated `constans` kick action 235 and `cyborg-n02` kick frame 4 cells show clear body attack poses.

### Browser checks

The browser checks below were recorded at the KOFA-only stage (1,016 fighters) and have not been re-run for the current 1,775-fighter roster in this audit.

Run on a local static server (`python3 -m http.server 3000 --bind 0.0.0.0`) in a cloud browser:

- Title screen reported **1,016 fighters**: five SFA3 plus 1,011 KOFA. The current roster is **1,775 fighters**: five SFA3, 1,011 KOFA and 759 M.U.G.E.N packs.
- Select screen at desktop sizes: `1-8 of 1,016 fighters`, `Page 1 / 127`, Prev disabled, Next advances to `9-16` and page 2, Prev returns to page 1. When the 16:9 screen box is narrower than 560 px the roster uses 4 cards in one row (`1-4 of 1,016 fighters`, `Page 1 / 254`); Next shows `5-8` and Prev returns to page 1.
- Select panel fits inside the 16:9 screen at 1366×768, 1280×900, 800×600, and 390×844: the panel has no vertical overflow and the search box, roster, pager and Back button are all inside the panel bounds.
- Keyboard: with an empty result (`zzzz`) and focus in the search field, Left/Right move the caret without errors and the empty message `No fighter matches "zzzz".` stays visible with both pager buttons disabled. Tab moves focus to the first card; Left/Right move card focus without errors.
- Search `Li Sima` returns `1-1 of 1 matching` with its portrait loaded.
- 2P match: **BILL** vs **RIN KAGAMINE** loads both formerly-fallback packs. The served metadata reports BILL `lp=511`, `hp=521`, `kick=515` (states 200/210/230) and RIN `lp=1000`, `hp=1006`, `kick=1001` (states 200/210/230). BILL's resolved kick pose renders in the live fight. No console, page or failed-request errors.
- Earlier CPU check: **KEN** vs **TESSE** (SFA3 + KOFA) started and rendered with no console errors; this pair was not re-run after the 37-pack reimport.
- Screenshots: [`live-title.png`](shots/kofa/live-title.png), [`live-select-desktop.png`](shots/kofa/live-select-desktop.png), [`live-select.png`](shots/kofa/live-select.png), [`live-resolved-idle.png`](shots/kofa/live-resolved-idle.png), [`live-resolved-kick.png`](shots/kofa/live-resolved-kick.png), `select-fit-1366x768.png`, `select-fit-1280x900.png`, `select-fit-800x600.png`, and `select-fit-390x844.png` in the same folder.

## Limits

- KOFA poses are the packs' own idle/walk/normal/special/block/hurt/KO/win/taunt actions mapped onto one generic 13-row set; they are not the full M.U.G.E.N movelists. One taunt row remains a documented fallback because the pack has no usable taunt animation.
- Hitboxes and hit windows for KOFA moves are derived from frame counts and use the SFA balance (LP 44/+6, HP 84/+9, kick 72/+8, special 134/−50), not per-character fighting data.
- The proof sheets display all 13 effective rows for every fighter, but manual visual review was sampled: 162 fighters, all 47 formerly-fallback rows and all 71 changed normal rows at the earlier stage, plus spot checks of `kofa-ella`, `kofa-hibiki` and `kofa-raiden-mk` on the updated pages. The Python verifier pixel-checks the first frame of all 13 rows, checks every proof cell is non-blank, validates every frame's geometry and finite numeric origin, and verifies status outlines; it does not pixel-check frames after the first in the catalog loop, but the proof-page check now compares every proof cell's sprite area pixel-for-pixel with the fitted effective atlas frame. Cross-pose artwork comparison and pose-specific geometry checks run in `tools/verify_movesets.mjs` over all 1,775 fighters, using rendered RGBA frame signatures and the recorded exemption registry; frame-sharing and source-art exemptions require exact pixel-identical frames (pixel containment after trimming transparent borders), not near-threshold matches.
- The five SFA3 fighters and their proof/audit in [`state-audit.md`](state-audit.md) were kept intact; this audit does not re-verify SFA3 frame data.
