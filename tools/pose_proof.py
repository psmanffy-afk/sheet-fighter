#!/usr/bin/env python3
"""Shared pose-proof status, alias and summary helpers."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIASES_PATH = ROOT / 'assets/pose-aliases.json'
EXTRA_POSES_PATH = ROOT / 'assets/extra-poses.json'
RULES = json.loads((Path(__file__).resolve().parent / 'pose_rules.json').read_text(encoding='utf-8'))
ALIAS_VERSION = RULES['alias_version']
SHOW = RULES['show']
EXTRA_POSES = json.loads(EXTRA_POSES_PATH.read_text(encoding='utf-8'))
EXPECTED_EXTRA_POSES = RULES['extra_poses']
for _pose, _want in EXPECTED_EXTRA_POSES.items():
    assert _pose in EXTRA_POSES, f'extra-poses.json missing {_pose}'
    _spec = EXTRA_POSES[_pose]
    assert _spec.get('base') == _want['base'], f'extra pose {_pose} base drift'
    assert _spec.get('maxFrames') == _want['maxFrames'], f'extra pose {_pose} maxFrames drift'
    _want_fps = None if _want['inheritFps'] else _want['fps']
    assert _spec.get('fps') == _want_fps, f'extra pose {_pose} fps drift'
    assert bool(_spec.get('loop', False)) == _want['loop'], f'extra pose {_pose} loop drift'
for _pose, _spec in EXTRA_POSES.items():
    assert _spec.get('base') in SHOW, f'extra pose {_pose} base is not a sheet pose'
EXTRA_SHOW = list(EXTRA_POSES)
PROOF_POSES = SHOW + EXTRA_SHOW
SOURCE_ALIAS_KINDS = RULES['source_alias_kinds']
FRAME_SHARING_KINDS = RULES['frame_sharing_kinds']
ALIAS_KINDS = SOURCE_ALIAS_KINDS + FRAME_SHARING_KINDS
STATUS_COLORS = {
    'strict': (60, 170, 95),
    'alias': (230, 170, 50),
    'shared': (180, 110, 220),
    'geom': (70, 150, 235),
    'fallback': (150, 55, 55),
}


def load_alias_doc(path=None):
    doc = json.loads(Path(path or ALIASES_PATH).read_text(encoding='utf-8'))
    assert doc.get('version') == ALIAS_VERSION, \
        f"pose-aliases.json version {doc.get('version')} != {ALIAS_VERSION}"
    return doc


def alias_pose_sets(aliases):
    source_poses = set()
    shared_poses = set()
    for alias in aliases:
        kind = alias['kind']
        if kind == 'row-reuse':
            source_poses.add(alias['originalPose'])
        elif kind in ('source-action', 'source-art'):
            source_poses.update(alias['poses'])
        elif kind == 'idle-frame-sharing':
            shared_poses.add(next(p for p in alias['poses'] if p != 'idle'))
        elif kind == 'frame-sharing':
            shared_poses.add(alias['subsetPose'])
        else:
            raise AssertionError(f'unknown alias kind {kind}')
    return source_poses, shared_poses


def alias_poses_for(aliases):
    source_poses, shared_poses = alias_pose_sets(aliases)
    return source_poses | shared_poses


def row_reuse_source(aliases):
    return {a['originalPose']: a['sourcePose'] for a in aliases if a['kind'] == 'row-reuse'}


def proof_legend(summary):
    return (
        'Pose proof: green=strict artwork+geometry · amber=source alias · '
        'purple=frame sharing · blue=geometry exception · red=fallback source | '
        f"{summary['fighters']} fighters, {summary['rows']} rows: "
        f"{summary['strict_rows']} strict, {summary['alias_rows']} source alias, "
        f"{summary['shared_rows']} frame sharing, {summary['geometry_exception_rows']} geometry exception, "
        f"{summary['fallback_rows']} fallback, {summary['integrity_only_rows']} integrity-only | "
        f"+{summary['extra_rows']} derived {'/'.join(EXTRA_SHOW)} cells mirror their base pose status"
    )


def pose_statuses(rec, alias_doc):
    aliases = alias_doc['aliases'].get(rec['id'], [])
    source_poses, shared_poses = alias_pose_sets(aliases)
    geom = alias_doc['geometry_exceptions'].get(rec['id'], {})
    statuses = {}
    for pose in SHOW:
        action = rec['actions'].get(pose)
        if isinstance(action, str) and action.startswith('fallback'):
            status = 'fallback'
        elif pose in geom:
            status = 'geom'
        elif pose in source_poses:
            status = 'alias'
        elif pose in shared_poses:
            status = 'shared'
        else:
            status = 'strict'
        statuses[pose] = status
    return statuses


def proof_statuses(rec, alias_doc):
    statuses = pose_statuses(rec, alias_doc)
    for pose in EXTRA_SHOW:
        statuses[pose] = statuses[EXTRA_POSES[pose]['base']]
    return statuses


def proof_cell_action(rec, anim, row_idx, row_src, row_names=SHOW):
    if anim in EXTRA_POSES:
        base_anim = EXTRA_POSES[anim]['base']
        source_pose = row_src.get(base_anim)
        action = rec['actions'].get(source_pose) if source_pose else rec['actions'].get(base_anim)
        remapped = True
    else:
        source_pose = row_src.get(anim)
        action = rec['actions'].get(source_pose) if source_pose else rec['actions'].get(anim)
        remapped = row_idx != row_names.index(anim)
    return remapped, 'FALLBACK' if str(action).startswith('fallback') else f'a{action}'


def effective_for(alias_doc, fighter_id, pose):
    eff = alias_doc['effective'].get(fighter_id)
    assert eff is not None and pose in eff, f'missing effective pose {fighter_id} {pose}'
    row, start, end = eff[pose]
    assert isinstance(row, int) and isinstance(start, int) and isinstance(end, int), \
        f'bad effective pose {fighter_id} {pose}: {eff[pose]}'
    assert 0 <= row < len(SHOW) and 0 <= start <= end, \
        f'bad effective pose range {fighter_id} {pose}: {eff[pose]}'
    return row, start, end


def extra_effective_for(alias_doc, fighter_id, pose):
    assert pose in EXTRA_POSES, f'unknown extra pose {pose}'
    spec = EXTRA_POSES[pose]
    row, start, end = effective_for(alias_doc, fighter_id, spec['base'])
    max_frames = spec.get('maxFrames')
    if max_frames is not None:
        assert isinstance(max_frames, int) and not isinstance(max_frames, bool) and max_frames >= 1, \
            f'bad extra pose maxFrames {pose}: {max_frames!r}'
        end = min(end, start + max_frames - 1)
    assert start <= end, f'empty extra pose range {fighter_id} {pose}: {[row, start, end]}'
    return row, start, end


def proof_effective_for(alias_doc, fighter_id, pose):
    if pose in EXTRA_POSES:
        return extra_effective_for(alias_doc, fighter_id, pose)
    return effective_for(alias_doc, fighter_id, pose)


def frame_pick_local(pick, start, end, row_frame_count, label):
    """Map a packed-row FRAME_PICKS index to a local effective frame offset."""
    if pick is None:
        return None
    assert isinstance(pick, int) and not isinstance(pick, bool), \
        f'FRAME_PICKS index must be an integer for {label}: {pick!r}'
    assert 0 <= pick < row_frame_count, \
        f'FRAME_PICKS frame {pick} out of packed row bounds ({row_frame_count}) for {label}'
    assert start <= pick <= end, \
        f'FRAME_PICKS frame {pick} outside effective range [{start}, {end}] for {label}'
    return pick - start


def proof_summary(chars, alias_doc):
    counts = {
        'fighters': len(chars),
        'rows': len(chars) * len(SHOW),
        'extra_rows': len(chars) * len(EXTRA_SHOW),
        'proof_rows': len(chars) * len(PROOF_POSES),
        'strict_rows': 0,
        'alias_rows': 0,
        'shared_rows': 0,
        'geometry_exception_rows': 0,
        'fallback_rows': 0,
        'alias_exempt_rows': 0,
        'source_alias_rows': 0,
        'frame_sharing_rows': 0,
        'artwork_verified_rows': 0,
        'integrity_only_rows': 0,
        'alias_fighters': 0,
        'alias_pairs': 0,
        'source_alias_pairs': 0,
        'frame_sharing_pairs': 0,
        'alias_kinds': {kind: 0 for kind in ALIAS_KINDS},
    }
    for rec in chars:
        aliases = alias_doc['aliases'].get(rec['id'], [])
        source_poses, shared_poses = alias_pose_sets(aliases)
        statuses = pose_statuses(rec, alias_doc)
        for status in statuses.values():
            key = 'geometry_exception_rows' if status == 'geom' else f'{status}_rows'
            counts[key] += 1
        frame_sharing_only = shared_poses - source_poses
        counts['source_alias_rows'] += len(source_poses)
        counts['frame_sharing_rows'] += len(frame_sharing_only)
        counts['alias_exempt_rows'] += len(source_poses | shared_poses)
        if aliases:
            counts['alias_fighters'] += 1
        for alias in aliases:
            counts['alias_pairs'] += 1
            counts['alias_kinds'][alias['kind']] += 1
    counts['source_alias_pairs'] = sum(counts['alias_kinds'][k] for k in SOURCE_ALIAS_KINDS)
    counts['frame_sharing_pairs'] = sum(counts['alias_kinds'][k] for k in FRAME_SHARING_KINDS)
    counts['artwork_verified_rows'] = counts['strict_rows'] + counts['geometry_exception_rows']
    counts['integrity_only_rows'] = (
        counts['rows'] - counts['artwork_verified_rows'] - counts['alias_exempt_rows']
    )
    assert counts['integrity_only_rows'] == 0, f'integrity-only rows: {counts}'
    assert counts['alias_rows'] + counts['fallback_rows'] == counts['source_alias_rows'], \
        f'source alias row mismatch: {counts}'
    assert counts['shared_rows'] == counts['frame_sharing_rows'], \
        f'frame-sharing row mismatch: {counts}'
    assert counts['alias_exempt_rows'] == counts['source_alias_rows'] + counts['frame_sharing_rows'], \
        f'exemption row sum mismatch: {counts}'
    assert (counts['strict_rows'] + counts['alias_rows'] + counts['shared_rows']
            + counts['geometry_exception_rows'] + counts['fallback_rows']) == counts['rows'], \
        f'proof row sum mismatch: {counts}'
    assert counts['proof_rows'] == counts['rows'] + counts['extra_rows'], \
        f'proof column sum mismatch: {counts}'
    return counts
