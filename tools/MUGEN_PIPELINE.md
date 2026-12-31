# M.U.G.E.N archive pipeline

This is the repeatable path from the linked archives to the verified
1,789-fighter roster: 5 SFA3 + 1,011 KOFA + 773 M.U.G.E.N archive packs
(330 from `put in chars².rar`, 323 from `chars.rar`, 108 from the Google Drive
RAR5 archive, 1 from the M.U.G.E.N Archive ZIP `Reimu_Hakurei_V3_0.zip`, and
11 from the M.U.G.E.N Archive Devil May Cry mirror pack set).

## Ownership of data

- `tools/mugen_archives.json` is the single owner of archive metadata:
  name, URL, format, origin, host, archive bytes, listing/extraction scope, the
  ZIP and PACKSET archives' raw listing filename (`listing_file`), and the Drive
  listing's next unlisted offset. It has no pack counts and no per-pack records. Runtime
  MediaFire/Drive cookies and direct URLs are never stored in the repo.
- `tools/listings/` holds the checked-in raw listing inputs from the list
  stage: `rar4_put_in_chars2.json`, `rar4_chars.json`, `drive_r5.json`,
  `mugenarchive_reimu.json` (the 25-member ZIP listing of `Reimu_Hakurei_V3_0.zip`
  from the Internet Archive M.U.G.E.N Archive rollback backup item, with the
  archive size, MD5, SHA-256 and the HTTP 403 record of the M.U.G.E.N Archive
  site page), and `mugenarchive_dmc.json` (the 11-pack Devil May Cry PACKSET
  listing with per-pack host, stable mirror URL, true archive format, bytes,
  MD5, SHA-256 and the HTTP 403 DMC category record). The Drive file holds all
  5,142 contiguous file entries, 156 folder
  entries, the final byte offset, and every host-refusal attempt record. A fresh
  clone needs no build outputs or scratch files to rebuild the inventory.
- `tools/mugen_listed_packs.json` is derived deterministically from
  `tools/listings/` by `tools/build_mugen_inventory.py`; it carries the checked-in
  folder universe plus the Drive listing metadata and host-error evidence.
- `tools/mugen_inventory.json` is the checked-in accounting artifact, rebuilt
  deterministically by `tools/build_mugen_inventory.py` from:
  `tools/listings/` (raw listings), `tools/mugen_sources.json` (added packs),
  and `tools/mugen_skip_reasons.json` (observed reason + evidence for every
  skipped pack). For each archive the inventory records `listed`, `attempted`,
  `added`, `skipped`, skip codes, and one row per listed folder with `added`
  status or a skipped `reason` + `evidence` (observed extensions/missing
  files/AIR fallback rows/import error). The builder fails on any unaccounted
  listed folder or stale skip entry.
- `tools/mugen_sources.json` is the exact import manifest (773 entries).
  `archive_url` is not stored there; the importer reads URL/format/origin from
  `tools/mugen_archives.json`.
-   `shots/mugen/live-results.json` preserves the earlier 227 rows and the first
  755 rows unchanged in `results` and adds one live-proof row per later fighter
  (now 773 M.U.G.E.N rows). The first 755 rows keep their
  frozen 2026-12-15 values (special cost 50 / 134 damage, super 235); the 18
  later rows carry `balance_epoch: "current-2026-12-16"` and record the current
  engine values (special cost 25 / 108 damage, super 240). The top-level
  `pose_results` list holds one persistent browser pose-proof row per M.U.G.E.N
  fighter for the derived `intro`, `crouch`, and `run` poses, with `pose_method`.
  Three live JPEGs per fighter (pose/special/super) and three pose-proof JPEGs
  (intro/crouch/run) live in `shots/mugen/live/` (4,638 files total).
- `shots/kofa/live-results.json` holds the persistent browser pose proof for all
  1,011 KOFA fighters in `pose_results` with `pose_method`; three pose-proof
  JPEGs per fighter (intro/crouch/run) live in `shots/kofa/live/` (3,033 files).
- `shots/sfa/live-results.json` keeps its legacy attack rows unchanged and adds
  `pose_results` with `pose_method` for all 5 SFA3 fighters; three pose-proof
  JPEGs per fighter (intro/crouch/run) live in `shots/sfa/live/` (15 files).
  The persistent browser pose proof therefore covers all 1,789 roster fighters
  (773 M.U.G.E.N + 1,011 KOFA + 5 SFA3), with 5,367 pose JPEGs and 7,686 live
  proof JPEGs in total (including 2,319 M.U.G.E.N attack JPEGs).

Achieved scope (asserted by `tools/verify_mugen_roster.py`):

| archive | format | listed | attempted | added | skipped |
| --- | --- | ---: | ---: | ---: | ---: |
| `put in chars².rar` | RAR4 | 332 | 332 | 330 | 2 |
| `chars.rar` | RAR4 | 323 | 323 | 323 | 0 |
| Drive SvC roster RAR5 | RAR5 | 156 | 156 | 108 | 48 |
| `Reimu_Hakurei_V3_0.zip (M.U.G.E.N Archive)` | ZIP | 1 | 1 | 1 | 0 |
| `Devil May Cry packs (M.U.G.E.N Archive)` | PACKSET | 11 | 11 | 11 | 0 |
| **total** | | **823** | **823** | **773** | **50** |

Six previously skipped packs were salvaged and added. `KOF_Ryo 2` (its AIR
is embedded in the `.def`, and the `anim` reference pointed at a missing file),
`MVC_Gambit EX`, `Akiha Tohno`, and `Arcueid Brunestud` (high-resolution SFF v2
canvases 960x768 and large transparent margins) came from the first rescue
pass; the importer accepts a `.def` with embedded AIR actions, retries with
crop-first frame cleaning when large canvases hide modest visible sprites, and
applies one uniform downscale per rescued pack. Those four KO rows use each
pack's own prone action 5110. A later workspace-wide scan added
`GGX_Leopaldon` (full boss, 243 sprites, 44 groups, 210 AIR actions; its
410-589 px sprites hit the legacy 400 px gate, so `process_entry` now catches
both local and importer `ImportErrorForPack` exceptions and retries the macro
crop path; AIR has no jump art and Common.cns state 40 disables jumping, so
`jump` maps to idle action 0; `ROW_OVERRIDES` sets lp=310, hp=320, kick=330,
special=380 and the KO row trims to final frame 5) and `MVC_Onslaught` (590
sprites, 246 AIR actions; AIR jump 40-48 and block 150-152 are empty action
blocks, so jump and block map to idle action 0; `ROW_OVERRIDES` sets
special=225, a full-body arms-forward clip; because win action 180 duplicates
idle artwork, `js/pose-fixes.js` uses special row 7 for win and kick row 6 for
taunt with a no-fallen KO note). See [`workspace-character-audit.md`](../workspace-character-audit.md)
for the full workspace scan evidence.

