#!/usr/bin/env python3
"""Remote Range lister and stream extractor for the linked M.U.G.E.N RAR4 archives.

No full archive is downloaded. `list-rar4` walks the RAR4 headers over HTTP
Range requests and records every entry (folders and files). `extract-rar4`
fetches only the M.U.G.E.N files (`.def/.air/.sff/.cns/.st/.cmd/.act`) for each
selected pack, joins them into a local mini RAR4 (signature + main header +
selected file blocks + end header), and runs the bundled `unrar` binary.

Archive metadata (name, URL, format, origin) lives only in
`tools/mugen_archives.json`; per-archive pack accounting lives in
`tools/mugen_inventory.json`. This tool reads only paths passed on the CLI
(for example listings under `build/mugen/listings`); it has no scratch-dir default.

Examples:
  python3 tools/fetch_mugen_archives.py list-rar4 --archive "chars.rar" \
      --url-file /path/direct_url.txt --out build/mugen/listings/chars_listing.json
  python3 tools/fetch_mugen_archives.py extract-rar4 --archive "chars.rar" \
      --listing build/mugen/listings/chars_listing.json --url-file /path/direct_url.txt \
      --cookie-file /path/cookie.txt --ua-file /path/ua.txt \
      --dest build/mugen/extracted/chars_raw/chars \
      --state build/mugen/states/chars_extract.json --resume --workers 8
"""
import argparse
import concurrent.futures
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES_FILE = ROOT / 'tools/mugen_archives.json'
UNRAR = ROOT / 'tools/bin/unrar'
PACK_EXTENSIONS = ('.def', '.air', '.sff', '.cns', '.st', '.cmd', '.act')
RAR4_SIG = b'Rar!\x1a\x07\x00'
RAR4_END = bytes.fromhex('c43d7b00400700')
CHUNK = 2 * 1024 * 1024


def load_registry():
    data = json.loads(ARCHIVES_FILE.read_text(encoding='utf-8'))
    return {a['name']: a for a in data['archives']}


def read_text_arg(value, file_path):
    if file_path:
        return Path(file_path).read_text(encoding='utf-8').strip()
    return (value or '').strip()


class HttpRangeError(RuntimeError):
    def __init__(self, message, status=None, location=None):
        super().__init__(message)
        self.status = status
        self.location = location


class RangeClient:
    """Small persistent HTTPS Range client for one archive host."""

    def __init__(self, url, cookie='', user_agent='', timeout=40):
        self.url = url
        self.cookie = cookie
        self.user_agent = user_agent or 'Mozilla/5.0'
        self.timeout = timeout
        self.conn = None
        self.requests = 0

    def _connect(self):
        parsed = urllib.parse.urlsplit(self.url)
        if parsed.scheme != 'https':
            raise HttpRangeError(f'unsupported scheme {parsed.scheme}')
        self.conn = http.client.HTTPSConnection(
            parsed.hostname, parsed.port or 443, timeout=self.timeout,
            context=ssl.create_default_context(),
        )
        return parsed.path + (('?' + parsed.query) if parsed.query else '')

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except OSError:
                pass
            self.conn = None

    def fetch(self, start, length):
        if length <= 0:
            return b''
        end = start + length - 1
        last_err = None
        for attempt in range(6):
            try:
                if self.conn is None:
                    path = self._connect()
                parsed = urllib.parse.urlsplit(self.url)
                path = parsed.path + (('?' + parsed.query) if parsed.query else '')
                headers = {
                    'Range': f'bytes={start}-{end}',
                    'User-Agent': self.user_agent,
                    'Accept': '*/*',
                    'Connection': 'close',
                }
                if self.cookie:
                    headers['Cookie'] = self.cookie
                self.conn.request('GET', path, headers=headers)
                resp = self.conn.getresponse()
                self.requests += 1
                status = resp.status
                if status == 206:
                    data = resp.read()
                    self.close()
                    if len(data) != length:
                        raise HttpRangeError(
                            f'range {start}-{end}: expected {length} bytes, got {len(data)}',
                            status=status,
                        )
                    return data
                location = resp.getheader('Location')
                snippet = resp.read(512).decode('latin-1', 'replace').replace('\n', ' ')
                self.close()
                if status in (301, 302, 303, 307, 308):
                    raise HttpRangeError(
                        f'range {start}-{end}: HTTP {status} redirect {location}; body={snippet[:180]!r}',
                        status=status, location=location,
                    )
                if status in (408, 425, 429, 500, 502, 503, 504):
                    last_err = HttpRangeError(f'range {start}-{end}: HTTP {status} body={snippet[:120]!r}', status=status)
                    time.sleep(1.5 + attempt * 2.5)
                    continue
                raise HttpRangeError(
                    f'range {start}-{end}: HTTP {status} body={snippet[:160]!r}',
                    status=status,
                )
            except HttpRangeError as exc:
                if exc.status not in (408, 425, 429, 500, 502, 503, 504):
                    raise
                last_err = exc
            except Exception as exc:  # network / TLS / timeout
                last_err = exc
                self.close()
                time.sleep(1.0 + attempt * 1.5)
        raise HttpRangeError(f'range {start}-{end} failed after retries: {last_err}')


