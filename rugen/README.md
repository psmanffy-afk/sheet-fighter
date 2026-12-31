# Sheet Fighter on rugen-engine

[rugen-engine](https://github.com/rugen-dev/rugen-engine) is a native
M.U.G.E.N-compatible fighting engine written in Rust. It is a desktop game,
not a web page. This folder holds the content that turns an unpacked rugen
release into Sheet Fighter with the stages and music from the shared Drive
folder **Main assets**
(<https://drive.google.com/drive/folders/1mIf7UCAS4lDRjJIf7X8dcM1-KvWxhuy6>).

The browser game in the repository root stays as it is.

## What is here

- `stages/` - six M.U.G.E.N stages built from the Drive "Main assets" folder
  (the six stage maps and six battle music tracks):

  | Folder | Stage name | Music |
  | --- | --- | --- |
  | `barren-field/` | Barren Field | `battle-01` |
  | `desert/` | Desert | `battle-02` |
  | `destroyed-city/` | Destroyed City | `battle-03` |
  | `field/` | Field | `battle-04` |
  | `snowfield/` | Snowfield | `battle-05` |
  | `supreme-kais-planet/` | Supreme Kai Planet | `battle-06` |

  Each stage folder has `<slug>.def` (M.U.G.E.N stage definition),
  `<slug>.sff` (SFF v2.0.1 sprite file with the 2x pixel-art map) and
  `<slug>.mp3` (the soundtrack track). The tool `tools/rugen_stages.py`
  generates the folders from `assets/dbz` (maps and music that
  `tools/import_drive_assets.py` copied from the Drive folder).
- `REPORT.md` - what rugen v0.8.0 reported for these stages and for the roster.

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
   for any other folder. It copies `rugen/stages/` into `<rugen>/stages/` and
   writes the fighter packs as `<rugen>/chars/<id>.zip`:

   - **KOFA packs** (1,011): taken from the local cache
     `tmpdownloads/kofa/zips` when present. Missing zips are downloaded from
     the Drive file ids in `assets/kofa/index.json` (this is the default;
     `--no-download-kofa` turns it off).
   - **M.U.G.E.N packs** (761): zipped from already extracted pack folders,
     default `tmpdownloads/newchars/extracted`. Pass `--mugen-packs DIR` for
     another folder. The three source archives are listed in
     `tools/mugen_archives.json`; the installer cannot fetch them, so without
     those packs only the KOFA roster installs.
   - `--ids id1,id2` installs chosen packs instead of `--chars`.

   The installer comments out `stN = file` lines in a pack's `.def` when that
   file is absent from the source archive (M.U.G.E.N ignored such optional
   files, rugen does not). `--force` replaces existing files, `--chars none`
   installs stages only.

   `--chars sample` installs 16 packs that cover both collections (8 + 8).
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

## Rebuild the stages

```sh
python3 tools/rugen_stages.py
```

## Not included

- Drive portrait sheets, voice packs and menu sound files: the browser game
  uses them (`assets/dbz`). rugen draws its own fighter portraits, plays the
  sounds inside each M.U.G.E.N pack, and has its own menu sounds, so the
  installer does not copy these Drive files.
- Source packs: they are not in git. The installer uses the local caches or
  downloads KOFA packs as described above.
- A custom rugen theme: none is shipped; the default `ink` theme is used and
  the Drive maps appear as the six stages above.
