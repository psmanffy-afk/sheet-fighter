#!/usr/bin/env python3
"""Rebuild tools/mugen_inventory.json from the checked-in accounting inputs.

Inputs (all checked in):
  tools/mugen_archives.json     archive metadata / archive order (single owner)
  tools/listings/                raw listing JSON from the list stage:
    rar4_put_in_chars2.json, rar4_chars.json, drive_r5.json,
    mugenarchive_reimu.json (ZIP member listing of the M.U.G.E.N Archive pack)
    and mugenarchive_dmc.json (PACKSET listing of the Devil May Cry mirror packs)
  tools/mugen_sources.json      exact added-pack manifest
  tools/mugen_skip_reasons.json observed reason + evidence for each skipped pack

The builder always derives tools/mugen_listed_packs.json (pack folders and Drive
listing metadata + host-error evidence) from the checked-in raw listings in
tools/listings/ before rebuilding tools/mugen_inventory.json. Optional
--raw-listings-dir overrides that directory (for example work/listings after a
fresh list pass). No scratch directory is used by default.

The builder fails if any listed folder is neither added nor given a skip
reason/evidence, if a skip entry is stale, or if the manifest contains a pack
that is not in the listed universe.
"""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'tools/mugen_archives.json'
MANIFEST = ROOT / 'tools/mugen_sources.json'
LISTED = ROOT / 'tools/mugen_listed_packs.json'
SKIPS = ROOT / 'tools/mugen_skip_reasons.json'
OUT = ROOT / 'tools/mugen_inventory.json'
RAR4_FILES = {
    'put in chars².rar': 'rar4_put_in_chars2.json',
    'chars.rar': 'rar4_chars.json',
}
DRIVE_FILE = 'drive_r5.json'
LISTINGS_DIR = ROOT / 'tools/listings'
DEFAULT_LISTED_NOTE = 'Derived by tools/build_mugen_inventory.py from the checked-in raw listings in tools/listings/.'
INVENTORY_NOTE = ('Per-archive pack accounting for the linked M.U.G.E.N archives. listed = every pack folder '
                  'from the remote archive listing; attempted = listed packs inspected through the stream '
                  'extractor and importer (or rejected after file inspection); added = entries present in '
                  'tools/mugen_sources.json and assets/mugen/index.json; skipped = listed packs with the '
                  'observed reason/evidence below. Archive file metadata lives only in tools/mugen_archives.json.')


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def derive_listed_from_raw(raw_dir, registry_path=REGISTRY):
    raw_dir = Path(raw_dir)
    registry = load_json(registry_path)
    derived = {'archives': {}}
    errors = []
    for archive in registry['archives']:
        name = archive['name']
        if archive['format'] == 'RAR4':
            path = raw_dir / RAR4_FILES[name]
            if not path.exists():
                errors.append(f'missing RAR4 listing {path}')
                continue
            data = load_json(path)
            entries = data.get('entries') or data.get('files') or []
            folders = set()
            for e in entries:
                if e.get('dir'):
                    continue
                parts = re.split(r'[\\/]', e.get('name', ''))
                if len(parts) >= 3:
                    folders.add(parts[1])
            derived['archives'][name] = {'listed': len(folders), 'packs': sorted(folders)}
        elif archive['format'] == 'RAR5':
            path = raw_dir / DRIVE_FILE
            if not path.exists():
                errors.append(f'missing Drive listing {path}')
                continue
            data = load_json(path)
            raw_files = data.get('files', [])
            if raw_files:
                for prev, cur in zip(raw_files, raw_files[1:]):
                    if cur.get('off') != prev.get('next'):
                        raise SystemExit(
                            f'Drive raw listing is not contiguous at {cur.get("off")} '
                            f'(previous next {prev.get("next")})'
                        )
                if int(raw_files[-1].get('next', -1)) != int(data.get('next_off', -2)):
                    raise SystemExit('Drive raw listing next_off does not match the final file block')
            folders = {f['folder'] for f in raw_files
                       if f.get('folder') and not f.get('is_dir')}
            listed_folders = list(data.get('folders_seen', []))
            if listed_folders and set(listed_folders) != folders:
                raise SystemExit('Drive raw listing folders_seen does not match file folder entries')
            listing = {
                'total_bytes': int(data.get('total', 0)),
                'listed_files': len(raw_files),
                'next_off': int(data.get('next_off', 0)),
            }
            if data.get('host_error') is not None:
                listing['host_error'] = data['host_error']
            derived['archives'][name] = {
                'listed': len(folders), 'packs': sorted(folders), 'listing': listing,
            }
        elif archive['format'] == 'ZIP':
            filename = archive.get('listing_file')
            if not filename:
                errors.append(f'missing ZIP listing_file for {name}')
                continue
            path = raw_dir / filename
            if not path.exists():
                errors.append(f'missing ZIP listing {path}')
                continue
            data = load_json(path)
            if data.get('archive') != name:
                errors.append(f'ZIP listing archive mismatch: {filename}')
                continue
            folders = set()
            for e in data.get('entries', []):
                parts = re.split(r'[\\/]', e.get('name', ''))
                if len(parts) >= 2 and parts[0]:
                    folders.add(parts[0])
            if sorted(data.get('folders', [])) != sorted(folders):
                errors.append(f'ZIP listing folders do not match entries: {filename}')
                continue
            derived['archives'][name] = {'listed': len(folders), 'packs': sorted(folders)}
        elif archive['format'] == 'PACKSET':
            filename = archive.get('listing_file')
            if not filename:
                errors.append(f'missing PACKSET listing_file for {name}')
                continue
            path = raw_dir / filename
            if not path.exists():
                errors.append(f'missing PACKSET listing {path}')
                continue
            data = load_json(path)
            if data.get('archive') != name:
                errors.append(f'PACKSET listing archive mismatch: {filename}')
                continue
            packs = data.get('packs', [])
            folders = [p.get('folder') for p in packs]
            if not folders or any(not f for f in folders) or len(set(folders)) != len(folders):
                errors.append(f'PACKSET listing has empty/duplicate pack folders: {filename}')
                continue
            if sorted(data.get('folders', [])) != sorted(folders):
                errors.append(f'PACKSET listing folders do not match packs: {filename}')
                continue
            derived['archives'][name] = {'listed': len(folders), 'packs': sorted(folders)}
        else:
            errors.append(f'unsupported archive format for {name}: {archive["format"]}')
            continue
    if errors:
        raise SystemExit('cannot derive listed packs: ' + '; '.join(errors))
    return derived


