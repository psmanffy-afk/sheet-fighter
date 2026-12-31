#!/usr/bin/env python3
"""Repeatable runner for the linked-archive M.U.G.E.N pipeline.

All stage inputs and outputs default to the work directory build/mugen/
(override with --work-dir or --packs-dir); nothing depends on a scratch folder.

Stages:
  list     Remote archive listings (RAR4 header walk + one RAR5 merge pass).
  extract  Stream-extract every listed pack into the pack layout (RAR4/RAR5
           via --access; M.U.G.E.N Archive ZIP member packs from their
           checked-in archive.org listing and PACKSET mirror packs from their
           checked-in mirror listing via tools/fetch_mugenarchive.py).
  import   Build assets/mugen/{sheets,meta,portraits,index.json} + js/mugen-roster.js.
  inventory Rebuild tools/mugen_listed_packs.json and tools/mugen_inventory.json from raw
           listings (work/listings if present, else checked-in tools/listings) + manifest + skip reasons.
  proof    Rebuild the paginated pose proof sheets in shots/mugen/ (13 atlas rows +
           derived intro/crouch/run poses).
  live     Run the live browser harness for M.U.G.E.N fighters missing from
           shots/mugen/live-results.json and for roster fighters missing from
           the persistent intro/crouch/run pose_results lists (M.U.G.E.N in
           shots/mugen/live-results.json, KOFA in shots/kofa/live-results.json,
           SFA3 in shots/sfa/live-results.json), or merge --live-input attack
           rows produced through the preview-browser export, then validate JPEG
           uploads.
  verify   Check the KOFA/SFA3 locks, exact M.U.G.E.N manifest, fallback-free
           sprites/poses, and all live browser proof rows plus live pose proof
           rows (intro/crouch/run rendered frames) for all 1,778 fighters.

Archive metadata (URL/format/origin) is read only from tools/mugen_archives.json.
Per-archive listed/attempted/added/skipped accounting lives in
tools/mugen_inventory.json.

Secrets are never stored in the repo. Pass --access /path/access.json for the
list/extract stages, shaped like:
  {
    "rar4": {
      "put in chars².rar": {"url_file": "/path/url.txt", "cookie_file": "/path/cookie.txt", "ua_file": "/path/ua.txt"},
      "chars.rar": {"url_file": "/path/url2.txt", "cookie_file": "/path/cookie.txt", "ua_file": "/path/ua.txt"}
    },
    "drive": {"cookie_file": "/path/drive_nid.txt"}
  }
Alternatively MediaFire direct URLs/cookies can be passed in that file and the
Drive NID via MUGEN_DRIVE_NID. The live stage launches the installed Playwright Chromium with the checked-in
runtime libraries and fonts in tools/browser_libs/ (no system packages needed).
`--live-input` can merge rows from the preview-browser export instead.

Examples:
  python3 tools/run_mugen_pipeline.py --stages list,extract --access /path/access.json
  python3 tools/run_mugen_pipeline.py --stages import,proof,verify --packs-dir build/mugen/extracted
  python3 tools/run_mugen_pipeline.py --stages live,verify --port 3000
  python3 tools/run_mugen_pipeline.py --stages verify
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
REGISTRY = TOOLS / 'mugen_archives.json'
CATALOG = ROOT / 'assets/mugen/index.json'
LIVE_RESULTS = ROOT / 'shots/mugen/live-results.json'
KOFA_CATALOG = ROOT / 'assets/kofa/index.json'
KOFA_LIVE_RESULTS = ROOT / 'shots/kofa/live-results.json'
SFA_LIVE_RESULTS = ROOT / 'shots/sfa/live-results.json'
SFA_DATA_JS = ROOT / 'js/data.js'
LIVE_DIRS = {
    'mugen': ROOT / 'shots/mugen/live',
    'kofa': ROOT / 'shots/kofa/live',
    'sfa': ROOT / 'shots/sfa/live',
}
POSE_LIVE_FILES = {
    'mugen': LIVE_RESULTS,
    'kofa': KOFA_LIVE_RESULTS,
    'sfa': SFA_LIVE_RESULTS,
}
RELAY_PREFIXES = {'mugen': 'mugen-live', 'kofa': 'kofa-live', 'sfa': 'sfa-live'}
RAR4_LISTINGS = {
    'put in chars².rar': 'rar4_put_in_chars2.json',
    'chars.rar': 'rar4_chars.json',
}
DRIVE_LISTING = 'drive_r5.json'
ALL_STAGES = ('list', 'extract', 'import', 'inventory', 'proof', 'live', 'verify')


def log(msg):
    print(f'[pipeline] {msg}', flush=True)


def run(cmd):
    log('+ ' + ' '.join(str(x) for x in cmd))
    subprocess.run([str(x) for x in cmd], cwd=ROOT, check=True)


def load_access(path):
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding='utf-8'))


def add_io_args(cmd, conf, include_ua=False):
    mapping = [('url', '--url'), ('url_file', '--url-file'), ('cookie', '--cookie'), ('cookie_file', '--cookie-file')]
    if include_ua:
        mapping += [('ua', '--ua'), ('ua_file', '--ua-file')]
    for key, flag in mapping:
        value = conf.get(key)
        if value:
            cmd += [flag, str(value)]
    return cmd


def archives_by_format(fmt):
    data = json.loads(REGISTRY.read_text(encoding='utf-8'))
    return [a for a in data['archives'] if a['format'] == fmt]


def stage_list(args, work, access):
    listings = work / 'listings'
    listings.mkdir(parents=True, exist_ok=True)
    rar4_access = access.get('rar4', {})
    for archive in archives_by_format('RAR4'):
        name = archive['name']
        conf = rar4_access.get(name)
        if not conf or not (conf.get('url') or conf.get('url_file')):
            raise SystemExit(
                f'list stage needs MediaFire direct URL for {name!r} in --access under rar4.{name} '
                '(url or url_file; optional cookie/cookie_file/ua/ua_file)')
        out = listings / RAR4_LISTINGS.get(name, f"rar4_{abs(hash(name))}.json")
        cmd = [sys.executable, TOOLS / 'fetch_mugen_archives.py', 'list-rar4',
               '--archive', name, '--out', out]
        add_io_args(cmd, conf, include_ua=True)
        run(cmd)
    drive_conf = access.get('drive', {})
    drive_out = listings / DRIVE_LISTING
    pass_minutes = args.drive_minutes
    if args.drive_quota_window > 0 and pass_minutes * 60 <= args.drive_quota_window:
        pass_minutes = (args.drive_quota_window + 60.0) / 60.0
        log(f'list: extending Drive pass window to {pass_minutes:.1f} min for the '
            f'{args.drive_quota_window:.0f}s patient quota window')
    pass_no = 0
    while True:
        pass_no += 1
        cmd = [sys.executable, TOOLS / 'fetch_drive_r5.py', 'list',
               '--out', drive_out, '--merge-existing',
               '--minutes', pass_minutes, '--max-files', args.drive_max_files,
               '--read-chunk', args.drive_read_chunk,
               '--quota-attempts', args.drive_quota_attempts,
               '--quota-delay', args.drive_quota_delay,
               '--quota-window-seconds', args.drive_quota_window,
               '--quota-max-delay', args.drive_quota_max_delay]
        add_io_args(cmd, drive_conf)
        run(cmd)
        data = json.loads(drive_out.read_text(encoding='utf-8'))
        next_off = int(data.get('next_off', 0))
        total = int(data.get('total', 0))
        log(f'Drive listing pass {pass_no}: files={len(data.get("files", []))} '
            f'folders={len(data.get("folders_seen", []))} next_off={next_off}/{total}')
        if data.get('host_error'):
            err = data['host_error']
            log(f"Drive host refusal recorded at byte {err.get('offset')}: "
                f"status={err.get('status')} title={err.get('title')!r} attempts={err.get('attempts')}")
            break
        if next_off >= total:
            log('Drive listing reached archive end')
            break
        if args.drive_max_passes and pass_no >= args.drive_max_passes:
            log(f'stopping Drive listing after --drive-max-passes={args.drive_max_passes} at offset {next_off}')
            break


def stage_extract(args, work, access, packs):
    listings = work / 'listings'
    states = work / 'states'
    states.mkdir(parents=True, exist_ok=True)
    rar4_access = access.get('rar4', {})
    for archive in archives_by_format('RAR4'):
        name = archive['name']
        listing = listings / RAR4_LISTINGS.get(name, '')
        if not listing.exists():
            raise SystemExit(f'missing RAR4 listing {listing}; run the list stage first')
        conf = rar4_access.get(name)
        if not conf:
            raise SystemExit(f'extract stage needs access entry rar4.{name!r} in --access')
        if name == 'chars.rar':
            dest = packs / 'chars_raw' / 'chars'
        else:
            dest = packs / 'put in chars²'
        cmd = [sys.executable, TOOLS / 'fetch_mugen_archives.py', 'extract-rar4',
               '--archive', name, '--listing', listing, '--dest', dest,
               '--state', states / f'rar4_{RAR4_LISTINGS.get(name, "archive").replace(".json", "")}.json',
               '--resume', '--workers', args.extract_workers]
        add_io_args(cmd, conf, include_ua=True)
        run(cmd)
    drive_listing = listings / DRIVE_LISTING
    if not drive_listing.exists():
        raise SystemExit(f'missing Drive listing {drive_listing}; run the list stage first')
    drive_conf = access.get('drive', {})
    cmd = [sys.executable, TOOLS / 'fetch_drive_r5.py', 'extract',
           '--listing', drive_listing,
           '--dest', packs / 'drive_raw' / 'drive' / 'chars',
           '--state', states / 'drive_extract.json',
           '--resume', '--workers', args.drive_workers]
    add_io_args(cmd, drive_conf)
    run(cmd)
    for archive in archives_by_format('ZIP') + archives_by_format('PACKSET'):
        name = archive['name']
        listing_file = archive.get('listing_file')
        if not listing_file:
            raise SystemExit(f'{archive["format"]} archive {name!r} has no listing_file in tools/mugen_archives.json')
        zip_listing = listings / listing_file
        if not zip_listing.exists():
            zip_listing = TOOLS / 'listings' / listing_file
        if not zip_listing.exists():
            raise SystemExit(f'missing checked-in ZIP listing for {name!r}')
        run([sys.executable, TOOLS / 'fetch_mugenarchive.py',
             '--listing', zip_listing, '--dest', packs / 'mugenarchive'])


def stage_import(args, packs):
    cmd = [sys.executable, TOOLS / 'import_mugen.py', '--packs-dir', packs]
    if args.force_import:
        cmd.append('--force')
    run(cmd)


def stage_inventory(work):
    cmd = [sys.executable, TOOLS / 'build_mugen_inventory.py']
    listings = work / 'listings'
    zip_listings = [a['listing_file'] for a in archives_by_format('ZIP') + archives_by_format('PACKSET')]
    raw_names = (*RAR4_LISTINGS.values(), DRIVE_LISTING, *zip_listings)
    raw_files = [listings / name for name in raw_names]
    checked_in = TOOLS / 'listings'
    if all(p.exists() for p in raw_files):
        cmd += ['--raw-listings-dir', listings]
        log(f'inventory: rebuilding listed packs from raw listings in {listings}')
    elif all((checked_in / name).exists() for name in raw_names):
        cmd += ['--raw-listings-dir', checked_in]
        log(f'inventory: rebuilding listed packs from checked-in raw listings in {checked_in}')
    else:
        raise SystemExit(f'inventory: raw listings not found in {listings} or {checked_in}')
    run(cmd)


def stage_proof():
    run([sys.executable, TOOLS / 'make_mugen_sheets.py'])


def server_ready(base_url):
    try:
        with urllib.request.urlopen(base_url.rstrip('/') + '/assets/mugen/index.json', timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def cleanup_live_relay_jsons():
    for collection, relay_dir in LIVE_DIRS.items():
        if not relay_dir.exists():
            continue
        prefix = RELAY_PREFIXES[collection]
        for pattern in (f'{prefix}-results-*.json', f'{prefix}-poses-*.json'):
            for path in relay_dir.glob(pattern):
                path.unlink()


def load_collection_records(collection):
    if collection == 'sfa':
        data_js = SFA_DATA_JS.read_text(encoding='utf-8')
        m = re.search(r'const SFA_ROSTER = \[(.*?)\n\];', data_js, re.S)
        assert m, 'SFA_ROSTER block not found in js/data.js'
        records = []
        for block in re.split(r'\n  \{\n', m.group(1))[1:]:
            fid = re.search(r"^\s+id: '([^']+)',", block, re.M)
            name = re.search(r"^\s+name: '([^']+)',", block, re.M)
            assert fid and name, 'incomplete SFA_ROSTER entry'
            records.append({'id': fid.group(1), 'name': name.group(1)})
        assert len(records) == 5, f'SFA_ROSTER parse found {len(records)} fighters'
        return records
    catalog_path = CATALOG if collection == 'mugen' else KOFA_CATALOG
    chars = json.loads(catalog_path.read_text(encoding='utf-8'))['characters']
    return [{'id': c['id'], 'name': c['name']} for c in chars]


def stage_live(args, work):
    work.mkdir(parents=True, exist_ok=True)
    mugen_catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    existing = json.loads(LIVE_RESULTS.read_text(encoding='utf-8')) if LIVE_RESULTS.exists() else {'results': []}
    have = {r['fighter'] for r in existing.get('results', [])}
    live_targets = [{'id': c['id'], 'name': c['name']} for c in mugen_catalog['characters'] if c['id'] not in have]
    pose_targets_by_collection = {}
    for collection in ('mugen', 'kofa', 'sfa'):
        records = load_collection_records(collection)
        live_path = POSE_LIVE_FILES[collection]
        doc = existing if collection == 'mugen' else (
            json.loads(live_path.read_text(encoding='utf-8')) if live_path.exists() else {})
        have_pose = {r['fighter'] for r in doc.get('pose_results', []) if r.get('verdict') == 'MATCH'}
        targets = [rec for rec in records if rec['id'] not in have_pose]
        if targets:
            pose_targets_by_collection[collection] = targets
    if not live_targets and not pose_targets_by_collection:
        cleanup_live_relay_jsons()
        log(f'live stage: all {sum(len(v) for v in (load_collection_records(c) for c in ("mugen", "kofa", "sfa")))} '
            'roster fighters already have live/pose proof rows')
        return
    if args.live_input:
        if pose_targets_by_collection:
            missing = ', '.join(f'{k}={len(v)}' for k, v in pose_targets_by_collection.items())
            raise SystemExit(
                f'live stage: intro/crouch/run pose proof rows are missing ({missing}); '
                '--live-input only merges attack rows; run without --live-input to capture '
                'pose proof in the browser')
        merge_cmd = [sys.executable, TOOLS / 'merge_mugen_live.py']
        for path in args.live_input:
            merge_cmd += ['--results', path]
        if args.live_elapsed is not None:
            merge_cmd += ['--elapsed', args.live_elapsed]
        try:
            run(merge_cmd)
        finally:
            cleanup_live_relay_jsons()
        return
    base_url = args.base_url or f'http://127.0.0.1:{args.port}/'
    proc = None
    if not server_ready(base_url):
        if args.no_server:
            raise SystemExit(f'live stage: server not reachable at {base_url}')
        log_file = open(work / 'server.log', 'ab')
        proc = subprocess.Popen([sys.executable, TOOLS / 'mugen_server.py', '--port', str(args.port)],
                                cwd=ROOT, stdout=log_file, stderr=subprocess.STDOUT)
        for _ in range(50):
            if server_ready(base_url):
                break
            time.sleep(0.2)
        else:
            proc.terminate()
            raise SystemExit(f'live stage: server did not start on {base_url}')
    try:
        try:
            t0 = time.time()
            merge_cmd = [sys.executable, TOOLS / 'merge_mugen_live.py']
            if live_targets:
                ids_path = work / 'live_ids.json'
                out_path = work / 'live-new.json'
                ids_path.write_text(json.dumps(live_targets, indent=1), encoding='utf-8')
                run(['node', TOOLS / 'run_mugen_live.mjs', '--base-url', base_url,
                     '--ids-file', ids_path, '--out', out_path, '--run-id', 'pipeline'])
                merge_cmd += ['--results', out_path]
            for collection, targets in pose_targets_by_collection.items():
                suffix = '' if collection == 'mugen' else f'-{collection}'
                pose_ids = work / f'live-pose-ids{suffix}.json'
                pose_out = work / f'live-poses-new{suffix}.json'
                pose_ids.write_text(json.dumps(targets, indent=1), encoding='utf-8')
                run(['node', TOOLS / 'run_mugen_live.mjs', '--poses', '--collection', collection,
                     '--base-url', base_url, '--ids-file', pose_ids, '--out', pose_out,
                     '--run-id', f'pipeline-poses{suffix}'])
                if collection == 'mugen':
                    merge_cmd += ['--pose-results', pose_out]
                else:
                    run([sys.executable, TOOLS / 'merge_mugen_live.py', '--pose-collection', collection,
                         '--pose-results', pose_out])
            elapsed = time.time() - t0
        finally:
            if proc is not None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if live_targets or 'mugen' in pose_targets_by_collection:
            if live_targets or args.live_elapsed is not None:
                merge_cmd += ['--elapsed', args.live_elapsed if args.live_elapsed is not None else elapsed]
            run(merge_cmd)
    finally:
        cleanup_live_relay_jsons()


def stage_verify():
    for name in ('verify_kofa_roster.py', 'verify_mugen_roster.py', 'verify_live_results.py'):
        run([sys.executable, TOOLS / name])
    node = subprocess.run(['node', '--check', str(TOOLS / 'mugen_live_harness.js')], cwd=ROOT)
    if node.returncode != 0:
        raise SystemExit('mugen_live_harness.js syntax check failed')
    node2 = subprocess.run(['node', '--check', str(TOOLS / 'run_mugen_live.mjs')], cwd=ROOT)
    if node2.returncode != 0:
        raise SystemExit('run_mugen_live.mjs syntax check failed')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--stages', default='verify', help='comma-separated: list,extract,import,proof,live,verify (or all)')
    ap.add_argument('--work-dir', type=Path, default=ROOT / 'build/mugen')
    ap.add_argument('--packs-dir', type=Path, default=None,
                    help='extracted pack directory (default: <work-dir>/extracted)')
    ap.add_argument('--access', type=Path, default=None, help='JSON file with short-lived host URLs/cookies')
    ap.add_argument('--extract-workers', type=int, default=8)
    ap.add_argument('--drive-workers', type=int, default=4)
    ap.add_argument('--drive-minutes', type=float, default=4.0)
    ap.add_argument('--drive-max-files', type=int, default=3000)
    ap.add_argument('--drive-max-passes', type=int, default=0,
                    help='0 = keep resuming Drive listing passes until archive end (or a host error)')
    ap.add_argument('--drive-read-chunk', type=int, default=262144,
                    help='Range window for the Drive RAR5 header listing')
    ap.add_argument('--drive-quota-attempts', type=int, default=6,
                    help='consecutive Google Drive quota HTML refusals at one offset before recording host_error')
    ap.add_argument('--drive-quota-delay', type=float, default=0.5,
                    help='delay in seconds between Drive quota retries')
    ap.add_argument('--drive-quota-window', type=float, default=0.0,
                    help='patient per-offset Drive quota retry window in seconds (exponential backoff)')
    ap.add_argument('--drive-quota-max-delay', type=float, default=25.0,
                    help='maximum backoff delay in seconds inside the Drive quota window')
    ap.add_argument('--force-import', action='store_true')
    ap.add_argument('--port', type=int, default=3000)
    ap.add_argument('--base-url', default='')
    ap.add_argument('--no-server', action='store_true')
    ap.add_argument('--live-elapsed', type=float, default=None)
    ap.add_argument('--live-input', action='append', default=[],
                    help='precomputed new live attack rows JSON from the preview-browser path (repeatable; skips local Playwright CLI; pose proof rows still need the local browser harness)')
    args = ap.parse_args()

    stages = list(ALL_STAGES) if args.stages.strip() == 'all' else [s.strip() for s in args.stages.split(',') if s.strip()]
    unknown = [s for s in stages if s not in ALL_STAGES]
    if unknown:
        raise SystemExit(f'unknown stages: {unknown}; choose from {ALL_STAGES}')
    work = args.work_dir.resolve()
    packs = (args.packs_dir or (work / 'extracted')).resolve()
    access = load_access(args.access)
    for stage in stages:
        log(f'stage: {stage}')
        if stage == 'list':
            stage_list(args, work, access)
        elif stage == 'extract':
            stage_extract(args, work, access, packs)
        elif stage == 'import':
            stage_import(args, packs)
        elif stage == 'inventory':
            stage_inventory(work)
        elif stage == 'proof':
            stage_proof()
        elif stage == 'live':
            stage_live(args, work)
        elif stage == 'verify':
            stage_verify()
    log('done')


if __name__ == '__main__':
    main()
