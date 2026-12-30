#!/usr/bin/env python3
"""Remote RAR5 reader for the Google Drive archive (Range requests).

Archive file id and total size come only from tools/mugen_archives.json.
No scratch file is read automatically: pass the Google session NID with
--cookie-file (Netscape cookie jar or a raw Cookie header), --cookie, or the
MUGEN_DRIVE_NID environment variable.

Lists block headers from the start of the archive and can build a local
"mini RAR5" (signature + main header + selected file blocks + end block)
for unrar extraction, without downloading the 24 GB archive.
"""
import argparse
import concurrent.futures
import hashlib
import http.client
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'tools/mugen_archives.json'
ARCHIVE_NAME = 'SvC Ultimate MUGEN Roster -1084 Slots- by@XDeathwingSilenceX.rar'
UUID = "0c5118e9-cbff-49b3-8374-002bde1f9fd9"
CHUNK = 262144
TRANSFER_CHUNK = 4 * 1024 * 1024


class QuotaExceeded(RuntimeError):
    """Observed Google Drive HTTP 200 HTML refusal for a Range request."""

    def __init__(self, record):
        self.record = record
        super().__init__(record.get('message') or 'Google Drive quota exceeded')


def html_error_record(off, length, status, headers, data):
    title = ''
    m = re.search(rb'<title>(.*?)</title>', data, re.S | re.I)
    if m:
        title = m.group(1).decode('utf-8', 'replace').strip()
    text = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', data.decode('utf-8', 'replace'), flags=re.S | re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    ctype = ''
    try:
        ctype = headers.get('Content-Type', '')
    except Exception:
        pass
    return {
        'offset': off,
        'length': length,
        'request_range': f'bytes={off}-{off + length - 1}',
        'status': status,
        'content_type': ctype,
        'bytes': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'title': title,
        'message': text[:500],
        'observed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }


def archive_meta():
    data = json.loads(REGISTRY.read_text(encoding='utf-8'))
    for archive in data['archives']:
        if archive['name'] == ARCHIVE_NAME:
            m = re.search(r'/d/([^/]+)', archive['url'])
            if not m:
                raise ValueError('Google Drive file id missing from archive URL')
            return archive, m.group(1), int(archive['archive_bytes'])
    raise ValueError(f'archive missing from {REGISTRY}: {ARCHIVE_NAME}')


def read_nid(cookie_file='', cookie=''):
    raw = cookie
    if cookie_file:
        raw = Path(cookie_file).read_text(encoding='utf-8')
    if not raw:
        raw = os.environ.get('MUGEN_DRIVE_NID', '')
    m = re.search(r"\tNID\t([^\s]+)", raw)
    if m:
        return m.group(1)
    m = re.search(r"(?:^|[;\s])NID=([^;\s]+)", raw)
    if m:
        return m.group(1)
    stripped = raw.strip()
    if stripped and '\t' not in stripped and ' ' not in stripped and '=' not in stripped:
        return stripped
    raise SystemExit('Google Drive NID cookie is required: pass --cookie-file or --cookie, or set MUGEN_DRIVE_NID')


def vint(b, o):
    v = 0
    s = 0
    while True:
        x = b[o]
        o += 1
        v |= (x & 0x7F) << s
        if not (x & 0x80):
            return v, o
        s += 7


class Drive:
    default_attempts = 30

    def __init__(self, nid, total, path):
        self.conn = None
        self.requests = 0
        self.nid = nid
        self.total = total
        self.path = path
        self.fetch_attempts = getattr(type(self), 'default_attempts', 30)

    def _request_once(self, off, length, headers_only=False):
        length = max(1, min(length, self.total - off))
        try:
            if self.conn is None:
                self.conn = http.client.HTTPSConnection(
                    "drive.usercontent.google.com", timeout=45
                )
            self.conn.request(
                "GET",
                self.path,
                headers={
                    "Range": f"bytes={off}-{off + length - 1}",
                    "Cookie": "NID=" + self.nid,
                    "User-Agent": "Mozilla/5.0",
                },
            )
            r = self.conn.getresponse()
            data = r.read()
            self.requests += 1
        except Exception:
            self.requests += 1
            self.close()
            raise
        if r.status == 206 and len(data) == length:
            return data
        if r.status == 206 and len(data) > 0:
            self.close()
            raise RuntimeError(
                f"partial range {off}+{length} status 206 len {len(data)}; refusing truncated block"
            )
        if r.status == 200 and (b'Quota exceeded' in data or b'Virus scan warning' in data):
            rec = html_error_record(off, length, r.status, r.headers, data)
            self.close()
            raise QuotaExceeded(rec)
        if r.status in (429, 500, 502, 503, 504):
            self.close()
            raise RuntimeError(f"transient range {off}+{length} status {r.status} len {len(data)}")
        raise RuntimeError(
            f"range {off}+{length} status {r.status} len {len(data)} body {data[:120]!r}"
        )

    def fetch_chunk(self, off, length, max_attempts=None, quota_delay=0.25):
        length = max(1, min(length, self.total - off))
        if max_attempts is None:
            max_attempts = self.fetch_attempts
        errors = []
        for attempt in range(max_attempts):
            try:
                return self._request_once(off, length)
            except QuotaExceeded as exc:
                errors.append(exc.record)
                if attempt + 1 == max_attempts:
                    exc.record['attempts'] = len(errors)
                    exc.record['attempt_records'] = errors[-8:]
                    raise
                time.sleep(quota_delay + (attempt % 4) * 0.1)
            except Exception as exc:
                errors.append({'offset': off, 'length': length, 'error': str(exc)})
                if attempt + 1 == max_attempts:
                    raise
                time.sleep(0.4 + (attempt % 4) * 0.2)

    def fetch(self, off, length):
        length = max(1, min(length, self.total - off))
        out = bytearray()
        pos = off
        end = off + length
        while pos < end:
            n = min(TRANSFER_CHUNK, end - pos)
            out += self.fetch_chunk(pos, n)
            pos += n
        return bytes(out)

    def fetch_header(self, off, length, attempts=6, delay=0.5):
        length = max(1, min(length, self.total - off))
        errors = []
        for attempt in range(attempts):
            try:
                return self._request_once(off, length)
            except QuotaExceeded as exc:
                errors.append(exc.record)
                if attempt + 1 == attempts:
                    rec = dict(exc.record)
                    rec.update({
                        'offset': off,
                        'length': length,
                        'request_range': f'bytes={off}-{off + length - 1}',
                        'attempts': len(errors),
                        'attempt_records': errors,
                        'archive_bytes': self.total,
                        'next_off': off,
                        'first_observed_utc': errors[0]['observed_utc'],
                        'last_observed_utc': errors[-1]['observed_utc'],
                    })
                    raise QuotaExceeded(rec)
                time.sleep(delay + (attempt % 3) * 0.2)
            except Exception:
                if attempt + 1 == attempts:
                    raise
                time.sleep(0.5 + (attempt % 3) * 0.3)

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


class Reader:
    def __init__(self, drive, chunk=CHUNK):
        self.d = drive
        self.chunk = max(1024, int(chunk))
        self.buf_off = 0
        self.buf = b""

    def ensure(self, off, n):
        if off >= self.buf_off and off + n <= self.buf_off + len(self.buf):
            return
        # Fetch only a small header window while listing; file data is skipped
        # by jumping to info['next'], so the archive need not be downloaded.
        want = max(self.chunk, n)
        want = min(want, max(1, self.d.total - off))
        if getattr(self.d, 'listing_quota_attempts', 0):
            self.buf = self.d.fetch_header(
                off, want, attempts=self.d.listing_quota_attempts,
                delay=getattr(self.d, 'listing_quota_delay', 0.5),
            )
        else:
            self.buf = self.d.fetch(off, want)
        self.buf_off = off

    def get(self, off, n):
        self.ensure(off, n)
        rel = off - self.buf_off
        return self.buf[rel : rel + n]

    def parse_block(self, off):
        # get header base: CRC + hsize vint + up to 16 bytes of header
        self.ensure(off, 4096 if self.d.total - off >= 4096 else self.d.total - off)
        rel = off - self.buf_off
        b = self.buf
        if rel + 8 > len(b):
            raise EOFError("short header")
        crc = struct.unpack_from("<I", b, rel)[0]
        p = rel + 4
        hs, p = vint(b, p)
        if hs <= 0 or hs > 65536:
            raise ValueError(f"bad hsize {hs} at {off}")
        if p + hs > len(b):
            # rare huge header: fetch exact header float
            need = (p - rel) + hs
            self.ensure(off, need)
            rel = off - self.buf_off
            b = self.buf
            crc = struct.unpack_from("<I", b, rel)[0]
            p = rel + 4
            hs, p = vint(b, p)
        hend_rel = p + hs
        q = p
        typ, q = vint(b, q)
        flags, q = vint(b, q)
        extra = 0
        data = 0
        if flags & 1:
            extra, q = vint(b, q)
        if flags & 2:
            data, q = vint(b, q)
        info = {
            "off": off,
            "hs": hs,
            "typ": typ,
            "flags": flags,
            "extra": extra,
            "data": data,
            "hend": off + (hend_rel - rel),
            "next": off + (hend_rel - rel) + data,
            "block_end": off + (hend_rel - rel) + data,
        }
        if typ == 1:
            af, q = vint(b, q)
            info["arch_flags"] = af
        elif typ in (2, 3):
            ff, q = vint(b, q)
            unp, q = vint(b, q)
            attr, q = vint(b, q)
            if ff & 2:
                q += 4
            if ff & 4:
                q += 4
            comp, q = vint(b, q)
            host, q = vint(b, q)
            ns, q = vint(b, q)
            name = b[q : q + ns].decode("utf-8", "replace")
            q += ns
            info.update(
                {
                    "ff": ff,
                    "unp": unp,
                    "attr": attr,
                    "comp": comp,
                    "host": host,
                    "name": name,
                    "is_dir": bool(ff & 1),
                }
            )
        elif typ == 5:
            ef, q = vint(b, q)
            info["end_flags"] = ef
        return info


def list_archive(reader, start_off=8, max_files=300, stop_folders=None, out_path=None, deadline=None, checkpoint=None,
                 quota_window_seconds=0.0, quota_max_delay=25.0):
    files = []
    blocks = []
    off = start_off
    t0 = time.time()
    seen_folders = []
    root = None
    host_error = None
    total = reader.d.total
    last_ck = 0.0
    refusal_records = []
    refusal_started = None
    refusal_delay = 1.0

    def clean_attempt(rec):
        raw = rec.get('attempt_records') or [rec]
        attempt = dict(raw[0])
        for key in ('attempts', 'attempt_records', 'archive_bytes', 'next_off',
                    'first_observed_utc', 'last_observed_utc', 'window_seconds', 'window_complete'):
            attempt.pop(key, None)
        return attempt

    def make_host_error(offset, window_complete):
        last = refusal_records[-1]
        err = dict(last)
        err.update({
            'offset': offset,
            'next_off': offset,
            'archive_bytes': total,
            'attempts': len(refusal_records),
            'attempt_records': refusal_records,
            'first_observed_utc': refusal_records[0]['observed_utc'],
            'last_observed_utc': last['observed_utc'],
            'window_seconds': quota_window_seconds,
            'window_complete': window_complete,
        })
        return err

    def partial():
        return {
            'total': total,
            'root': root,
            'files': files,
            'blocks': blocks,
            'folders_seen': seen_folders,
            'next_off': off,
            'requests': reader.d.requests,
            'elapsed': round(time.time() - t0, 1),
            'host_error': host_error,
        }

    while off < total and len(files) < max_files:
        if deadline and time.time() > deadline:
            print(f"deadline reached at off={off} files={len(files)}", file=sys.stderr)
            break
        while True:
            try:
                info = reader.parse_block(off)
                if refusal_records:
                    print(f"host serving again at off={off} after {len(refusal_records)} refusals "
                          f"over {time.time() - refusal_started:.1f}s", flush=True)
                    refusal_records = []
                    refusal_started = None
                    refusal_delay = 1.0
                break
            except QuotaExceeded as exc:
                rec = clean_attempt(exc.record)
                refusal_records.append(rec)
                now = time.time()
                if refusal_started is None:
                    refusal_started = now
                print(f"host refusal at off={off} attempt={len(refusal_records)} "
                      f"t={now - t0:.1f}s status={rec.get('status')} bytes={rec.get('bytes')} "
                      f"sha256={rec.get('sha256')} title={rec.get('title')!r}", flush=True)
                window_left = quota_window_seconds - (now - refusal_started) if quota_window_seconds > 0 else 0
                deadline_left = (deadline - now) if deadline else float('inf')
                if window_left > 0 and deadline_left > 0:
                    host_error = make_host_error(off, False)
                    if checkpoint:
                        checkpoint(partial(), False)
                    sleep_for = max(0.0, min(refusal_delay, quota_max_delay, window_left, deadline_left))
                    print(f"  waiting {sleep_for:.1f}s before retry", flush=True)
                    time.sleep(sleep_for)
                    refusal_delay = min(quota_max_delay, refusal_delay * 1.8)
                    continue
                window_complete = quota_window_seconds <= 0 or now - refusal_started >= quota_window_seconds
                host_error = make_host_error(off, window_complete)
                print(f"host refusal stopped at off={off}: attempts={host_error['attempts']} "
                      f"window_complete={host_error['window_complete']} status={host_error.get('status')} "
                      f"title={host_error.get('title')!r}", file=sys.stderr, flush=True)
                if checkpoint:
                    checkpoint(partial(), False)
                break
        if host_error is not None:
            break
        blocks.append(info)
        if info["typ"] == 5:
            print("END block at", off)
            break
        if info["typ"] == 1:
            print("main header at", off, "arch_flags", info.get("arch_flags"))
        elif info["typ"] in (2, 3):
            name = info.get("name", "")
            parts = name.split("/")
            if root is None and parts:
                root = parts[0]
            folder = None
            new_folder = False
            if len(parts) >= 3 and parts[1] == "chars":
                folder = parts[2]
                if folder not in seen_folders:
                    seen_folders.append(folder)
                    new_folder = True
                    print(
                        f"folder[{len(seen_folders)}] {folder!r} at off={off} "
                        f"t={time.time()-t0:.1f}s files={len(files)} req={reader.d.requests}",
                        flush=True,
                    )
            if stop_folders and new_folder and len(seen_folders) > stop_folders:
                print("collected folders:", seen_folders[:-1], flush=True)
                break
            files.append(
                {
                    "name": name,
                    "folder": folder,
                    "off": off,
                    "next": info["next"],
                    "size": info["data"],
                    "unp": info.get("unp", 0),
                    "typ": info["typ"],
                    "is_dir": info.get("is_dir", False),
                    "comp": info.get("comp"),
                }
            )
            print(
                f"{len(files):4d} off={off} c={info['data']:>9d} u={info.get('unp',0):>9d} {name[-90:]}",
                flush=True,
            )
        off = info["next"]
        if checkpoint and (time.time() - last_ck >= 5.0):
            checkpoint(partial(), False)
            last_ck = time.time()
    data = {
        "total": total,
        "root": root,
        "files": files,
        "blocks": blocks,
        "folders_seen": seen_folders,
        "next_off": off,
        "requests": reader.d.requests,
        "elapsed": round(time.time() - t0, 1),
        "host_error": host_error,
    }
    if out_path:
        Path(out_path).write_text(json.dumps(data, indent=1))
        print("wrote", out_path, "files", len(files), "requests", reader.d.requests)
    return data


def build_mini(reader, listing, folder, out_path, wanted_ext=None, max_bytes=30 * 1024 * 1024):
    """Build a mini RAR5 with root main header + selected file blocks + end block."""
    blocks = listing["blocks"]
    main = next(b for b in blocks if b["typ"] == 1)
    end = next((b for b in blocks if b["typ"] == 5), None)
    sel = []
    total = 0
    for f in listing["files"]:
        if f.get("folder") != folder or f.get("is_dir"):
            continue
        nm = f["name"].lower()
        if wanted_ext is None or any(nm.endswith(e) for e in wanted_ext):
            blen = f["next"] - f["off"]
            sel.append(f)
            total += blen
    if not sel:
        raise ValueError(f"no files for folder {folder!r}")
    if total > max_bytes:
        raise ValueError(f"folder {folder!r} selected bytes {total} > max {max_bytes}")
    # read signature + main header from remote
    sig = reader.d.fetch(0, 8)
    if sig != b"Rar!\x1a\x07\x01\x00":
        raise ValueError("not RAR5 signature")
    # Minimal clean main header (type=1, flags=0, archive_flags=0). The original
    # main header has an extra area (archive locator) that makes unrar expect
    # the rest of the full 25 GB archive; copying it into a mini archive fails.
    hd = bytes([1, 0, 0])
    body = bytes([len(hd)]) + hd
    main_bytes = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF) + body
    if end:
        end_bytes = reader.d.fetch(end["off"], end["next"] - end["off"])
    else:
        hd = bytes([5, 4, 0])
        body = bytes([len(hd)]) + hd
        end_bytes = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF) + body
    out = bytearray()
    out += sig + main_bytes
    for f in sel:
        blob = reader.d.fetch(f["off"], f["next"] - f["off"])
        out += blob
        print(f"  + {f['name'].split('/')[-1]} {len(blob)} bytes", flush=True)
    out += end_bytes
    Path(out_path).write_bytes(out)
    print("mini", out_path, len(out), "bytes", len(sel), "files")
    return {"mini": str(out_path), "bytes": len(out), "files": [f["name"] for f in sel]}


