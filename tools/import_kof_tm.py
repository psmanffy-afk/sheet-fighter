#!/usr/bin/env python3
"""Export web assets from the KOF TM Special Ver Final screenpack.

The attached archive is a M.U.G.E.N screenpack: its chars/ folder is empty,
so it adds no fighters. This tool extracts the screenpack's usable visuals into
assets/kof-tm/:

  stage/vanish*.png + stage/vanish.json
      VANISH stage layers, feathers, embers and motes from stages/VANISH.sff.
  ui/title.png, ui/select.png, ui/bar-fill-p1.png, ui/bar-fill-p2.png
      Title and select composites from data/system.sff and lifebar strips from
      data/fight.sff.
  story/loading.png, story/future-is-now.png, story/ending-cathedral.png,
  story/history-hall.png, story/ending-bad-city.png, story/credits-skyline.png,
  story/yukino-memorial.png
      Loading scene (Loading.def), intro logo (Little.def), ending backdrop
      (Original-Ending.def), and the History, Ending-Bad, Credits and
      Yukino-Ending backdrop art.
  archive-inventory.json
      One row per file in the attached archive: used (with the derived game
      assets) or unusable (with the concrete reason). Every archive file must
      be accounted for or the tool fails.

Run:
  python3 tools/import_kof_tm.py --source "tmpdownloads/kof-tm-special/KOF TM Special Ver Final"
"""
import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_kofa as ik

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets/kof-tm'
DEFAULT_SOURCE = ROOT / 'tmpdownloads/kof-tm-special' / 'KOF TM Special Ver Final'
DEFAULT_ARCHIVE = ROOT / '.cloud-attachments' / '29c42fe21557b2cf6e9a99cf6c7322e8d29a4e600e7bbfc1a7c164065d691ad4.zip'
GAME_DIR = 'KOF TM Special Ver Final'


def find_root(path):
    path = Path(path)
    for candidate in (path, path / GAME_DIR, path / 'KOF TM Special Ver Final'):
        if (candidate / 'data' / 'system.sff').exists():
            return candidate
    raise SystemExit(f'KOF TM Special Ver Final root not found under {path}')


def decode_pcx(payload):
    """Decode 8-bit indexed PCX; stage backgrounds exceed the importer 1024 cap."""
    if len(payload) < 128 or payload[0] != 10:
        raise ValueError('not a PCX payload')
    hdr = payload[:128]
    xmin, ymin, xmax, ymax = struct.unpack_from('<HHHH', hdr, 4)
    w = xmax - xmin + 1
    h = ymax - ymin + 1
    bpp = hdr[3]
    planes = hdr[65]
    bpl = struct.unpack_from('<H', hdr, 66)[0]
    if bpp != 8 or planes != 1 or w < 1 or h < 1 or w > 4096 or h > 4096:
        raise ValueError(f'unsupported PCX {w}x{h} {bpp}bpp {planes} planes')
    total = bpl * h
    out = bytearray()
    pos = 128
    while pos < len(payload) and len(out) < total:
        v = payload[pos]
        pos += 1
        if (v & 0xC0) == 0xC0:
            count = v & 0x3F
            if pos < len(payload):
                out.extend([payload[pos]] * count)
                pos += 1
        else:
            out.append(v)
    if len(out) < total:
        raise ValueError('truncated PCX')
    if bpl != w:
        rows = bytearray()
        for y in range(h):
            rows.extend(out[y * bpl:y * bpl + w])
        out = rows
    return w, h, bytes(out)


def sff_sprite(sff, key):
    ent = sff.by_key[key]
    if isinstance(sff, ik.SffV2):
        return sff.sprite_rgba(ent)
    src = sff.source_entry(ent)
    w, h, pix = decode_pcx(src['payload'])
    pal = src['pal'] or ent['pal']
    if not pal or len(pal) < 768:
        raise ValueError(f'{key} has no palette')
    pim = Image.frombytes('P', (w, h), pix)
    pim.putpalette(pal[:768])
    rgba = pim.convert('RGBA')
    alpha = Image.frombytes('L', (w, h), pix).point(lambda v: 0 if v == 0 else 255)
    rgba.putalpha(alpha)
    return rgba


def load_sff(path):
    return ik.open_sff(path.read_bytes())


