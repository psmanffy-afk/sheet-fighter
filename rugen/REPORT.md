# rugen-engine checks for Sheet Fighter

Engine: [rugen-engine](https://github.com/rugen-dev/rugen-engine) release
**v0.8.0**, prebuilt Linux x86_64 tarball
(sha256 `95fc90625e009c16a136d2a4993b9650e55a6c9a0342414e094d1a268dbbf74c`).
All checks used the headless command line of the official binary
(`list`, `convert`, `verify`). The virtual machine used for these checks has
no display, GPU or Vulkan support, so the game screens were not opened.

## Stages (`rugen/stages/`)

`rugen list --root <root>` lists all seven stage folders next to the four
built-in rugen stages (`ink_arena`, `ink_dojo`, `night_festival`,
`training`). `rugen convert --stage` packed every stage folder to `.rgs`
without an error:

| Stage | `.rgs` size | Pack time | Fingerprint |
| --- | --- | --- | --- |
| vanish | 1.6 MB | 74 ms | `5ba4d5c5691a` |
| barren-field | 1.6 MB | 58 ms | `90cd8da373e2` |
| desert | 1.6 MB | 67 ms | `daa69b8dd194` |
| destroyed-city | 1.6 MB | 73 ms | `9390ffa643a3` |
| field | 1.7 MB | 60 ms | `f8a9e04bfc90` |
| snowfield | 1.1 MB | 69 ms | `7a28ae52a26a` |
| supreme-kais-planet | 1.3 MB | 56 ms | `76c213ca7b0e` |

`tools/rugen_stages.py --only vanish` builds the VANISH stage alone, and
`--no-vanish` skips it. Each pack holds the stage def, the SFF v2.0.1 sprite
file and the battle music track. The six Drive stages carry a 0.1 MB map sprite; the VANISH
stage carries a 0.5 MB sprite (one 896x424 frame of the browser's own
`js/stage.js` drawing, drawn by `tools/rugen_vanish.mjs`, with the browser
floor row at 326 placed on zoffset 190). It is a still frame: the browser's
falling feathers, embers, motes and camera parallax are not reproduced.
rugen accepted the SFF files and the `.def` files of all seven stages.

## Browser-version content

The installer (`tools/rugen_game.py install`) now also adds the browser
version's look to a rugen folder:

- **Roster portraits.** Every installed pack gets `rugen_art.png`, the
  browser's 260x144 portrait (`assets/kofa/portraits/<id>.png`,
  `assets/mugen/portraits/<id>.png`) from the same sheets the browser's
  roster and gallery use (1,011 + 773 files, all 260x144). After
  `rugen verify` on the 16-pack sample root, all 16 cache manifests carry an
  `art` file (`art.webp` for 15 packs, `art.png` for one); the cached art of
  `kofa-akari` and `mugen-cvs-ken-ex` has the same 260x144 pixels as the
  browser portrait file. rugen uses this art in the roster, the select
  cards, the title's featured fighter, and the vs, pause and result screens.
  The browser portrait is 260x144 (wide), while rugen's auto-generated
  portraits are tall; in the tall featured/vs boxes the art is fitted whole
  and so looks smaller than the sprite crop it replaces (not viewed here).
- **Theme `sheet-fighter`.** `rugen/themes/sheet-fighter/` builds on `ink`
  (`theme.toml`: name "Sheet Fighter", base "ink") and holds:
  `ui/sheet_title_bg.webp` and `ui/sheet_select_bg.webp` (the browser's
  `assets/kof-tm/ui/title.png` and `select.png`, 4:3 art widened to
  1280x720 with mirrored side strips and dimmed 24 %),
  `ui/sheet_logo.webp` (546x182 "SHEET FIGHTER" wordmark in the browser's
  Anton font), `ui/title.toml` and `ui/select.toml` (the ink screens with
  the new backgrounds and paper-coloured, dark-outlined text for the labels
  that sit on the art), `system.def` (ink screenpack with `[Music]`) and
  `theme.toml`. All other screens fall back to the ink theme. Both TOML
  files parse with a TOML reader, every `ui/...` image they name exists in
  the theme or the ink base, and the installer sets
  `[video] theme = "sheet-fighter"` in `rugen.toml` (tested on a missing
  file, a `[video]` table with `theme = "ink"` and other keys, a `[video]`
  table without `theme`, a file without `[video]`, an already-set file, a
  single-quoted value with a trailing comment, a `[video] # comment`
  header, and a file naming another theme: that theme is kept unless
  `--force` is given).