PACK_EXTS = (".def", ".air", ".sff", ".cns", ".st", ".cmd", ".act")
UNRAR = ROOT / "tools/bin/unrar"


def folder_files(listing, folder):
    return [
        f for f in listing["files"]
        if f.get("folder") == folder and not f.get("is_dir") and f.get("size", 0) > 0
        and any(f["name"].lower().endswith(ext) for ext in PACK_EXTS)
    ]


def extract_folder(nid, total, path, listing, folder, dest_chars, temp_root, max_bytes):
    target = Path(dest_chars) / folder
    all_files = [f for f in listing["files"] if f.get("folder") == folder and not f.get("is_dir")]
    exts = sorted({f["name"].lower().rsplit(".", 1)[-1] for f in all_files if "." in f["name"]})
    if target.is_dir():
        return {"status": "already_extracted", "path": str(target)}
    missing = [e for e in ("def", "air", "sff") if e not in exts]
    if missing:
        return {
            "status": "skipped",
            "reason": f"missing required file(s) {', '.join('.' + e for e in missing)}; observed extensions: {', '.join(exts)}",
        }
    sel = folder_files(listing, folder)
    if not sel:
        return {"status": "skipped", "reason": "no M.U.G.E.N files in folder"}
    blen = sum(f["next"] - f["off"] for f in sel)
    if blen > max_bytes:
        return {"status": "skipped", "reason": f"selected archive blocks {blen} bytes exceed --max-bytes {max_bytes}"}
    work = Path(tempfile.mkdtemp(prefix="drive_mini_", dir=temp_root))
    drive = Drive(nid, total, path)
    reader = Reader(drive)
    try:
        sig = drive.fetch(0, 8)
        if sig != b"Rar!\x1a\x07\x01\x00":
            return {"status": "skipped", "reason": f"not RAR5 signature: {sig.hex()}"}
        hd = bytes([1, 0, 0])
        body = bytes([len(hd)]) + hd
        main_bytes = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF) + body
        hd = bytes([5, 4, 0])
        body = bytes([len(hd)]) + hd
        end_bytes = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF) + body
        mini = bytearray(sig + main_bytes)
        for f in sel:
            mini += drive.fetch(f["off"], f["next"] - f["off"])
        mini += end_bytes
        rar_path = work / "mini.rar"
        rar_path.write_bytes(mini)
        out_dir = work / "out"
        out_dir.mkdir()
        proc = subprocess.run(
            [str(UNRAR), "x", "-inul", "-p-", "-y", str(rar_path), str(out_dir) + os.sep],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode != 0:
            tail = " | ".join((proc.stderr or proc.stdout or "").strip().splitlines()[-3:])[:300]
            return {"status": "skipped", "reason": f"unrar extract failed exit {proc.returncode}: {tail}"}
        matches = [p for p in out_dir.rglob('*') if p.is_dir() and p.name == folder]
        if not matches:
            return {"status": "skipped", "reason": f"unrar exit 0 but extracted folder {folder!r} not found"}
        matches.sort(key=lambda p: (len(p.parts), str(p)))
        dest_chars = Path(dest_chars)
        dest_chars.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(matches[0]), str(target))
        return {"status": "extracted", "bytes": blen, "files": len(sel), "path": str(target)}
    finally:
        drive.close()
        shutil.rmtree(work, ignore_errors=True)


