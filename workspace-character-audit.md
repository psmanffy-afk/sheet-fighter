# Workspace character-source audit (2026-12-22)

Question: does the workspace contain any usable fighter source not yet in the
roster? Result: **yes — two salvaged boss packs**, now integrated. No other
unintegrated usable character source exists outside the existing three M.U.G.E.N
archives, the KOFA asset set, and the five SFA3 fighters.

## What was scanned

The scan covered every archive (`115` `.zip`/`.rar` files outside
`node_modules/`, `.git/`, `build/`, `shots/`), every extracted folder, and every
`.def`/`.air`/`.sff`/`.cns`/`.st` file outside the already-integrated asset
trees. Folder universes were compared against `tools/mugen_sources.json`,
`assets/mugen/index.json`, `assets/kofa/meta/`, and the SFA3 roster.

| path | contents | finding |
| --- | --- | --- |
| `tmpdownloads/newchars/extracted/chars_raw/chars` | 323 folders from `chars.rar` (411 `.def` files, extras are docs/in-pack variants) | 323/323 integrated, including newly added `GGX_Leopaldon` |
| `tmpdownloads/newchars/extracted/put in chars²` | 332 folders from `put in chars².rar` (437 `.def` files) | 330 integrated, including newly added `MVC_Onslaught`; 2 rejected (`MVC_Abyss`, `MVC_Apocalypse`) |
| `tmpdownloads/newchars/extracted/drive_raw/.../chars` | 109 folders from the Drive RAR5 archive | 108 integrated; 1 rejected (`AMBUSH`) |
| `tmpdownloads/newchars/relay` | 47 `.rar` byte-range chunks, 2 `.bin` heads, 3 listing JSONs | not standalone packs: listing JSONs have 8,788 files / 332 folders (`put in chars².rar`) and 9,748 files / 323 folders (`chars.rar`); folder sets exactly equal the extracted 332 and 323 folders |
| `tmpdownloads/newchars/drive_mini` | 4 RARs (`00dudley`, `0D_Duke`, `0D_Roy_Wilson`, `_so_mexican_HR`) | all already integrated as `mugen-svc-dudley`, `mugen-svc-duke`, `mugen-svc-roy-wilson`, `mugen-svc-mexican-hr` |
| `tmpdownloads/newchars/extracted_drive` | empty | no packs |
| `tmpdownloads/newchars/{apt,debs,browser_libs,tools}` and loose files | OS packages, Playwright/browser libraries, diagnostic PNGs/JSON/logs | no character sources |
| `tmpdownloads/newchars/live_pipeline_test_backup` | live-results JSON + 3 JPEGs | proof snapshot only |
| `tmpdownloads/kofa/zips` | 39 zips | all match KOFA roster entries; no new folders |
| `tools/kofa_local` | 2 zips (`li-sima-kofa.zip`, `lien-kofa.zip`) | match integrated `kofa-li-sima`, `kofa-lien` |
| `tmpdownloads/tesse` and `tmpdownloads/tesse-kofa.zip` | extracted `tesse-kofa` + zip | matches integrated `kofa-tesse` |
| `tmpdownloads/posefix` | 2 zips (`amoumi-kofa.zip`, `agni-kofa.zip`), 15 diagnostic `kofa_bad_zips` for already-integrated KOFA ids, `import_test`/`spotcheck` outputs, contact-sheet PNGs | no unintegrated folders; PNGs are inspection renders, not sources |
| `tmpdownloads/stages` | 4 zips + extracted `astral-void`, `bowser-64`, `dracula`, `marx` | stage-only `.def/.sff/.snd/...`; no character `.def` or fighter sprites |
| `tmpdownloads/kof-tm-special` and `.cloud-attachments/*.zip` | KOF TM Special Ver Final screenpack | screenpack only: `chars/` empty, `select.def` has 1,568 `empty` slots + 1 `randomselect`, `mugen.log` has 410 load errors; `verify_screenpack.py` accounts for 223/223 files (20 used, 203 unusable) |
| `tmpdownloads/ikemen-go/repo` | Ikemen GO engine source, fonts, `data/common.air` | engine/fonts only; no character packs |
| `assets`, `build`, `shots` | generated sheets/meta/portraits, proof pages, live JPEGs | derived from integrated roster only; `build/site/public` is a stale build copy with 755 M.U.G.E.N sheets and no unique fighter IDs or source packs (its `js/mugen-roster.js` is hard-linked to the current roster file) |
| `tmpdownloads/audit_movesets.log` | log | no sources |

Also scanned outside the KOF TM archive: no root-level character archives, no
character files under `tools/` or `js/` other than the app/tooling data, and no
unlisted archives under `build/` or `shots/`.

## Added from the scan

Both came from the two already-linked MediaFire archives (local extracted copies
under `tmpdownloads/newchars/extracted`), not from a new external download.

1. **`mugen-ggx-leopaldon` — LEOPALDON MUGEN** (`GGX_Leopaldon`, `chars.rar`,
   243 sprites / 44 groups / 210 AIR actions, 78 pose frames, scale 0.85).
   - Full boss sprite/action set, but all sprites are 410–589 px and fail the
     legacy 400 px gate. `tools/import_mugen.py` now catches both local and
     `ik.ImportErrorForPack` failures around `pick_actions` and retries the
     macro crop path, which rescues every row.
   - No jump art: AIR actions 40–48 reference absent sprite `99999,99999` and
     Common.cns state 40 disables jumping, so `jump` uses idle action 0
     (recorded source-action alias).
   - `ROW_OVERRIDES`: `lp=310`, `hp=320`, `kick=330`, `special=380` (real
     Clsn1 attack clips; old defaults were a cinematic and idle frames).
   - KO row 10 is trimmed to final frame 5 with a recorded no-fallen note in
     `js/pose-fixes.js`.
