# KOF TM Special Ver Final screenpack audit

Source archive: `KOF TM Special Ver Final.zip`
(SHA-256 `29c42fe21557b2cf6e9a99cf6c7322e8d29a4e600e7bbfc1a7c164065d691ad4`).

The archive has **244 entries: 223 files and 21 directories**. Every file is
accounted for in `assets/kof-tm/archive-inventory.json` with a status (`used` or
`unusable`) and a concrete reason. `tools/verify_screenpack.py` fails if any
archive file is missing from that ledger, if a used file lacks its exported game
asset, or if an exported asset is not referenced by the game.

## Characters: none added

- `chars/` is empty (0 character files). `data/select.def` has **1,568 `empty`
  slots and 1 `randomselect` slot**, with no character folders and only
  `stages/VANISH.def` in `[ExtraStages]`.
- `mugen.log` has **410** `Error reading character file` lines, including
  `chars/empty/empty.def` and missing `chars/Gold Superman Prime`.
- The roster is unchanged at **1,775 fighters**: 5 SFA3 + 1,011 KOFA +
  759 M.U.G.E.N.

## Used screenpack files (20 source files, 32 exported game files)

| Archive source files | Exported game asset(s) | Where the game uses it |
| --- | --- | --- |
| `stages/VANISH.def`, `stages/VANISH.sff` | `stage/vanish.json`, 20 stage PNGs (cloud, graveyard, ruins, foreground, 10 feathers, 3 embers, 3 motes) | `js/stage.js` draws the VANISH parallax stage and particles; `groundY` 326 is the verifier floor. |
| `data/system.def`, `data/system.sff` | `ui/title.png`, `ui/select.png` | `.panel-title` and `.panel-select` backgrounds. |
| `data/fight.def`, `data/fight.sff` | `ui/bar-fill-p1.png`, `ui/bar-fill-p2.png` | HUD `.bar-fill` and `.meter-fill` strips; `.timer`, `.bar`, `.pips` use the matching screenpack colors. |
| `data/Loading.def`, `data/Loading.sff` | `story/loading.png` | `#panel-loading` background. |
| `data/Little.def`, `data/Little.sff` | `story/future-is-now.png` | `.title-logo` in the title panel. |
| `data/Original-Ending.def`, `data/Original-Ending.sff` | `story/ending-cathedral.png` | `#panel-result` background. |
| `data/History.def`, `data/History.sff` | `story/history-hall.png` | `.panel-pause` background. |
| `data/Ending-Bad.def`, `data/Ending-Bad.sff` | `story/ending-bad-city.png` | `#panel-error` background. |
| `data/Credits.def`, `data/Credits.sff` | `story/credits-skyline.png` | `.coinop` footer credit backdrop. |
| `data/Yukino-Ending.def`, `data/Yukino-Ending.sff` | `story/yukino-memorial.png` | `.panel-bracket` tournament bracket background. |

`tools/import_kof_tm.py` reads the extracted archive and rebuilds these assets
and `assets/kof-tm/manifest.json`:

```bash
python3 tools/import_kof_tm.py
python3 tools/verify_screenpack.py
```

## Unusable files (203 files)

The complete per-file reason is in `assets/kof-tm/archive-inventory.json`.
Counts and the shared concrete reason for each group:

| Category | Files | Concrete reason it cannot be used in this browser build |
| --- | ---: | --- |
| `windows-binary` | 2 | `mugen 1.1.exe` and `4 GB PATCH (1.1).exe` are Windows PE executables; browsers cannot run them. |
| `windows-runtime` | 26 | M.U.G.E.N Windows DLLs, manifests, VC90 CRT files, plugins and the SDL readme; native binaries cannot load in a browser. |
| `mugen-documentation` | 60 | M.U.G.E.N manuals, tutorials, license texts and tutorial images; documentation only, not executable game content. |
| `legacy-tool` | 6 | `old_tools/` legacy Windows editor, config, docs and duplicate bitmap fonts; not usable by the browser build. |
| `mugen-bitmap-font` | 41 | M.U.G.E.N `.fnt`/`.sff` bitmap fonts; the game renders HUD/panels with CSS and the bundled Anton webfont and has no `.fnt` loader. |
| `audio-track` | 25 | MP3/OGG screenpack, stage and storyboard music/sound; the browser build has no audio subsystem, so playback needs new engine/UI work outside the pose/move mission. |
| `mugen-sound-bank` | 3 | `common.snd`, `fight.snd`, `system.snd` are M.U.G.E.N sound-bank containers and the browser build has no audio subsystem. |
| `mugen-runtime-data` | 2 | `common1.cns` and `fightfx.air` are M.U.G.E.N CNS/AIR data; the browser match engine has its own data model. |
| `mugen-hit-effects` | 1 | `fightfx.sff` has 722 hit-effect sprites bound to `fightfx.air` actions and HitDef spark numbers; `js/game.js` draws its own sparks, so using it requires engine rendering changes not needed for pose/move correctness. |
| `mugen-runtime-config` | 12 | M.U.G.E.N Lua scripts, shaders (`*.frag`, `*.vert`) and `mugen.cfg`; browsers do not run M.U.G.E.N runtime scripts or shaders. |
| `empty-roster-config` | 1 | `data/select.def` is an empty M.U.G.E.N roster definition (1,568 empty slots, 1 randomselect, no fighters); the browser roster owns selection. Recorded as character evidence instead. |
| `stock-alternate-motif` | 2 | `data/big/` is an alternate 60-slot M.U.G.E.N select layout and readme; not referenced by the active motif `data/system.def` and reuses the main `system.sff`. |
| `stock-kfm-motif` | 11 | `data/kfm/` is the stock KFM default motif bundled with M.U.G.E.N; not referenced by the active motif and contains no KOF TM art. |
| `stock-mugen1-motif` | 4 | `data/mugen1/` is the stock M.U.G.E.N 1.1 motif; not referenced by the active motif and duplicates HUD/select functions already supplied by this game. |
| `unreferenced-duplicate` | 1 | `data/nnmnmngggg.png` is an unreferenced 320x240 "SELECT PLAYER" bitmap; the same text is already inside `ui/select.png` from `system.sff` action 100,2. |
| `windows-cache` | 2 | `Thumbs.db` files are Windows Explorer thumbnail caches, not game content. |
| `mugen-log` | 3 | `mugen.log`, `stdout.txt`, `stderr.txt` are runtime logs/output. `mugen.log` is kept as evidence of the 410 empty character loads; none is a runtime asset. |
| `author-readme` | 1 | `Leer porfavor..txt` is the author's Spanish release note; the screenpack is credited in the game footer instead. |

## Verification

- `python3 tools/verify_screenpack.py`: 223/223 archive files accounted
  (20 used source files, 203 unusable with reasons); `chars/` empty; 1,568 empty
  + 1 randomselect slots; 410 log errors; 32 exported game files verified and
  referenced.
- `node tools/verify_movesets.mjs` uses the shipped `stage/vanish.json` floor
  height (`groundY` 326) for all 1,775 fighters' poses and moves.
- Browser check on the current build: title, select, fights with a fighter from
  each roster source (KEN / SFA3, AAASH! / KOFA, K' ULTIMATE / M.U.G.E.N),
  pause, tournament bracket, and footer loaded with zero application console
  errors and zero failed requests. The static loading and error panel styles
  were also inspected. Final fighter count: **1,775**.
