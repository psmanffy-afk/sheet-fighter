#!/usr/bin/env python3
"""Merge live browser proof rows into the persistent live proof files.

M.U.G.E.N (default, `--pose-collection mugen`):
  `shots/mugen/live-results.json` preserves the earlier rows in `results` and
  keeps one MATCH attack row per catalog fighter (three 640x360 JPEGs for
  idle/special/super in `shots/mugen/live/`). Its top-level `pose_results` list
  holds intro/crouch/run pose proof rows with three JPEGs per fighter.
KOFA (`--pose-collection kofa`):
  `shots/kofa/live-results.json` holds one intro/crouch/run pose proof row per
  KOFA fighter in `pose_results`, with JPEGs in `shots/kofa/live/`.
SFA3 (`--pose-collection sfa`):
  `shots/sfa/live-results.json` keeps its legacy `results` rows unchanged and
  adds one intro/crouch/run pose proof row per SFA3 fighter in `pose_results`,
  with JPEGs in `shots/sfa/live/`.

Existing MATCH pose rows are preserved byte-for-value; missing or non-MATCH
pose rows can be replaced by a newly captured MATCH row. Rows follow catalog
order. Relay JSON files in the collection live folder are removed after the
inputs are read so the standalone CLI-and-merge flow leaves only images. Every
fighter in the selected collection must end up with a MATCH pose row (run
captures are all-or-nothing for the three poses) before verification passes.

Usage:
  python3 tools/merge_mugen_live.py --results build/mugen/live-new.json
  python3 tools/merge_mugen_live.py --pose-results build/mugen/live-poses-new.json
  python3 tools/merge_mugen_live.py --pose-collection kofa --pose-results build/kofa/live-poses-new.json
  python3 tools/merge_mugen_live.py --pose-collection sfa --pose-results build/sfa/live-poses-new.json
  python3 tools/merge_mugen_live.py --results work/a.json --results work/b.json --elapsed 123
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'assets/mugen/index.json'
LIVE = ROOT / 'shots/mugen/live-results.json'
LIVE_DIR = ROOT / 'shots/mugen/live'
KOFA_CATALOG = ROOT / 'assets/kofa/index.json'
KOFA_LIVE = ROOT / 'shots/kofa/live-results.json'
KOFA_LIVE_DIR = ROOT / 'shots/kofa/live'
SFA_JS = ROOT / 'js/data.js'
SFA_LIVE = ROOT / 'shots/sfa/live-results.json'
SFA_LIVE_DIR = ROOT / 'shots/sfa/live'
KOFA_ROSTER = ROOT / 'js/kofa-roster.js'
ENGINE = 'js/data.js RULES + live browser preview'
METHOD = ('Live browser on the preview server: search card by roster id, click card, skip intro with '
          'match.startFight(), read idle pose, press all six normal keys, enter QCF+HP for special and '
          'double-QCF+HP for super, read attack/meter/damage, capture canvas JPEGs for pose/special/super.')
POSE_METHOD = ('Live browser on the preview server: search card by roster id, click card, verify round-start '
               'intro (Match.resetRound() then Match.startFight()), hold KeyS for crouch, hold KeyD through 24 '
               'walk ticks into run; record state/anim/frame/walkT ticks and every rendered player-one drawImage '
               'atlas frame, then capture canvas JPEGs for intro/crouch/run.')
LIVE_DIRS = {'mugen': LIVE_DIR, 'kofa': KOFA_LIVE_DIR, 'sfa': SFA_LIVE_DIR}
LIVE_FILES = {'mugen': LIVE, 'kofa': KOFA_LIVE, 'sfa': SFA_LIVE}
RELAY_PREFIXES = {'mugen': 'mugen-live', 'kofa': 'kofa-live', 'sfa': 'sfa-live'}


def load_kofa_count():
    lines = KOFA_ROSTER.read_text(encoding='utf-8').splitlines()
    body = [line for line in lines if line.strip() and not line.lstrip().startswith('//')]
    prefix = 'export const KOFA_ROSTER = '
    assert len(body) == 1 and body[0].startswith(prefix) and body[0].endswith(';')
    return len(json.loads(body[0][len(prefix):-1]))


def load_sfa_records():
    data_js = SFA_JS.read_text(encoding='utf-8')
    m = re.search(r'const SFA_ROSTER = \[(.*?)\n\];', data_js, re.S)
    assert m, 'SFA_ROSTER block not found in js/data.js'
    blocks = re.split(r'\n  \{\n', m.group(1))[1:]
    records = []
    for block in blocks:
        fid = re.search(r"^\s+id: '([^']+)',", block, re.M)
        name = re.search(r"^\s+name: '([^']+)',", block, re.M)
        meta = re.search(r"^\s+meta: '([^']+)',", block, re.M)
        assert fid and name and meta, 'incomplete SFA_ROSTER entry'
        records.append({'id': fid.group(1), 'name': name.group(1), 'meta': meta.group(1)})
    assert len(records) == 5, f'SFA_ROSTER parse found {len(records)} fighters'
    return records


def cleanup_relay_jsons(collection):
    prefix = RELAY_PREFIXES[collection]
    relay_dir = LIVE_DIRS[collection]
    if not relay_dir.exists():
        return
    for pattern in (f'{prefix}-results-*.json', f'{prefix}-poses-*.json'):
        for relay_path in relay_dir.glob(pattern):
            relay_path.unlink()


def merge_pose_rows(old_doc, records, incoming_paths):
    by_id = {rec['id']: rec for rec in records}
    old_pose_rows = old_doc.get('pose_results', [])
    old_pose_by_id = {}
    for row in old_pose_rows:
        fid = row.get('fighter')
        assert fid in by_id, f'existing pose row id not in catalog: {fid!r}'
        assert fid not in old_pose_by_id, f'duplicate existing pose row: {fid}'
        old_pose_by_id[fid] = row

    pose_new_by_id = {}
    pose_incoming = 0
    for path in incoming_paths:
        rows = json.loads(Path(path).read_text(encoding='utf-8'))
        if isinstance(rows, dict):
            rows = rows.get('pose_results', [])
        for row in rows:
            fid = row.get('fighter')
            if fid not in by_id:
                print(f'skip unknown pose row id: {fid!r}', file=sys.stderr)
                continue
            if fid in old_pose_by_id and old_pose_by_id[fid].get('verdict') == 'MATCH':
                # Earlier MATCH pose proof rows stay exactly as recorded.
                continue
            pose_incoming += 1
            prev = pose_new_by_id.get(fid)
            if prev is None or (row.get('verdict') == 'MATCH' and prev.get('verdict') != 'MATCH'):
                pose_new_by_id[fid] = row

    merged_pose = []
    for rec in records:
        fid = rec['id']
        old = old_pose_by_id.get(fid)
        if old is not None and old.get('verdict') == 'MATCH':
            merged_pose.append(old)
        elif fid in pose_new_by_id:
            merged_pose.append(pose_new_by_id[fid])
        elif old is not None:
            merged_pose.append(old)
    pose_present = {r['fighter'] for r in merged_pose}
    assert len(merged_pose) == len(pose_present), 'duplicate fighter rows in merged pose results'
    pose_bad = [r['fighter'] for r in merged_pose if r.get('verdict') != 'MATCH']
    pose_missing = [rec['id'] for rec in records if rec['id'] not in pose_present]
    return old_pose_rows, merged_pose, pose_bad, pose_missing, pose_incoming


def merge_pose_collection(collection, args):
    if args.results:
        raise SystemExit(f'--results is not supported for {collection}; only pose proof rows exist')
    if collection == 'kofa':
        records = json.loads(KOFA_CATALOG.read_text(encoding='utf-8'))['characters']
    else:
        records = load_sfa_records()
    target = LIVE_FILES[collection]
    if target.exists():
        doc = json.loads(target.read_text(encoding='utf-8'))
    elif collection == 'kofa':
        doc = {
            'generated': datetime.date.today().isoformat(),
            'engine': ENGINE,
            'collection': 'kofa',
            'pose_method': POSE_METHOD,
            'pose_results': [],
        }
    else:
        raise SystemExit(f'missing SFA3 live proof file: {target}')
    old_pose_rows, merged_pose, pose_bad, pose_missing, pose_incoming = merge_pose_rows(
        doc, records, args.pose_results)
    doc['pose_results'] = merged_pose
    doc['pose_method'] = POSE_METHOD
    if collection == 'kofa':
        doc['collection'] = 'kofa'
        doc['pose_collection'] = 'kofa'
        doc['roster_count'] = len(records)
        doc['kofa_count'] = len(records)
    else:
        doc['pose_collection'] = 'sfa'
        doc['pose_roster_count'] = len(records)
    today = datetime.date.today().isoformat()
    if collection == 'kofa':
        if pose_incoming:
            doc['generated'] = today
        doc.setdefault('generated', today)
    if pose_incoming or 'pose_generated' not in doc:
        doc['pose_generated'] = today
    cleanup_relay_jsons(collection)
    jpgs = len(list(LIVE_DIRS[collection].glob('*.jpg')))
    if collection == 'kofa':
        doc['uploads'] = {'pending': 0, 'done': jpgs, 'errors': []}
    target.write_text(json.dumps(doc, indent=1) + '\n', encoding='utf-8')
    print(f'merged {collection} live pose rows: {len(old_pose_rows)} existing + '
          f'{len(merged_pose) - len(old_pose_rows)} new = {len(merged_pose)} of {len(records)} '
          f'{collection} fighters ({pose_incoming} incoming rows); shots={jpgs}')
    if pose_bad:
        print(f'FAIL: {len(pose_bad)} non-MATCH {collection} pose rows: {pose_bad[:10]}', file=sys.stderr)
    if pose_missing:
        print(f'MISSING: {len(pose_missing)} {collection} pose proof rows: {pose_missing[:10]}', file=sys.stderr)
    if (pose_bad or pose_missing) and not args.allow_incomplete:
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--results', action='append', default=[], help='new M.U.G.E.N live result JSON file (repeatable)')
    ap.add_argument('--pose-results', action='append', default=[],
                    help='new live pose proof JSON file (repeatable)')
    ap.add_argument('--pose-collection', choices=('mugen', 'kofa', 'sfa'), default='mugen',
                    help='collection that owns the pose proof rows (default mugen)')
    ap.add_argument('--live', type=Path, default=None,
                    help='override the target live proof file (M.U.G.E.N default)')
    ap.add_argument('--catalog', type=Path, default=None,
                    help='override the M.U.G.E.N catalog (default assets/mugen/index.json)')
    ap.add_argument('--elapsed', type=float, default=None)
    ap.add_argument('--allow-incomplete', action='store_true')
    args = ap.parse_args()

    if args.pose_collection != 'mugen':
        if args.live is not None or args.catalog is not None:
            raise SystemExit('--live/--catalog overrides are only supported for the M.U.G.E.N collection')
        return merge_pose_collection(args.pose_collection, args)

    catalog_path = args.catalog or CATALOG
    live_path = args.live or LIVE
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    chars = catalog['characters']
    by_id = {c['id']: c for c in chars}
    if live_path.exists():
        live_doc = json.loads(live_path.read_text(encoding='utf-8'))
    else:
        live_doc = {
            'generated': datetime.date.today().isoformat(),
            'engine': ENGINE,
            'method': METHOD,
            'roster_count': 5 + load_kofa_count() + len(chars),
            'mugen_count': len(chars),
            'elapsed_seconds': 0,
            'uploads': {'pending': 0, 'done': 0, 'errors': []},
            'results': [],
        }
    old_rows = live_doc.get('results', [])
    old_by_id = {}
    for row in old_rows:
        fid = row.get('fighter')
        assert fid in by_id, f'existing live row id not in catalog: {fid!r}'
        assert fid not in old_by_id, f'duplicate existing live row: {fid}'
        old_by_id[fid] = row

    new_by_id = {}
    incoming = 0
    for path in args.results:
        rows = json.loads(Path(path).read_text(encoding='utf-8'))
        if isinstance(rows, dict):
            rows = rows.get('results', [])
        for row in rows:
            fid = row.get('fighter')
            if fid not in by_id:
                print(f'skip unknown live row id: {fid!r}', file=sys.stderr)
                continue
            if fid in old_by_id:
                # Earlier proof rows stay exactly as recorded.
                continue
            incoming += 1
            prev = new_by_id.get(fid)
            if prev is None or (row.get('verdict') == 'MATCH' and prev.get('verdict') != 'MATCH'):
                new_by_id[fid] = row

    merged = list(old_rows)
    for c in chars:
        fid = c['id']
        if fid in old_by_id:
            continue
        if fid in new_by_id:
            merged.append(new_by_id[fid])

    bad = [r['fighter'] for r in merged if r.get('verdict') != 'MATCH']
    present = {r['fighter'] for r in merged}
    missing = [c['id'] for c in chars if c['id'] not in present]
    assert len(merged) == len(present), 'duplicate fighter rows in merged live results'

    old_pose_rows, merged_pose, pose_bad, pose_missing, pose_incoming = merge_pose_rows(
        live_doc, chars, args.pose_results)
    pose_active = bool(args.pose_results) or ('pose_results' in live_doc)

    live_doc['results'] = merged
    if pose_active:
        live_doc['pose_results'] = merged_pose
        live_doc['pose_method'] = POSE_METHOD
    live_doc['mugen_count'] = len(chars)
    live_doc['roster_count'] = 5 + load_kofa_count() + len(chars)
    if args.elapsed is not None:
        live_doc['elapsed_seconds'] = round(args.elapsed, 1)
    cleanup_relay_jsons('mugen')
    jpgs = len(list(LIVE_DIR.glob('*.jpg')))
    live_doc['uploads'] = {'pending': 0, 'done': jpgs, 'errors': []}
    if incoming or pose_incoming:
        live_doc['generated'] = datetime.date.today().isoformat()
    else:
        live_doc.setdefault('generated', datetime.date.today().isoformat())
    live_doc.setdefault('engine', ENGINE)
    live_doc.setdefault('method', METHOD)
    live_path.write_text(json.dumps(live_doc, indent=1) + '\n', encoding='utf-8')
    print(f'merged live rows: {len(old_rows)} existing + {len(merged) - len(old_rows)} new = {len(merged)} '
          f'of {len(chars)} catalog fighters ({incoming} incoming rows); shots={jpgs}')
    if pose_active:
        print(f'merged live pose rows: {len(old_pose_rows)} existing + {len(merged_pose) - len(old_pose_rows)} new = '
              f'{len(merged_pose)} of {len(chars)} catalog fighters ({pose_incoming} incoming rows)')
    if bad:
        print(f'FAIL: {len(bad)} non-MATCH rows: {bad[:10]}', file=sys.stderr)
    if missing:
        print(f'MISSING: {len(missing)} catalog fighters: {missing[:10]}', file=sys.stderr)
    if pose_active and pose_bad:
        print(f'FAIL: {len(pose_bad)} non-MATCH pose rows: {pose_bad[:10]}', file=sys.stderr)
    if pose_active and pose_missing:
        print(f'MISSING: {len(pose_missing)} pose proof rows: {pose_missing[:10]}', file=sys.stderr)
    if (bad or missing or (pose_active and (pose_bad or pose_missing))) and not args.allow_incomplete:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