The 762nd pack is `Reimu Hakurei V3.0` by Boo Gamers (Touhou Project) from the
M.U.G.E.N Archive file page `downloads.php?do=file&id=223014-reimu-hakurei-v3-0-boo-gamers`.
The M.U.G.E.N Archive site refuses this network with Cloudflare HTTP 403, so
the file bytes come from the M.U.G.E.N Archive rollback backup item
`mugen-archive-nov-9-2026-backup-files` on archive.org (`Reimu_Hakurei_V3_0.zip`,
85,601,975 bytes, MD5 `01d1e6ba4352b7dc92ae90a2b468c86a`, SHA-256
`8b859c9de7803e1ab7e68a2b87d930cac074036573886abd917df7f9a1a7ca65` from its
`.SHA256.txt`; recorded in `tools/listings/mugenarchive_reimu.json` and pinned
by `verify_mugen_roster.py`). `tools/fetch_mugenarchive.py` fetches the 22
importer files of the 25 ZIP members (`.def/.air/.sff/.cns/.st/.cmd/.act`) into
`<packs>/mugenarchive/Reimu Hakurei`; the 122.9 MB sound bank, the `.jpg`
artwork and the moveset `.txt` stay skipped. The import maps 13 poses with 87
frames, 0 fallback rows, palette `embedded_palette_0_v1`, scale 1.41 (idle 0,
walk 20, back 21, jump 41, lp 200, hp 210, kick 220, special 1000, block 150,
hurt 5000, ko 5100, win 180, taunt 195). `tools/extract_pack_moves.py` adds
five real moves from the source commands and states: `qcbK` Big Hakurei Amulet
(state 1100, `sp1`), `hcfP` Ying Yang Ball (state 1200, `sp2`), `rising`
Ying Yang Ball Air (state 1210, `sp3`), `superP` Hakurei Combo (state 3000,
`sup1`) and `superK` Small Demon Binding Circle (state 3100, `sup2`).
`NAME_OVERRIDES` in `tools/extract_pack_moves.py` keeps the source CMD names
for `qcbK` and `rising`, which the generic `clean_name()` heuristic rejects
(motion-letter prefix, `air` word). The manifest entry carries `series: "TH"`
so the card tagline reads `TH pack · Reimu Hakurei folder · 13 mapped poses.`
`js/pose-fixes.js` trims the KO row to 10:0 and the win row to 11:1-6.

Packs 763-773 are 11 Devil May Cry packs from the M.U.G.E.N Archive Devil May
Cry category (`downloads.php?do=cat&id=423-devil-may-cry`):
`DMC_Dante_Bugya`, `DMC_Vergil_Bugya`, `DMC_Nero_CaWO4`,
`DMC_Dante_Alexlexus`, `DMC_Cliff_Dante`, `DMC_Trish_Arumikan`,
`DMC_Dante_ShinMako`, `DMC_Lady_Betalille`, `DMC_Nelo_Angelo`,
`DMC_Dante_JUS` and `DMC_Vergil_Resentone` (Dante x5, Vergil x2, Nero, Lady,
Trish, Nelo Angelo; manifest `series: "DMC"`). The M.U.G.E.N Archive site
refuses this network with Cloudflare HTTP 403, so the archive bytes come from
public mirror downloads recorded in `tools/listings/mugenarchive_dmc.json`:
six MediaFire file pages, four Google Drive files (Mugenation PXZ and Mugen
Free For All DMC lists), and the Doom Joshua Boy resource download for Vergil
by Bugya. The listing records host, stable URL, true archive format (5 ZIP,
4 RAR4, 2 RAR5), byte size, MD5 and SHA-256 for 251,394,807 bytes total. Three
packs carry their confirmed M.A. file page URL (Vergil Bugya id=951, Nero
CaWO4 id=1682, Dante Alexlexus id=218825); other packs are listed under the
DMC category page only. `tools/fetch_mugenarchive.py --listing
tools/listings/mugenarchive_dmc.json` resolves each mirror URL, checks the
listed size and SHA-256, and extracts ZIP with Python `zipfile` and RAR with
`tools/bin/unrar` into `<packs>/mugenarchive/<folder>` (`--only FOLDER`
selects packs; `--cache-dir DIR` reuses an archive whose size and SHA-256
match). All 11 packs import 13/13 poses with 0 fallback rows (812 frames,
palettes `embedded_palette_0_v1`, `embedded_palette_5_v1`,
`embedded_palette_356_v1` and `sff_v2_palettes`, scales 0.9-1.38).
`ROW_OVERRIDES` maps `mugen-dmc-dante-bugya` hp to action 204 because action
210 renders only sword effect particles; `PALETTE_OVERRIDES` maps
`mugen-dmc-trish-arumikan` to palette 356 because palette 296 renders flat
yellow. `tools/extract_pack_moves.py --collection mugen --packs-dir
build/mugen/extracted` adds 30 real moves on all 11 packs (`qcbK`, `hcfP`,
`rising`, `superP`, `superK`); `read_pack` reads the `.def`-named command file
even when its extension is not `.cmd` (`N.cmd.txt` for Nero, `Trish_cmd.cns`
for Trish), and `pack_zip` includes that `.def`-named `cmd` file so the packed
zip keeps it. `js/pose-fixes.js` adds 11
entries (win/taunt row reuse or trims for 7 packs, KO notes for 4 packs). Each
new pack has one live attack row, one live pose row, three attack JPEGs and
three pose JPEGs; `verify_live_results.py` pins the first 762 live attack rows
and the first 762 pose rows unchanged.

Remaining skipped packs are 2 with AIR/CNS content leaving unusable fallback
pose rows (`MVC_Abyss`: 4 fallback rows for block/hurt/jump/ko; `MVC_Apocalypse`:
10 fallback rows), 1 Drive pack (`AMBUSH`, 11 fallback rows and missing
referenced state/sound files), 1 Drive pack (`- Extravaganza -`) with no `.air`
file in its listed extensions, and 46 newly listed Drive folders whose
extraction Range requests were refused by Google Drive with HTTP 200
2,040-byte `Quota exceeded` HTML after 160 attempts each (exact range,
timestamps, and body SHA-256 recorded per folder). No size-only or silent skip
exists.