def save_png(im, rel_path):
    path = OUT / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, optimize=True)
    return path


def composite_layers(size, layers, scale=2, origin_center_x=320):
    """Render a 320x240 screenpack background at 640x480 using BG placement."""
    canvas = Image.new('RGBA', size, (2, 2, 8, 255))
    for image, sx, sy, axis_x, axis_y, mode in layers:
        if scale != 1:
            image = image.resize(
                (round(image.width * scale), round(image.height * scale)),
                Image.Resampling.LANCZOS,
            )
        x = round(origin_center_x + (sx - axis_x) * scale)
        y = round((sy - axis_y) * scale)
        canvas.alpha_composite(image, (x, y)) if mode == 'normal' else blend_mode(canvas, image, (x, y), mode)
    return canvas.convert('RGB')


def blend_mode(canvas, image, xy, mode):
    result = canvas.copy()
    base = result.load()
    src = image.load()
    ox, oy = xy
    for y in range(image.height):
        cy = oy + y
        if cy < 0 or cy >= result.height:
            continue
        for x in range(image.width):
            cx = ox + x
            if cx < 0 or cx >= result.width:
                continue
            r, g, b, a = src[x, y]
            if not a:
                continue
            cr, cg, cb, _ = base[cx, cy]
            if mode == 'add':
                weight = a / 255.0
                base[cx, cy] = (
                    min(255, round(cr + r * weight)),
                    min(255, round(cg + g * weight)),
                    min(255, round(cb + b * weight)),
                    255,
                )
            elif mode == 'sub':
                weight = a / 255.0
                base[cx, cy] = (
                    max(0, round(cr - r * weight)),
                    max(0, round(cg - g * weight)),
                    max(0, round(cb - b * weight)),
                    255,
                )
    return result


def export_stage(root):
    sff = load_sff(root / 'stages' / 'VANISH.sff')
    out_dir = 'stage'
    images = []
    layers = []

    def add_image(name, key):
        im = sff_sprite(sff, key)
        save_png(im, f'{out_dir}/{name}')
        images.append(name)
        return im

    # Main stage layers from stages/VANISH.def. relX/relY are the source
    # top-left positions relative to the top-center of a 640x480 screen.
    for name, key, start_x, start_y, delta in [
        ('cloud.png', (3, 0), -610, -423, (1.2, 1.3)),
        ('graveyard.png', (1, 0), -647, -503, (1.7, 1.8)),
        ('ruins.png', (2, 0), -640, -533, (2.0, 2.0)),
        ('foreground.png', (0, 0), -640, -513, (2.0, 2.0)),
    ]:
        add_image(name, key)
        ent = sff.by_key[key]
        layers.append({
            'image': name,
            'relX': start_x - ent['ax'],
            'relY': start_y - ent['ay'],
            'delta': list(delta),
        })

    # Animated particles from the stage SFF: action 8 feathers (group 9),
    # action 10 blooms (group 10) and action 11 motes (group 11).
    feathers = []
    for i in range(10):
        key = (9, i)
        if key in sff.by_key:
            name = f'feather-{i}.png'
            add_image(name, key)
            feathers.append(name)
    embers = []
    for i in range(3):
        key = (10, i)
        if key in sff.by_key:
            name = f'ember-{i}.png'
            add_image(name, key)
            embers.append(name)
    motes = []
    for i in range(3):
        key = (11, i)
        if key in sff.by_key:
            name = f'mote-{i}.png'
            add_image(name, key)
            motes.append(name)

    meta = {
        'name': 'VANISH',
        'source': 'KOF TM Special Ver Final/stages/VANISH.def + VANISH.sff',
        'virtualWidth': 640,
        'virtualHeight': 480,
        'scale': 0.75,
        'offsetY': -8,
        'groundY': 326,
        'cameraCenter': 480,
        'cameraFactor': 0.08,
        'images': images,
        'layers': layers,
        'feathers': feathers,
        'embers': embers,
        'motes': motes,
    }
    (OUT / out_dir / 'vanish.json').write_text(json.dumps(meta, indent=1), encoding='utf-8')
    return len(images)