2. **`mugen-mvc-onslaught` — ONSLAUGHT MUGEN** (`MVC_Onslaught`,
   `put in chars².rar`, 590 sprites / 246 AIR actions, 49 pose frames, scale
   0.9).
   - Full red/purple armored fighter art; AIR jump 40–48 and block 150–152 are
     empty action blocks (0 frame lines), so `jump` and `block` use idle action 0
     (recorded source-action aliases).
   - `ROW_OVERRIDES`: `special=225` (full-body arms-forward clip; the old
     special=500 was only a face close-up).
   - Win action 180 duplicates idle artwork, so `js/pose-fixes.js` maps `win` to
     special row 7 and `taunt` to kick row 6 (recorded row-reuse aliases), plus
     a no-fallen KO note for KO row 10 frame 0.

## Remaining unintegrated local packs and why they are unusable

- **`MVC_Abyss`** (`put in chars².rar`): AIR/CNS conversion leaves 4 fallback
  pose rows (`block`, `hurt`, `jump`, `ko`) with no usable animated frames.
  AIR has no candidate actions for jump (40–50), block (150–155), hurt
  (5000–5030), or KO (5100–5120); SFF has no 5000/5100 sprite groups. No
  13-row fighter can be built without inventing rows.
- **`MVC_Apocalypse`** (`put in chars².rar`): 10 fallback rows (`back`, `block`,
  `hp`, `hurt`, `jump`, `kick`, `ko`, `lp`, `special`, `walk`). Idle action 0
  references missing sprite `0,10`; the SFF is mostly helper/part sprites and
  the `.def` references missing common files. Only a minority of actions yield
  frames, leaving most required rows empty.
- **`AMBUSH`** (Drive RAR5): 11 fallback rows (`back`, `block`, `hp`, `hurt`,
  `jump`, `kick`, `ko`, `lp`, `taunt`, `walk`, `win`). Its `.def` references
  missing `States.st`, `Helpers.st`, `Robo_Parts.st`, `common1.cns`, and
  `Sound.snd`; the SFF/AIR contain mostly helper/part/effect sprites (swordsman,
  ninja, effects), and idle references missing sprite `-1,-1`. Not a standalone
  fighter.
- **`- Extravaganza -`** (Drive RAR5): listed archive extensions contain no
  `.air` file at all (`act, bat, cc, cns, def, ico, inc, ini, mp3, sff, snd, st,
  txt`), so it is recorded as `missing_required_air`.
- **46 Drive folders** were listed but their range-extraction requests were
  refused by Google Drive with HTTP 200 2,040-byte `Quota exceeded` HTML after
  160 attempts each; no pack bytes exist locally.

Per-pack evidence (fallback row maps, missing extensions, quota attempts) is in
`tools/mugen_inventory.json` and `tools/mugen_skip_reasons.json`; the pinned
verifier `tools/verify_mugen_roster.py` asserts the 4 baseline skips and 46
quota skips exactly.

## Verification

- `python3 tools/verify_mugen_roster.py` — PASS: 761/761 archive packs, 13/13
  rows each, 53,576 frames, 9,893 first-frame checks, 0 fallback rows, 100 CNS
  rows, 182 explicit action overrides, 6 composited rows; 43/43 proof pages with
  9,893 artwork-checked cells (9,305 strict, 496 source alias, 92 frame sharing;
  588 exemptions / 465 pairs).
- `python3 tools/verify_kofa_roster.py` — PASS: 1,011/1,011 packs; unchanged.
- `python3 tools/verify_screenpack.py` — PASS: 223/223 files accounted, empty
  `chars/`, 32 exported game files verified.
- `python3 tools/verify_live_results.py` — PASS: 761 M.U.G.E.N live rows (every
  id once, select/pose/6 normals/special/super); 1,777 persistent live pose
  rows (761 M.U.G.E.N + 1,011 KOFA + 5 SFA3) with rendered intro/crouch/run
  atlas frames; 5,331 pose JPEGs and 2,283 attack JPEGs (7,614 valid live proof
  JPEGs total); legacy, Dhalsim and frozen rows unchanged.
- `node tools/verify_movesets.mjs` — PASS: 1,777 fighters, 24,878 move checks,
  1,777 cancel juggles, 1,777 KO/win pose pairs, 23,101/23,101 pose rows /
  128,964 frames, 21,592 artwork-verified (21,591 strict + 1 geometry
  exception), 1,509 artwork-reuse exemptions (1,289 source alias + 220 frame
  sharing), 0 integrity-only rows, pose negative self-check PASS, taunt hold and
  tournament/AI checks.
- `node --check` passed on `js/data.js`, `js/pose-fixes.js`, `js/mugen-roster.js`,
  and `tools/verify_movesets.mjs`.

Net roster change: **1,775 → 1,777** fighters (5 SFA3 + 1,011 KOFA + 761
M.U.G.E.N); archive scope **761 added / 50 skipped** (4 baseline + 46 quota).