class RangeReader:
    """Buffered reader over an HTTP Range client (for header walking)."""

    def __init__(self, client, total=None):
        self.client = client
        self.total = total
        self.buf_off = 0
        self.buf = b''
        self.requests = 0

    def read(self, off, n):
        if off >= self.buf_off and off + n <= self.buf_off + len(self.buf):
            rel = off - self.buf_off
            return self.buf[rel:rel + n]
        want = max(CHUNK, n)
        if self.total is not None:
            want = min(want, max(0, self.total - off))
        self.buf = self.client.fetch(off, want)
        self.buf_off = off
        self.requests += 1
        if len(self.buf) < n:
            raise HttpRangeError(f'short read at {off}: wanted {n}, got {len(self.buf)}')
        return self.buf[:n]


def rar4_entry(reader, off):
    """Parse one RAR4 header. Returns dict with headSize/pack/unp/name/type."""
    base = reader.read(off, 7)
    crc, htype, flags, head_size = (
        int.from_bytes(base[0:2], 'little'), base[2],
        int.from_bytes(base[3:5], 'little'), int.from_bytes(base[5:7], 'little'),
    )
    if head_size < 7 or head_size > 65536:
        raise HttpRangeError(f'bad RAR4 header size {head_size} at offset {off}')
    head = reader.read(off, head_size)
    info = {
        'off': off, 'headSize': head_size, 'type': htype, 'flags': flags,
        'pack': 0, 'unp': 0, 'name': '', 'dir': False, 'crc': crc,
    }
    if htype in (0x74, 0x7a):  # FILE_HEAD / NEWSUB_HEAD (RAR4)
        if head_size < 32:
            raise HttpRangeError(f'truncated RAR4 file header at {off}')
        pack = int.from_bytes(head[7:11], 'little')
        unp = int.from_bytes(head[11:15], 'little')
        name_size = int.from_bytes(head[26:28], 'little')
        p = 32
        if flags & 0x100:  # LHD_LARGE
            high_pack = int.from_bytes(head[p:p + 4], 'little')
            high_unp = int.from_bytes(head[p + 4:p + 8], 'little')
            pack |= high_pack << 32
            unp |= high_unp << 32
            p += 8
        raw_name = head[p:p + name_size]
        # RAR4 filenames in these archives are stored with backslashes in the
        # header encoding; decode latin1/CP437-compatible byte values and use
        # forward slashes only for path handling.
        name = raw_name.decode('utf-8', 'replace') if (flags & 0x200) else raw_name.decode('cp437')
        name = name.replace('\\', '/')
        info.update({'pack': pack, 'unp': unp, 'name': name,
                     'dir': (flags & 0xE0) == 0xE0})
    return info


def list_rar4(client, max_packs=0, max_entries=0, start_off=7):
    reader = RangeReader(client)
    entries = []
    folders = []
    seen_folders = set()
    root = None
    off = start_off
    main_end = None
    while True:
        info = rar4_entry(reader, off)
        if info['type'] == 0x73:
            main_end = off + info['headSize']
        elif info['type'] == 0x7b:
            break
        elif info['type'] in (0x74, 0x7a):
            name = info['name']
            parts = name.split('/')
            if root is None and parts:
                root = parts[0]
            if len(parts) >= 3:
                folder = parts[1]
                if folder not in seen_folders:
                    if max_packs and len(folders) >= max_packs:
                        break
                    seen_folders.add(folder)
                    folders.append(folder)
            entries.append({
                'name': info['name'], 'pack': info['pack'], 'unp': info['unp'],
                'off': info['off'], 'headSize': info['headSize'],
                'flags': info['flags'], 'dir': info['dir'],
            })
            if max_entries and len(entries) >= max_entries:
                break
        off = info['off'] + info['headSize'] + info['pack']
        if off > 10 ** 12:
            raise HttpRangeError(f'runaway offset {off}')
    return {
        'root': root, 'main_end': main_end, 'folders': folders,
        'entries': entries, 'next_off': off,
        'requests': client.requests,
    }


