#!/usr/bin/env python3
"""Import the Google Drive "Main assets" pack into assets/dbz.

Source files were downloaded from the shared Drive folder:
  Main assets (1mIf7UCAS4lDRjJIf7X8dcM1-KvWxhuy6)
    Soundtrack.rar
    Character Voices English.zip
    Barren Field.gif, Desert.gif, Destroyed City.gif, Field.gif,
      Snowfield.gif, Supreme Kais Planet.gif
    kof2002_portraits.png
    mvc_character_select_portraits.png
    mshvsf_select_portraits.png
    mshvsf_versus_portraits.png

The importer extracts the archives (when needed), copies the files into
assets/dbz with URL-safe names, classifies the voice lines, and writes
assets/dbz/manifest.json plus assets/dbz/CREDITS.md.

Run:
  python3 tools/import_drive_assets.py --source tmpdownloads/main-assets
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets' / 'dbz'
DEFAULT_SOURCE = ROOT / 'tmpdownloads' / 'main-assets'
UNRAR = ROOT / 'tools' / 'bin' / 'unrar'
MUSIC_DIR_NAME = 'DBZ SUPERSONIC WARRIORS 2 OST'
DRIVE_FOLDER = 'Google Drive / Main assets (1mIf7UCAS4lDRjJIf7X8dcM1-KvWxhuy6)'


def fail(message):
    raise SystemExit(message)


def ensure_extracted(source):
    """Extract the RAR/ZIP and copy portraits into source/extracted."""
    base = source / 'extracted'
    music = base / 'music' / MUSIC_DIR_NAME
    voices = base / 'voices'
    portraits = base / 'portraits'
    if not music.exists():
        if not UNRAR.exists():
            fail(f'missing unrar helper: {UNRAR}')
        music.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [str(UNRAR), 'x', '-y', '-o+', str(source / 'Soundtrack.rar'), str(music.parent) + '/'],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    if not voices.exists():
        with zipfile.ZipFile(source / 'Character Voices English.zip') as archive:
            archive.extractall(voices)
    portraits.mkdir(parents=True, exist_ok=True)
    for name in [
        'kof2002_portraits.png',
        'mvc_character_select_portraits.png',
        'mshvsf_select_portraits.png',
        'mshvsf_versus_portraits.png',
    ]:
        target = portraits / name
        if not target.exists():
            shutil.copyfile(source / name, target)
    return base


def copy_file(src, rel_dest, records=None):
    dest = OUT / rel_dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    if records is not None:
        records.append({'path': f'assets/dbz/{rel_dest}', 'bytes': dest.stat().st_size})
    return dest


def safe_slug(text):
    text = text.lower().replace("'", '')
    text = re.sub(r'[^a-z0-9]+', '-', text).strip('-')
    return text or 'file'


def hex_codes(start, end):
    return [f'{n:04X}' for n in range(start, end + 1)]


def build_tracks(source, base):
    """Copy the OST as a title/versus/battle/extra playlist."""
    music_dir = base / 'music' / MUSIC_DIR_NAME
    spec = [
        ('Title Theme 0230.mp3', 'title-theme', 'Title Theme', 'title', 'title-theme.mp3'),
        ('Versus-0242.mp3', 'versus', 'Versus', 'versus', 'versus.mp3'),
    ]
    for i, code in enumerate(hex_codes(0x231, 0x241), 1):
        spec.append((
            f'{code}.mp3', f'battle-{i:02d}', f'Battle {i:02d} ({code})', 'battle',
            f'battle-{i:02d}-{code.lower()}.mp3',
        ))
    extras = hex_codes(0x000, 0x00C) + ['0243']
    for i, code in enumerate(extras, 1):
        spec.append((
            f'{code}.mp3', f'extra-{i:02d}', f'Extra {i:02d} ({code})', 'extra',
            f'extra-{i:02d}-{code.lower()}.mp3',
        ))

    source_files = {p.name for p in music_dir.glob('*.mp3')}
    expected = {entry[0] for entry in spec}
    if source_files != expected:
        fail(f'music mismatch: missing={sorted(expected - source_files)} extra={sorted(source_files - expected)}')

    tracks = []
    for index, (src_name, track_id, title, role, dest_name) in enumerate(spec):
        copy_file(music_dir / src_name, f'music/{dest_name}')
        tracks.append({
            'index': index,
            'id': track_id,
            'title': title,
            'role': role,
            'file': f'assets/dbz/music/{dest_name}',
            'sourceFile': src_name,
        })
    return tracks


def build_maps(source, base):
    spec = [
        ('Barren Field.gif', 'barren-field', 'Barren Field', 'barren-field.gif'),
        ('Desert.gif', 'desert', 'Desert', 'desert.gif'),
        ('Destroyed City.gif', 'destroyed-city', 'Destroyed City', 'destroyed-city.gif'),
        ('Field.gif', 'field', 'Field', 'field.gif'),
        ('Snowfield.gif', 'snowfield', 'Snowfield', 'snowfield.gif'),
        ('Supreme Kais Planet.gif', 'supreme-kais-planet', 'Supreme Kai Planet', 'supreme-kais-planet.gif'),
    ]
    maps = []
    for src_name, key, name, dest_name in spec:
        src = source / src_name
        if not src.exists():
            src = base / 'maps' / src_name
        if not src.exists():
            fail(f'missing map: {src_name}')
        dest = copy_file(src, f'maps/{dest_name}')
        with Image.open(dest) as im:
            width, height = im.size
        maps.append({
            'key': key,
            'name': name,
            'file': f'assets/dbz/maps/{dest_name}',
            'sourceFile': src_name,
            'width': width,
            'height': height,
        })
    return maps


def build_portraits(base):
    spec = [
        (
            'kof2002', 'kof2002_portraits.png', 'KOF 2002 portraits',
            'SNK. Ripped by AyanamiRei0.', 'kof2002_portraits.png',
        ),
        (
            'mvc-select', 'mvc_character_select_portraits.png',
            'Marvel vs. Capcom character select portraits',
            'Marvel / Capcom. Ripped by Acfusion.', 'mvc_character_select_portraits.png',
        ),
        (
            'mshvsf-select', 'mshvsf_select_portraits.png',
            'Marvel Super Heroes vs. Street Fighter select portraits',
            'Capcom / Marvel. Ripped by Omega.', 'mshvsf_select_portraits.png',
        ),
        (
            'mshvsf-versus', 'mshvsf_versus_portraits.png',
            'Marvel Super Heroes vs. Street Fighter versus portraits',
            'Capcom / Marvel. Ripped by Magma MK-II.', 'mshvsf_versus_portraits.png',
        ),
    ]
    portraits = []
    for key, src_name, name, credit, dest_name in spec:
        src = base / 'portraits' / src_name
        if not src.exists():
            src = ROOT.parent / src_name
        if not src.exists():
            fail(f'missing portrait sheet: {src_name}')
        dest = copy_file(src, f'portraits/{dest_name}')
        with Image.open(dest) as im:
            width, height = im.size
        portraits.append({
            'key': key,
            'name': name,
            'credit': credit,
            'file': f'assets/dbz/portraits/{dest_name}',
            'sourceFile': src_name,
            'width': width,
            'height': height,
        })
    return portraits


PACK_NAMES = {
    'Android 18': ('android-18', 'Android 18'),
    'Buu': ('buu', 'Buu'),
    'Captain Ginyu and Force': ('captain-ginyu-and-force', 'Captain Ginyu and Force'),
    'Cell': ('cell', 'Cell'),
    'Dr. Gero': ('dr-gero', 'Dr. Gero'),
    'Frieza': ('frieza', 'Frieza'),
    'Goku': ('goku', 'Goku'),
    'Gotenks': ('gotenks', 'Gotenks'),
    'Krillin': ('krillin', 'Krillin'),
    'Mystic Gohan': ('mystic-gohan', 'Mystic Gohan'),
    'Piccolo': ('piccolo', 'Piccolo'),
    'Trunks': ('trunks', 'Trunks'),
    'Vegeta': ('vegeta', 'Vegeta'),
    'Young Gohan': ('young-gohan', 'Young Gohan'),
}

QUOTE_STEMS = {
    'did it!', 'result of my training!', 'majin - ha ha!', 'majin-laughter1',
    'no way!', 'majin - you!', "majin-i'm mad!", 'are you ready',
    'get away from me!', 'fools!', 'now!', 'change!',
}


def classify_voice(stem):
    low = stem.lower()
    if low.startswith('hit') or low.startswith('majin-hit'):
        return 'hit'
    if low.startswith('hurt') or low.startswith('majin-hurt'):
        return 'hurt'
    if 'defeat' in low:
        return 'defeat'
    if 'gathering energy' in low or 'gethering energy' in low:
        return 'charge'
    if low in QUOTE_STEMS:
        return 'quote'
    return 'attack'


def build_voices(base):
    voices_dir = base / 'voices'
    if not voices_dir.exists():
        fail(f'missing extracted voices: {voices_dir}')
    packs = {}
    total = 0
    for folder in sorted(p for p in voices_dir.iterdir() if p.is_dir()):
        if folder.name not in PACK_NAMES:
            fail(f'unknown voice folder: {folder.name}')
        pack_id, pack_name = PACK_NAMES[folder.name]
        files = {'hit': [], 'hurt': [], 'defeat': [], 'charge': [], 'attack': [], 'quote': []}
        used_names = set()
        for src in sorted(folder.glob('*.wav')):
            dest_name = safe_slug(src.stem) + '.wav'
            if dest_name in used_names:
                fail(f'duplicate voice file name: {folder.name}/{dest_name}')
            used_names.add(dest_name)
            copy_file(src, f'voices/{pack_id}/{dest_name}')
            files[classify_voice(src.stem)].append(dest_name)
            total += 1
        packs[pack_id] = {
            'id': pack_id,
            'name': pack_name,
            'dir': f'assets/dbz/voices/{pack_id}',
            'files': files,
        }
    if set(packs) != {v[0] for v in PACK_NAMES.values()}:
        fail('voice pack set mismatch')
    return packs, total


def build_fighter_voices():
    mapping = {
        'kofa-goku': 'goku',
        'mugen-dbz-android-18': 'android-18',
        'mugen-dbz-burter': 'captain-ginyu-and-force',
        'mugen-dbz-cell-perfect': 'cell',
        'mugen-dbz-dr-gero': 'dr-gero',
        'mugen-dbz-frieza': 'frieza',
        'mugen-dbz-ginyu': 'captain-ginyu-and-force',
        'mugen-dbz-gogeta': 'goku',
        'mugen-dbz-gohan': 'mystic-gohan',
        'mugen-dbz-goku': 'goku',
        'mugen-dbz-goku-ss': 'goku',
        'mugen-dbz-krillin': 'krillin',
        'mugen-dbz-piccolo': 'piccolo',
        'mugen-dbz-super-buu': 'buu',
        'mugen-dbz-trunks': 'trunks',
        'mugen-dbz-vegeta': 'vegeta',
        'mugen-svc-balance-ssj4vegeta': 'vegeta',
    }
    roster_ids = set()
    for rel in ['js/mugen-roster.js', 'js/kofa-roster.js']:
        text = (ROOT / rel).read_text(encoding='utf-8')
        data = json.loads(text[text.index('['):text.rindex(']') + 1])
        roster_ids.update(row['id'] for row in data)
    unknown = sorted(set(mapping) - roster_ids)
    if unknown:
        fail(f'voice mapping points at missing roster ids: {unknown}')
    return dict(sorted(mapping.items()))


def write_credits(path, tracks, maps_count, portraits, voice_count, unused_voice_packs=()):
    lines = [
        '# DBZ Drive assets',
        '',
        f'Source: {DRIVE_FOLDER}.',
        '',
        '## Soundtrack',
        '',
        f'{len(tracks)} MP3 tracks from *DBZ Supersonic Warriors 2 OST* (Soundtrack.rar).',
        'Titles use the original file numbers. The title theme, versus theme, battle',
        'themes, and extra tracks are ordered for the game playlist.',
        '',
        '## Voice lines',
        '',
        f'{voice_count} English WAV lines across {len(PACK_NAMES)} character packs',
        'from Character Voices English.zip. The archive credit file says:',
        '"All these .WAV files were ripped by LDEJRuff. Give credit if used."',
    ]
    if unused_voice_packs:
        lines += [
            '',
            f'Included packs without a roster match in this build: {", ".join(unused_voice_packs)}.',
            'These files stay in assets/dbz/voices for future roster mappings.',
        ]
    lines += [
        '',
        '## Maps',
        '',
        f'{maps_count} animated GIF maps from the Main assets folder: Barren Field,',
        'Desert, Destroyed City, Field, Snowfield and Supreme Kais Planet.',
        '',
        '## Portraits',
        '',
    ]
    for p in portraits:
        lines.append(f'- **{p["name"]}** ({p["width"]}x{p["height"]}): {p["credit"]}')
    lines += [
        '',
        'The source archives stay in the Drive folder; only the used assets are',
        'copied to `assets/dbz/`.',
        '',
    ]
    path.write_text('\n'.join(lines), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', default=str(DEFAULT_SOURCE))
    args = parser.parse_args()
    source = Path(args.source)
    if not source.exists():
        fail(f'source folder not found: {source}')
    base = ensure_extracted(source)

    # Rebuild assets/dbz so stale files cannot remain.
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    tracks = build_tracks(source, base)
    maps = build_maps(source, base)
    portraits = build_portraits(base)
    voice_packs, voice_count = build_voices(base)
    fighter_voices = build_fighter_voices()
    unmapped_voice_packs = sorted(set(voice_packs) - set(fighter_voices.values()))

    manifest = {
        'source': DRIVE_FOLDER,
        'generatedBy': 'tools/import_drive_assets.py',
        'music': {
            'titleTrack': next(t['index'] for t in tracks if t['role'] == 'title'),
            'versusTrack': next(t['index'] for t in tracks if t['role'] == 'versus'),
            'battleTracks': [t['index'] for t in tracks if t['role'] == 'battle'],
            'tracks': tracks,
        },
        'maps': maps,
        'portraits': portraits,
        'voicePacks': voice_packs,
        'fighterVoices': fighter_voices,
        'unmappedVoicePacks': unmapped_voice_packs,
        'counts': {
            'tracks': len(tracks),
            'maps': len(maps),
            'portraits': len(portraits),
            'voicePacks': len(voice_packs),
            'voiceFiles': voice_count,
            'fightersWithVoices': len(fighter_voices),
        },
    }
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    unused_pack_names = [voice_packs[pid]['name'] for pid in unmapped_voice_packs]
    write_credits(OUT / 'CREDITS.md', tracks, len(maps), portraits, voice_count, unused_pack_names)

    print(json.dumps({
        'out': str(OUT.relative_to(ROOT)),
        **manifest['counts'],
        'titleTrack': manifest['music']['titleTrack'],
        'versusTrack': manifest['music']['versusTrack'],
        'battleTracks': len(manifest['music']['battleTracks']),
    }, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        sys.exit(f'import_drive_assets failed: {exc}')