def run_extract(args, nid, total, path):
    listing = json.loads(Path(args.listing).read_text(encoding="utf-8"))
    folders = []
    for f in listing["files"]:
        if f.get("folder") and not f.get("is_dir") and f["folder"] not in folders:
            folders.append(f["folder"])
    state_path = Path(args.state)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = {"archive": ARCHIVE_NAME, "status": {}, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if args.resume and state_path.exists():
        state = json.loads(state_path.read_text())
    lock = threading.Lock()
    temp_root = Path(tempfile.mkdtemp(prefix="drive_extract_"))

    def save():
        state["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        tmp = state_path.with_suffix(state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(state, indent=1))
        tmp.replace(state_path)

    def work(folder):
        if args.resume and folder in state["status"]:
            prev = state["status"][folder]
            reason = str(prev.get("reason", ""))
            if prev.get("status") in ("extracted", "already_extracted"):
                return
            if prev.get("status") == "skipped" and not reason.startswith("extract error") and prev.get("code") != "host_quota_refused":
                return
        t0 = time.time()
        try:
            res = extract_folder(nid, total, path, listing, folder, args.dest, temp_root, args.max_bytes)
        except QuotaExceeded as exc:
            rec = exc.record
            evidence = {
                'http_status': rec.get('status'),
                'title': rec.get('title'),
                'bytes': rec.get('bytes'),
                'sha256': rec.get('sha256'),
                'request_range': rec.get('request_range'),
                'offset': rec.get('offset'),
                'length': rec.get('length'),
                'attempts': rec.get('attempts', 1),
                'first_observed_utc': rec.get('first_observed_utc') or rec.get('observed_utc'),
                'last_observed_utc': rec.get('last_observed_utc') or rec.get('observed_utc'),
                'archive_bytes': total,
                'listing_scope': 'tools/mugen_archives.json',
            }
            res = {
                'status': 'skipped',
                'code': 'host_quota_refused',
                'reason': (f"Google Drive refused archive extraction request HTTP {rec.get('status')} "
                           f"{rec.get('title')!r} for {rec.get('request_range')} after {rec.get('attempts', 1)} "
                           f"attempt(s); observed {rec.get('bytes')} byte HTML refusal, no pack files obtained"),
                'evidence': evidence,
            }
        except Exception as exc:
            res = {"status": "skipped", "reason": f"extract error: {type(exc).__name__}: {exc}"}
        res["seconds"] = round(time.time() - t0, 2)
        with lock:
            state["status"][folder] = res
            save()
            print(f"[{len(state['status'])}/{len(folders)}] {folder}: {res['status']} "
                  f"{res.get('reason') or str(res.get('bytes')) + 'B'} ({res['seconds']}s)", flush=True)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(work, f) for f in folders]
            for fut in concurrent.futures.as_completed(futs):
                fut.result()
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
        with lock:
            state["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            save()
    counts = {}
    for v in state["status"].values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    print("done", counts)


def combine_listing(prev, pass_data, start_off, complete_pass):
    if prev is None:
        data = dict(pass_data)
        data.setdefault('passes', 1 if complete_pass else 0)
        data.setdefault('last_pass_start_off', start_off)
        data.setdefault('last_pass_files', len(pass_data.get('files', [])))
        return data

    def dedupe(items, key_fields):
        seen = set()
        out = []
        for item in items:
            key = tuple(item.get(k) for k in key_fields)
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    files = dedupe(prev.get('files', []) + pass_data.get('files', []), ('name', 'off'))
    blocks = dedupe(prev.get('blocks', []) + pass_data.get('blocks', []), ('typ', 'off'))
    folders = list(prev.get('folders_seen', []))
    for folder in pass_data.get('folders_seen', []):
        if folder not in folders:
            folders.append(folder)
    data = {
        'total': pass_data.get('total', prev.get('total')),
        'root': prev.get('root') or pass_data.get('root'),
        'files': files,
        'blocks': blocks,
        'folders_seen': folders,
        'next_off': max(int(prev.get('next_off', 8)), int(pass_data.get('next_off', 8))),
        'requests': int(prev.get('requests', 0)) + int(pass_data.get('requests', 0)),
        'elapsed': round(float(prev.get('elapsed', 0)) + float(pass_data.get('elapsed', 0)), 1),
        'passes': int(prev.get('passes', 1)) + (1 if complete_pass else 0),
        'last_pass_start_off': start_off,
        'last_pass_files': len(pass_data.get('files', [])),
    }
    host_error = pass_data.get('host_error')
    if host_error is None and int(pass_data.get('next_off', 8)) <= int(prev.get('next_off', 8)):
        host_error = prev.get('host_error')
    if host_error is not None:
        data['host_error'] = host_error
    return data


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    lp = sub.add_parser("list")
    lp.add_argument("--max-files", type=int, default=300)
    lp.add_argument("--stop-folders", type=int, default=0)
    lp.add_argument("--out", required=True)
    lp.add_argument("--minutes", type=float, default=4.0)
    lp.add_argument("--start-off", type=int, default=None)
    lp.add_argument("--merge-existing", action="store_true",
                    help="append blocks from an existing listing at its next_off and extend it (repeatable pass)")
    lp.add_argument("--read-chunk", type=int, default=16384,
                    help="Range window for header parsing while listing (smaller skips file data faster)")
    lp.add_argument("--quota-attempts", type=int, default=6,
                    help="consecutive HTTP 200 quota refusals at one header offset before recording host_error")
    lp.add_argument("--quota-delay", type=float, default=0.5,
                    help="seconds between listing retries after a quota refusal")
    lp.add_argument("--quota-window-seconds", type=float, default=0.0,
                    help="patient per-offset retry window in seconds with exponential backoff before recording host_error")
    lp.add_argument("--quota-max-delay", type=float, default=25.0,
                    help="maximum backoff delay in seconds inside the patient quota window")
    bp = sub.add_parser("mini")
    bp.add_argument("--listing", required=True)
    bp.add_argument("--folder", required=True)
    bp.add_argument("--out", required=True)
    bp.add_argument("--max-bytes", type=int, default=30 * 1024 * 1024)
    ep = sub.add_parser("extract")
    ep.add_argument("--listing", required=True)
    ep.add_argument("--dest", required=True, help="destination chars/ directory")
    ep.add_argument("--state", required=True)
    ep.add_argument("--max-bytes", type=int, default=128 * 1024 * 1024)
    ep.add_argument("--workers", type=int, default=4)
    ep.add_argument("--fetch-attempts", type=int, default=30,
                    help="Range request attempts per pack block before recording a host_quota_refused skip")
    ep.add_argument("--resume", action="store_true")
    for p in (lp, bp, ep):
        p.add_argument('--cookie-file', default='', help='file with NID cookie (Netscape jar or Cookie header)')
        p.add_argument('--cookie', default='', help='NID cookie value or Cookie header')
    args = ap.parse_args()
    archive, file_id, total = archive_meta()
    nid = read_nid(args.cookie_file, args.cookie)
    path = f'/download?id={file_id}&export=download&confirm=t&uuid={UUID}'
    if args.cmd == 'extract':
        Drive.default_attempts = max(1, args.fetch_attempts)
        run_extract(args, nid, total, path)
        return
    d = Drive(nid, total, path)
    if args.cmd == "list":
        d.listing_quota_attempts = max(1, args.quota_attempts)
        d.listing_quota_delay = max(0.0, args.quota_delay)
    chunk = args.read_chunk if args.cmd == "list" else CHUNK
    r = Reader(d, chunk=chunk)
    try:
        if args.cmd == "list":
            deadline = time.time() + args.minutes * 60
            out_path = Path(args.out)
            prev = None
            if args.merge_existing and out_path.exists():
                prev = json.loads(out_path.read_text(encoding='utf-8'))
            start_off = args.start_off
            if start_off is None:
                start_off = int(prev.get('next_off', 8)) if prev else 8
            base_prev = prev

            def write_listing(partial_data, complete_pass):
                data = combine_listing(base_prev, partial_data, start_off, complete_pass)
                tmp = out_path.with_suffix(out_path.suffix + '.tmp')
                tmp.write_text(json.dumps(data, indent=1))
                tmp.replace(out_path)
                return data

            def checkpoint(partial_data, complete_pass):
                data = write_listing(partial_data, complete_pass)
                print(f"checkpoint files={len(data['files'])} folders={len(data.get('folders_seen', []))} "
                      f"next_off={data.get('next_off')} requests={data.get('requests')}",
                      file=sys.stderr, flush=True)

            try:
                pass_data = list_archive(
                    r,
                    start_off=start_off,
                    max_files=args.max_files,
                    stop_folders=args.stop_folders or None,
                    out_path=None,
                    deadline=deadline,
                    checkpoint=checkpoint,
                    quota_window_seconds=max(0.0, args.quota_window_seconds),
                    quota_max_delay=max(0.0, args.quota_max_delay),
                )
            except Exception as exc:
                print(f"listing pass stopped by error at offset {start_off}: {type(exc).__name__}: {exc}",
                      file=sys.stderr, flush=True)
                data = json.loads(out_path.read_text(encoding='utf-8')) if out_path.exists() else None
                if data:
                    data.setdefault('host_error', {
                        'offset': int(data.get('next_off', start_off)),
                        'archive_bytes': total,
                        'next_off': int(data.get('next_off', start_off)),
                        'error': f'{type(exc).__name__}: {exc}',
                    })
                    out_path.write_text(json.dumps(data, indent=1))
                raise
            data = write_listing(pass_data, True)
            print(f"wrote {out_path} files={len(data['files'])} folders={len(data.get('folders_seen', []))} "
                  f"next_off={data.get('next_off')} passes={data.get('passes', 1)} total={data.get('total')}")
            if data.get('host_error'):
                err = data['host_error']
                print(f"host_error at offset {err.get('offset')}: "
                      f"{err.get('title') or err.get('error')} attempts={err.get('attempts')} "
                      f"window_complete={err.get('window_complete')}")
        else:
            listing = json.loads(Path(args.listing).read_text())
            exts = PACK_EXTS
            build_mini(
                r, listing, args.folder, args.out, wanted_ext=exts, max_bytes=args.max_bytes
            )
    finally:
        d.close()


if __name__ == "__main__":
    main()