def path_parts(name):
    return re.split(r'[\\/]', name)


def select_folder_entries(entries, folder):
    """Return the needed M.U.G.E.N file entries for one pack folder."""
    selected = []
    for e in entries:
        if e.get('dir'):
            continue
        parts = path_parts(e['name'])
        if len(parts) < 3 or parts[1] != folder:
            continue
        base = parts[-1].lower()
        if any(base.endswith(ext) for ext in PACK_EXTENSIONS):
            if e['pack'] > 0 or any(base.endswith(x) for x in PACK_EXTENSIONS):
                selected.append(e)
    return selected


def find_folder_dir(temp_dir, folder):
    matches = [p for p in Path(temp_dir).rglob('*') if p.is_dir() and p.name == folder]
    if len(matches) == 1:
        return matches[0]
    if matches:
        matches.sort(key=lambda p: (len(p.parts), str(p)))
        return matches[0]
    return None


def extract_pack(client, listing, folder, dest_dir, temp_root, min_tail=20):
    entries = select_folder_entries(listing['entries'], folder)
    if not entries:
        return {'status': 'skipped', 'reason': 'no M.U.G.E.N files (.def/.air/.sff/.cns/.st/.cmd/.act) in archive folder'}
    # signature (7 bytes) + RAR4 main header (13 bytes)
    prefix = client.fetch(0, 20)
    if not prefix.startswith(RAR4_SIG):
        return {'status': 'skipped', 'reason': f'archive entry is not RAR4 (magic {prefix[:7].hex()})'}
    mini = bytearray()
    mini += prefix[:20]
    total_bytes = 0
    for e in entries:
        blob = client.fetch(e['off'], e['headSize'] + e['pack'])
        mini += blob
        total_bytes += len(blob)
    mini += RAR4_END
    work = Path(tempfile.mkdtemp(prefix='mugen_mini_', dir=temp_root))
    rar_path = work / 'mini.rar'
    out_dir = work / 'out'
    out_dir.mkdir()
    try:
        rar_path.write_bytes(mini)
        cmd = [str(UNRAR), 'x', '-inul', '-p-', '-y', str(rar_path), str(out_dir) + os.sep]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or '').strip().splitlines()
            tail = ' | '.join(err[-3:])[:300]
            return {
                'status': 'skipped',
                'reason': f'unrar extract failed exit {proc.returncode}: {tail}',
                'bytes': total_bytes, 'files': len(entries),
            }
        src = find_folder_dir(out_dir, folder)
        if src is None:
            return {
                'status': 'skipped',
                'reason': f'unrar exit 0 but extracted folder {folder!r} was not found',
                'bytes': total_bytes, 'files': len(entries),
            }
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / folder
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(src), str(target))
        return {
            'status': 'extracted', 'bytes': total_bytes,
            'files': len(entries), 'path': str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target),
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_list(args):
    registry = load_registry()
    archive = registry[args.archive]
    url = read_text_arg(args.url, args.url_file)
    cookie = read_text_arg(args.cookie, args.cookie_file)
    ua = read_text_arg(args.ua, args.ua_file) or None
    client = RangeClient(url, cookie=cookie, user_agent=ua)
    try:
        t0 = time.time()
        result = list_rar4(client, max_packs=args.max_packs, max_entries=args.max_entries)
        result.update({
            'archive': archive['name'], 'format': archive['format'],
            'elapsed': round(time.time() - t0, 2),
        })
        folders = {}
        for e in result['entries']:
            parts = e['name'].split('/')
            if len(parts) >= 3:
                folders.setdefault(parts[1], []).append(e)
        result['folder_count'] = len(folders)
        result['file_count'] = len(result['entries'])
        Path(args.out).write_text(json.dumps(result, indent=1))
        print(f"listed {len(folders)} folders / {len(result['entries'])} entries in {result['elapsed']}s "
              f"({client.requests} requests) -> {args.out}")
    finally:
        client.close()


