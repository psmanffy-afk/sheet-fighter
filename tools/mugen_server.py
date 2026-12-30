#!/usr/bin/env python3
"""Static game server with a same-origin upload relay for the live harness.

The browser can fetch archive ranges from archive hosts, while the live harness
posts screenshots and progress JSON back to `/__relay?name=...&collection=...`.
With no `--relay-dir` override, the relay routes each collection to its
checked-in live proof folder:

  mugen -> shots/mugen/live
  kofa  -> shots/kofa/live
  sfa   -> shots/sfa/live

An explicit `--relay-dir` sends every collection to that directory (handy for
isolated tests). No scratch directory is required.

Usage:
  python3 tools/mugen_server.py --port 3000            # serve repo root on 0.0.0.0
"""
import argparse
import json
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r'^[A-Za-z0-9_.-]+$')
RELAY_DIRS = {
    'mugen': ROOT / 'shots/mugen/live',
    'kofa': ROOT / 'shots/kofa/live',
    'sfa': ROOT / 'shots/sfa/live',
}


class Handler(SimpleHTTPRequestHandler):
    relay_dir = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _relay_base(self, qs):
        collection = qs.get('collection', ['mugen'])[0]
        if collection not in RELAY_DIRS:
            return None
        if self.relay_dir is not None:
            return self.relay_dir
        return RELAY_DIRS[collection]

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/__relay/status':
            qs = parse_qs(parsed.query)
            name = qs.get('name', [''])[0]
            if not NAME_RE.match(name):
                return self._json(400, {'error': 'bad name'})
            base = self._relay_base(qs)
            if base is None:
                return self._json(400, {'error': 'bad collection'})
            target = base / name
            return self._json(200, {'size': target.stat().st_size if target.exists() else 0})
        return super().do_GET()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if parsed.path == '/__relay/status':
            return self.do_GET()
        return super().do_HEAD()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != '/__relay':
            return self._json(404, {'error': 'not found'})
        qs = parse_qs(parsed.query)
        name = qs.get('name', [''])[0]
        if not NAME_RE.match(name):
            return self._json(400, {'error': 'bad name'})
        base = self._relay_base(qs)
        if base is None:
            return self._json(400, {'error': 'bad collection'})
        try:
            offset = int(qs.get('offset', ['-1'])[0])
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self._json(400, {'error': 'bad offset/length'})
        if offset < 0 or length < 0 or length > 32 * 1024 * 1024:
            return self._json(400, {'error': 'bad range'})
        base.mkdir(parents=True, exist_ok=True)
        target = base / name
        if offset == 0 and qs.get('truncate', ['0'])[0] == '1' and target.exists():
            target.unlink()
        current = target.stat().st_size if target.exists() else 0
        if offset != current:
            return self._json(409, {'error': 'offset mismatch', 'size': current})
        remaining = length
        with target.open('ab') as fh:
            while remaining > 0:
                block = self.rfile.read(min(1024 * 1024, remaining))
                if not block:
                    break
                fh.write(block)
                remaining -= len(block)
        if remaining:
            return self._json(400, {'error': 'short body', 'remaining': remaining})
        return self._json(200, {'ok': True, 'size': offset + length})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=3000)
    ap.add_argument('--relay-dir', default=None,
                    help='override every collection upload into this directory')
    args = ap.parse_args()
    if args.relay_dir is not None:
        Handler.relay_dir = Path(args.relay_dir)
        Handler.relay_dir.mkdir(parents=True, exist_ok=True)
        relay_note = f'override {Handler.relay_dir}'
    else:
        for base in RELAY_DIRS.values():
            base.mkdir(parents=True, exist_ok=True)
        relay_note = ', '.join(f'{k}={v}' for k, v in RELAY_DIRS.items())
    server = ThreadingHTTPServer(('0.0.0.0', args.port), Handler)
    print(f'serving {ROOT} on 0.0.0.0:{args.port}; relay dirs {relay_note}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
