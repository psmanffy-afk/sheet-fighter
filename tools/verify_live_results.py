#!/usr/bin/env python3
"""Check the live proof records for every roster collection.

Frozen SFA3 baseline rows and the 16 legacy rows are checked unchanged, the
M.U.G.E.N attack rows are checked for all 773 M.U.G.E.N fighters, and the
persistent browser pose proof is checked for all 1,789 roster fighters:

  M.U.G.E.N  773 rows in shots/mugen/live-results.json `pose_results`
  KOFA     1,011 rows in shots/kofa/live-results.json `pose_results`
  SFA3         5 rows in shots/sfa/live-results.json `pose_results`

Every pose row records the live browser tick state and the rendered
player-one drawImage atlas rects observed for intro (first two frames when
more than one), crouch (held single frame), and run (all frames plus loop
wrap). The verifier recomputes each expected frame rect from
assets/pose-aliases.json and the atlas meta, checks the observed draws, and
checks the three 640x360 JPEGs per fighter.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from merge_mugen_live import POSE_METHOD
from pose_proof import EXPECTED_EXTRA_POSES, extra_effective_for, load_alias_doc

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / 'shots/sfa/live-results.json'
BASE = ROOT / 'shots/sfa/live-results-baseline.json'
SFA_SHOTS = ROOT / 'shots/sfa/live'
SFA_SHOT_PREFIX = 'shots/sfa/live'
KOFA_CATALOG = ROOT / 'assets/kofa/index.json'
KOFA_LIVE = ROOT / 'shots/kofa/live-results.json'
KOFA_SHOTS = ROOT / 'shots/kofa/live'
KOFA_SHOT_PREFIX = 'shots/kofa/live'
MUGEN_CATALOG = ROOT / 'assets/mugen/index.json'
MUGEN_LIVE = ROOT / 'shots/mugen/live-results.json'
MUGEN_SHOTS = ROOT / 'shots/mugen/live'
MUGEN_SHOT_PREFIX = 'shots/mugen/live'
KOFA_ROSTER_JS = ROOT / 'js/kofa-roster.js'
DATA_JS = ROOT / 'js/data.js'
EXPECTED_SFA = 5
EXPECTED_SFA_LIVE_ROWS = 20
EXPECTED_KOFA = 1011
EXPECTED_MUGEN = 773
EXPECTED_ROSTER = EXPECTED_SFA + EXPECTED_KOFA + EXPECTED_MUGEN
EXPECTED_POSE_ROWS = EXPECTED_ROSTER
EXPECTED_LIVE_JPEGS = 6 * EXPECTED_MUGEN + 3 * EXPECTED_KOFA + 3 * EXPECTED_SFA
EXPECTED_EARLY_LIVE_ROWS = 227
EXPECTED_EARLY_LIVE_IDS_SHA256 = '1f6e5d6527bd3a5b7932390b9978cee899c42be4d4e73ae5ccda9df62d2a8d63'
EXPECTED_EARLY_LIVE_JSON_SHA256 = 'ebf2d836b8cd59bd76873dd022e1adc4c31271dc743510efcfdb78e38b5e0530'
EXPECTED_PRIOR_LIVE_ROWS = 729
EXPECTED_PRIOR_LIVE_JSON_SHA256 = 'd79e99f0ff33218c4c4d8855362011847f278cde8af0561aec7c93854ea377cb'
EXPECTED_PRIOR_MUGEN_ROWS = 762
EXPECTED_PRIOR_MUGEN_ATTACK_SHA256 = '14a319e1cdad81924cba7e4981806867d7f5ca6491d728227ea6bfc978ad0653'
# 2026-12-31: mugen-joj-death-13 pose row recaptured after its generator-aligned
# win range [4,0,9] changed the intro frames from 1 to 10.
EXPECTED_PRIOR_MUGEN_POSE_SHA256 = '26b0d01ca44ca6392381376512d75458008db1babee465ae0558e1ef3ca70b4a'
# Rows recorded before 2026-12-16 use the earlier balance (special cost 50 /
# 134 damage, super 235 damage) and have no balance_epoch field. Rows written by
# the current live harness are self-describing with balance_epoch
# 'current-2026-12-16' and are checked against the current engine: RULES
# specialCost 25, qcfP damage 108, superP damage 240. A missing legacy row
# re-proved by the harness therefore validates in its current-engine form.
LEGACY_SPECIAL_VALUES = (100, 50, 50, 134)
LEGACY_SUPER_VALUES = (100, 0, 100, 235)
CURRENT_SPECIAL_VALUES = (100, 75, 25, 108)
CURRENT_SUPER_VALUES = (100, 0, 100, 240)
CURRENT_PURE_SUPER_VALUES = (100, 0, 100, 228)  # pure-projectile M.U.G.E.N fighters
CURRENT_LIVE_EPOCH = 'current-2026-12-16'


def load_pure_projectile_ids():
    data_js = DATA_JS.read_text(encoding='utf-8')
    block = re.search(r'const PURE_PROJECTILE_IDS = \[(.*?)\];', data_js, re.S)
    assert block, 'PURE_PROJECTILE_IDS not found in js/data.js'
    return set(re.findall(r"'([^']+)'", block.group(1)))


def load_sfa_records():
    data_js = DATA_JS.read_text(encoding='utf-8')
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
    assert len(records) == EXPECTED_SFA, f'SFA3 count {len(records)} != {EXPECTED_SFA}'
    return records


def load_sfa_count():
    return len(load_sfa_records())


def load_kofa_count():
    lines = KOFA_ROSTER_JS.read_text(encoding='utf-8').splitlines()
    body = [line for line in lines if line.strip() and not line.lstrip().startswith('//')]
    prefix = 'export const KOFA_ROSTER = '
    assert len(body) == 1 and body[0].startswith(prefix) and body[0].endswith(';')
    return len(json.loads(body[0][len(prefix):-1]))


def check_shot(rel, seen, shot_prefix, shot_name):
    expected = f'{shot_prefix}/{shot_name}'
    assert rel == expected, f'bad live shot path: {rel!r} != {expected!r}'
    path = ROOT / rel
    assert path.exists(), f'missing live shot {rel}'
    assert path.stat().st_size > 1500, f'tiny live shot {rel}'
    with Image.open(path) as im:
        assert im.format == 'JPEG' and im.size == (640, 360), f'bad live shot {rel}'
        lo, hi = im.convert('L').resize((32, 18)).getextrema()
        assert hi - lo >= 20, f'blank live shot {rel}'
    assert rel not in seen, f'duplicate live shot {rel}'
    seen.add(rel)


def expected_extra_rects(alias_doc, rec, meta, pose):
    row, start, end = extra_effective_for(alias_doc, rec['id'], pose)
    rows = meta.get('rows')
    assert isinstance(rows, list) and 0 <= row < len(rows), \
        f'{rec["id"]} {pose} row {row} out of atlas range'
    frames = rows[row].get('frames') if isinstance(rows[row], dict) else None
    assert isinstance(frames, list) and 0 <= start <= end < len(frames), \
        f'{rec["id"]} {pose} effective frames [{start}, {end}] outside row {row}'
    return [[frames[i]['x'], frames[i]['y'], frames[i]['w'], frames[i]['h']] for i in range(start, end + 1)]


def check_drawn(draws, anim_name, rects, fid, pose, require_all):
    assert isinstance(draws, list) and draws, f'{fid} {pose} no rendered draws'
    seen = set()
    for entry in draws:
        assert isinstance(entry, dict), f'{fid} {pose} draw entry {entry!r}'
        assert entry.get('anim') == anim_name, f'{fid} {pose} draw anim {entry.get("anim")!r}'
        idx = entry.get('frame')
        assert isinstance(idx, int) and not isinstance(idx, bool) and 0 <= idx < len(rects), \
            f'{fid} {pose} drawn frame {idx!r}'
        assert entry.get('rect') == rects[idx], \
            f'{fid} {pose} frame {idx} rect {entry.get("rect")} != {rects[idx]}'
        assert idx not in seen, f'{fid} {pose} duplicate frame {idx} draw'
        seen.add(idx)
    assert 0 in seen, f'{fid} {pose} frame 0 was not drawn'
    if require_all:
        assert seen == set(range(len(rects))), \
            f'{fid} {pose} drawn frames {sorted(seen)} != {len(rects)} expected frames'
    return seen


def verify_pose_proof(live, chars, label, shot_prefix, seen):
    alias_doc = load_alias_doc()
    pose_rows = live.get('pose_results')
    assert isinstance(pose_rows, list), f'{label} live proof missing pose_results'
    assert live.get('pose_method') == POSE_METHOD, f'{label} live pose_method drift'
    assert len(pose_rows) == len(chars), \
        f'{label} live pose rows {len(pose_rows)} != roster {len(chars)}'
    pose_ids = [r.get('fighter') for r in pose_rows]
    assert len(pose_ids) == len(set(pose_ids)), f'{label} duplicate live pose fighter ids'
    by_id = {c['id']: c for c in chars}
    shot_stem = f'{label}-live'
    assert pose_ids == [c['id'] for c in chars], f'{label} live pose rows do not follow roster order'
    meta_cache = {}
    for row in pose_rows:
        fid = row['fighter']
        rec = by_id[fid]
        assert row.get('name') == rec['name'], f'{label} live pose name drift {fid}'
        assert row.get('verdict') == 'MATCH', f'{fid} pose verdict {row.get("verdict")}'
        select = row.get('select') or {}
        assert select.get('found') is True and select.get('clicked') is True \
            and select.get('p1_match') is True, f'{fid} pose select failed'
        meta = meta_cache.get(fid)
        if meta is None:
            meta = json.loads((ROOT / rec['meta']).read_text(encoding='utf-8'))
            meta_cache[fid] = meta

        intro = row.get('intro')
        assert isinstance(intro, dict), f'{fid} missing intro block'
        intro_rects = expected_extra_rects(alias_doc, rec, meta, 'intro')
        intro_contract = EXPECTED_EXTRA_POSES['intro']
        assert intro.get('ok') is True, f'{fid} intro browser check failed'
        assert intro.get('phase') == 'intro' and intro.get('state') == 'intro' \
            and intro.get('anim') == 'intro', f'{fid} intro state {intro}'
        assert intro.get('started_in_intro') is True, f'{fid} match did not start in intro'
        assert intro.get('sprite_loaded') is True, f'{fid} intro sprite not loaded'
        assert intro.get('frame_count') == len(intro_rects), \
            f'{fid} intro frame_count {intro.get("frame_count")} != {len(intro_rects)}'
        assert intro.get('fps') == intro_contract['fps'], f'{fid} intro fps {intro.get("fps")}'
        assert intro.get('loop') is intro_contract['loop'], f'{fid} intro loop {intro.get("loop")}'
        assert isinstance(intro.get('ticks_observed'), int) and intro['ticks_observed'] >= 10, \
            f'{fid} intro ticks {intro.get("ticks_observed")}'
        intro_seen = check_drawn(intro.get('drawn'), 'intro', intro_rects, fid, 'intro', require_all=False)
        intro_want = {0} if len(intro_rects) == 1 else {0, 1}
        assert intro_seen == intro_want, \
            f'{fid} intro rendered frames {sorted(intro_seen)} != {sorted(intro_want)}'
        assert [d.get('frame') for d in intro['drawn']] == sorted(intro_seen), \
            f'{fid} intro rendered frames not in playback order'
        assert intro.get('still_intro_at_shot') is True and intro.get('returned_idle') is True, \
            f'{fid} intro shot/return flags'
        check_shot(intro.get('shot'), seen, shot_prefix, f'{shot_stem}_{fid}_intro.jpg')

        crouch = row.get('crouch')
        assert isinstance(crouch, dict), f'{fid} missing crouch block'
        crouch_rects = expected_extra_rects(alias_doc, rec, meta, 'crouch')
        assert len(crouch_rects) == 1, f'{fid} crouch expected frames {len(crouch_rects)}'
        crouch_contract = EXPECTED_EXTRA_POSES['crouch']
        assert crouch.get('ok') is True, f'{fid} crouch browser check failed'
        assert crouch.get('state') == 'crouch' and crouch.get('anim') == 'crouch' \
            and crouch.get('frame') == 0, f'{fid} crouch state {crouch}'
        assert crouch.get('sprite_loaded') is True, f'{fid} crouch sprite not loaded'
        assert crouch.get('frame_count') == 1, f'{fid} crouch frame_count {crouch.get("frame_count")}'
        assert crouch.get('fps') == crouch_contract['fps'], f'{fid} crouch fps {crouch.get("fps")}'
        assert crouch.get('loop') is crouch_contract['loop'], f'{fid} crouch loop {crouch.get("loop")}'
        assert crouch.get('held_single_frame') is True \
            and isinstance(crouch.get('ticks_held'), int) and crouch['ticks_held'] >= 6, \
            f'{fid} crouch hold check failed'
        check_drawn(crouch.get('drawn'), 'crouch', crouch_rects, fid, 'crouch', require_all=True)
        assert crouch.get('still_crouch_at_shot') is True and crouch.get('returned_idle') is True, \
            f'{fid} crouch shot/return flags'
        check_shot(crouch.get('shot'), seen, shot_prefix, f'{shot_stem}_{fid}_crouch.jpg')

        run = row.get('run')
        assert isinstance(run, dict), f'{fid} missing run block'
        run_rects = expected_extra_rects(alias_doc, rec, meta, 'run')
        assert 1 <= len(run_rects) <= 4, f'{fid} run expected frames {len(run_rects)}'
        run_contract = EXPECTED_EXTRA_POSES['run']
        assert run.get('ok') is True, f'{fid} run browser check failed'
        assert run.get('state') == 'walk' and run.get('anim') == 'run', f'{fid} run state {run}'
        assert run.get('sprite_loaded') is True, f'{fid} run sprite not loaded'
        assert run.get('frame_count') == len(run_rects), \
            f'{fid} run frame_count {run.get("frame_count")} != {len(run_rects)}'
        assert run.get('fps') == run_contract['fps'], f'{fid} run fps {run.get("fps")}'
        assert run.get('loop') is run_contract['loop'], f'{fid} run loop {run.get("loop")}'
        assert run.get('walk_ticks') == 24 and run.get('first_run_walk_t') == 25, \
            f'{fid} run threshold walk_ticks={run.get("walk_ticks")} first_run_walk_t={run.get("first_run_walk_t")}'
        assert run.get('frames_seen') == list(range(len(run_rects))), \
            f'{fid} run tick frames {run.get("frames_seen")} != {len(run_rects)}'
        assert run.get('loop_ok') is True, f'{fid} run loop check failed'
        check_drawn(run.get('drawn'), 'run', run_rects, fid, 'run', require_all=True)
        assert run.get('still_running_at_shot') is True and run.get('returned_idle') is True, \
            f'{fid} run shot/return flags'
        check_shot(run.get('shot'), seen, shot_prefix, f'{shot_stem}_{fid}_run.jpg')
    return pose_rows


def verify_mugen_live():
    catalog = json.loads(MUGEN_CATALOG.read_text(encoding='utf-8'))
    chars = catalog['characters']
    by_id = {c['id']: c for c in chars}
    live = json.loads(MUGEN_LIVE.read_text(encoding='utf-8'))
    results = live['results']
    sfa_count = load_sfa_count()
    kofa_count = load_kofa_count()
    assert sfa_count == EXPECTED_SFA, f'SFA3 count {sfa_count} != {EXPECTED_SFA}'
    assert kofa_count == EXPECTED_KOFA, f'KOFA count {kofa_count} != {EXPECTED_KOFA}'
    assert len(chars) == EXPECTED_MUGEN, f'MUGEN catalog {len(chars)} != {EXPECTED_MUGEN}'
    assert live.get('mugen_count') == EXPECTED_MUGEN, 'live mugen_count drift'
    assert live.get('roster_count') == EXPECTED_ROSTER, 'live roster_count drift'
    assert live.get('roster_count') == sfa_count + kofa_count + len(chars), 'live roster total drift'
    assert len(results) == len(chars), f'live rows {len(results)} != catalog {len(chars)}'
    ids = [r['fighter'] for r in results]
    assert len(ids) == len(set(ids)), 'duplicate live fighter ids'
    assert set(ids) == set(by_id), 'live rows do not cover the M.U.G.E.N catalog'
    early = results[:EXPECTED_EARLY_LIVE_ROWS]
    assert len(early) == EXPECTED_EARLY_LIVE_ROWS, 'earlier 227 live rows are missing'
    early_ids_hash = hashlib.sha256('\n'.join(r['fighter'] for r in early).encode()).hexdigest()
    assert early_ids_hash == EXPECTED_EARLY_LIVE_IDS_SHA256, 'earlier 227 live row ids changed'
    early_json_hash = hashlib.sha256(
        json.dumps(early, separators=(',', ':'), ensure_ascii=False).encode()
    ).hexdigest()
    assert early_json_hash == EXPECTED_EARLY_LIVE_JSON_SHA256, 'earlier 227 live rows changed'
    prior = results[:EXPECTED_PRIOR_LIVE_ROWS]
    assert len(prior) == EXPECTED_PRIOR_LIVE_ROWS, 'prior 729 live rows are missing'
    prior_json_hash = hashlib.sha256(
        json.dumps(prior, separators=(',', ':'), ensure_ascii=False).encode()
    ).hexdigest()
    assert prior_json_hash == EXPECTED_PRIOR_LIVE_JSON_SHA256, 'prior 729 live rows changed'
    prior_mugen = results[:EXPECTED_PRIOR_MUGEN_ROWS]
    assert len(prior_mugen) == EXPECTED_PRIOR_MUGEN_ROWS, 'prior 762 live rows are missing'
    prior_mugen_hash = hashlib.sha256(
        json.dumps(prior_mugen, separators=(',', ':'), ensure_ascii=False).encode()
    ).hexdigest()
    assert prior_mugen_hash == EXPECTED_PRIOR_MUGEN_ATTACK_SHA256, 'prior 762 live rows changed'
    seen = set()
    pure_projectile_ids = load_pure_projectile_ids()
    for row in results:
        fid = row['fighter']
        rec = by_id[fid]
        epoch = row.get('balance_epoch')
        assert epoch in (None, CURRENT_LIVE_EPOCH), f'{fid} unknown live balance epoch {epoch!r}'
        current_engine = epoch == CURRENT_LIVE_EPOCH
        assert row['name'] == rec['name'], f'live name drift {fid}'
        assert row['verdict'] == 'MATCH', f'{fid} verdict {row["verdict"]}'
        select = row['select']
        assert select.get('found') is True and select.get('clicked') is True \
            and select.get('p1_match') is True, f'{fid} select failed'
        pose = row['pose']
        frames_n = pose.get('frame_count')
        assert pose.get('sprite_loaded') is True and pose.get('hud_name') is True, \
            f'{fid} pose flags failed'
        assert isinstance(frames_n, int) and frames_n >= 1, f'{fid} pose frames {frames_n}'
        assert pose.get('animated') is True or frames_n == 1, \
            f'{fid} pose has {frames_n} frames but is not animated'
        check_shot(pose.get('shot'), seen, MUGEN_SHOT_PREFIX, f'mugen-live_{fid}_pose.jpg')
        normals = row['normals']
        assert set(normals) == {'lp', 'mp', 'hp', 'lk', 'mk', 'hk'}, f'{fid} normal keys'
        assert all(v is True for v in normals.values()), f'{fid} normal failed: {normals}'
        special = row['special']
        assert special.get('input') == '236+HP' and special.get('triggered') is True \
            and special.get('attack') == 'special', f'{fid} special trigger failed'
        special_expected = CURRENT_SPECIAL_VALUES if current_engine else LEGACY_SPECIAL_VALUES
        assert (special.get('meter_before'), special.get('meter_after'),
                special.get('cost'), special.get('damage')) == special_expected, \
            f'{fid} special values {special}'
        check_shot(special.get('shot'), seen, MUGEN_SHOT_PREFIX, f'mugen-live_{fid}_special.jpg')
        super_ = row['super']
        assert super_.get('input') == '236236+HP' and super_.get('triggered') is True \
            and super_.get('attack') == 'super', f'{fid} super trigger failed'
        pure_super = fid in pure_projectile_ids and current_engine
        super_expected = (CURRENT_PURE_SUPER_VALUES if pure_super else CURRENT_SUPER_VALUES) \
            if current_engine else LEGACY_SUPER_VALUES
        assert (super_.get('meter_before'), super_.get('meter_after'),
                super_.get('cost'), super_.get('damage')) == super_expected, \
            f'{fid} super values {super_}'
        check_shot(super_.get('shot'), seen, MUGEN_SHOT_PREFIX, f'mugen-live_{fid}_super.jpg')
    assert len(seen) == 3 * len(chars), f'{len(seen)} live shots for {len(chars)} fighters'
    mugen_pose_rows = verify_pose_proof(live, chars, 'mugen', MUGEN_SHOT_PREFIX, seen)
    prior_pose = mugen_pose_rows[:EXPECTED_PRIOR_MUGEN_ROWS]
    assert len(prior_pose) == EXPECTED_PRIOR_MUGEN_ROWS, 'prior 762 pose rows are missing'
    prior_pose_hash = hashlib.sha256(
        json.dumps(prior_pose, separators=(',', ':'), ensure_ascii=False).encode()
    ).hexdigest()
    assert prior_pose_hash == EXPECTED_PRIOR_MUGEN_POSE_SHA256, 'prior 762 pose rows changed'
    assert len(seen) == 6 * len(chars), f'{len(seen)} live+pose shots for {len(chars)} fighters'
    shot_files = list(MUGEN_SHOTS.glob('*.jpg'))
    assert len(shot_files) == 6 * len(chars), \
        f'{len(shot_files)} shot files, expected {6 * len(chars)}'
    all_entries = list(MUGEN_SHOTS.iterdir())
    assert len(all_entries) == 6 * len(chars), \
        f'{len(all_entries)} entries in live folder, expected only {6 * len(chars)} JPEGs'

    kofa_live = json.loads(KOFA_LIVE.read_text(encoding='utf-8'))
    kofa_chars = json.loads(KOFA_CATALOG.read_text(encoding='utf-8'))['characters']
    assert len(kofa_chars) == EXPECTED_KOFA, f'KOFA catalog {len(kofa_chars)} != {EXPECTED_KOFA}'
    kofa_pose_rows = verify_pose_proof(kofa_live, kofa_chars, 'kofa', KOFA_SHOT_PREFIX, seen)
    assert KOFA_SHOTS.exists(), 'missing KOFA live folder'
    kofa_files = list(KOFA_SHOTS.iterdir())
    assert len(kofa_files) == 3 * EXPECTED_KOFA, \
        f'{len(kofa_files)} entries in KOFA live folder, expected {3 * EXPECTED_KOFA}'
    assert all(p.suffix == '.jpg' for p in kofa_files), 'KOFA live folder has non-JPEG entries'

    sfa_doc = json.loads(LIVE.read_text(encoding='utf-8'))
    assert len(sfa_doc.get('results', [])) == EXPECTED_SFA_LIVE_ROWS, \
        f'SFA3 legacy live rows {len(sfa_doc.get("results", []))} != {EXPECTED_SFA_LIVE_ROWS}'
    sfa_records = load_sfa_records()
    sfa_pose_rows = verify_pose_proof(sfa_doc, sfa_records, 'sfa', SFA_SHOT_PREFIX, seen)
    sfa_jpgs = list(SFA_SHOTS.glob('*.jpg'))
    assert len(sfa_jpgs) == 3 * EXPECTED_SFA, \
        f'{len(sfa_jpgs)} SFA3 pose JPEGs, expected {3 * EXPECTED_SFA}'
    assert not list(SFA_SHOTS.glob('*.json')), 'SFA3 live folder has relay JSON leftovers'
    assert len(seen) == EXPECTED_LIVE_JPEGS, \
        f'{len(seen)} valid live JPEGs, expected {EXPECTED_LIVE_JPEGS}'
    pose_total = len(mugen_pose_rows) + len(kofa_pose_rows) + len(sfa_pose_rows)
    assert pose_total == EXPECTED_POSE_ROWS == EXPECTED_ROSTER, \
        f'pose rows {pose_total} != roster {EXPECTED_ROSTER}'
    print(f'PASS: {len(chars)} M.U.G.E.N live rows; every id once; select/pose/6 normal inputs/'
          f'special(236+HP)/super(236236+HP); {pose_total} live pose rows '
          f'({len(mugen_pose_rows)} M.U.G.E.N + {len(kofa_pose_rows)} KOFA + '
          f'{len(sfa_pose_rows)} SFA3) with rendered intro/crouch/run atlas frames; '
          f'{len(seen)} valid screenshots')


def main():
    live = json.loads(LIVE.read_text())
    base = json.loads(BASE.read_text())
    results = live['results']
    legacy = base['results']

    assert len(results) == EXPECTED_SFA_LIVE_ROWS, \
        f'SFA3 live rows {len(results)} != {EXPECTED_SFA_LIVE_ROWS}'
    assert len(legacy) == 16
    assert results[:16] == legacy, 'the original 16 live rows changed'

    normal_keys = list(legacy[0].keys())
    dhalsim = [r for r in results if r['fighter'] == 'dhalsim']
    assert len(dhalsim) == 4, 'expected exactly four Dhalsim rows'
    assert [r['move'] for r in dhalsim] == ['lp', 'hp', 'kick', 'special']
    for row in dhalsim:
        assert list(row.keys()) == normal_keys, f'{row["move"]} schema drifted'
        assert row['verdict'] == 'MATCH'
        assert row['damage'] == row['code_damage']
        assert row['meter'] == row['code_meter']
        assert (ROOT / row['pose']).exists()
        assert (ROOT / row['hit']).exists()

    expected = {
        'lp': (100, 95.6, 44, 30, 36, 6),
        'hp': (95.6, 87.2, 84, 36, 45, 9),
        'kick': (87.2, 80.0, 72, 45, 53, 8),
        'special': (80.0, 66.6, 134, 53, 3, -50),
    }
    for row in dhalsim:
        assert (row['before_hp2_pct'], row['after_hp2_pct'], row['damage'],
                row['before_meter_p1'], row['after_meter_p1'], row['meter']) == expected[row['move']], row['move']

    print('PASS: 16 legacy rows unchanged; 4 uniform Dhalsim rows; HUD values and images match')
    verify_mugen_live()


if __name__ == '__main__':
    main()