def cmd_extract(args):
    registry = load_registry()
    archive = registry[args.archive]
    listing = json.loads(Path(args.listing).read_text(encoding='utf-8'))
    if 'entries' not in listing:
        listing['entries'] = listing.get('files', [])
    url = read_text_arg(args.url, args.url_file)
    cookie = read_text_arg(args.cookie, args.cookie_file)
    ua = read_text_arg(args.ua, args.ua_file) or None
    dest_dir = Path(args.dest)
    state_path = Path(args.state)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_root = Path(tempfile.mkdtemp(prefix='mugen_extract_'))
    # Work out the target pack list from the listing.
    folders = []
    seen = set()
    for e in listing['entries']:
        if e.get('dir'):
            continue
        parts = path_parts(e['name'])
        if len(parts) >= 3 and parts[1] not in seen:
            seen.add(parts[1])
            folders.append(parts[1])
    if args.only:
        wanted = set(Path(args.only).read_text().splitlines()) if Path(args.only).exists() else set(args.only.split(','))
        folders = [f for f in folders if f in wanted]
    if args.skip_existing:
        folders = [f for f in folders if not (dest_dir / f).is_dir()]
    state = {'archive': archive['name'], 'status': {}, 'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    if args.resume and state_path.exists():
        state = json.loads(state_path.read_text())
        state.setdefault('status', {})
    lock = threading.Lock()

    def save_state():
        state['updated'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        tmp = state_path.with_suffix(state_path.suffix + '.tmp')
        tmp.write_text(json.dumps(state, indent=1))
        tmp.replace(state_path)

    def work(folder):
        if args.resume and folder in state['status'] and state['status'][folder].get('status') == 'extracted':
            return
        t0 = time.time()
        client = RangeClient(url, cookie=cookie, user_agent=ua)
        try:
            res = extract_pack(client, listing, folder, dest_dir, temp_root)
        except Exception as exc:
            res = {'status': 'skipped', 'reason': f'extract error: {type(exc).__name__}: {exc}'}
        finally:
            client.close()
        res['seconds'] = round(time.time() - t0, 2)
        with lock:
            state['status'][folder] = res
            done = len(state['status'])
            save_state()
            print(f"[{done}/{len(folders)}] {folder}: {res['status']} "
                  f"{res.get('reason') or str(res.get('bytes')) + 'B'} ({res['seconds']}s)", flush=True)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(work, f) for f in folders]
            for fut in concurrent.futures.as_completed(futures):
                fut.result()
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
        with lock:
            state['finished'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            save_state()
    counts = {}
    for v in state['status'].values():
        counts[v['status']] = counts.get(v['status'], 0) + 1
    print('done', counts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    common_io = argparse.ArgumentParser(add_help=False)
    common_io.add_argument('--url', default='', help='direct archive URL (omit if --url-file)')
    common_io.add_argument('--url-file', help='file containing the direct archive URL')
    common_io.add_argument('--cookie', default='', help='Cookie header value for the host')
    common_io.add_argument('--cookie-file', help='file containing the Cookie header value')
    common_io.add_argument('--ua', default='', help='User-Agent header')
    common_io.add_argument('--ua-file', help='file containing the User-Agent header')

    lp = sub.add_parser('list-rar4', parents=[common_io])
    lp.add_argument('--archive', required=True)
    lp.add_argument('--out', required=True)
    lp.add_argument('--max-packs', type=int, default=0)
    lp.add_argument('--max-entries', type=int, default=0)
    lp.set_defaults(func=cmd_list)

    ep = sub.add_parser('extract-rar4', parents=[common_io])
    ep.add_argument('--archive', required=True)
    ep.add_argument('--listing', required=True)
    ep.add_argument('--dest', required=True)
    ep.add_argument('--state', required=True)
    ep.add_argument('--only', default='', help='comma-separated folder names, or a file with one folder per line')
    ep.add_argument('--skip-existing', action='store_true')
    ep.add_argument('--resume', action='store_true')
    ep.add_argument('--workers', type=int, default=8)
    ep.set_defaults(func=cmd_extract)

    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
