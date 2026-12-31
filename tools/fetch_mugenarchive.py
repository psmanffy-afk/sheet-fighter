#!/usr/bin/env python3
"""Fetch M.U.G.E.N Archive character packs from their checked-in listings.

Two listing shapes are supported:

* ZIP member listing (`tools/listings/mugenarchive_reimu.json`): the M.U.G.E.N
  Archive rollback backup item on archive.org serves every ZIP member on its
  own URL (`<zip url>/<member path>`), so only the files the importer reads are
  downloaded: `.def`, `.air`, `.sff`, `.cns`, `.st`, `.cmd` and `.act`. The
  sound bank, artwork and text files stay in the archive. Each member must
  match the size recorded in the listing.
* PACKSET listing (`tools/listings/mugenarchive_dmc.json`): one row per pack
  with folder, archive file, true archive format (`ZIP`, `RAR4`, `RAR5`), byte
  size, MD5, SHA-256 and a stable mirror URL. `MediaFire` file pages are
  resolved to their direct download link, `Google Drive` file pages to the
  usercontent download URL, and other hosts are fetched directly. The file
  byte size and SHA-256 must match the listing before extraction (ZIP with
  Python `zipfile`, RAR4/RAR5 with `tools/bin/unrar`) into
  `<dest>/<folder>`.

The M.U.G.E.N Archive site (mugenarchive.com) refuses this network with
Cloudflare HTTP 403, so the bytes come from the recorded backup/mirror hosts.
No credentials are stored in the repo.

Usage:
  python3 tools/fetch_mugenarchive.py \
    --listing tools/listings/mugenarchive_reimu.json \
    --dest build/mugen/extracted/mugenarchive
  python3 tools/fetch_mugenarchive.py \
    --listing tools/listings/mugenarchive_dmc.json \
    --dest build/mugen/extracted/mugenarchive \
    --cache-dir tmpdownloads/dmc --only DMC_Dante_Bugya
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK_EXTENSIONS = ('.def', '.air', '.sff', '.cns', '.st', '.cmd', '.act')
UNRAR = ROOT / 'tools/bin/unrar'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0 Safari/537.36')


def fetch(url, timeout=600):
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


def resolve_mediafire(page_url):
    """Return the direct download link from a MediaFire file page."""
    req = urllib.request.Request(page_url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        text = resp.read().decode('utf-8', 'replace')
    match = re.search(r'https://download[^"\'<>\s]+', text)
    if not match:
        raise RuntimeError(f'no direct link on MediaFire page {page_url}')
    return html.unescape(match.group(0))


def drive_download_url(page_url):
    """Return the usercontent download URL for a Google Drive file page."""
    match = re.search(r'/d/([A-Za-z0-9_-]+)', page_url) \
        or re.search(r'[?&]id=([A-Za-z0-9_-]+)', page_url)
    if not match:
        raise RuntimeError(f'no file id in Google Drive URL {page_url}')
    file_id = match.group(1)
    return (f'https://drive.usercontent.google.com/download?id={file_id}'
            '&export=download&confirm=t')


def find_cached(cache_dir, size, sha256):
    if not cache_dir:
        return None
    cache_dir = Path(cache_dir)
    if not cache_dir.is_dir():
        return None
    for path in sorted(cache_dir.iterdir()):
        if path.is_file() and path.stat().st_size == size:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == sha256:
                return data, path
    return None


def download_pack(pack, cache_dir=None, attempts=4):
    size = int(pack['bytes'])
    want_sha = pack['sha256'].lower()
    folder = pack['folder']
    cached = find_cached(cache_dir, size, want_sha)
    if cached is not None:
        data, path = cached
        print(f'  = cache hit {folder}: {path.name}', flush=True)
        return data
    host = pack['host']
    url = pack['url']
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            if host == 'MediaFire':
                data = fetch(resolve_mediafire(url))
            elif host == 'Google Drive':
                data = fetch(drive_download_url(url))
            else:
                data = fetch(url)
            if len(data) != size:
                last_error = f'size {len(data)} != listed {size}'
            else:
                got_sha = hashlib.sha256(data).hexdigest()
                if got_sha != want_sha:
                    last_error = f'sha256 {got_sha} != listed {want_sha}'
                else:
                    return data
        except Exception as exc:  # noqa: BLE001 - keep the last host error
            last_error = f'{type(exc).__name__}: {exc}'
        time.sleep(min(2 * attempt, 8))
    raise SystemExit(f'cannot fetch {folder} from {url}: {last_error}')


def safe_member_path(dest, name):
    rel = Path(name.replace('\\', '/'))
    if rel.is_absolute() or '..' in rel.parts or (rel.parts and ':' in rel.parts[0]):
        raise SystemExit(f'unsafe archive member path: {name}')
    return dest / rel


def extract_zip(data, dest):
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            target = safe_member_path(dest, info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, 'wb') as out:
                shutil.copyfileobj(src, out)


def extract_rar(data, dest, fmt):
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix='.rar', delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        proc = subprocess.run(
            [str(UNRAR), 'x', '-o+', '-idq', '-y', str(tmp_path), str(dest) + os.sep],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise SystemExit(
                f'unrar failed for {fmt} pack: {proc.stdout[-800:]} {proc.stderr[-800:]}'
            )
    finally:
        tmp_path.unlink(missing_ok=True)


def fetch_packset(doc, args):
    archive = doc.get('archive', args.listing.stem)
    all_packs = doc['packs']
    packs = all_packs
    if args.only:
        wanted = set(args.only)
        packs = [p for p in all_packs if p['folder'] in wanted]
        missing = sorted(wanted - {p['folder'] for p in all_packs})
        if missing:
            raise SystemExit(f'unknown pack folder(s) for --only: {", ".join(missing)}')
    print(f'fetch {archive}: {len(all_packs)} listed packs; {len(packs)} selected '
          f'-> {args.dest}', flush=True)
    args.dest.mkdir(parents=True, exist_ok=True)
    started = time.time()
    present = 0
    extracted = 0
    for pack in packs:
        folder = pack['folder']
        target = args.dest / folder
        if not args.force and target.is_dir() and any(
                p.suffix.lower() == '.def' for p in target.rglob('*')):
            print(f'  = {folder} already extracted', flush=True)
            present += 1
            continue
        if pack.get('format') not in ('ZIP', 'RAR4', 'RAR5'):
            raise SystemExit(f'bad PACKSET format for {folder}: {pack.get("format")!r}')
        if not isinstance(pack.get('bytes'), int) or not isinstance(pack.get('sha256'), str):
            raise SystemExit(f'bad PACKSET size/sha256 for {folder}')
        data = download_pack(pack, args.cache_dir)
        staging = args.dest / f'._staging_{folder}'
        if staging.exists():
            shutil.rmtree(staging)
        try:
            if pack['format'] == 'ZIP':
                extract_zip(data, staging)
            else:
                extract_rar(data, staging, pack['format'])
            files = [p for p in staging.rglob('*')
                     if p.is_file() and p.suffix.lower() in PACK_EXTENSIONS]
            if not any(p.suffix.lower() == '.def' for p in files):
                raise SystemExit(f'pack {folder} has no .def file after extraction')
            if target.exists():
                shutil.rmtree(target)
            staging.rename(target)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        present += 1
        extracted += 1
        print(f'  + {folder}: {pack["format"]} {pack["bytes"]} bytes sha256 ok, '
              f'{len(files)} importer files -> {target}', flush=True)
    print(f'done: {present}/{len(packs)} packs present ({extracted} extracted), '
          f'{time.time() - started:.1f}s -> {args.dest}', flush=True)
    return 0


def fetch_archive_members(doc, args):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--listing', type=Path, default=ROOT / 'tools/listings/mugenarchive_reimu.json')
    ap.add_argument('--dest', type=Path, default=ROOT / 'build/mugen/extracted/mugenarchive',
                    help='pack root; each listed folder is created under it')
    ap.add_argument('--all-members', action='store_true',
                    help='also download members outside the importer extensions (sound/artwork/text)')
    ap.add_argument('--only', action='append', default=[],
                    help='PACKSET listing: fetch only these pack folders (repeatable)')
    ap.add_argument('--cache-dir', type=Path, default=None,
                    help='PACKSET listing: reuse an archive in this directory when its size and SHA-256 match')
    ap.add_argument('--force', action='store_true',
                    help='PACKSET listing: extract again even when the folder is already present')
    args = ap.parse_args()

    doc = json.loads(args.listing.read_text(encoding='utf-8'))
    if 'packs' in doc and 'entries' not in doc:
        return fetch_packset(doc, args)
    return fetch_archive_members(doc, args)


if __name__ == '__main__':
    sys.exit(main())
