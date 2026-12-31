#!/usr/bin/env python3
"""Install the Sheet Fighter browser-version content into a rugen-engine folder.

rugen-engine (https://github.com/rugen-dev/rugen-engine) is a native
M.U.G.E.N-compatible fighting engine in Rust. This tool completes an
unpacked rugen release folder (the release archive with `rugen`, `data/`,
`motif/`, `chars/`, `stages/`) with the same content the browser version
shows:

  * stages/  the seven stages (rugen/stages/<slug>/): the browser's VANISH
             graveyard plus the six Drive "Main assets" maps, each with a
             soundtrack track, built by tools/rugen_stages.py
  * chars/   the roster's M.U.G.E.N packs:
             - KOFA: zips from tools/kofa_drive.json (cached under
               tmpdownloads/kofa/zips; missing zips are downloaded from Drive
               unless --no-download-kofa is given)
             - M.U.G.E.N: pack folders from tmpdownloads/newchars/extracted
               (or --mugen-packs), zipped with tools/import_mugen.py's
               pack_zip. State lines (`stN = file`) that point at files
               absent from the source pack are commented out, so rugen loads
               the pack instead of refusing it (M.U.G.E.N ignored those
               missing optional files).
             - every pack gets `rugen_art.png` from the browser version's
               portrait (assets/<collection>/portraits/<id>.png); rugen shows
               it in the roster and on the title/select/vs/result screens.
  * themes/sheet-fighter/  the browser's title and select art, the Sheet
             Fighter wordmark and the Drive title/versus music on rugen's ink
             base (rugen/themes/, built by tools/rugen_theme.py)
  * sound/   title-theme.mp3 and versus.mp3 from the Drive soundtrack
  * rugen.toml  `[video] theme = "sheet-fighter"` so the theme is active

rugen converts every new pack to its compact `.rgc`/`.rgs` format on launch
(or headlessly with `rugen verify` / `rugen convert`).

Examples:
  python3 tools/rugen_game.py install --rugen-dir ~/rugen --chars sample
  python3 tools/rugen_game.py install --rugen-dir ~/rugen --chars all
  python3 tools/rugen_game.py verify  --root ~/rugen --ids kofa-aaash,mugen-cvs-ken-ex
"""
import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_kofa as ik  # noqa: E402
import import_mugen as im  # noqa: E402

STAGES_DIR = ROOT / 'rugen' / 'stages'
THEMES_DIR = ROOT / 'rugen' / 'themes'
THEME_ID = 'sheet-fighter'
ART_DIRS = {'kofa': ROOT / 'assets' / 'kofa' / 'portraits', 'mugen': ROOT / 'assets' / 'mugen' / 'portraits'}
MUSIC_FILES = ('title-theme.mp3', 'versus.mp3')
MUSIC_DIR = ROOT / 'assets' / 'dbz' / 'music'
DEFAULT_K_ZIPS = ROOT / 'tmpdownloads' / 'kofa' / 'zips'
DEFAULT_M_PACKS = ROOT / 'tmpdownloads' / 'newchars' / 'extracted'
LOCAL_KOFA = ROOT / 'tools' / 'kofa_local'
DEFAULT_RUGEN = ROOT / 'tmpdownloads' / 'rugen' / 'bin' / 'rugen-0.8.0-linux-x86_64' / 'rugen'

# A spread of the roster for a quick install + engine check: both collections,
# ordinary packs, "State SP" packs, scaled high-res packs and packs with no
# extracted moves.
SAMPLE_IDS = [
    'kofa-aaash', 'kofa-alou', 'kofa-goku', 'kofa-kim', 'kofa-akari',
    'kofa-akira-ogake', 'kofa-daimon', 'kofa-geese-kai',
    'mugen-cvs-ken-ex', 'mugen-motw-kain-2', 'mugen-ggx-sol-ex', 'mugen-kof-kyo',
    'mugen-svc-andy', 'mugen-svc-akiha-tohno', 'mugen-ff7-aeris', 'mugen-kof-igniz',
]