- **Menu music.** `system.def` sets `title.bgm = sound/title-theme.mp3`,
  `select.bgm` and `vs.bgm = sound/versus.mp3` (volume 80). The installer
  copies those two files from `assets/dbz/music/` into `<root>/sound/`;
  `cmp` shows the copies are byte-identical. Each stage plays its own Drive
  battle track (`battle-01` ... `battle-07`).
- **VANISH Graveyard.** The browser's default stage is now a rugen stage
  too (see the stage table).

## Roster (`rugen verify`: load + 3000-frame headless soak)

Every roster id was installed into a scratch rugen root, checked with
`rugen verify <id> --root <root>`, and removed again after the check.
1,772 packs were checked (1,011 KOFA + 761 M.U.G.E.N), 4 workers in
parallel, 1,236 s in total. The 762nd M.U.G.E.N pack, `mugen-th-reimu-hakurei`,
was installed and checked on its own later (2026-12-31) with the same command:
`warn`, 183 states, 1,404 controllers, 10 sprite MB, 3,000-frame soak with
0 simulation warnings (warnings: 1 AIR frame names sprite 9999,0 which is
missing from the SFF, and unsupported controllers `bindtotarget` x1,
`displaytoclipboard` x3, `envcolor` x14). The 11 Devil May Cry packs
(`mugen-dmc-*`) were installed together into the same scratch root on
2026-12-31 and checked with `tools/rugen_game.py verify` (with the checked-in
`tools/browser_libs/lib` runtime): 9 `warn` and 2 `broken`. `mugen-dmc-nero-cawo4`
loads (53 states, 318 controllers, 46 sprite MB) after the exporter included
its `.def`-named command file `N.cmd.txt`; its soak is `broken` (stuck in
state 195 for 1801 frames, 200 simulation warnings, 25 frames name sprites
missing from its SFF). `mugen-dmc-dante-alexlexus` is `broken` (stuck in state
1400 for 1801 frames, 22 simulation warnings, 1220 frames name sprites missing
from its SFF, unsupported `envcolor` x2). The totals below now cover 1,784
packs (1,011 KOFA + 773 M.U.G.E.N).

`rugen verify` returns `verified` only for a pack with no warning at all.
No pack reached that level: every pack shows at least one warning, mostly
animation frames that point at sprites not present in the pack's own SFF
(1,421 of the 1,653 packs that loaded in the first pass), or unsupported
cosmetic controllers (for example `envcolor`, `appendtoclipboard`).
`warn` means the pack loads and runs its 3000-frame soak. `broken` means
the pack does not load, or the soak panics.

Results with the installer as delivered (`tools/rugen_game.py install`):

| Collection | Packs | `warn` | `broken` | timeout / error |
| --- | --- | --- | --- | --- |
| KOFA | 1,011 | 1,011 | 0 | 0 |
| M.U.G.E.N | 773 | 754 | 19 | 0 |
| **Total** | **1,784** | **1,765** | **19** | **0** |

### Def cleanup in the installer

A first pass without cleanup gave 1,653 `warn` and 119 `broken` (all
M.U.G.E.N packs). 117 of those 119 did not load because their `.def` names
a file that is not in the source archive; the other 2 load but hit a
simulation panic (listed below). 102 of the 117 only lack optional extra
state files (`st2 = AI.txt`, `config.txt`, ...): M.U.G.E.N ignored those
missing files, while rugen refuses to load the pack.

`install_mugen` in `tools/rugen_game.py` now comments out `[Files]` lines
whose file is not in the zip (`stN`, and `cns` when a usable `st` file
stays). `stcommon` is never touched because it comes from rugen's `data/`
folder. With this cleanup, 102 of the 119 packs load and pass the soak. With
the later Reimu and Devil May Cry packs included, 1,765 of 1,784 packs
(98.9 %) are at `warn`.

### The 19 packs that stay `broken`

15 packs are missing a required file (`cmd`, `cns`/`st` or `sprite`) in the
source archive. They cannot run in M.U.G.E.N either:

| Pack id | Missing file named by its `.def` |
| --- | --- |
| `mugen-ggx-ky-sol` | `cmd = ETC/KAS_cmd.txt` |
| `mugen-kof-igniz` | `cns` / `st = igniz.moe` (the archive has only def, air, sff) |
| `mugen-kof-mai-dark` | `cmd = cmd/Mai.mai` |
| `mugen-kof-ryo-2` | `cmd`, `cns`, `st`, `anim = KOF_Ryo2.def` |
| `mugen-mb-tohno-nanaya` | `cmd = ETC/tn_cmd.txt` |
| `mugen-mvc-akuma-ex` | `cmd = Akuma_s.soc` |
| `mugen-mvc-cable` | `cmd = cable_cmd.txt` |
| `mugen-mvc-leo` | `cmd = Leo_cmd.txt` |
| `mugen-mvc-tron-bonne` | `cmd = Tbonne_cmd.txt` |
| `mugen-svc-a-mizuchi-kofa` | `cmd = Mizuchi.c` |
| `mugen-svc-adon2` | `cmd = Constants/Adon.cma` |
| `mugen-svc-alice-rp` | `cmd = Alice_RP.cma` |
| `mugen-svc-alphax-kofa` | `cns` / `st = CNS/Alphax.txt` |
| `mugen-svc-anime-leo` | `sprite = Es.sff` (the pack's only def is `AI.def`) |
| `mugen-svc-b-rugal-kofa` | `cns = cns.txt` |

2 packs load but rugen's simulation panics during the soak (engine-side):

- `mugen-mvc-spiral-ex`: simulation panicked at frame 370 (state 1410 / 420)
- `mugen-mvc-strider-hiryu-2`: simulation panicked at frame 924 (state 1465 / 50)

2 Devil May Cry packs load but stall during the soak and stay `broken`:

- `mugen-dmc-nero-cawo4`: stuck in state 195 for 1801 frames, 200 simulation
  warnings, 25 frames name sprites missing from its SFF
- `mugen-dmc-dante-alexlexus`: stuck in state 1400 for 1801 frames, 22
  simulation warnings, 1220 frames name sprites missing from its SFF,
  unsupported `envcolor` x2

rugen refuses `broken` packs in `play` unless `--force` is given.

### Numbers from the 1,653 packs of the first pass

- States per pack: median 187, average 208, maximum 796.
- Controllers per pack: average 1,716, maximum 9,461.
- Decoded sprite memory: average 26 MB, maximum 490 MB.
- All 1,653 soak runs reached 3,000 frames.
- Simulation warnings: 33,359 in total; 993 packs had none.
- `rugen verify` time: average 2.52 s per pack (slowest:
  `kofa-daemon-goro`, 87 s).

## Sample install (`--chars sample`, 16 packs)

`tools/rugen_game.py install --rugen-dir <fresh release copy> --chars sample`
installs 7 stages, the theme, 2 music files, the rugen.toml theme line and
16 packs with 16 portraits (10.7-20.2 s across runs: KOFA zips are copied
and get the appended portrait, M.U.G.E.N packs are zipped). A second run
without `--force` changes nothing (`exists`, `has-art`, theme unchanged).
`tools/rugen_game.py verify --root <root>` gave 15 `warn` and 1 `broken`
(`mugen-kof-igniz`, a missing-file pack listed above). Before the def
cleanup the same sample gave 14 `warn` and 2 `broken` (`mugen-ggx-sol-ex`
now loads with 250 states and 3,265 controllers).

## Not checked here

- Title, select, fight and stage view screens: the VM has no display, no
  GPU and no Vulkan, so nothing was rendered or looked at. rugen's
  `view --shot` stops with "neither WAYLAND_DISPLAY nor WAYLAND_SOCKET nor
  DISPLAY is set". The theme files and images were checked by reading them
  (TOML parse, image sizes, reference lookups), not on screen; how the new
  backgrounds, logo and roster portraits look in the running game is not
  verified here. The title background and the VANISH frame were viewed as
  images outside rugen.
- First launch on a real desktop (automatic conversion of installed packs
  and stages), character select with the full roster, sound output, and
  the 2D rendering of the six stages.
- Windows and macOS builds; online/LAN play.
- A full `install --chars all` into one folder: the full-roster check
  installed and verified packs one at a time to stay inside this VM's disk
  space. On a user machine the installed set needs the extracted
  M.U.G.E.N archives plus about 9 GB of KOFA zips (or the automatic Drive
  download).
