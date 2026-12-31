# Sheet Fighter

A M.U.G.E.N-style arcade fighter with Street Fighter Alpha 3, KOF AllStar KOFA
and M.U.G.E.N fighters. This repository holds two editions:

- **Browser edition** - the Vite web game in this folder (`index.html`, `js/`,
  `css/`, `assets/`).
- **rugen edition** - stages, themes, music and an installer that turn the
  native rugen-engine into the same game ([rugen/README.md](rugen/README.md)).

## Links

- Repository: <https://github.com/psmanffy-afk/sheet-fighter>
- Engine: [rugen-engine](https://github.com/rugen-dev/rugen-engine) -
  [releases](https://github.com/rugen-dev/rugen-engine/releases)
- Google Drive - Main assets (DBZ soundtrack, voice lines, maps, portrait
  sheets): <https://drive.google.com/drive/folders/1mIf7UCAS4lDRjJIf7X8dcM1-KvWxhuy6>
- Google Drive - KOF Anthology / KOFA roster:
  <https://drive.google.com/drive/folders/1tIaGyicJyOceZ0wBE2BZHAYOSjNeict6>
- M.U.G.E.N archive packs:
  [put in chars².rar](https://www.mediafire.com/file/zrg85w8xc4tikbm/put_in_chars%C2%B2.rar/file),
  [chars.rar](https://www.mediafire.com/file/ipyn4yieao677vc/chars.rar/file),
  [SvC roster (Google Drive)](https://drive.google.com/file/d/1PnvUmxqMOhpe7wUqfDozI5Gk4RFNOtR2/view),
  [Reimu Hakurei V3.0 by Boo Gamers (M.U.G.E.N Archive)](https://mugenarchive.com/forums/downloads.php?do=file&id=223014-reimu-hakurei-v3-0-boo-gamers)
  (its file bytes come from the
  [M.U.G.E.N Archive rollback backup](https://archive.org/details/mugen-archive-nov-9-2026-backup-files)
  because mugenarchive.com refuses this network with HTTP 403),
  [Devil May Cry packs (M.U.G.E.N Archive DMC category)](https://mugenarchive.com/forums/downloads.php?do=cat&id=423-devil-may-cry)
  - 11 packs (Dante, Vergil, Nero, Lady, Trish, Nelo Angelo) listed in
  [tools/listings/mugenarchive_dmc.json](tools/listings/mugenarchive_dmc.json);
  their file bytes come from MediaFire, Google Drive and Doom Joshua Boy
  mirrors because mugenarchive.com refuses this network with HTTP 403
- UI art: [HoloUI by Wenrexa](https://wenrexa.itch.io/holoui) and
  [pixel bars by BDragon1727](https://bdragon1727.itch.io/basic-pixel-health-bar-and-scroll-bar)

## Docs

- [rugen/README.md](rugen/README.md) - install and start the rugen edition
- [rugen/REPORT.md](rugen/REPORT.md) - what rugen v0.8.0 reported for the
  stages, theme, music and roster
- [tools/MUGEN_PIPELINE.md](tools/MUGEN_PIPELINE.md) - the M.U.G.E.N archive
  pipeline
- [assets/dbz/CREDITS.md](assets/dbz/CREDITS.md) - credits for the Drive assets
- Audits: [state-audit.md](state-audit.md), [attack-audit.md](attack-audit.md),
  [kofa-audit.md](kofa-audit.md), [screenpack-audit.md](screenpack-audit.md),
  [workspace-character-audit.md](workspace-character-audit.md)