## Runner

`tools/run_mugen_pipeline.py` chains every stage. Defaults live under
`build/mugen/`.

```bash
# 1. Remote listings: RAR4 full header walks + Drive RAR5 merge passes that keep
#    resuming from next_off until archive end or a host error (--drive-max-passes
#    bounds it; checking passes are logged).
python3 tools/run_mugen_pipeline.py --stages list --access /path/access.json

# 2. Stream-extract all listed packs with Range requests + tools/bin/unrar.
#    M.U.G.E.N Archive ZIP members (the Reimu backup pack) are fetched member
#    by member from archive.org, and the Devil May Cry PACKSET mirror packs are
#    resolved and extracted, by tools/fetch_mugenarchive.py (no credentials).
python3 tools/run_mugen_pipeline.py --stages extract --access /path/access.json

# 3. Import packs -> assets/mugen/{index.json,sheets,meta,portraits} + js/mugen-roster.js.
python3 tools/run_mugen_pipeline.py --stages import

# 4. Rebuild listed_packs + inventory from tools/listings/ raw listings +
#    manifest + skip reasons (checked-in inputs only).
python3 tools/run_mugen_pipeline.py --stages inventory

# 5. Rebuild paginated pose-proof pages in shots/mugen/.
python3 tools/run_mugen_pipeline.py --stages proof

# 6. Live browser proof for M.U.G.E.N catalog fighters missing from
#    shots/mugen/live-results.json (attack rows), and for all roster fighters
#    missing from the persistent pose_results lists (intro/crouch/run pose rows
#    in shots/mugen, shots/kofa, and shots/sfa live-results.json).
#    Primary route: the pipeline launches the installed Playwright Chromium
#    with the checked-in libraries/fonts in tools/browser_libs/.
python3 tools/run_mugen_pipeline.py --stages live --port 3000
# Optional preview-browser export merge for attack rows only (no local browser launch):
python3 tools/run_mugen_pipeline.py --stages live --live-input /path/live-new-a.json

# 7. Locked checks: KOFA 1,011, SFA3 5, exact M.U.G.E.N manifest, 0 fallbacks,
#    all pose/frame pixels, strict pose artwork/geometry plus recorded aliases,
#    every live row + three attack JPEGs, and every pose proof row for all
#    1,789 fighters (rendered intro/crouch/run atlas frames) + three pose JPEGs.
python3 tools/run_mugen_pipeline.py --stages verify
```

`--work-dir` changes the listing/state/pack directory layout (default
`build/mugen`). `--packs-dir` overrides the extracted packs directory for the
import stage (default `<work-dir>/extracted`). The pipeline can also run all
stages in one go with `--stages all`.

### Archive access file (not committed)

`--access` points to a JSON file with short-lived host values:

```json
{
  "rar4": {
    "put in chars².rar": {"url_file": "/path/mf_url.txt", "cookie_file": "/path/mf_cookie.txt", "ua_file": "/path/mf_ua.txt"},
    "chars.rar": {"url_file": "/path/mf_url2.txt", "cookie_file": "/path/mf_cookie.txt", "ua_file": "/path/mf_ua.txt"}
  },
  "drive": {"cookie_file": "/path/drive_nid.txt"}
}
```

For Drive, the NID cookie can also be supplied with `MUGEN_DRIVE_NID`. The
listing command passes `--merge-existing`; `run_mugen_pipeline.py --stages list`
loops 4-minute passes (default `--drive-max-passes 0` = until archive end or a
host error) resuming from `next_off` and logging each pass. Quota-exceeded
HTTP 200 HTML bodies are retried by `fetch_drive_r5.py`; `--drive-quota-window`
(forwarded as `--quota-window-seconds`) holds one offset through a patient
exponential-backoff window before recording `host_error`, and all attempts are
kept in the evidence. If the patient window is at least the pass length, the
pipeline automatically extends that pass so the deadline cannot cut the window
short. Replay the patient window with:

```bash
python3 tools/run_mugen_pipeline.py --stages list --access /path/access.json \
  --drive-quota-attempts 1 --drive-quota-delay 0.25 \
  --drive-quota-window 360 --drive-quota-max-delay 25 \
  --drive-minutes 10 --drive-max-files 2000000 \
  --drive-read-chunk 16384 --drive-max-passes 1
```

The checked-in Drive listing stopped at `next_unlisted_offset: 2285827888`
(156 folders / 5,142 contiguous files listed). The final pass resumed at that
exact byte with a 360-second patient retry window and exponential backoff
(1s to 25s); all 20 Range requests for bytes 2285827888-2285844271 (16,384 bytes)
returned HTTP 200, 2,040-byte HTML titled `Google Drive - Quota exceeded`
(first 2026-12-15T23:29:21Z, last 2026-12-15T23:35:22Z; first body SHA-256
`bc163e5d...`, last `c290ac24...`; all 20 records are checked in). No archive
header at or after that byte was parsed. The checked-in raw listing
`tools/listings/drive_r5.json` has the contiguous file entries, folder entries,
final offset, and full host-refusal attempt evidence; the builder derives
`tools/mugen_listed_packs.json` and the inventory listing metadata from it, and
`verify_mugen_roster.py` pins the raw-file SHA-256, counts, continuity, and
host-refusal record. All 156 listed folders are accounted for: 108 added and 48
skipped with evidence (the 2 remaining prior skips plus 46 extraction folders
refused by the same quota HTML after 160 attempts each).

