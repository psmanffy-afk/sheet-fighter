#!/usr/bin/env python3
"""Import M.U.G.E.N packs extracted from the linked archives.

Input packs are extracted from all linked archives: MediaFire's
`put in chars².rar` and `chars.rar` (RAR4), the Google Drive SvC roster RAR5
archive and the M.U.G.E.N Archive ZIP `Reimu_Hakurei_V3_0.zip` (fetched by
tools/fetch_mugenarchive.py into `<packs>/mugenarchive/<folder>`). Pass the
extracted-packs directory with `--packs-dir` (the default
`build/mugen/extracted` is the layout used by tools/run_mugen_pipeline.py).
Each pack is read from its local folder with the same .def/.air/.sff pipeline
as the KOFA roster: the 13 animations are packed into one PNG atlas with a
canonical JSON meta file, and the roster entry is emitted to
assets/mugen/index.json plus js/mugen-roster.js. KOFA assets are never touched.

SFF v1 packs that ship several embedded palettes use the first valid embedded
palette (the pack's primary/default sprite palette) for every sprite. External
.act palettes in these packs often do not match the sprite indices and turn
the sprites magenta; the embedded primary palette keeps them colored. Candidate
palettes whose sampled sprite indices collapse to one flat color, or to mostly
chroma-key magenta, are skipped (KOF_Foxy's palette 0 is all (242, 0, 242)).
"""
import argparse
import io
import json
import posixpath
import re
import sys
import time
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_kofa as ik

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tools/mugen_sources.json'
PACKS_DIR = ROOT / 'build/mugen/extracted'
OUT = ROOT / 'assets/mugen'
SHEETS = OUT / 'sheets'
META = OUT / 'meta'
PORTRAITS = OUT / 'portraits'
JS_ROSTER = ROOT / 'js/mugen-roster.js'
PACK_EXTENSIONS = ('.def', '.air', '.sff', '.cns', '.st', '.cmd', '.act')
ROW_NAMES = ik.ROW_NAMES
ACT_RE = re.compile(r'\[\s*Begin\s+Action\s+(-?\d+)\s*\]', re.I)

