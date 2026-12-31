#!/usr/bin/env python3
"""Fetch one M.U.G.E.N Archive character pack from its checked-in ZIP listing.

The M.U.G.E.N Archive site (mugenarchive.com) refuses this network with
Cloudflare HTTP 403. The same file is preserved in the Internet Archive item
`mugen-archive-nov-9-2026-backup-files` (the M.U.G.E.N Archive rollback backup
posted by its administrator). `tools/listings/mugenarchive_reimu.json` records
that item, the archive.org member URL and the file SHA-256.

Archive.org serves every ZIP member on its own URL
(`<zip url>/<member path>`), so only the files the importer reads are
downloaded: `.def`, `.air`, `.sff`, `.cns`, `.st`, `.cmd` and `.act`. The sound
bank, artwork and text files stay in the archive. Each member must match the
size recorded in the listing.

Usage:
  python3 tools/fetch_mugenarchive.py \
    --listing tools/listings/mugenarchive_reimu.json \
    --dest build/mugen/extracted/mugenarchive
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK_EXTENSIONS = ('.def', '.air', '.sff', '.cns', '.st', '.cmd', '.act')
UA = 'Mozilla/5.0 (X11; Linux x86_64) sheet-fighter-mugenarchive-fetch/1.0'


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_member(base_url, member, expected_size, dest, attempts=4):
    path = dest / member
    if path.exists() and path.stat().st_size == expected_size:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    url = base_url + '/' + urllib.parse.quote(member)
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            data = fetch(url)
            if len(data) != expected_size:
                last_error = f'size {len(data)} != listed {expected_size}'
            else:
                path.write_bytes(data)
                return True
        except Exception as exc:  # noqa: BLE001 - keep the last host error
            last_error = f'{type(exc).__name__}: {exc}'
        time.sleep(min(2 * attempt, 8))
    raise SystemExit(f'cannot fetch {member} from {url}: {last_error}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--listing', type=Path, default=ROOT / 'tools/listings/mugenarchive_reimu.json')
    ap.add_argument('--dest', type=Path, default=ROOT / 'build/mugen/extracted/mugenarchive',
                    help='pack root; each listed folder is created under it')
    ap.add_argument('--all-members', action='store_true',
                    help='also download members outside the importer extensions (sound/artwork/text)')
    args = ap.parse_args()

    doc = json.loads(args.listing.read_text(encoding='utf-8'))
    source = doc['source']
    base_url = source['url'].rstrip('/')
    archive = doc.get('archive', args.listing.stem)
    entries = doc['entries']
    folders = sorted({e['name'].split('/', 1)[0] for e in entries if '/' in e['name']})
    wanted = []
    skipped = []
    for entry in entries:
        member = entry['name']
        suffix = Path(member).suffix.lower()
        if args.all_members or suffix in PACK_EXTENSIONS:
            wanted.append(entry)
        else:
            skipped.append(member)
    print(f'fetch {archive}: {len(entries)} listed members in {len(folders)} folder(s); '
          f'{len(wanted)} to fetch, {len(skipped)} skipped (sound/art/text)', flush=True)
    started = time.time()
    downloaded = 0
    total_bytes = 0
    for entry in wanted:
        if fetch_member(base_url, entry['name'], entry['size'], args.dest):
            downloaded += 1
            total_bytes += entry['size']
            print(f'  + {entry["name"]} ({entry["size"]} bytes)', flush=True)
    for folder in folders:
        pack = args.dest / folder
        files = [p for p in pack.rglob('*') if p.is_file() and p.suffix.lower() in PACK_EXTENSIONS]
        if not any(p.suffix.lower() == '.def' for p in files):
            raise SystemExit(f'pack {folder} has no .def file after fetch')
    print(f'done: {downloaded} downloaded ({total_bytes} bytes), '
          f'{len(wanted) - downloaded} already present, {len(skipped)} skipped, '
          f'{time.time() - started:.1f}s -> {args.dest}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