Primary live-proof route (works in this minimal VM): run
`python3 tools/run_mugen_pipeline.py --stages live --port 3000`. The pipeline
starts/reuses `tools/mugen_server.py`, runs `tools/run_mugen_live.mjs` with the
installed Playwright Chromium, and merges rows into
`shots/mugen/live-results.json`, `shots/kofa/live-results.json`, or
`shots/sfa/live-results.json` for the collection being captured.
`run_mugen_live.mjs` automatically points
`LD_LIBRARY_PATH` at the checked-in `tools/browser_libs/lib/` runtime libraries,
writes a `FONTCONFIG_FILE` that uses `tools/browser_libs/fonts/`, and launches
Chromium with `--no-sandbox --disable-dev-shm-usage --disable-gpu`. No system
packages or preview-browser call is needed; a fresh clone needs `npm ci` and
`npx playwright install chromium` once to materialize the Playwright browser
binary (alongside the checked-in runtime libraries/fonts in `tools/browser_libs/`).
Relay uploads route by collection (`mugen` -> `shots/mugen/live`, `kofa` ->
`shots/kofa/live`, `sfa` -> `shots/sfa/live`); the pipeline removes the
`<collection>-live-results-*.json` and `<collection>-live-poses-*.json` relay
files after merging. Missing M.U.G.E.N attack rows and missing `pose_results`
rows in any of the three collections are all detected by the `live` stage;
`--poses` captures only intro/crouch/run pose proof through the same roster UI,
and `--collection mugen|kofa|sfa` selects the collection. Pose results merge
into the matching `live-results.json` (`--pose-collection`). The harness uses a
frozen long-hitstun dummy that can take hits, checks attack ids and move types,
and measures the current declared move cost/damage. It selects each fighter
through the real roster search and presses the same card twice, 160 ms apart,
between the app's 100 ms pick debounce and its 320 ms CPU auto-pick timer, so
Player 1 and Player 2 are both the selected fighter. The 755 pre-existing live
rows remain frozen at their earlier balance values; the four new rows record
current engine values with the self-describing `balance_epoch` field, and
`verify_live_results.py` selects the expected value set from that field rather
than a fighter-ID allowlist. The preview-browser export remains available as
`--live-input` for optional manual attack batches (pose proof rows are captured
locally). The harness itself (`tools/mugen_live_harness.js`) needs no npm package
and `run_mugen_live.mjs` also exports `preparePage`, `runBatch`, `runLive`,
`runPoseBatch`, and `runPoseLive`.

### Individual tools

- `tools/fetch_mugen_archives.py`: RAR4 remote list (`list-rar4`) and range
  extract (`extract-rar4`) using mini RAR4 archives and `tools/bin/unrar`.
- `tools/fetch_drive_r5.py`: RAR5 remote list (`list`, `--merge-existing`,
  `--quota-window-seconds`, `--quota-max-delay`), `mini`, and range extract
  (`extract`) using mini RAR5 archives; exact-length 206 blocks only.
- `tools/fetch_mugenarchive.py`: fetches M.U.G.E.N Archive packs from the
  checked-in listings. For `tools/listings/mugenarchive_reimu.json` (the
  M.U.G.E.N Archive rollback backup item on archive.org) it downloads only the
  `.def/.air/.sff/.cns/.st/.cmd/.act` members, checks each member size against
  the listing, and skips the sound bank, artwork and text files
  (`--all-members` fetches them too). For `tools/listings/mugenarchive_dmc.json`
  (PACKSET listing) it resolves MediaFire file pages, Google Drive file pages
  and direct resource URLs, checks each archive's listed size and SHA-256, and
  extracts ZIP with Python `zipfile` and RAR4/RAR5 with `tools/bin/unrar` into
  `<dest>/<folder>` (`--only`, `--cache-dir`, `--force`).
- `tools/import_mugen.py`: `.def/.air/.sff` converter, including `.def`-embedded
  AIR actions, `.def`-named `cmd` files with a non-`.cmd` extension in the
  packed zip, SFF v1 palette selection, crop-first cleaning for large
  high-resolution canvases with uniform pack downscaling, explicit row
  overrides, declarative `ROW_COMPOSITES` body-under-overlay layering,
  atlas/meta/portrait emission, and manifest rebuild.
- `tools/audit_attack_rows.py`: class-level attack-row audit. Reads every
  KOFA/M.U.G.E.N source AIR action and checks that the catalog `lp`, `hp` and
  `kick` actions contain source `Clsn1` hitboxes; also checks SFA3's 30 browser
  attack rows have positive hitbox boxes and valid `hitFrames`. Reports counts,
  errors and any remaining hitboxless rows. Results are in
  [`attack-audit.md`](attack-audit.md).
- `tools/make_mugen_sheets.py`: 18-fighter pose-proof pages (`poses-XX.png`).
  Each page has a top legend strip with the exact status counts. Pages have 16
  pose columns: the 13 atlas rows from `pose_rules.json` plus the derived
  `intro`, `crouch`, and `run` poses from `assets/extra-poses.json`. A derived
  cell shows a frame from its base pose row/range (`intro` = win, `crouch` =
  block first frame, `run` = first up to 4 walk frames) and mirrors the base
  pose status outline. Each cell shows
  the effective pose art from [`assets/pose-aliases.json`](assets/pose-aliases.json)
  (including remapped alias rows), its own header bar with pose name, effective
  row and action number (`aN`), ellipsis-fitted left labels, an alpha-trimmed
  sprite on a mid-tone backdrop, and a status outline: green = strict
  artwork+geometry, amber = source alias, purple = frame sharing, blue =
  geometry exception, red = fallback source. `FRAME_PICKS` selects a clean
  frame for actions that mix body and effect frames; `make_kofa_sheets.py`
  supports the same `FRAME_PICKS` mechanism. Both resolve picks through shared
  `frame_pick_local()` in `tools/pose_proof.py`, which rejects picks outside
  the packed row or effective alias range. `pose-index.json` records
  the summary, per-cell status and selected `frame_index` list for all 16
  columns. The Python
  verifiers recompute the selected effective frame with the shared
  `proof_cell_frame()` helper, compare every proof cell pixel-for-pixel with
  the fitted atlas frame, check the derived effective ranges against the base
  pose ranges, and check the manifest index. `make_kofa_sheets.py`
  uses the same layout and shared helpers in `tools/pose_proof.py`.
- `tools/mugen_server.py`: repo server plus `/__relay` upload endpoint routing
  `collection=mugen|kofa|sfa` directly to `shots/{mugen,kofa,sfa}/live/`;
  `--relay-dir` overrides every collection into one directory.
- `tools/mugen_live_harness.js` + `tools/run_mugen_live.mjs`: real roster-UI
  selection, idle pose check, six normal inputs, QCF+HP special and
  double-QCF+HP super with meter/damage assertions, three JPEG uploads per
  M.U.G.E.N fighter. A separate `window.__startMugenPoseLive` / `--poses` path
  works for any collection (`{collection}` / `--collection mugen|kofa|sfa`) and
  captures the same match's round-start intro (`Match.resetRound()` then
  `Match.startFight()`), holds KeyS for crouch, and holds KeyD through 24 walk
  ticks into run. It reads the shared derived-pose contract from
  `tools/pose_rules.json`; tick and canvas `drawImage` probes check the live
  state, anim, fps, loop, frame index, walkT sequence, and the actual
  player-one atlas source rect rendered for each pose. It records the first
  two rendered intro frames when the intro has more than one frame, the held
  crouch frame, and every run frame plus the wrap back to frame 0; three pose
  JPEGs per fighter (intro/crouch/run) are uploaded to the collection's live
  folder. `--missing` selects roster fighters lacking a MATCH live row (or a
  MATCH pose row with `--poses`); `--ids-file` runs a specific list; `--out`
  writes the batch rows.