def roster(collection):
    path = ROOT / 'assets' / collection / 'index.json'
    return json.loads(path.read_text(encoding='utf-8'))['characters']


def all_entries():
    return {e['id']: ('kofa', e) for e in roster('kofa')} | {e['id']: ('mugen', e) for e in roster('mugen')}


_KV_LINE = re.compile(r'^\s*([A-Za-z][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$')


def _sanitize_def(raw, exists):
    """Drop [Files] lines that point at files absent from the pack.

    The source archives often omit optional extra state files (AI.txt,
    config.txt, ...) that M.U.G.E.N tolerated. rugen refuses to load a pack
    when a `stN` file is missing, so drop those references (never `stcommon`,
    which lives in the engine's data/ folder). A missing `cns` constants file
    is dropped only when a usable `st` file remains. Returns new bytes or None.
    """
    lines = raw.decode('latin1').splitlines(keepends=True)
    section = ''
    found = []  # (index, key, value, present)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            section = stripped[1:-1].strip().lower()
            continue
        if section != 'files':
            continue
        m = _KV_LINE.match(line.split(';', 1)[0])
        if m:
            key, value = m.group(1).lower(), m.group(2).strip().strip('"').strip()
            found.append((i, key, value, bool(value) and exists(value)))
    has_st = any(k == 'st' and v and ok for _, k, v, ok in found)
    drop = set()
    for i, key, value, ok in found:
        if not value or ok:
            continue
        if key.startswith('st') and not key.startswith('stcommon'):
            drop.add(i)
        elif key == 'cns' and has_st:
            drop.add(i)
    if not drop:
        return None
    out = []
    for i, line in enumerate(lines):
        if i in drop:
            stripped = line.strip()
            eol = '\r\n' if line.endswith('\r\n') else ('\n' if line.endswith('\n') else '')
            out.append(f'; [rugen_game skipped missing file] {stripped}{eol}')
        else:
            out.append(line)
    return ''.join(out).encode('latin1')