# Several packs lack a usable direct/CNS action for specific rows, or use
# nonstandard action numbers; use clearly matching attack clips from the same
# AIR file instead of leaving an idle fallback:
#   Krizalid 2: action 221 is the flaming strong punch, 203 the high kick.
#   Orochi Leona: action 202 is the forward standing kick.
#   Terry: CNS points hp at action 206 (a kick); 204 is the rising punch and
#     206 the high kick, so both rows get their matching clip.
#   Last Blade Kaede: specials use 300-453 instead of 1000+; 380 is the sword
#     slash combo that shows the fighter.
#   chars.rar packs with nonstandard action numbers are listed below.
ROW_OVERRIDES = {
    'mugen-kof-krizalid-2': {'hp': 221, 'kick': 203},
    'mugen-kof-leona-orochi': {'kick': 202},
    'mugen-kof-terry': {'hp': 204, 'kick': 206},
    'mugen-lb-kaede': {'special': 380, 'kick': 209},
    # chars.rar packs whose CNS/AIR use nonstandard action numbers:
    #   Midler: 620 is the flying slash special.
    #   Orochi Heidern: 510/515/520 are the standing light/medium punch and
    #     kick, 170 the hands-on-hips taunt.
    #   Vega: 206 is the standing side kick.
    #   Urien: 200 is absent and 205 is only the recovery tail; 201 is the
    #     Stand Light Punch (Jab) action used by the pack's CNS.
    #   Ken (Sensei/Riot) and Ryu-Riot: 206 is the standing high kick, 202
    #     the standing strong punch (205 is a kick).
    'mugen-joj-midler': {'special': 620},
    'mugen-kof-heidern': {'lp': 510, 'hp': 515, 'kick': 520, 'taunt': 170},
    'mugen-cvs-vega': {'kick': 206},
    'mugen-cvs-urien': {'lp': 201, 'hp': 221, 'kick': 231},
    'mugen-cvs-ken-sensei': {'hp': 202, 'kick': 206},
    'mugen-cvs-ryu-riot': {'kick': 206},
    'mugen-cvs-ken-riot': {'hp': 202, 'kick': 206},
    # Exhaustive RAR4 pass: packs whose AIR uses nonstandard action numbers or
    # has one unmapped row. Every clip below was checked to render real frames.
    'mugen-kof-rugal-shin': {'hp': 202, 'kick': 206},
    'mugen-kof-todo-dark': {'kick': 205},
    # Ciel AIR has only two distinct body-attack Clsn1 animations usable for
    # normal rows (2100 and 2200); action 100 is RUN_FWD run/dash data with
    # Clsn1 boxes (not an attack animation) and 2300 is the special. CNS names
    # 2100/2200 as special moves (聖典バンカー / 第七聖典・原罪救済 判定), so
    # lp/hp share 2100 as a documented source limitation.
    'mugen-mb-ciel': {'jump': 47, 'lp': 2100, 'hp': 2100, 'kick': 2200, 'special': 2300},
    'mugen-mb-hisui': {'taunt': 170},
    'mugen-mvc-akuma-ex': {'hp': 202, 'kick': 206},
    'mugen-mvc-akuma-ogre': {'hp': 202, 'kick': 206},
    'mugen-mvc-akuma-shin': {'hp': 202, 'kick': 206},
    'mugen-mvc-akuma-shin-ex': {'hp': 202, 'kick': 206},
    'mugen-mvc-cammy-mech': {'taunt': 170},
    'mugen-mvc-sabretooth': {'hp': 202, 'kick': 205},
    'mugen-mvc-sakura-dark': {'hp': 202},
    'mugen-mvc-vega-2': {'kick': 206},
    'mugen-mvc-vega-mech': {'taunt': 170},
    # Expanded Drive RAR5 listing packs with one or three unmapped rows.
    'mugen-svc-tohno-kamen': {'kick': 310},
    'mugen-svc-aqn': {'lp': 1000, 'hp': 1020, 'kick': 1010, 'special': 1050},
    'mugen-svc-akira-yuki': {'hp': 300},
    'mugen-svc-akuma-gouki': {'hp': 202, 'kick': 206},
    'mugen-svc-akuma-dragoon316': {'hp': 202, 'kick': 205},
    'mugen-svc-aragon': {'hp': 202, 'kick': 206},
    # Google Drive full-listing wave (host-refusal boundary) packs.
    #   A_Vlov_1.0: AIR walk/back actions 20/21 reference sprites missing from
    #     its SFF; 100 is the running-forward loop and 105 the hop-back clip.
    #   axel_stone: AIR lose/win/taunt actions 170/181/195 have no sprites in
    #     the SFF; action 1 is the alternate standing animation clip.
    'mugen-svc-a-vlov-1-0': {
        'walk': 100, 'back': 105, 'hp': 210, 'kick': 220, 'win': 131, 'taunt': 141,
    },
    'mugen-svc-axel-stone': {'taunt': 1},
    # Proof-quality audit: rows whose selected clip shows only an effect,
    # projectile, prop, or palette-glitched frame get a same-character clip
    # that renders the fighter body clearly.
    'mugen-mvc-phoenix': {'taunt': 170},
    'mugen-mvc-strider-hien': {'taunt': 190},
    'mugen-joj-devo': {'taunt': 191},
    'mugen-mvc-chunli-shadow': {'taunt': 186},
    'mugen-mvc-deadpool': {'win': 182},
    'mugen-mvc-ghost-rider': {'win': 190},
    'mugen-svc-a-mizuchi-kofa': {'win': 183},
    'mugen-mvc-war-machine': {'special': 3200},
    'mugen-joj-gray-fly': {'special': 1001},
    'mugen-joj-enya': {'special': 601},
    'mugen-mvc-strong-guy': {'special': 801},
    'mugen-mvc-capt-america-ex': {'special': 810, 'kick': 300},
    'mugen-mvc-arthur': {'special': 2001},
    'mugen-mvc-dr-doom': {'special': 810},
    'mugen-mvc-strider-hiryu-evil': {'taunt': 100, 'special': 902, 'win': 150},
    'mugen-kof-iori-ex': {'special': 3000},
    'mugen-ah2-heart': {'lp': 201, 'hp': 220, 'kick': 230, 'special': 500, 'taunt': 182},
    'mugen-mvc-magnetman': {'hp': 310, 'special': 3102},
    'mugen-mvc-metalman': {'hp': 205, 'special': 500},
    'mugen-mvc-roll': {'special': 1200},
    'mugen-joj-kakyoin': {'kick': 330, 'special': 1010},
    'mugen-dbz-super-buu': {'special': 810},
    'mugen-svc-angry-joe-kofa': {'special': 500},
    'mugen-cvs-terry-2': {'special': 600},
    'mugen-mvc-onslaught-symbiote': {'lp': 225, 'kick': 226},
    'mugen-ah2-mildred': {'lp': 230, 'hp': 270, 'kick': 280},
    'mugen-mvc-ryu-evil': {'kick': 302},
    'mugen-mvc-akuma-cyber-2': {'hp': 202, 'kick': 210},
    'mugen-mvc-thanos': {'hp': 220, 'kick': 410},
    'mugen-mvc-blackheart': {'kick': 230, 'block': 130},
    'mugen-mb-chaos': {'block': 120},
    'mugen-mvc-morrigan': {'block': 5},
    'mugen-ds-morrigan': {'block': 5},
    'mugen-ds-lilith': {'block': 190},
    'mugen-cvs-lilith': {'block': 190},
    'mugen-mvc-anakaris': {'block': 181},
    'mugen-cvs-anakaris': {'block': 181},
    'mugen-svc-anime-leo': {'ko': 5040},
    'mugen-bbb-rouga': {'taunt': 190},
    'mugen-ds-jedah': {'taunt': 170},
    'mugen-motw-marco': {'taunt': 180},
    'mugen-mvd-etrigan': {'taunt': 179},
    'mugen-mvc-megaman-ex': {'walk': 100, 'back': 105, 'taunt': 185},
    'mugen-mvc-cutman': {'hp': 205, 'special': 500},
    'mugen-mvc-cammy2': {'special': 1010},
    'mugen-mvc-spiderman-2099': {'hp': 202, 'kick': 210, 'taunt': 194},
    'mugen-mk2d-shang-tsung': {'special': 3000, 'taunt': 100},
    'mugen-svc-battle-suit-kofa': {'special': 3000},
    'mugen-mvd-superman': {'kick': 201, 'win': 181},
    # Salvaged packs (large/high-resolution canvases and combined .def AIR).
    # Their default KO actions stop before the prone frame; action 5110 is the
    # pack's own lying-down frame.
    'mugen-kof-ryo-2': {'ko': 5110},
    'mugen-mvc-gambit-ex': {'ko': 5110},
    'mugen-svc-akiha-tohno': {'ko': 5110},
    'mugen-svc-arcueid-brunestud': {'ko': 5110},
    # Attack-hitbox audit: every normal attack row (lp/hp/kick) was checked
    # against its source AIR Clsn1 boxes. Rows whose default action had no
    # hitbox get the character's own hitbox-bearing normal attack action.
    # Representative source evidence is in attack-audit.md; mugen-kof-heidern
    # also aligns hp/kick with its CMD y/a state actions 515/520.
    'mugen-mvc-magneto': {'hp': 204, 'kick': 201},
    'mugen-mvc-servbot': {'hp': 620},
    'mugen-mvc-megaman-x': {'hp': 205},
    'mugen-mvc-megaman': {'hp': 205},
    'mugen-joj-judgement': {'kick': 222},
    'mugen-joj-mariah': {'hp': 240},
    'mugen-cvs-queen-bee': {'kick': 230},
    'mugen-bbb-burai': {'kick': 410},
    'mugen-kof-rugal-omega': {'kick': 230},
    'mugen-mb-akiha': {'hp': 213},
    'mugen-mb-tohno-nanaya': {'kick': 221},
    'mugen-mvc-anita': {'lp': 20200, 'hp': 20210, 'kick': 20220},
    'mugen-mvc-chunli-chaos': {'kick': 430},
    'mugen-mvc-cyclops': {'kick': 230},
    'mugen-mvc-cyclops-ex': {'kick': 230},
    'mugen-mvc-elecman': {'kick': 230},
    'mugen-mvc-gladiator': {'kick': 201},
    'mugen-mvc-iceman-mm': {'hp': 310},
    'mugen-mvc-sentinel-ex': {'hp': 205, 'kick': 300},
    'mugen-mvc-war-machine-mega': {'kick': 230},
    'mugen-mvc-zangief-mech': {'lp': 600, 'hp': 688, 'kick': 888},
    'mugen-bbb-agito': {'kick': 230},
    'mugen-svc-accelerator': {'kick': 230},
    'mugen-svc-anji-kofa': {'lp': 300, 'hp': 320, 'kick': 340},
    # Death 13: the body animations 200/210/230 have no Clsn1; the actual
    # normal-attack HitDefs run in helper states 201/211/231, whose clips are
    # the source Clsn1 hitbox actions 6029/6030/6002. Actions 240/400/410/
    # 430/440 also declare Clsn1 but reference sprites absent from the SFF.
    'mugen-joj-death-13': {'lp': 6029, 'hp': 6030, 'kick': 6002},
    # Salvaged boss packs from the full archive listing.
    #   Leopaldon: the 410-589px boss sprites all fail the legacy 400px side
    #     gate, so the crop-first macro pass is required. AIR actions 40-48
    #     reference absent sprite 99999,99999 and Common.cns state 40 disables
    #     jumping, so jump uses idle action 0. States 310/320/330/380 are its
    #     Clsn1 attack clips (state 400 is the instant-kill cinematic, and
    #     action 1000 is only idle frames).
    'mugen-ggx-leopaldon': {
        'lp': 310, 'hp': 320, 'kick': 330, 'special': 380, 'jump': 0,
    },
    #   Onslaught: AIR actions 40-48 (jump) and 150-152 (block) are empty
    #     blocks with no frames, so those rows use idle action 0. Action 500
    #     is only the super-flash face close-up; action 225 is the full-body
    #     arms-forward special clip.
    'mugen-mvc-onslaught': {'jump': 0, 'block': 0, 'special': 225},
    # Devil May Cry mirror packs.
    #   Dante (Bugya): action 210's frames are only sword effect particles with
    #     no fighter body; action 204 is the clear big-sword slash clip.
    'mugen-dmc-dante-bugya': {'hp': 204},
}