def build(listed_doc, skip_doc, manifest, archive_names):
    listed_archives = listed_doc.get('archives', {})
    assert set(listed_archives) == set(archive_names), \
        f'listed-packs archives {set(listed_archives)} != registry archives {set(archive_names)}'
    listed_by_archive = {}
    for name in archive_names:
        entry = listed_archives[name]
        packs = entry.get('packs', [])
        assert packs == sorted(set(packs)), f'{name}: listed pack list is not sorted/unique'
        assert entry.get('listed') == len(packs), f'{name}: listed count drift'
        listed_by_archive[name] = set(packs)

    added = collections.defaultdict(set)
    for e in manifest:
        assert e['archive'] in listed_by_archive, f'manifest archive not listed: {e["archive"]}'
        assert e['folder'] in listed_by_archive[e['archive']], \
            f'manifest pack not in listed universe: {e["archive"]} / {e["folder"]}'
        assert e['folder'] not in added[e['archive']], \
            f'duplicate manifest pack: {e["archive"]} / {e["folder"]}'
        added[e['archive']].add(e['folder'])

    skip_by_key = {}
    for s in skip_doc.get('skips', []):
        key = (s.get('archive'), s.get('folder'))
        assert None not in key and key not in skip_by_key, f'bad/duplicate skip entry: {key}'
        assert isinstance(s.get('code'), str) and s['code'].strip(), f'skip without code: {key}'
        assert isinstance(s.get('reason'), str) and s['reason'].strip(), f'skip without reason: {key}'
        assert s.get('evidence') not in (None, {}, []), f'skip without evidence: {key}'
        assert key[0] in listed_by_archive, f'skip archive not listed: {key}'
        assert key[1] in listed_by_archive[key[0]], f'skip folder not in listing: {key}'
        assert key[1] not in added[key[0]], f'skip entry is actually in manifest: {key}'
        skip_by_key[key] = s

    inv = {'note': INVENTORY_NOTE, 'archives': {}}
    totals = {'listed': 0, 'attempted': 0, 'added': 0, 'skipped': 0}
    for name in archive_names:
        packs = []
        codes = collections.Counter()
        n_added = 0
        n_skipped = 0
        for folder in sorted(listed_by_archive[name]):
            key = (name, folder)
            if folder in added[name]:
                packs.append({'folder': folder, 'status': 'added'})
                n_added += 1
            else:
                s = skip_by_key.get(key)
                if s is None:
                    raise SystemExit(f'UNACCOUNTED skipped folder (no reason/evidence): {name} / {folder}')
                packs.append({
                    'folder': folder, 'status': 'skipped', 'code': s['code'],
                    'reason': s['reason'], 'evidence': s['evidence'],
                })
                codes[s['code']] += 1
                n_skipped += 1
        inv_arch = {
            'listed': len(listed_by_archive[name]), 'attempted': len(listed_by_archive[name]),
            'added': n_added, 'skipped': n_skipped, 'skip_codes': dict(sorted(codes.items())),
            'packs': packs,
        }
        if listed_archives[name].get('listing') is not None:
            inv_arch['listing'] = listed_archives[name]['listing']
        inv['archives'][name] = inv_arch
        totals['listed'] += len(listed_by_archive[name])
        totals['attempted'] += len(listed_by_archive[name])
        totals['added'] += n_added
        totals['skipped'] += n_skipped
    inv['totals'] = totals
    used = {(name, folder) for name in archive_names for folder in listed_by_archive[name]
            if folder not in added[name]}
    stale = sorted(set(skip_by_key) - used)
    if stale:
        raise SystemExit(f'stale skip entries: {stale[:5]}')
    return inv


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--registry', type=Path, default=REGISTRY)
    ap.add_argument('--manifest', type=Path, default=MANIFEST)
    ap.add_argument('--listed-packs', type=Path, default=LISTED)
    ap.add_argument('--skip-reasons', type=Path, default=SKIPS)
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--raw-listings-dir', type=Path, default=LISTINGS_DIR,
                    help='directory of raw listings from the list stage (default: checked-in tools/listings)')
    args = ap.parse_args()

    registry = load_json(args.registry)
    archive_names = [a['name'] for a in registry['archives']]
    if not args.raw_listings_dir.exists():
        raise SystemExit(f'raw listings directory not found: {args.raw_listings_dir}')
    derived = derive_listed_from_raw(args.raw_listings_dir, args.registry)
    listed_doc = {
        'note': load_json(args.listed_packs).get('note', DEFAULT_LISTED_NOTE) if args.listed_packs.exists() else DEFAULT_LISTED_NOTE,
        'archives': derived['archives'],
    }
    args.listed_packs.parent.mkdir(parents=True, exist_ok=True)
    args.listed_packs.write_text(json.dumps(listed_doc, indent=1) + '\n', encoding='utf-8')
    skip_doc = load_json(args.skip_reasons)
    manifest = load_json(args.manifest)
    inv = build(listed_doc, skip_doc, manifest, archive_names)
    args.out.write_text(json.dumps(inv, indent=1) + '\n', encoding='utf-8')
    t = inv['totals']
    print(f'inventory: listed={t["listed"]} attempted={t["attempted"]} added={t["added"]} '
          f'skipped={t["skipped"]} -> {args.out}')
    for name in archive_names:
        a = inv['archives'][name]
        print(f'  {name}: listed={a["listed"]} added={a["added"]} skipped={a["skipped"]} {a["skip_codes"]}')


if __name__ == '__main__':
    main()