def export_ui(root):
    sysff = load_sff(root / 'data' / 'system.sff')
    sys = {}

    def sprite(key):
        if key not in sys:
            sys[key] = sff_sprite(sysff, key)
        return sys[key]

    def layer(key, start_x=0, start_y=0, mode='normal'):
        ent = sysff.by_key[key]
        return (sprite(key), start_x, start_y, ent['ax'], ent['ay'], mode)

    title = composite_layers((640, 480), [
        layer((1, 0)),
        layer((1, 1), mode='add'),
        layer((1, 2), mode='add'),
        layer((0, 20)),
        layer((0, 21), mode='sub'),
        layer((0, 22)),
    ])
    save_png(title, 'ui/title.png')

    select = composite_layers((640, 480), [
        layer((97, 0)),
        layer((97, 1), mode='add'),
        layer((97, 2), mode='add'),
        layer((100, 1), mode='add'),
        layer((99, 0), 0, 10, mode='add'),
        layer((100, 0), 0, 10),
        layer((99, 1), 0, 10, mode='add'),
        layer((100, 2), 0, 10),
    ])
    save_png(select, 'ui/select.png')

    fightsff = load_sff(root / 'data' / 'fight.sff')
    save_png(sff_sprite(fightsff, (2, 0)), 'ui/bar-fill-p1.png')
    save_png(sff_sprite(fightsff, (2, 1)), 'ui/bar-fill-p2.png')
    return {'title': 'ui/title.png', 'select': 'ui/select.png',
            'barFillP1': 'ui/bar-fill-p1.png', 'barFillP2': 'ui/bar-fill-p2.png'}


def export_story(root):
    loading_sff = load_sff(root / 'data' / 'Loading.sff')
    save_png(sff_sprite(loading_sff, (1, 0)), 'story/loading.png')

    little_sff = load_sff(root / 'data' / 'Little.sff')
    logo = sff_sprite(little_sff, (2, 1)).copy()
    pixels = logo.load()
    for y in range(logo.height):
        for x in range(logo.width):
            r, g, b, _ = pixels[x, y]
            glow = max(r, g, b)
            pixels[x, y] = (r, g, b, 0 if glow < 5 else min(255, round(glow * 1.6)))
    logo = logo.crop(logo.getbbox())
    save_png(logo, 'story/future-is-now.png')

    ending_sff = load_sff(root / 'data' / 'Original-Ending.sff')
    save_png(sff_sprite(ending_sff, (10, 0)), 'story/ending-cathedral.png')

    history_sff = load_sff(root / 'data' / 'History.sff')
    save_png(sff_sprite(history_sff, (10, 1)), 'story/history-hall.png')

    bad_sff = load_sff(root / 'data' / 'Ending-Bad.sff')
    save_png(sff_sprite(bad_sff, (100, 0)), 'story/ending-bad-city.png')

    credits_sff = load_sff(root / 'data' / 'Credits.sff')
    save_png(sff_sprite(credits_sff, (1, 0)), 'story/credits-skyline.png')

    yukino_sff = load_sff(root / 'data' / 'Yukino-Ending.sff')
    save_png(sff_sprite(yukino_sff, (999, 0)), 'story/yukino-memorial.png')

    return {'loading': 'story/loading.png', 'logo': 'story/future-is-now.png',
            'ending': 'story/ending-cathedral.png', 'historyHall': 'story/history-hall.png',
            'endingBad': 'story/ending-bad-city.png', 'creditsSkyline': 'story/credits-skyline.png',
            'yukinoMemorial': 'story/yukino-memorial.png'}


def archive_rel_names(root, archive):
    """List archive-relative files/dirs, reading the zip when it is available."""
    if archive and archive.exists():
        with zipfile.ZipFile(archive) as zf:
            names = zf.namelist()
        prefix = GAME_DIR + '/'
        files = sorted(n[len(prefix):] for n in names if n.startswith(prefix) and not n.endswith('/'))
        dirs = sorted(n[len(prefix):].rstrip('/') for n in names if n.startswith(prefix) and n.endswith('/'))
        return files, dirs
    files = sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file())
    dirs = sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_dir())
    return files, dirs