# Rows whose primary hitbox action is a helper/weapon overlay (the source
# Clsn1 hitbox lives on the weapon/effect clip) while the fighter body is a
# separate action. Import the body action and layer the primary overlay frame
# over it so the browser and proof page show the complete attack.
ROW_COMPOSITES = {
    'mugen-joj-death-13': {'lp': 200, 'hp': 210, 'kick': 230},
    'mugen-mvc-anita': {'lp': 200, 'hp': 210, 'kick': 220},
}

# SFF v1 packs whose default embedded palette is corrupt. Etrigan's palette
# entry 729 holds the normal orange/cream demon palette; palette 0 renders
# lime/magenta glitch colors.
PALETTE_OVERRIDES = {
    'mugen-mvd-etrigan': 729,
    # Trish (Arumikan): embedded palette 296 renders the sprite in flat yellow;
    # palette 356 is the authored blue/white outfit palette.
    'mugen-dmc-trish-arumikan': 356,
}


ARCHIVES_FILE = ROOT / 'tools/mugen_archives.json'
ARCHIVE_REGISTRY = json.loads(ARCHIVES_FILE.read_text(encoding='utf-8'))['archives']


def archive_info(entry):
    """Return format, origin label, and URL from the single archive registry."""
    for archive in ARCHIVE_REGISTRY:
        if archive['name'] == entry['archive']:
            return {'format': archive['format'], 'origin': archive['origin'], 'url': archive['url']}
    raise ValueError(f"archive missing from tools/mugen_archives.json: {entry['archive']}")


