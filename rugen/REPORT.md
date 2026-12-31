# rugen-engine checks for Sheet Fighter

Engine: [rugen-engine](https://github.com/rugen-dev/rugen-engine) release
**v0.8.0**, prebuilt Linux x86_64 tarball
(sha256 `95fc90625e009c16a136d2a4993b9650e55a6c9a0342414e094d1a268dbbf74c`).
All checks used the headless command line of the official binary
(`list`, `convert`, `verify`). The virtual machine used for these checks has
no display, GPU or Vulkan support, so the game screens were not opened.

## Stages (`rugen/stages/`)

`rugen list --root <root>` lists all six stage folders next to the four
built-in rugen stages (`ink_arena`, `ink_dojo`, `night_festival`,
`training`). `rugen convert --stage` packed every stage folder to `.rgs`
without an error:

| Stage | `.rgs` size | Pack time | Fingerprint |
| --- | --- | --- | --- |
| barren-field | 1.6 MB | 58 ms | `90cd8da373e2` |
| desert | 1.6 MB | 67 ms | `daa69b8dd194` |
| destroyed-city | 1.6 MB | 73 ms | `9390ffa643a3` |
| field | 1.7 MB | 60 ms | `f8a9e04bfc90` |
| snowfield | 1.1 MB | 69 ms | `7a28ae52a26a` |
| supreme-kais-planet | 1.3 MB | 56 ms | `76c213ca7b0e` |

Each pack holds the stage def, the SFF v2.0.1 map sprite (0.1 MB) and the
battle music track (1.0-1.6 MB). rugen accepted the SFF files and the
`.def` files of all six stages.

## Roster (`rugen verify`: load + 3000-frame headless soak)

Every roster id was installed into a scratch rugen root, checked with
`rugen verify <id> --root <root>`, and removed again after the check.
1,772 packs were checked (1,011 KOFA + 761 M.U.G.E.N), 4 workers in
parallel, 1,236 s in total.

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
| M.U.G.E.N | 761 | 744 | 17 | 0 |
| **Total** | **1,772** | **1,755** | **17** | **0** |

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
folder. With this cleanup, 102 of the 119 packs load and pass the soak:
1,755 of 1,772 packs (99.0 %) are at `warn`.

### The 17 packs that stay `broken`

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
took 10.9 s (KOFA zips hardlinked, M.U.G.E.N packs zipped). Then
`tools/rugen_game.py verify --root <root>` gave 15 `warn` and 1 `broken`
(`mugen-kof-igniz`, a missing-file pack listed above). Before the def
cleanup the same sample gave 14 `warn` and 2 `broken` (`mugen-ggx-sol-ex`
now loads with 250 states and 3,265 controllers).

## Not checked here

- Title, select, fight and stage view screens: the VM has no display, no
  GPU and no Vulkan, so nothing was rendered or looked at. rugen's
  `view --shot` stops with "neither WAYLAND_DISPLAY nor WAYLAND_SOCKET nor
  DISPLAY is set".
- First launch on a real desktop (automatic conversion of installed packs
  and stages), character select with the full roster, sound output, and
  the 2D rendering of the six stages.
- Windows and macOS builds; online/LAN play.
- A full `install --chars all` into one folder: the full-roster check
  installed and verified packs one at a time to stay inside this VM's disk
  space. On a user machine the installed set needs the extracted
  M.U.G.E.N archives plus about 9 GB of KOFA zips (or the automatic Drive
  download).