def build_inventory(root, exported_files, archive=None):
    """Account for every archive file as used in the game or unusable."""
    archive_files, archive_dirs = archive_rel_names(root, archive)

    def with_prefix(*prefixes, suffix=None):
        return [f for f in exported_files
                if any(f.startswith(p) for p in prefixes) and (suffix is None or f.endswith(suffix))]

    used = {
        'stages/VANISH.def': (with_prefix('stage/'), 'VANISH stage definition: layer order, starts, deltas, ground height and camera bounds converted into stage/vanish.json and drawn by js/stage.js.'),
        'stages/VANISH.sff': (with_prefix('stage/', suffix='.png'), 'VANISH stage layers and feather/ember/mote sprites converted to PNGs and drawn by js/stage.js.'),
        'data/system.def': (['ui/title.png', 'ui/select.png'], 'Title/select composition and action definitions converted into ui/title.png and ui/select.png for the title and select panels.'),
        'data/system.sff': (['ui/title.png', 'ui/select.png'], 'Title and select screen sprites composited into ui/title.png and ui/select.png and used by the title and select panels.'),
        'data/fight.def': (['ui/bar-fill-p1.png', 'ui/bar-fill-p2.png'], 'Fight screen lifebar definitions used to identify lifebar/powerbar sprite groups converted into ui/bar-fill-p1.png and ui/bar-fill-p2.png.'),
        'data/fight.sff': (['ui/bar-fill-p1.png', 'ui/bar-fill-p2.png'], 'Lifebar gradient strips converted into ui/bar-fill-p1.png and ui/bar-fill-p2.png and applied to the HUD health and meter bars.'),
        'data/Loading.def': (['story/loading.png'], 'Loading storyboard definition paired with Loading.sff for the loading panel background.'),
        'data/Loading.sff': (['story/loading.png'], 'Loading artwork exported as story/loading.png and used as the loading panel background.'),
        'data/Little.def': (['story/future-is-now.png'], 'Intro storyboard definition paired with Little.sff for the title logo.'),
        'data/Little.sff': (['story/future-is-now.png'], 'Intro logo frame (2,1) exported as story/future-is-now.png and shown in the title panel.'),
        'data/Original-Ending.def': (['story/ending-cathedral.png'], 'Ending storyboard paired with Original-Ending.sff for the result panel backdrop.'),
        'data/Original-Ending.sff': (['story/ending-cathedral.png'], 'Ending cathedral (10,0) exported as story/ending-cathedral.png and used as the result panel background.'),
        'data/History.def': (['story/history-hall.png'], 'History storyboard paired with History.sff for the pause panel backdrop.'),
        'data/History.sff': (['story/history-hall.png'], 'History hall scene (10,1) exported as story/history-hall.png and used as the pause panel background.'),
        'data/Ending-Bad.def': (['story/ending-bad-city.png'], 'Bad-ending storyboard paired with Ending-Bad.sff for the load-error panel backdrop.'),
        'data/Ending-Bad.sff': (['story/ending-bad-city.png'], 'Bad-ending city skyline (100,0) exported as story/ending-bad-city.png and used as the error panel background.'),
        'data/Credits.def': (['story/credits-skyline.png'], 'Credits storyboard paired with Credits.sff for the footer credit backdrop.'),
        'data/Credits.sff': (['story/credits-skyline.png'], 'Credits blue skyline (1,0) exported as story/credits-skyline.png and used as the footer credit background.'),
        'data/Yukino-Ending.def': (['story/yukino-memorial.png'], 'Yukino ending storyboard paired with Yukino-Ending.sff for the tournament bracket backdrop.'),
        'data/Yukino-Ending.sff': (['story/yukino-memorial.png'], 'KOF Memorial Level 2 frame (999,0) exported as story/yukino-memorial.png and used as the tournament bracket background.'),
    }

    select = (root / 'data' / 'select.def').read_text(errors='replace').splitlines()
    inside = False
    empty_slots = random_slots = 0
    for line in select:
        stripped = line.strip()
        if stripped.startswith('['):
            inside = stripped.lower() == '[characters]'
            continue
        if inside and stripped and not stripped.startswith(';'):
            if stripped == 'empty':
                empty_slots += 1
            elif stripped == 'randomselect':
                random_slots += 1
    log_path = root / 'mugen.log'
    log_errors = re.findall(r'Error reading character file: .+', log_path.read_text(errors='replace')) if log_path.exists() else []
    chars_dir = root / 'chars'
    chars_files = [p for p in chars_dir.rglob('*') if p.is_file()] if chars_dir.exists() else []

    files = {}
    for rel in archive_files:
        if rel in used:
            assets, reason = used[rel]
            missing = [a for a in assets if a not in exported_files]
            if not assets or missing:
                raise ValueError(f'used archive file {rel} has missing exported assets: {missing}')
            files[rel] = {'status': 'used', 'category': 'used-source', 'gameAssets': assets, 'reason': reason}
            continue
        lower = rel.lower()
        suffix = Path(rel).suffix.lower()
        if rel == 'Thumbs.db' or lower.endswith('/thumbs.db'):
            row = ('windows-cache', 'Windows Explorer thumbnail cache; not game content.')
        elif lower in ('mugen.log', 'stdout.txt', 'stderr.txt'):
            row = ('mugen-log', f'M.U.G.E.N runtime log/output (mugen.log has {len(log_errors)} failed character-load lines, including missing chars/empty/empty.def); not a runtime asset.')
        elif lower == 'leer porfavor..txt':
            row = ('author-readme', "Author's release note; acknowledgement text only and not a runtime asset. The screenpack is credited in the game footer.")
        elif suffix == '.exe':
            row = ('windows-binary', 'Windows M.U.G.E.N 1.1 executable or its 4 GB memory patch; browsers cannot execute Windows PE binaries.')
        elif suffix in ('.dll', '.manifest') and lower.startswith(('elecbyte.mugen.libs/', 'microsoft.vc90.crt/', 'plugins/')):
            row = ('windows-runtime', 'Windows native DLL/manifest shipped for the M.U.G.E.N executable; cannot load in a browser.')
        elif lower == 'elecbyte.mugen.libs/readme-sdl.txt':
            row = ('windows-runtime', 'SDL license/readme shipped with the bundled Windows M.U.G.E.N runtime DLLs; documentation only and not used by the browser build.')
        elif rel.startswith('docs/'):
            row = ('mugen-documentation', 'M.U.G.E.N reference manual, tutorial or license text; documentation only and not executable game content.')
        elif rel.startswith('old_tools/'):
            row = ('legacy-tool', 'Legacy Windows M.U.G.E.N editing tool, config or duplicate font; not usable by the browser build.')
        elif rel.startswith('font/'):
            row = ('mugen-bitmap-font', 'M.U.G.E.N bitmap font definition/glyphs (.fnt/.sff); the browser build uses CSS and the bundled Anton webfont and has no .fnt glyph loader.')
        elif lower.startswith('sound/') or suffix in ('.ogg', '.mp3'):
            row = ('audio-track', 'Screenpack/storyboard music or sound track; the browser build has no audio subsystem, so playing it requires new engine and UI work outside this pose/move mission.')
        elif suffix == '.snd':
            row = ('mugen-sound-bank', 'M.U.G.E.N .snd sound bank; M.U.G.E.N container format and unused because the browser build has no audio subsystem.')
        elif rel in ('data/common1.cns', 'data/fightfx.air'):
            row = ('mugen-runtime-data', 'M.U.G.E.N engine CNS/AIR data; the browser match engine has its own data model and cannot load this format.')
        elif rel == 'data/fightfx.sff':
            row = ('mugen-hit-effects', 'M.U.G.E.N hit-effect atlas (722 sprites) coupled to fightfx.air actions and HitDef spark numbers; js/game.js draws its own sparks, so using it requires engine rendering changes not needed for pose/move correctness.')
        elif rel.startswith('data/big/'):
            row = ('stock-alternate-motif', 'M.U.G.E.N alternate 60-slot select-screen config/readme; not referenced by the active motif data/system.def and reuses the main system.sff art.')
        elif rel.startswith('data/kfm/'):
            row = ('stock-kfm-motif', 'Stock KFM default motif bundled with M.U.G.E.N; not referenced by the active motif data/system.def and contains no KOF TM screenpack art.')
        elif rel.startswith('data/mugen1/'):
            row = ('stock-mugen1-motif', 'Stock M.U.G.E.N 1.1 default motif; not referenced by the active motif data/system.def and duplicates HUD/select functions already supplied by this game.')
        elif suffix in ('.lua', '.frag', '.vert') or rel == 'data/mugen.cfg':
            row = ('mugen-runtime-config', 'M.U.G.E.N Lua/shader/config runtime file; the browser build does not run M.U.G.E.N scripts, shaders or mugen.cfg.')
        elif rel == 'data/select.def':
            row = ('empty-roster-config', f'M.U.G.E.N select definition with {empty_slots} empty slots and {random_slots} randomselect slot, no fighters, and only stage VANISH.def; runtime format not used by the browser roster.')
        elif rel == 'data/nnmnmngggg.png':
            row = ('unreferenced-duplicate', "Unreferenced 320x240 'SELECT PLAYER' bitmap (no archive definition points to it); the same text is already in ui/select.png from system.sff action 100,2.")
        else:
            raise ValueError(f'unclassified archive file: {rel}')
        files[rel] = {'status': 'unusable', 'category': row[0], 'reason': row[1]}

    categories = {}
    for row in files.values():
        categories[row['category']] = categories.get(row['category'], 0) + 1
    archive_info = {
        'name': archive.name if archive and archive.exists() else 'KOF TM Special Ver Final',
        'sha256': hashlib.sha256(archive.read_bytes()).hexdigest() if archive and archive.exists() else None,
        'totalEntries': len(archive_files) + len(archive_dirs),
        'files': len(archive_files),
        'directories': len(archive_dirs),
        'emptyDirectories': [d.rstrip('/') for d in archive_dirs if d.rstrip('/') == 'chars'],
        'characters': {
            'charsDirectoryEmpty': not chars_files,
            'characterFiles': len(chars_files),
            'selectEmptySlots': empty_slots,
            'selectRandomSlots': random_slots,
            'mugenLogCharacterErrors': len(log_errors),
            'note': 'No playable character definitions, sprites or sounds exist in the archive; chars/ is empty and select.def lists only empty placeholders and one randomselect slot.',
        },
    }
    inventory = {
        'archive': archive_info,
        'summary': {
            'totalFiles': len(files),
            'used': sum(1 for r in files.values() if r['status'] == 'used'),
            'unusable': sum(1 for r in files.values() if r['status'] == 'unusable'),
            'byCategory': dict(sorted(categories.items())),
        },
        'files': dict(sorted(files.items())),
    }
    (OUT / 'archive-inventory.json').write_text(json.dumps(inventory, indent=1), encoding='utf-8')
    return inventory


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', type=Path, default=DEFAULT_SOURCE,
                    help='extracted KOF TM Special Ver Final folder (or a zip containing it)')
    ap.add_argument('--archive', type=Path, default=DEFAULT_ARCHIVE,
                    help='original screenpack zip used for the archive inventory')
    args = ap.parse_args()
    archive = args.archive if args.archive.exists() else None
    source = args.source
    if source.suffix.lower() == '.zip':
        # Optional convenience: a zip with the same folder layout as the attachment.
        archive = source
        temp = ROOT / 'tmpdownloads' / 'kof-tm-special'
        with zipfile.ZipFile(source) as zf:
            zf.extractall(temp)
        source = temp / GAME_DIR
    root = find_root(source)
    OUT.mkdir(parents=True, exist_ok=True)
    stage_images = export_stage(root)
    ui = export_ui(root)
    story = export_story(root)
    exported = sorted(str(p.relative_to(OUT)) for p in OUT.rglob('*')
                      if p.is_file() and p.name not in ('manifest.json', 'archive-inventory.json'))
    manifest = {
        'note': 'Extracted from the KOF TM Special Ver Final screenpack archive. The archive has no playable characters.',
        'source': 'KOF TM Special Ver Final (KOF TM Special Version Screenpack, M.U.G.E.N 1.1)',
        'stage': {'manifest': 'stage/vanish.json', 'images': stage_images},
        'ui': ui,
        'story': story,
        'files': exported,
    }
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    inventory = build_inventory(root, exported, archive)
    total = sum((OUT / f).stat().st_size for f in exported)
    print(f'exported {len(exported)} files ({total / 1024:.1f} KiB) to {OUT.relative_to(ROOT)}')
    print(f'stage: {stage_images} images; ui: {sorted(ui)}; story: {sorted(story)}')
    print(f'archive inventory: {inventory["summary"]["used"]} used, {inventory["summary"]["unusable"]} unusable of {inventory["summary"]["totalFiles"]} files')


if __name__ == '__main__':
    main()