class ImportErrorForPack(Exception):
    pass


def parse_air_first(text):
    """Parse AIR actions, keeping only the first block for each action.

    Some packs append cutscene or alternate snippets with duplicate action
    numbers later in the same AIR file (Kula has four action 0 blocks). The
    first block is the real fighter animation; later duplicates are ignored.
    """
    acts = {}
    cur = None
    for raw in text.splitlines():
        line = raw.split(';', 1)[0].strip()
        m = ACT_RE.match(line)
        if m:
            num = int(m.group(1))
            if num in acts:
                cur = 'skip'
            else:
                acts[num] = []
                cur = num
            continue
        if cur is None or cur == 'skip' or not line:
            continue
        parts = [p.strip() for p in line.split(',')]
        if len(parts) < 5:
            continue
        try:
            g, i, x, y, t = (int(parts[k]) for k in range(5))
        except ValueError:
            continue
        flags = parts[5].upper() if len(parts) > 5 else ''
        acts[cur].append((g, i, x, y, t, flags))
    return acts


def refine_frames(acts, sff, action, max_n, macro=False):
    """Drop tiny preview icons, duplicate loop frames, then bound the row."""
    frames = ik.clean_action_frames(acts, sff, action, max(120, max_n), macro=macro)
    if not frames:
        return []
    if len(frames) >= 3:
        areas = sorted(f['img'].width * f['img'].height for f in frames)
        median = areas[len(areas) // 2]
        if median > 0:
            kept = [f for f in frames if f['img'].width * f['img'].height >= median * 0.25]
            if kept:
                frames = kept
    seen = set()
    unique = []
    for f in frames:
        key = (f['img'].size, f['img'].tobytes(), f['ox'], f['oy'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(f)
    frames = unique
    if len(frames) > max_n:
        if max_n == 1:
            frames = [frames[len(frames) // 2]]
        else:
            idxs = sorted(set(round(k * (len(frames) - 1) / (max_n - 1)) for k in range(max_n)))
            frames = [frames[k] for k in idxs]
    return frames


def norm_key(text):
    return re.sub(r'[^a-z0-9]+', '', text.lower())


def find_pack_folder(packs_dir, folder, archive=None):
    candidates = [packs_dir / folder, packs_dir / 'put in chars²' / folder]
    if archive == 'chars.rar':
        candidates.insert(0, packs_dir / 'chars_raw' / 'chars' / folder)
    elif archive and 'Google Drive' in archive or archive == 'SvC Ultimate MUGEN Roster -1084 Slots- by@XDeathwingSilenceX.rar':
        candidates = [p / 'chars' / folder for p in packs_dir.glob('drive_raw/*')] + candidates
    elif archive and any(a['name'] == archive and a['format'] in ('ZIP', 'PACKSET') for a in ARCHIVE_REGISTRY):
        candidates.insert(0, packs_dir / 'mugenarchive' / folder)
    for root in sorted(packs_dir.iterdir()) if packs_dir.exists() else []:
        if root.is_dir() and root.name != folder:
            candidates.append(root / folder)
    for path in candidates:
        if path.is_dir():
            return path
    matches = [p for p in packs_dir.rglob('*') if p.is_dir() and p.name == folder] if packs_dir.exists() else []
    if not matches:
        raise ImportErrorForPack(f'pack folder not found: {folder}')
    # Some packs contain an inner folder with the same name (for example
    # Anderson/Pals/Anderson); prefer the shallowest real pack root.
    matches.sort(key=lambda p: (len(p.parts), str(p)))
    top_depth = len(matches[0].parts)
    shallow = [p for p in matches if len(p.parts) == top_depth]
    if len(shallow) == 1:
        return shallow[0]
    raise ImportErrorForPack(f'ambiguous pack folder: {folder}')


def def_cmd_files(folder, files):
    """Return existing `.def` `cmd =` targets outside PACK_EXTENSIONS.

    Some packs name their command file with a different extension (for
    example `N.cmd.txt` or `Trish_cmd.cns`). M.U.G.E.N resolves the path
    relative to the `.def`, and rugen refuses to load a pack when the named
    file is absent from the zip.
    """
    by_rel = {p.relative_to(folder).as_posix().lower(): p
              for p in folder.rglob('*') if p.is_file()}
    wanted = set()
    for path in files:
        if path.suffix.lower() != '.def':
            continue
        rel_def = path.relative_to(folder).as_posix()
        text = path.read_text('latin1', 'replace')
        for match in re.finditer(r'(?im)^\s*cmd\s*=\s*([^;\r\n]+)', text):
            rel = match.group(1).strip().strip('"').replace('\\', '/')
            target = posixpath.normpath(posixpath.join(posixpath.dirname(rel_def), rel))
            found = by_rel.get(target.lower())
            if found is not None:
                wanted.add(found)
    return wanted


def pack_zip(folder):
    files = [p for p in sorted(folder.rglob('*')) if p.is_file() and p.suffix.lower() in PACK_EXTENSIONS]
    if not files:
        raise ImportErrorForPack(f'no M.U.G.E.N files in {folder.name}')
    extra = def_cmd_files(folder, files) - set(files)
    if extra:
        files = sorted(set(files) | extra, key=lambda p: p.relative_to(folder).as_posix())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, path.relative_to(folder).as_posix())
    return buf.getvalue(), len(files)


def choose_pack_files(zf, folder_name):
    """Pick the .def matching the pack folder, then its resolved AIR/SFF.

    The shortest valid .def is only a fallback: several packs include side
    folders such as ending.def or kusanagi.def next to the main fighter def.
    """
    names = zf.namelist()
    names_lower = {n.lower(): n for n in names}
    defs = [n for n in names if n.lower().endswith('.def')]
    airs = [n for n in names if n.lower().endswith('.air')]
    sffs = [n for n in names if n.lower().endswith('.sff')]
    candidates = []
    for d in sorted(defs, key=lambda n: (n.count('/'), len(n), n.lower())):
        try:
            text = zf.read(d).decode('latin1', 'replace')
        except Exception:
            continue
        anim = re.search(r'(?im)^\s*anim\s*=\s*([^;\r\n]+)', text)
        spr = re.search(r'(?im)^\s*sprite\s*=\s*([^;\r\n]+)', text)
        if not (anim and spr):
            continue
        ddir = posixpath.dirname(d)
        air = ik.resolve_member(ddir, anim.group(1), names_lower)
        # Some older packs point `anim` at a missing file but embed the
        # [Begin Action N] blocks directly in the .def (KOF_Ryo 2). Use that
        # combined file as the AIR source when it has real action blocks.
        if not air and ACT_RE.search(text):
            air = d
        sff = ik.resolve_member(ddir, spr.group(1), names_lower)
        if air and sff:
            nm = re.search(r'(?im)^\s*name\s*=\s*([^;\r\n]+)', text)
            candidates.append({
                'def': d, 'air': air, 'sff': sff,
                'name': nm.group(1).strip().strip('"') if nm else '',
            })
    if candidates:
        wanted = norm_key(folder_name)
        exact = [c for c in candidates if norm_key(posixpath.splitext(posixpath.basename(c['def']))[0]) == wanted]
        if exact:
            return exact[0]
        stem_match = [c for c in candidates if wanted in norm_key(posixpath.splitext(posixpath.basename(c['def']))[0])]
        if stem_match:
            return stem_match[0]
        return candidates[0]
    if airs and sffs:
        for air in airs:
            stem = posixpath.splitext(air)[0].lower()
            for sff in sffs:
                if posixpath.splitext(sff)[0].lower() == stem:
                    return {'def': None, 'air': air, 'sff': sff, 'name': ''}
        return {'def': None, 'air': airs[0], 'sff': sffs[0], 'name': ''}
    raise ImportErrorForPack(f'missing air/sff (defs={len(defs)}, airs={len(airs)}, sffs={len(sffs)})')


def palette_luminance(pal, indices):
    total = 0.0
    for k in indices:
        off = k * 3
        total += (pal[off] + pal[off + 1] + pal[off + 2]) / 3.0
    return total / max(1, len(indices))


def apply_primary_palette(sff, acts, preferred_index=None):
    """Pick the first embedded SFF v1 palette that renders the fighter lit.

    Pack authors often ship sparse default palettes (21-35 used colors), while
    the first palette with 256 non-black entries can be an unused dark/shadow
    alternate. Test each embedded palette on the actual idle sprite indices and
    keep the first one with usable luminance; Megaman's first palette is a
    near-black placeholder, so the scan continues to its blue palette.
    Returns (sff, palette_note). SFF v2 keeps its per-sprite palette links.
    """
    if not isinstance(sff, ik.SffV1):
        return sff, 'sff_v2_palettes'
    preferred_ent = None
    if preferred_index is not None:
        for ent in sff.entries:
            pal = ent.get('pal')
            if ent.get('flag') == 0 and ent.get('index') == preferred_index and pal and len(pal) >= 768:
                preferred_ent = ent
                break
    sample_indices = set()
    for action in (0, 20, 200, 1000):
        raw = acts.get(action)
        if not raw:
            continue
        for g, i, _x, _y, _t, _flags in raw[:4]:
            ent = sff.by_key.get((g, i))
            if ent is None:
                continue
            try:
                src = sff.source_entry(ent)
                _w, _h, pix = ik.decode_pcx(src['payload'])
            except Exception:
                continue
            sample_indices.update(v for v in pix if v)
            if sample_indices:
                break
        if sample_indices:
            break
    if not sample_indices:
        return sff, 'embedded_v1_palette'

    entries = list(sff.entries)
    if preferred_ent is not None:
        entries = [preferred_ent] + [e for e in entries if e is not preferred_ent]
    seen = set()
    best = None
    chosen = None
    for ent in entries:
        pal = ent.get('pal')
        if ent.get('flag') != 0 or not pal or len(pal) < 768:
            continue
        sig = bytes(pal)
        if sig in seen:
            continue
        seen.add(sig)
        nonblack = sum(1 for k in range(0, 768, 3) if pal[k:k + 3] != b'\x00\x00\x00')
        if nonblack < 8:
            continue
        # Reject placeholder palettes whose sampled sprite indices collapse to
        # one flat color, or mostly chroma-key magenta (KOF_Foxy's palette 0 is
        # all (242, 0, 242); its palette 1 holds the real colors).
        colors = [bytes(pal[k * 3:k * 3 + 3]) for k in sample_indices]
        if len(colors) >= 2 and len(set(colors)) < 2:
            continue
        if colors:
            magenta_like = sum(1 for r, g, b in colors if r >= 230 and g <= 20 and b >= 230)
            if magenta_like / len(colors) > 0.35:
                continue
        lum = palette_luminance(pal, sample_indices)
        candidate = (bytes(pal), lum, ent['index'])
        if ent is preferred_ent:
            chosen = candidate
            break
        if best is None or lum > best[1]:
            best = candidate
        if lum >= 25.0:
            chosen = candidate
            break
    if chosen is None:
        chosen = best
    if chosen is None:
        return sff, 'embedded_v1_palette'
    primary = chosen[0]
    note = f'embedded_palette_{chosen[2]}_v1'
    cache = {}

    def sprite_rgba(ent):
        key = (ent['group'], ent['item'])
        if key in cache:
            return cache[key]
        src = sff.source_entry(ent)
        w, h, pix = ik.decode_pcx(src['payload'])
        pim = Image.frombytes('P', (w, h), pix)
        pim.putpalette(primary)
        rgba = pim.convert('RGBA')
        alpha = Image.frombytes('L', (w, h), pix).point(lambda v: 255 if v else 0)
        rgba.putalpha(alpha)
        cache[key] = rgba
        return rgba

    sff.sprite_rgba = sprite_rgba
    return sff, note


def compose_frames(base_frames, overlay_frames, action):
    """Layer body frames under the primary hitbox frames, preserving origin."""
    if not base_frames or not overlay_frames:
        return []
    out = []
    base_count = len(base_frames)
    overlay_count = len(overlay_frames)
    for idx, overlay in enumerate(overlay_frames):
        if base_count == 1 or overlay_count == 1:
            base = base_frames[0]
        else:
            base = base_frames[round(idx * (base_count - 1) / (overlay_count - 1))]
        left = min(base['ox'], overlay['ox'])
        top = min(base['oy'], overlay['oy'])
        right = max(base['ox'] + base['img'].width, overlay['ox'] + overlay['img'].width)
        bottom = max(base['oy'] + base['img'].height, overlay['oy'] + overlay['img'].height)
        img = Image.new('RGBA', (right - left, bottom - top), (0, 0, 0, 0))
        img.alpha_composite(base['img'], dest=(base['ox'] - left, base['oy'] - top))
        img.alpha_composite(overlay['img'], dest=(overlay['ox'] - left, overlay['oy'] - top))
        out.append({'img': img, 'ox': int(left), 'oy': int(top), 'action': action})
    return out


def process_entry(entry, packs_dir):
    slug = entry['id']
    meta_path = META / f'{slug}.json'
    sheet_path = SHEETS / f'{slug}.png'
    portrait_path = PORTRAITS / f'{slug}.png'
    folder = find_pack_folder(packs_dir, entry['folder'], entry.get('archive'))
    zip_data, file_count = pack_zip(folder)
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_data))
    except zipfile.BadZipFile as exc:
        raise ImportErrorForPack(f'bad pack zip: {exc}') from exc
    chosen = choose_pack_files(zf, entry['folder'])
    air_text = zf.read(chosen['air']).decode('latin1', 'replace')
    acts = parse_air_first(air_text)
    sff_bytes = zf.read(chosen['sff'])
    sff = ik.open_sff(sff_bytes)
    sff, palette_note = apply_primary_palette(sff, acts, PALETTE_OVERRIDES.get(entry['id']))
    states = ik.parse_cns_states(zf)
    use_macro = False
    try:
        selected, cns_actions, fallback_reasons = ik.pick_actions(acts, sff, states)
    except (ImportErrorForPack, ik.ImportErrorForPack):
        # Some packs have no frame that passes the legacy 400px side gate
        # (for example GGX_Leopaldon's 410-589px boss sprites), so the legacy
        # pass cannot even find an idle row. Retry once with crop-first macro
        # frames before reporting the pack as unusable.
        selected, cns_actions, fallback_reasons = ik.pick_actions(acts, sff, states, macro=True)
        use_macro = True
    if fallback_reasons and not use_macro:
        # High-resolution SFF v2 packs and packs with large transparent
        # margins can fail the legacy canvas-size gate even when the visible
        # fighter is normal size. Retry with crop-first frame cleaning only
        # when the legacy pass leaves fallback rows; existing complete packs
        # never change their action selection.
        macro_sel, macro_cns, macro_fb = ik.pick_actions(acts, sff, states, macro=True)
        if len(macro_fb) < len(fallback_reasons):
            selected, cns_actions, fallback_reasons = macro_sel, macro_cns, macro_fb
            use_macro = True
    for anim in ROW_NAMES:
        action, _ = selected[anim]
        if isinstance(action, int):
            refined = refine_frames(acts, sff, action, ik.MAX_FRAMES[anim], macro=use_macro)
            if refined:
                selected[anim] = (action, refined)
    overrides_used = {}
    composites_used = {}
    for anim, action in ROW_OVERRIDES.get(entry['id'], {}).items():
        if action not in acts:
            continue
        refined = refine_frames(acts, sff, action, ik.MAX_FRAMES[anim], macro=use_macro)
        if not refined:
            continue
        body_action = ROW_COMPOSITES.get(entry['id'], {}).get(anim)
        if body_action is not None:
            base_frames = ik.clean_action_frames(
                acts, sff, body_action, max(120, len(refined)), macro=use_macro
            )
            composed = compose_frames(base_frames, refined, action)
            if not composed:
                raise ImportErrorForPack(
                    f'composite body action {body_action} has no usable frames for {entry["id"]} {anim}'
                )
            refined = composed
            composites_used[anim] = {'body': body_action, 'overlay': action}
        selected[anim] = (action, refined)
        overrides_used[anim] = action
        cns_actions.pop(anim, None)
        fallback_reasons.pop(anim, None)
    for anim in fallback_reasons:
        if selected[anim][0] == 'fallback idle':
            selected[anim] = ('fallback idle', [dict(f) for f in selected['idle'][1]])
    max_selected_side = max(
        max(f['img'].width, f['img'].height)
        for anim in ROW_NAMES
        for f in selected[anim][1]
    )
    scaled_frames = max_selected_side > ik.MAX_SPRITE_SIDE
    if scaled_frames:
        # One uniform scale for every row of this pack so relative poses stay
        # correct. The text-only selection pass above keeps unscaled originals.
        factor = ik.OVERSIZE_TARGET_SIDE / max_selected_side
        for anim in ROW_NAMES:
            for f in selected[anim][1]:
                w, h = f['img'].size
                nw = max(1, int(round(w * factor)))
                nh = max(1, int(round(h * factor)))
                f['img'] = f['img'].resize((nw, nh), Image.Resampling.LANCZOS)
                f['ox'] = int(round(f['ox'] * factor))
                f['oy'] = int(round(f['oy'] * factor))
                f['scaled'] = True
    atlas, rows = ik.pack_atlas(selected)
    SHEETS.mkdir(parents=True, exist_ok=True)
    META.mkdir(parents=True, exist_ok=True)
    PORTRAITS.mkdir(parents=True, exist_ok=True)
    atlas.save(sheet_path, optimize=True)
    idle_frame = selected['idle'][1][0]
    ik.make_portrait(idle_frame, portrait_path)

    counts = {anim: len(selected[anim][1]) for anim in ROW_NAMES}
    actions = {anim: selected[anim][0] for anim in ROW_NAMES}
    idle_heights = sorted(f['img'].height for f in selected['idle'][1])
    idle_h = idle_heights[len(idle_heights) // 2]
    # High-resolution packs (for example 960x768 SFF v2 canvases scaled from
    # localcoord 320x240) use sprites that are ~3-4x taller than the standard
    # packs after cropping. Let those packs scale below the old 0.9 floor so
    # the fighter renders at the same on-screen height as the rest of the roster.
    min_scale = 0.2 if scaled_frames else 0.9
    scale = round(min(2.4, max(min_scale, 142.0 / max(40, idle_h))), 2)
    series = entry.get('series') or ('KOF' if entry['folder'].upper().startswith('KOF_') else '')
    archive_meta = archive_info(entry)
    pack_label = f'{series} pack' if series else 'M.U.G.E.N pack'
    record = {
        'id': slug,
        'name': entry['name'],
        'folder': entry['folder'],
        'source_file': entry['archive'],
        'collection': 'mugen',
        'origin': archive_meta['origin'],
        'tagline': f"{pack_label} · {entry['folder']} folder · 13 mapped poses.",
        'sheet': f'assets/mugen/sheets/{slug}.png',
        'meta': f'assets/mugen/meta/{slug}.json',
        'portrait': f'assets/mugen/portraits/{slug}.png',
        'scale': scale,
        'counts': counts,
        'actions': actions,
        'sprite_bytes': len(zip_data),
        'sff_bytes': len(sff_bytes),
        'air_file': posixpath.basename(chosen['air']),
        'sff_file': posixpath.basename(chosen['sff']),
        'def_file': chosen['def'],
        'palette': palette_note,
        'source': {
            'archive': entry['archive'],
            'url': archive_meta['url'],
            'folder': entry['folder'],
        },
    }
    if scaled_frames:
        record['scaled'] = True
    if series:
        record['series'] = series
    if cns_actions:
        record['cns_actions'] = cns_actions
    if overrides_used:
        record['action_overrides'] = overrides_used
    if composites_used:
        record['action_composites'] = composites_used
    if fallback_reasons:
        record['fallback_reasons'] = fallback_reasons
    meta = {
        'sheet': record['sheet'],
        'width': atlas.width,
        'height': atlas.height,
        'alpha': True,
        'entry': record,
        'rows': rows,
    }
    meta_path.write_text(json.dumps(meta, separators=(',', ':')), encoding='utf-8')
    return {
        'status': 'ok', 'id': slug, 'record': record, 'def': chosen['def'],
        'air': chosen['air'], 'sff': chosen['sff'], 'pack_files': file_count,
    }


def rebuild_catalog(manifest):
    records = []
    for entry in manifest:
        path = META / f"{entry['id']}.json"
        if not path.exists():
            continue
        meta = json.loads(path.read_text(encoding='utf-8'))
        rec = meta.get('entry')
        if rec and rec.get('id') == entry['id']:
            records.append(rec)
    by_id = {r['id']: r for r in records}
    ordered = [by_id[e['id']] for e in manifest if e['id'] in by_id]
    archives = []
    seen = set()
    for e in manifest:
        key = e['archive']
        if key in seen:
            continue
        seen.add(key)
        folders = [m['folder'] for m in manifest if m['archive'] == key]
        info = archive_info(e)
        archives.append({
            'name': e['archive'],
            'url': info['url'],
            'format': info['format'],
            'origin': info['origin'],
            'folders': folders,
        })
    catalog = {
        'source': {
            'name': 'Linked M.U.G.E.N archives',
            'manifest': 'tools/mugen_sources.json',
            'archives': archives,
            'expected': len(manifest),
        },
        'count': len(ordered),
        'characters': ordered,
    }
    (OUT / 'index.json').write_text(json.dumps(catalog, indent=1), encoding='utf-8')
    js = ('// Generated by tools/import_mugen.py. Do not edit by hand.\n'
          'export const MUGEN_ROSTER = ' + json.dumps(ordered, separators=(',', ':')) + ';\n')
    JS_ROSTER.write_text(js, encoding='utf-8')
    return ordered


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', type=Path, default=MANIFEST)
    ap.add_argument('--packs-dir', type=Path, default=PACKS_DIR)
    ap.add_argument('--only', action='append', default=[])
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    ids = [e['id'] for e in manifest]
    assert len(ids) == len(set(ids)), 'duplicate manifest ids'
    entries = manifest
    if args.only:
        wanted = set(args.only)
        entries = [e for e in entries if e['id'] in wanted or e['folder'] in wanted]
    print(f'importing {len(entries)} of {len(manifest)} M.U.G.E.N packs from {args.packs_dir}', flush=True)

    failures = []
    started = time.time()
    for n, entry in enumerate(entries, 1):
        meta_path = META / f"{entry['id']}.json"
        if not args.force and meta_path.exists():
            rec = json.loads(meta_path.read_text(encoding='utf-8')).get('entry')
            if rec:
                print(f'[{n}/{len(entries)}] skipped {entry["id"]}', flush=True)
                continue
        try:
            result = process_entry(entry, args.packs_dir)
            rec = result['record']
            fb = rec.get('fallback_reasons', {})
            extra = f" fallback={list(fb)}" if fb else ''
            print(f"[{n}/{len(entries)}] ok {rec['id']}: def={result['def']} air={result['air']} "
                  f"sff={result['sff']} frames={sum(rec['counts'].values())} {rec['palette']}{extra}", flush=True)
        except Exception as exc:
            msg = f'{type(exc).__name__}: {exc}'
            failures.append({'id': entry['id'], 'folder': entry['folder'], 'error': msg})
            print(f'[{n}/{len(entries)}] FAIL {entry["id"]}: {msg}', flush=True)

    if not args.only:
        (OUT / 'failures.json').write_text(json.dumps(failures, indent=1), encoding='utf-8')
    ordered = rebuild_catalog(manifest)
    fallback_rows = sum(len(r.get('fallback_reasons', {})) for r in ordered)
    print(f'done: {len(ordered)} characters in catalog, {fallback_rows} fallback rows, '
          f'{len(failures)} failures, {time.time() - started:.1f}s', flush=True)
    if failures:
        for f in failures:
            print('  fail:', f['id'], f['error'], flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
