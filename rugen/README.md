# Sheet Fighter on rugen-engine

[rugen-engine](https://github.com/rugen-dev/rugen-engine) is a native
M.U.G.E.N-compatible fighting engine written in Rust. It is a desktop game,
not a web page. This folder holds the content that turns an unpacked rugen
release into the same Sheet Fighter the browser version shows: the full
roster with its browser portraits, the seven stages (the browser's VANISH
graveyard plus the six Drive maps), the Drive soundtrack on the menus and in
the stages, and a theme with the browser's title and select art.

The browser game in the repository root stays as it is.

## What is here

- `stages/` - seven M.U.G.E.N stages:

  | Folder | Stage name | Music | Source |
  | --- | --- | --- | --- |
  | `vanish/` | VANISH Graveyard | `battle-07` | browser default stage (KOF TM screenpack) |
  | `barren-field/` | Barren Field | `battle-01` | Drive map |
  | `desert/` | Desert | `battle-02` | Drive map |
  | `destroyed-city/` | Destroyed City | `battle-03` | Drive map |
  | `field/` | Field | `battle-04` | Drive map |
  | `snowfield/` | Snowfield | `battle-05` | Drive map |
  | `supreme-kais-planet/` | Supreme Kai Planet | `battle-06` | Drive map |

  Each stage folder has `<slug>.def` (M.U.G.E.N stage definition),
  `<slug>.sff` (SFF v2.0.1 sprite file) and `<slug>.mp3` (the soundtrack
  track). `tools/rugen_stages.py` generates the folders: the six Drive maps
  come from `assets/dbz` (copied from the shared Drive folder **Main assets**
  by `tools/import_drive_assets.py`), and the VANISH stage is one frame of
  the browser's own stage code drawn by `tools/rugen_vanish.mjs`. The VANISH
  stage is a still image: the falling feathers, embers and moving parallax
  layers of the browser stage are not animated.
- `themes/sheet-fighter/` - a rugen user theme on the bundled `ink` theme.
  It brings the browser's title background (`assets/kof-tm/ui/title.png`),
  select background (`assets/kof-tm/ui/select.png`) and the Anton-font
  "SHEET FIGHTER" wordmark to the title and select screens, with the Drive
  title and versus music. Other screens (options, controls, stages list, vs,
  results, pause) fall back to the `ink` theme. `tools/rugen_theme.py` and
  `tools/rugen_logo.mjs` rebuild it.
- `REPORT.md` - what rugen v0.8.0 reported for the stages, the theme and the
  roster.

## Install and start

1. Download a rugen release from
   <https://github.com/rugen-dev/rugen-engine/releases> (tested with v0.8.0,
   Linux x86_64 tarball) and unpack it, for example to `~/rugen`.