- `tools/merge_mugen_live.py`: merges M.U.G.E.N attack rows into `results` and
  pose batch rows into `pose_results` for the selected `--pose-collection`
  (`mugen` default, `kofa`, or `sfa`), preserving existing MATCH rows, letting
  a new MATCH pose row replace a missing/non-MATCH one, removing relay JSONs
  from the collection live folder, checking roster coverage, and rewriting the
  matching `live-results.json`.
- `tools/build_mugen_inventory.py`: deterministic builder; derives
  `mugen_listed_packs.json` and listing metadata from `tools/listings/` raw
  listings, then builds the inventory from listed packs + `mugen_sources.json`
  + `mugen_skip_reasons.json`. `verify_mugen_roster.py` pins the raw-listing
  hashes and Drive continuity/counts/host-error, rebuilds the inventory in
  memory, and requires it to equal `mugen_inventory.json` exactly.
- `tools/verify_kofa_roster.py`, `tools/verify_mugen_roster.py`,
  `tools/verify_live_results.py`: locked verifiers (`bootstrap.sh` also runs
  them). `tools/verify_movesets.mjs` checks all 13 atlas pose rows and every
  frame of every fighter (1,789 fighters, 23,257 rows, 129,863 frames) for
  valid atlas bounds, non-empty pixels and fallback-free rows, then proves
  pose correctness across all 13 rows, not just KO/win/taunt:
  - Source-row mapping: SFA3 rows must match `SFA_POSE_ROWS`; KOFA/M.U.G.E.N
    non-KO/win/taunt rows must equal the default source row; alternate
    KO/win/taunt rows require a recorded `row-reuse` alias with source pose,
    row/action and evidence.
  - Artwork comparison: full-row rendered frame signatures across all 13
    effective poses. Distinct rows must be pixel-distinct from other poses they
    claim to differ from. Recorded exemptions in
    [`assets/pose-aliases.json`](assets/pose-aliases.json) are validated
    against the pixels and split into two classes:
    * **Source-data aliases** (`source aliases`): `row-reuse` (original row is
      fallback or an alternate remapped with evidence; 403), `source-action`
      (both rows come from the same catalog action; 48), and `source-art`
      (exact full-row pixel clone, including reverse playback; 428).
    * **Shared-frame exemptions** (`frame sharing`): `idle-frame-sharing`
      (every frame of a non-idle pose is an exact idle frame; 16) and
      `frame-sharing` (every frame of one non-idle pose is an exact frame of
      another non-idle pose; 271). These record pixel-identical visible-frame
      containment, not source-row reuse or near-threshold lookalikes. Exact
      keys trim the alpha>16 bounding box, normalize RGB under alpha 0, and
      compare visible RGBA pixels; frame origin offsets are not part of the
      artwork key. The proof legend marks them purple, separate from amber
      source aliases. The shared schema (`version`, pose order, alias kinds)
      lives in `tools/pose_rules.json`, read by both `pose_art.mjs` and
      `pose_proof.py`.
    Approximate lookalike poses are no longer exempt: they remain strict rows
    and must pass the artwork+geometry checks. Partial frame overlaps where each
    pose still has unique frames are allowed and reported (5,492 pairs). Strict
    KO/win/taunt no-near-frame-pair checks and fallen-KO silhouette checks
    remain in force.
    Pose review (2026-12-17): the original 268 M.U.G.E.N frame-sharing rows were
    audited against local AIR actions; after regeneration, all 131 then-current
    M.U.G.E.N frame-sharing pairs and 103 of 170 then-current KOFA frame-sharing
    pairs were checked against source AIR actions. The review found and fixed two
    real mapping defects: jump rows used action 40 (the one-frame jump-start
    crouch) instead of action 41 (the airborne jump animation), and
    `mugen-cvs-urien` lp used action 205 (a recovery tail with no hitbox)
    instead of action 201. Both rosters were fully reimported. A follow-up
    class-level attack-hitbox sweep (see [`attack-audit.md`](attack-audit.md))
    checked all 5,310 KOFA/M.U.G.E.N normal attack rows (lp/hp/kick) against
    source AIR Clsn1 definitions and remapped 81 hitboxless rows on 56 packs
    (58 across 41 M.U.G.E.N packs, 23 across 15 KOFA packs); no hitboxless
    normal attack row remains. SFA3's 15 source normal rows (30 browser
    lp/mp/hp/lk/mk/hk rows) use engine move hitboxes and pass the six-button
    hitbox check; their full pose/timing/live audit is in `state-audit.md`.
  - Geometry: `pose_art.mjs` rules assert median height ratio/aspect limits for
    walk/back, jump, block, hurt, normals, special, win and taunt, plus minimum
    2x2 rendered bounds for degenerate frames; KO keeps the fallen/upright rule.
    One recorded geometry exception exists: `kofa-ella` walk (source action 20
    is a low rolling walk with low AIR Clsn2 boxes).
  - Derived poses: every fighter must resolve `intro`, `crouch`, and `run`
    from `assets/extra-poses.json`. The verifier and `pose_proof.py` pin the
    shared template contract in `tools/pose_rules.json` (`intro` = win row/range,
    fps 8, non-looping; `crouch` = first block frame, fps 6, non-looping; `run`
    = first up to 4 walk frames, fps 20, looping), and the verifier checks
    every fighter's resolved row/range/fps/loop and non-empty in-bounds
    frames. It also runs all three through the real engine for every fighter:
    intro plays during the round intro and returns to idle, down holds the
    single crouch frame, and 24 forward-walk ticks switch to a looping run that
    resets to walk on the next forward hold. In the live browser proof, each
    fighter's collection `pose_results` row records the rendered player-one
    atlas frame rects observed through `drawImage` for intro (first two frames
    when the intro has more than one), crouch (held single frame), and run (all
    frames plus the loop wrap). The persistent proof has one row for each of
    the 1,789 roster fighters (773 M.U.G.E.N + 1,011 KOFA + 5 SFA3);
    `verify_live_results.py` checks those observed frames against the expected
    effective frame ranges and the three pose JPEGs.
  - Negative self-check: the verifier runs the validator on ten mutated
    copies and requires rejection of all of them: mis-mapped taunt row to idle,
    swapped `lp`/`hp` rows on `kofa-agrail`, missing clone alias for Ken
    walk/back, corrupted alias relation, missing geometry exception for
    `kofa-ella` walk, missing `frame-sharing` exemption (on a recorded
    frame-sharing row), missing `idle-frame-sharing` exemption (on a recorded
    idle-frame-sharing row), approximate-only `frame-sharing` alias on
    `kofa-agni` hp/taunt, malformed catalog action (`lp: null`) on
    `kofa-agrail`, and a mutated crouch range plus run loop flag. Any accepted
    mutation fails the run.
  - Exact coverage (2026-12-31, alias schema version 3): **1,789/1,789 fighters
    pass** (5 SFA3, 1,011 KOFA, 773 M.U.G.E.N); **23,257/23,257 pose rows**
    covered: **21,692** strict artwork+geometry rows, **1** geometry-exception
    row (`kofa-ella` walk), **21,693** artwork-verified rows in total, and
    **1,564** recorded artwork-reuse exemptions = **1,341 source-alias rows** +
    **223 frame-sharing rows** (including 1 fallback source row,
    `kofa-raiden-mk` taunt, remapped to block row 8); **0 integrity-only rows**.
    Registry: **778 fighters / 1,203 exemption pairs** = 916 source aliases
    (row-reuse 440, source-action 48, source-art 428) + 287 frame-sharing pairs
    (idle-frame-sharing 16, frame-sharing 271); 1 geometry exception; 5,534
    partial-overlap pairs reported. Frame total **129,863** = SFA3 382 + KOFA
    75,006 + M.U.G.E.N 54,475. All 1,789 fighters also resolve `intro`,
    `crouch`, and `run` (**5,367** derived poses, 16 poses per fighter); the
    verifier checks the template contract, every derived row/range/fps/loop and
    atlas frame, and engine playback for all 1,789 fighters. The 2026-12-31
    Devil May Cry wave added 11 packs, 143 M.U.G.E.N rows and 812 frames
    (M.U.G.E.N 53,663 → 54,475; 23,257 rows, 129,863 frames), 30 real moves on
    11 packs, 11 pose-fix entries and 2,319 M.U.G.E.N derived poses. The 2026-12-22
    salvaged packs added 26 M.U.G.E.N
    rows and 127 frames (`mugen-ggx-leopaldon` 78 frames, `mugen-mvc-onslaught`
    49 frames). Jump mapping moved from the one-frame action 40
    to the real airborne action 41 animation: KOFA grew by 4,647 frames (1,010
    of 1,011 packs use action 41; `kofa-kyo-forgetten` keeps action 40) and
    M.U.G.E.N grew by 3,055 frames (754 use action 41, 3 action 40, 1 action 42,
    1 explicit action 47 override). Urien's lp override changed action 205 to
    the real jab action 201. The follow-up attack-hitbox sweep changed 23 KOFA
    normal-row overrides (net -16 frames: 75,021 → 75,005) and M.U.G.E.N normal
    attack overrides (net +15 frames: 53,386 → 53,401). The visual proof-page
    pass and follow-up fixes changed 25 M.U.G.E.N packs (net +48 frames:
    53,401 → 53,449; 6 rows layer the body action under the primary hitbox
    overlay through `ROW_COMPOSITES`) and added `kofa-constans` kick 235
    (+1 frame: 75,005 → 75,006). Follow-up fixes changed `mugen-mb-akiha` hp to
    213, `mugen-lb-kaede` kick to 209 (high kick, `FRAME_PICKS` 3) and
    `mugen-ah2-mildred` hp/kick to 270/280 (`FRAME_PICKS` 5/5/1); the old
    akiha and kaede duplicate-action aliases became strict rows, while Mildred
    hp/kick still share pixel-identical frame art as a source-art alias.
    `mugen-mvc-servbot` hp changed from 440 (duplicated kick) to 620 (Jump
    Strong Punch, `FRAME_PICKS` 3), and `mugen-mvc-thanos` hp changed from 210
    (shared lp frames) to 220 (Stand Hard Punch, `FRAME_PICKS` 3).
    `mugen-mb-ciel` lp/hp still share action
    2100: its AIR has only two distinct body-attack `Clsn1` animations usable
    for normal rows (2100 and 2200); action 100 is `RUN_FWD` run/dash data with
    `Clsn1` boxes (not an attack animation) and 2300 is the special.     CNS names
    2100/2200 as special moves (`聖典バンカー`, `第七聖典・原罪救済 判定`),
    recorded as a source limitation.
    The 2026-12-31 full-roster visual pose review checked every proof cell and
    every atlas row with 20 review agents and added `tools/pose_overrides.mjs`.
    Fourteen KOFA/M.U.G.E.N fighters whose special row is a projectile/effect
    animation only are listed in `PURE_PROJECTILE_IDS` (with SFA3 Dhalsim, 15
    sheet-projectile fighters in total; extra projectile rows in the move layer
    are counted separately in Source move layer): the game spawns that row as the moving
    projectile attack and the special pose uses the hp casting row. The
    `mugen-mvc-onslaught-symbiote` special row is a super portrait, so its pose
    uses the hp row (`SPECIAL_ROW_OVERRIDES`). Twenty-one fighters had an
    effect-only, prop-only, wrong-character or smoke taunt/win row (22 pose
    rows, e.g. `kofa-geki` win, `kofa-orochi-kyo-sp` win, `kofa-lauren` taunt)
    remapped to a clean character row (`EFFECT_ONLY_POSES`,
    `EFFECT_ONLY_ROWS`), and 19 new `FRAME_PICKS` entries select clean body
    frames on rows that also contain effects.
  - Proof pages (2026-12-31): 16
    columns per page = 13 atlas rows + derived `intro`/`crouch`/`run` cells whose
    statuses mirror their base pose. KOFA 57 pages / 16,176 cells = 13,143 atlas
    cells (12,193 strict, 820 source alias, 128 frame sharing, 1 geometry
    exception, 1 fallback; 949 exemptions = 821 source-alias + 128 frame-sharing
    rows; 717 pairs) + 3,033 derived cells. M.U.G.E.N 43 pages / 12,368 cells =
    10,049 atlas cells (9,439 strict, 515 source alias, 95 frame sharing, 0
    geometry exception, 0 fallback; 610 exemptions = 515 + 95 rows; 483 pairs) +
    2,319 derived cells. The last KOFA page has 3 fighters and the last M.U.G.E.N
    page has 17; `mugen-dmc-vergil-resentone` is the last row (its last two
    cells are the derived `crouch`/`run` cells).
    SFA3's 65 rows (60 strict, 5 source alias) are verified by
    `verify_movesets.mjs` and have no KOFA/M.U.G.E.N proof pages. Known source
    limitation: several SFA3 raw frame boxes from the TSR sheet clip or merge
    sprites in used rows (documented in `shots/sfa/contact-sheets/REVIEW.md`);
    `verify_movesets.mjs` checks SFA3 frame bounds/non-empty, not sprite-box
    integrity, and this pass did not re-slice those raw sheets. The proof
    verifiers check the index summary/status/frame_index, legend strip,
    non-blank cells, status-colored outlines on all four corners, effective
    alias and derived ranges, and every cell's pixels against the fitted
    effective atlas frame. Combined proof cells: 28,544 = 23,192 atlas cells
    (21,632 strict, 1,335 source alias, 223 frame sharing, 1 geometry
    exception, 1 fallback) + 5,352 derived cells (3,033 KOFA + 2,319 M.U.G.E.N;
    SFA3's 15 derived poses have no proof pages); with SFA3: 21,692 strict +
    1 geometry exception + 1,341 source-alias + 223 frame-sharing = 23,257
    atlas rows, 1,564 exemptions, 0 integrity-only rows.
- `tools/verify_live_results.py`: live browser rows, HUD values and JPEGs
  (773 M.U.G.E.N rows, 2,319 attack JPEGs; 16 legacy rows unchanged, 4 uniform
  Dhalsim rows) plus 1,789 persistent live pose rows (773 M.U.G.E.N + 1,011
  KOFA + 5 SFA3) with rendered intro/crouch/run frames and 5,367 pose JPEGs
  (7,686 valid live proof JPEGs total).

## Source move layer

`tools/extract_pack_moves.py` adds every real special/super move from each
KOFA and M.U.G.E.N pack (source `.cmd` commands plus `.cns`/`.st` states and
AIR actions) next to the 14 base moves. The 14 base moves (six buttons, special,
overhead, sweep, three special slots, two super slots) are unchanged. Up to
five source moves fill the slot moves (`qcbK`, `hcfP`, `rising`, `superP`,
`superK`); every remaining unique valid source action becomes an extra move
(`ex1`..`exN`) in `entry.extraMoveList`, `entry.moveOrder` and the shared
`assets/<collection>/moves/<id>.png` move atlas. The meta records
`entry.moveAnims`, `entry.moveRows`, `entry.moveSources` (`state`, `action`,
`command`, `power`, `super`, `motion`), `entry.extraMoves`,
`entry.extraMoveList` and `moveScan` (version 7: `moves`, `slots`, `extras`,
`candidates`).

Final counts (2026-12-31):

| collection | fighters | with source moves | source rows | slot rows | extra moves | at 14 moves |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| KOFA | 1,011 | 1,011 | 11,596 | 4,775 | 6,821 | 32 |
| M.U.G.E.N | 773 | 751 | 7,960 | 3,385 | 4,575 | 92 |
| SFA3 | 5 | 0 | 0 | 0 | 0 | 5 |
| **total** | **1,789** | **1,762** | **19,556** | **8,160** | **11,396** | **129** |

Every fighter without extra moves is at 14 moves: 32 KOFA and 70 M.U.G.E.N
packs have at most five unique valid source actions (rest are base actions,
empty actions, unreadable states, or full-frame duplicates), and 22 M.U.G.E.N
packs have no readable source moves. Five of those 22 (`mugen-mb-tohno-nanaya`,
`mugen-mvc-akuma-ex`, `mugen-mvc-cable`, `mugen-mvc-leo`,
`mugen-mvc-tron-bonne`) have no `.def`-named command file in the extracted
folder (the source MediaFire archive returns HTTP 403 without browser cookies),
so they stay at 14 moves as a known source limitation.

Extra move inputs come from a shared free-input pool: after motion families
(super 236, super 214, hcb, hcf, dp, qcb, qcf), direction commands are handed
out as `3, 1, 7, 9, 6, 2, 4, 8` with buttons, so a diagonal press always starts
an exact diagonal move (the engine accepts down-forward for `6` and down-left
or down-forward for `2`). Extra moves are sorted in `moveOrder` by their input
priority between `qcbK` and `overhead`, so the most specific inputs match first.

Parser and data rules:

- Command routing follows `Varset` chains and state-file `[State -1]` blocks,
  and reads direct command `ChangeState`/`SelfState` blocks under any
  `[State ...]` header (including the `state - 1` variant); commands with two
directions plus a button are accepted.
- A target state without a `Statedef` or animation falls back to the AIR action
  equal to the target state id.
- Duplicate moves are detected by a SHA1 of every extracted frame, not only
  the first three frames, so strength variants with different late frames are
  kept and full-frame clones are dropped.
- `EFFECT_ONLY_ACTIONS` lists 18 source rows (14 fighters) that show only a
  projectile or effect in every frame (`kofa-kloss` ex12, `kofa-nakozuki` ex2,
  `kofa-shizumaru` ex7, `kofa-another-iori` ex7, `kofa-curly-brace` sup2,
  `kofa-sandy` ex19, `kofa-yagami-ad` ex12/ex14, `mugen-lb-okina` sp2,
  `mugen-kof-athena-2` sp2/sup1/ex2/ex14, `mugen-mvc-marrow` sp1,
  `mugen-mvc-sonson` sp1, `mugen-kof-iori-2` ex7,
  `mugen-svc-another-iori-kofa` ex7, `mugen-svc-akuma` ex8). These rows set
  `projectile: true` in `extraMoves`/`extraMoveList` and `moveSources`;
  `applyProjectileRow` in `js/data.js` plays the base cast pose (base
  `special`, or `hp` for pure sheet-projectile packs), strips all melee-only
  fields (box, grab, unblockable, low, overhead, knockdown, launch, launchVy,
  shake), clears the melee hit window, and spawns the row as a projectile
  (speed 5.6 or 7.4, spawn at frame 0). Slot moves use the slot's base
  damage/stun/hitstop values (for example `hcfP` 140/38/16/10, `qcbK`
  116/32/15/8); extra moves use the extra move template (damage 108 special /
  228 super, hitstun 24/40, blockstun 16/20, hitstop 7/12). Super projectiles
  keep `launch`, `launchVy` -7.2 and `shake` 11. The move list marks these
  moves as projectile and shows `launcher` only for super projectiles. `DROP_ACTIONS` drops non-move rows
  (`mugen-mvc-blanka` action 8000, the "DAN + BLANKA ATTACK!" banner).
- `NAME_OVERRIDES` and `GENERIC_NAMES` keep real source names (including
  non-Latin names) and reject parser artifacts (`ChangeState`, `SelfState`,
  `Varset`, `Change`, `0`, `-1`).

Rebuild and audit commands:

```bash
# Full KOFA extraction and rebuild (M.U.G.E.N archive packs: --collection mugen
# --packs-dir build/mugen/extracted; DMC packs are under the same directory).
python3 tools/extract_pack_moves.py --collection kofa
# Targeted re-extraction of changed packs, then rebuild the roster JS.
python3 tools/extract_pack_moves.py --collection kofa --only kofa-kloss --force
python3 -c "import sys; sys.path.insert(0,'tools'); import extract_pack_moves as em; em.rebuild('kofa')"
npm run build
# Audit tools.
python3 tools/audit_move_meta.py --collection all --out build/audit_moves/meta-all
python3 tools/audit_move_visual.py --collection all --out build/audit_moves/visual-all.json --quiet
python3 tools/make_move_contacts.py --collection kofa --out build/audit_moves/contacts-kofa
node tools/audit_move_engine.mjs   # every move input through the real engine
node tools/verify_movesets.mjs     # full roster, move, pose and AI checks
```

`tools/audit_move_meta.py` checks metadata shape, ids, inputs, ordering,
names and atlas rows and fails on any issue (warnings are fallback names or
unused action notes). `tools/audit_move_visual.py` flags low-palette,
no-character, one-frame, single-pose and height-outlier rows for manual
review. `tools/make_move_contacts.py` renders contact-sheet pages.
`tools/audit_move_engine.mjs` starts every move through the real input matcher
and game engine and checks that the started move is the requested one and
connects. `tools/verify_movesets.mjs` adds sheet-projectile checks for the 14
`PURE_PROJECTILE_IDS` fighters plus Dhalsim, extra-projectile move checks for
the 18 projectile rows, and checks every extra move resolves to its atlas row.

## Row overrides and observed skips

`ROW_OVERRIDES` in `tools/import_mugen.py` (183 rows across 113 packs) and
`tools/import_kofa.py` (24 rows across 15 packs) maps specific packs/rows to a
valid animated AIR action instead of a missing/blank/non-attack action, and
proof-quality rows whose default action shows only effects or props
(`mugen-cvs-urien` lp uses 201 instead of recovery-only 205). The attack-hitbox
sweep (see [`attack-audit.md`](attack-audit.md)) added the normal-attack
overrides for rows whose default action has no Clsn1, including KOFA Anji
(lp=300, hp=320, kick=340) and M.U.G.E.N Death 13 (lp=6029, hp=6030, kick=6002:
the body actions 200/210/230 have no Clsn1; the pack's normal-attack HitDefs run
in helper states 201/211/231 using those hitbox actions, while actions
240/400/410/430/440 declare Clsn1 but reference sprites absent from the SFF).
The visual proof-page pass corrected wrong/duplicate attack actions (for example
CPS2/Akuma-family hp/kick rows, Accelerator, Agito, Burai, Todo-Dark,
Onslaught Symbiote, Spiderman 2099, AQN, Akiha, Kaede, Mildred, Servbot,
Thanos and KOFA Constans) and added
`ROW_COMPOSITES` for the 6 body-under-overlay rows on `mugen-joj-death-13`
(body 200/210/230 under hitbox actions 6029/6030/6002) and `mugen-mvc-anita`
(body 200/210/220 under 20200/20210/20220), recorded in the catalog as
`action_composites`. `mugen-mb-ciel` lp/hp share action 2100 as a documented
source limit: AIR has only two distinct body-attack `Clsn1` animations usable
for normal rows (2100 and 2200); action 100 is `RUN_FWD` run/dash data with
`Clsn1` boxes (not an attack animation) and 2300 is the special. CNS names
2100/2200 as special moves (`聖典バンカー`, `第七聖典・原罪救済 判定`).
`mugen-joj-death-13` block uses action 40
(one static sprite `0,8`) because its AIR block actions 150-152 reference
sprite groups 120-122 that are absent from its SFF; it is a source-limited
static guard recorded as exact idle-frame sharing, not a distinct block
animation. The four salvaged packs use
`ROW_OVERRIDES` for their prone KO action 5110. High-resolution packs use the
importer's crop-first (`macro`) frame path and one uniform pack scale; the
legacy canvas-size gate is unchanged for all earlier packs. `PALETTE_OVERRIDES` selects a
specific clean embedded SFF v1 palette (Etrigan uses palette entry 729 instead
of its glitched palette 0; Trish (Arumikan) uses palette entry 356 instead of
palette 296, which renders flat yellow). `tools/verify_mugen_roster.py` and
`tools/verify_kofa_roster.py` check that every configured override, composite
and `FRAME_PICKS` entry (plus the M.U.G.E.N palette override) was applied and
recorded.
Packs whose AIR/CNS leaves fallback rows without usable frames are not added to
the manifest; their fallback map is recorded as skip evidence in
`tools/mugen_inventory.json`.

Note on the sprite brightness check: most sprites have >=4% lit pixels; the
black-suit Alexander Anderson sprite legitimately has ~2.5-3% lit face/hand
pixels, so the verifier floor is 2%. Blank/empty/all-black frames still fail.

## KOF TM Special Ver Final screenpack

The attached `KOF TM Special Ver Final.zip` is a screenpack only: its `chars/`
directory is empty, `data/select.def` has 1,568 `empty` slots plus one
`randomselect`, and `mugen.log` records 410 failed character loads. It adds no
fighters to the 1,789-fighter roster.

- `tools/import_kof_tm.py` exports the VANISH stage layers/particles, title and
  select composites, lifebar fill strips, loading scene, title logo, and the
  Original-Ending, History, Ending-Bad, Credits and Yukino-Ending backdrops into
  `assets/kof-tm/`, and writes `assets/kof-tm/archive-inventory.json` with one
  status + reason row for every archive file.
- `tools/verify_screenpack.py` checks 223/223 archive files are accounted for,
  all exported files exist and are referenced, and the empty `chars/` evidence
  matches. See [`screenpack-audit.md`](screenpack-audit.md) for the summary and
  unusable groups; the JSON ledger has the per-file reasons.
- `tools/verify_movesets.mjs` reads `assets/kof-tm/stage/vanish.json` and uses
  the shipped VANISH floor height (`groundY` 326) for all pose/move checks.

```bash
python3 tools/import_kof_tm.py
python3 tools/verify_screenpack.py
node tools/verify_movesets.mjs
```