def sanitize_char_zip(data):
    """Rewrite the pack's .def files in memory, skipping missing `stN` files."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return data
    names = {n.replace('\\', '/').strip('/').lower() for n in zf.namelist()}

    def exists(value):
        v = value.replace('\\', '/').strip('/')
        if '..' in v.split('/'):
            return False
        return v.lower() in names

    buf = io.BytesIO()
    changed = False
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zo:
        for info in zf.infolist():
            raw = zf.read(info)
            if info.filename.lower().endswith('.def'):
                fixed = _sanitize_def(raw, exists)
                if fixed is not None:
                    raw = fixed
                    changed = True
            zo.writestr(info, raw)
    return buf.getvalue() if changed else data


def inject_art(zip_path, art_path):
    """Add `rugen_art.png` (the browser portrait) to a pack zip when missing.

    Returns 'art' (added), 'has-art' (already there) or 'no-art'.
    """
    if not art_path.is_file():
        return 'no-art'
    try:
        with zipfile.ZipFile(zip_path) as zf:
            if any(n.replace('\\', '/').strip('/').lower() == 'rugen_art.png' for n in zf.namelist()):
                return 'has-art'
    except zipfile.BadZipFile:
        return 'no-art'
    # Append-only update: the existing entries are not decompressed or
    # recompressed, so this costs milliseconds even for a 100 MB pack.
    with zipfile.ZipFile(zip_path, 'a', zipfile.ZIP_DEFLATED) as zf:
        zf.write(art_path, 'rugen_art.png')
    return 'art'


def _kofa_zip_dir(entry, zips_dir):
    name = Path(entry.get('source_file') or f"{entry['id']}.zip").name
    src = zips_dir / name
    if not src.exists() and (LOCAL_KOFA / name).exists():
        src = LOCAL_KOFA / name
    return src


def install_kofa(entry, chars_dir, zips_dir, force, download):
    src = _kofa_zip_dir(entry, zips_dir)
    if not src.exists() and download:
        try:
            zips_dir.mkdir(parents=True, exist_ok=True)
            data = ik.drive_download(entry['drive_id'], filename=src.name)
            src.write_bytes(data)
        except Exception:
            return 'download-failed'
    if not src.exists():
        return 'missing'
    dest = chars_dir / f"{entry['id']}.zip"
    if dest.exists():
        if not force:
            return 'exists'
        dest.unlink()
    # Copy, never hardlink: the browser portrait is appended to the copy and
    # the cached download must stay unchanged.
    shutil.copyfile(src, dest)
    return 'copied'


def install_mugen(entry, chars_dir, packs_dir, force, fix=True):
    dest = chars_dir / f"{entry['id']}.zip"
    if dest.exists() and not force:
        return 'exists'
    try:
        folder = im.find_pack_folder(packs_dir, entry['folder'], entry.get('archive'))
        data, _ = im.pack_zip(folder)
    except Exception:
        return 'missing'
    if fix:
        data = sanitize_char_zip(data)
    if dest.exists():
        dest.unlink()
    dest.write_bytes(data)
    return 'copied'


def install_stages(rugen_dir, force):
    stages = sorted(p for p in STAGES_DIR.iterdir() if p.is_dir()) if STAGES_DIR.exists() else []
    done = 0
    for stage in stages:
        dest = rugen_dir / 'stages' / stage.name
        if dest.exists() and not force:
            continue
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(stage, dest)
        done += 1
    return len(stages), done


def install_themes(rugen_dir, force):
    themes = sorted(p for p in THEMES_DIR.iterdir() if p.is_dir()) if THEMES_DIR.exists() else []
    done = 0
    for theme in themes:
        dest = rugen_dir / 'themes' / theme.name
        if dest.exists() and not force:
            continue
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(theme, dest)
        done += 1
    return len(themes), done


def install_music(rugen_dir, force):
    sound = rugen_dir / 'sound'
    available = [name for name in MUSIC_FILES if (MUSIC_DIR / name).is_file()]
    done = 0
    for name in available:
        dest = sound / name
        if dest.exists() and not force:
            continue
        sound.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MUSIC_DIR / name, dest)
        done += 1
    return len(available), done


_VIDEO_HEAD = re.compile(r'^\s*\[\s*video\s*\]\s*(?:#.*)?$')
_THEME_LINE = re.compile(r'^\s*theme\s*=\s*(?:"([^"]*)"|\'([^\']*)\')\s*(?:#.*)?$')


def set_theme(rugen_dir, name=THEME_ID, force=False):
    """Make `[video] theme = "<name>"` in rugen.toml (create it when missing).

    A rugen.toml that already picks a theme other than the default "ink" is
    kept unless `force` is given. Returns 'written', 'unchanged' or
    'kept:<current>'.
    """
    path = rugen_dir / 'rugen.toml'
    was_missing = not path.exists()
    lines = path.read_text(encoding='utf-8').splitlines() if not was_missing else []
    start = next((i for i, l in enumerate(lines) if _VIDEO_HEAD.match(l)), None)
    current = None
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith('[')), len(lines))
        for i in range(start + 1, end):
            m = _THEME_LINE.match(lines[i])
            if m:
                current = m.group(1) if m.group(1) is not None else m.group(2)
                break
    if not was_missing and not force and current not in (None, '', 'ink', name):
        return f'kept:{current}'
    changed = False
    if start is None:
        if lines and lines[-1].strip():
            lines.append('')
        lines += ['[video]', f'theme = "{name}"']
        changed = True
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith('[')), len(lines))
        for i in range(start + 1, end):
            if _THEME_LINE.match(lines[i]):
                if current != name:
                    lines[i] = f'theme = "{name}"'
                    changed = True
                break
        else:
            lines.insert(start + 1, f'theme = "{name}"')
            changed = True
    if changed or was_missing:
        path.write_text('\n'.join(lines).rstrip('\n') + '\n', encoding='utf-8')
        return 'written'
    return 'unchanged'


def cmd_install(args):
    rugen_dir = Path(args.rugen_dir).expanduser().resolve()
    if not (rugen_dir / 'data').is_dir():
        print(f'error: {rugen_dir} is not an unpacked rugen release folder (no data/ folder);')
        print('       pass the folder that holds the rugen binary, data/ and motif/')
        return 1
    (rugen_dir / 'chars').mkdir(parents=True, exist_ok=True)
    stages_total, stages_done = install_stages(rugen_dir, args.force)
    print(f'stages: {stages_total} source folders, {stages_done} installed')
    themes_total, themes_done = install_themes(rugen_dir, args.force)
    if themes_total:
        print(f'themes: {themes_total} source folders, {themes_done} installed')
    music_total, music_done = install_music(rugen_dir, args.force)
    print(f'music: {music_done}/{music_total} files installed in sound/')
    if not args.keep_theme:
        state = set_theme(rugen_dir, force=args.force)
        if state.startswith('kept:'):
            print(f'rugen.toml: kept theme "{state[5:]}" (pass --force to switch to "{THEME_ID}")')
        else:
            print(f'rugen.toml: theme = "{THEME_ID}" ({state})')
    if args.chars == 'none':
        return 0
    entries = all_entries()
    if args.ids:
        ids = [i.strip() for i in args.ids.split(',') if i.strip()]
    elif args.chars == 'sample':
        ids = SAMPLE_IDS
    else:
        ids = [e['id'] for c in ('kofa', 'mugen') for e in roster(c)]
    download = not args.no_download_kofa
    zips_dir = Path(args.kofa_zips)
    if download:
        missing_local = sum(
            1 for slug in ids
            if slug in entries and entries[slug][0] == 'kofa' and not _kofa_zip_dir(entries[slug][1], zips_dir).exists()
        )
        if missing_local:
            print(f'note: {missing_local} KOFA zips are not in {zips_dir}; downloading them from Drive '
                  f'(the full KOFA set is about 9 GB, so this can take a long time)')
    counts = {}
    arts = {}
    missing = []
    started = time.time()
    for n, slug in enumerate(ids, 1):
        if slug not in entries:
            counts['unknown'] = counts.get('unknown', 0) + 1
            missing.append(slug)
            continue
        collection, entry = entries[slug]
        if collection == 'kofa':
            status = install_kofa(entry, rugen_dir / 'chars', zips_dir, args.force, download)
        else:
            status = install_mugen(entry, rugen_dir / 'chars', Path(args.mugen_packs), args.force)
        counts[status] = counts.get(status, 0) + 1
        if status in ('missing', 'download-failed'):
            missing.append(slug)
        else:
            art = 'skipped' if args.no_art else inject_art(rugen_dir / 'chars' / f'{slug}.zip', ART_DIRS[collection] / f'{slug}.png')
            arts[art] = arts.get(art, 0) + 1
        if n % 100 == 0 or args.ids:
            print(f'  chars {n}/{len(ids)} {slug} {status}', flush=True)
    print(f'chars: {counts} in {round(time.time() - started, 1)}s')
    if arts:
        print(f'portrait art: {arts}')
    if missing:
        print(f'  {len(missing)} packs not installed (first: {", ".join(missing[:5])})')
        print('  hint: KOFA zips download from the Drive manifest unless --no-download-kofa is given;')
        print('        M.U.G.E.N packs must be extracted locally and passed with --mugen-packs DIR')
    return 0


def find_rugen(args):
    if args.rugen:
        return args.rugen
    env = os.environ.get('RUGEN_BIN')
    if env and Path(env).exists():
        return env
    if DEFAULT_RUGEN.exists():
        return str(DEFAULT_RUGEN)
    found = shutil.which('rugen')
    return found or 'rugen'


def _verify_verdict(out):
    for token in ('VERIFIED', 'WARN', 'BROKEN'):
        if f': {token}' in out:
            return token.lower()
    return 'error'


def cmd_verify(args):
    rugen = find_rugen(args)
    root = Path(args.root).expanduser().resolve()
    entries = all_entries()
    if args.all:
        ids = [e['id'] for c in ('kofa', 'mugen') for e in roster(c)]
    elif args.ids:
        ids = [i.strip() for i in args.ids.split(',') if i.strip()]
    else:
        ids = SAMPLE_IDS
    results = []
    for slug in ids:
        if slug not in entries:
            print(f'{slug:26} unknown  unknown roster id')
            results.append({'id': slug, 'verdict': 'unknown', 'seconds': 0.0, 'detail': ['unknown roster id']})
            continue
        started = time.time()
        detail = []
        verdict = 'error'
        try:
            proc = subprocess.run([rugen, 'verify', slug, '--root', str(root)], capture_output=True, text=True, timeout=args.timeout)
            out = (proc.stdout or '') + (proc.stderr or '')
            verdict = _verify_verdict(out)
            detail = [line.strip() for line in out.splitlines() if line.strip().startswith(('load ', 'soak ', '!', 'unsupported', 'Error:'))]
            if verdict == 'error' and not detail:
                detail = [line.strip() for line in out.splitlines() if line.strip()][-1:]
        except subprocess.TimeoutExpired:
            verdict = 'timeout'
            detail = [f'no answer in {args.timeout}s']
        except OSError as exc:
            verdict = 'error'
            detail = [f'cannot run {rugen}: {exc}']
        seconds = round(time.time() - started, 1)
        results.append({'id': slug, 'verdict': verdict, 'seconds': seconds, 'detail': detail[:10]})
        print(f'{slug:26} {verdict:8} {seconds}s  {" | ".join(detail[:2])[:140]}', flush=True)
    (ROOT / 'tmpdownloads').mkdir(exist_ok=True)
    (ROOT / 'tmpdownloads' / 'rugen-verify.json').write_text(json.dumps(results, indent=1), encoding='utf-8')
    counts = {}
    for r in results:
        counts[r['verdict']] = counts.get(r['verdict'], 0) + 1
    print(f'verdicts: {counts}')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p_install = sub.add_parser('install', help='copy stages, theme, music and chars into an unpacked rugen release folder')
    p_install.add_argument('--rugen-dir', required=True, help='unpacked rugen release folder (has the rugen binary, data/, motif/)')
    p_install.add_argument('--chars', choices=['sample', 'all', 'none'], default='sample', help='sample: 16 packs; all: the whole roster; none: stages only')
    p_install.add_argument('--ids', default='', help='comma-separated roster ids instead of --chars')
    p_install.add_argument('--kofa-zips', default=str(DEFAULT_K_ZIPS), help='local cache folder for KOFA zips')
    p_install.add_argument('--mugen-packs', default=str(DEFAULT_M_PACKS), help='folder with the extracted M.U.G.E.N pack folders')
    p_install.add_argument('--no-download-kofa', action='store_true', help='only use the local --kofa-zips cache; do not fetch missing KOFA zips from Drive')
    p_install.add_argument('--no-art', action='store_true', help='do not add the browser portrait (rugen_art.png) to the packs')
    p_install.add_argument('--keep-theme', action='store_true', help='do not change the theme in rugen.toml')
    p_install.add_argument('--force', action='store_true', help='replace existing stage folders, theme files, packs and a different theme in rugen.toml')
    p_install.set_defaults(func=cmd_install)
    p_verify = sub.add_parser('verify', help='run `rugen verify` on installed fighters')
    p_verify.add_argument('--root', required=True, help='rugen root folder (the --rugen-dir used for install)')
    p_verify.add_argument('--ids', default='', help='comma-separated roster ids (default: the 16 sample packs)')
    p_verify.add_argument('--all', action='store_true', help='check the whole roster')
    p_verify.add_argument('--rugen', default='', help='path to the rugen binary (default: $RUGEN_BIN, the local test binary, or `rugen` in PATH)')
    p_verify.add_argument('--timeout', type=int, default=300, help='seconds allowed per pack')
    p_verify.set_defaults(func=cmd_verify)
    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == '__main__':
    main()