2. From this project folder, run the installer:

   ```sh
   python3 tools/rugen_game.py install --rugen-dir ~/rugen --chars sample
   # or the whole roster (downloads missing KOFA zips from Drive, about 9 GB):
   python3 tools/rugen_game.py install --rugen-dir ~/rugen --chars all
   ```

   `--rugen-dir` must be an unpacked rugen release folder (it holds the
   `rugen` binary, `data/` and `motif/`); the installer stops with an error
   for any other folder. The installer:

   - copies `rugen/stages/` into `<rugen>/stages/` (7 stages);
   - copies `rugen/themes/sheet-fighter/` into `<rugen>/themes/` and sets
     `[video] theme = "sheet-fighter"` in `<rugen>/rugen.toml` (created when
     missing; a `rugen.toml` that already names another theme is kept, and
     `--force` switches it; `--keep-theme` skips this, and the theme can be
     switched in OPTIONS -> INTERFACE);
   - copies `title-theme.mp3` and `versus.mp3` from `assets/dbz/music` into
     `<rugen>/sound/` for the title, select and versus screens;
   - writes the fighter packs as `<rugen>/chars/<id>.zip`:

   - **KOFA packs** (1,011): copied from the local cache
     `tmpdownloads/kofa/zips` when present. Missing zips are downloaded from
     the Drive file ids in `assets/kofa/index.json` (this is the default;
     `--no-download-kofa` turns it off).
   - **M.U.G.E.N packs** (773): zipped from already extracted pack folders,
     default `tmpdownloads/newchars/extracted`. Pass `--mugen-packs DIR` for
     another folder. The five source archives are listed in
     `tools/mugen_archives.json`; the installer cannot fetch them, so without
     those packs only the KOFA roster installs. The M.U.G.E.N Archive packs
     (`mugen-th-reimu-hakurei` plus the 11 Devil May Cry packs) are looked up
     in `mugenarchive/<folder>` under the packs folder, the layout written by
     `tools/fetch_mugenarchive.py`.
   - `--ids id1,id2` installs chosen packs instead of `--chars`.

   Every installed pack gets `rugen_art.png`, the browser version's portrait
   of that fighter (`assets/kofa/portraits/<id>.png` or
   `assets/mugen/portraits/<id>.png`); rugen shows it in the roster, on the
   select cards, on the title's featured fighter and on the versus, pause and
   result screens (`--no-art` skips this). The installer also comments out
   `stN = file` lines in a pack's `.def` when that file is absent from the
   source archive (M.U.G.E.N ignored such optional files, rugen does not).
   `--force` replaces existing files; `--chars none` installs stages, theme
   and music only.

   `--chars sample` installs 16 packs that cover both collections (8 + 8).
   With `--chars all`, the KOFA zips are copied into `<rugen>/chars/`, so
   they take about 9 GB there next to the cache download.
3. Start the game: run `./rugen` (or `rugen --root <folder>`) from the unpacked
   release. It opens the title, character select and fight screens. rugen
   converts each new pack and stage to its `.rgc`/`.rgs` cache on first use.
   On Linux, install `libasound2t64` if the binary asks for `libasound.so.2`.
4. Optional engine check (no display needed):

   ```sh
   python3 tools/rugen_game.py verify --root ~/rugen
   # chosen packs:  --ids kofa-aaash,mugen-cvs-ken-ex
   # whole roster:  --all
   ```

   Without options this runs `rugen verify` (load + 3000-frame headless soak)
   on the 16 sample packs. Use `--ids a,b` for chosen roster ids and `--all`
   for the whole roster. The verdicts go to `tmpdownloads/rugen-verify.json`.

## Rebuild the stages and the theme

```sh
python3 tools/rugen_stages.py      # 7 stages into rugen/stages/
python3 tools/rugen_theme.py       # theme into rugen/themes/sheet-fighter/
```

`rugen_stages.py` needs only the files in `assets/`; `rugen_theme.py` also
reads the `ink` theme of an unpacked rugen release (default
`tmpdownloads/rugen/bin/rugen-0.8.0-linux-x86_64/motif/themes/ink`;
`--ink DIR` takes another path). The VANISH frame and the logo are rendered
with Node/Playwright, the browser's own `js/stage.js` and the Anton font
(`tools/rugen_vanish.mjs`, `tools/rugen_logo.mjs`); for that, `npm ci` and
`npx playwright install chromium` must have been run in the project folder.
`--only vanish` builds one stage, `--no-vanish` skips the graveyard.

## Browser-only parts

These browser features have no rugen counterpart here:

- Drive voice lines for the 17 DBZ fighters (rugen plays the sounds inside
  each pack) and the portrait-sheet gallery;
- motion in the VANISH stage (falling feathers, embers, motes and parallax):
  the rugen VANISH stage is one still frame;
- browser game modes (tag team, spectator, tournaments), the 1x-2x speed
  selector with its 1.5x default, and the move list with the real move names;
- the browser fight HUD art (rugen draws its own health bars from its theme);
- the Drive story/ending art, which the browser does not show in fights.
