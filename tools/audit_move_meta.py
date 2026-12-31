#!/usr/bin/env python3
"""Audit mapped move metadata for a slice of the KOFA / M.U.G.E.N roster.

Checks every source-move row and extra move against the atlas metadata and PNG
bounds, command rules, name rules and simple artwork visibility. Writes a JSON
report and prints a compact summary with every hard issue. This is a review
helper for the move-mapping work; tools/verify_movesets.mjs stays the full
release verifier.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BASE_MOVE_COUNT = 14
BUTTONS = {'LP', 'MP', 'HP', 'LK', 'MK', 'HK', 'P', 'K'}
MOTIONS = {'236', '214', '623', '41236', '63214', '236236', '214214'}
DIRECTIONS = {'1', '2', '3', '4', '6', '7', '8', '9'}
ALLOWED_NAME_RE = re.compile(r"^[\w '&+!.・\-]+$", re.UNICODE)
SANDWICH_RE = re.compile(r'[A-Za-z][\u3041-\u30fa\u3400-\u9fff][A-Za-z]')
ACCENT_RUN_RE = re.compile(r'[\u00c0-\u00ff]{3,}')
MOJIBAKE_RE = re.compile(r'(?:Ã[\u0080-\u00bf]|Â[\u0080-\u00bf]|â€|ã[\u0080-\u00bf]|ï»¿|\ufffd)')
GENERIC_FALLBACK = {
    'sp1': 'Special Move', 'sp2': 'Special Move 2', 'sp3': 'Special Move 3',
    'sup1': 'Super Move', 'sup2': 'Super Move 2',
}
EXTRA_FALLBACK_RE = re.compile(r'^(Special|Super) Move( \d+)?$')
SLOT_MAP = {'qcbK': 'sp1', 'hcfP': 'sp2', 'rising': 'sp3', 'superP': 'sup1', 'superK': 'sup2'}


def name_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in text)


def name_problem(name, slot, extra=False):
    if not isinstance(name, str) or not name:
        return 'empty name'
    if extra:
        if EXTRA_FALLBACK_RE.match(name):
            return None
    elif name == GENERIC_FALLBACK.get(slot):
        return None
    if len(name) < 2 or len(name) > 26:
        return f'length {len(name)}'
    if name_width(name) > 30:
        return f'width {name_width(name)}'
    if not ALLOWED_NAME_RE.match(name):
        return 'disallowed characters'
    if not name[0].isalpha():
        return 'does not start with a letter'
    if MOJIBAKE_RE.search(name):
        return 'mojibake'
    if SANDWICH_RE.search(name):
        return 'Latin/CJK sandwich'
    if ACCENT_RUN_RE.search(name):
        return 'accent run'
    if re.match(r'^(Special|Super) Move( \d+)?$', name):
        return 'generic name not matching fallback'
    return None


def sheet_palette(path):
    img = Image.open(path).convert('RGBA')
    img.thumbnail((256, 256), Image.Resampling.NEAREST)
    palette = set()
    for r, g, b, a in img.getdata():
        if a > 32:
            palette.add((r >> 4, g >> 4, b >> 4))
    return palette


def visible_metrics(png, frame, palette=None):
    crop = png.crop((frame['x'], frame['y'], frame['x'] + frame['w'], frame['y'] + frame['h'])).convert('RGBA')
    alpha = crop.getchannel('A')
    bbox = alpha.point(lambda a: 255 if a > 24 else 0).getbbox()
    if not bbox:
        return {'visible': 0.0, 'bbox': None, 'width': frame['w'], 'height': frame['h']}
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    out = {
        'visible': round((bw * bh) / max(1, frame['w'] * frame['h']), 3),
        'bbox': [bw, bh], 'width': frame['w'], 'height': frame['h'],
    }
    if palette:
        small = crop.resize((min(64, crop.width), min(64, crop.height)), Image.Resampling.NEAREST)
        opaque = matched = 0
        for r, g, b, a in small.getdata():
            if a > 48:
                opaque += 1
                if (r >> 4, g >> 4, b >> 4) in palette:
                    matched += 1
        out['match'] = round(matched / opaque, 3) if opaque else 0.0
    return out


def load_chars(collection):
    idx = json.loads((ROOT / f'assets/{collection}/index.json').read_text(encoding='utf-8'))
    return idx['characters']


def audit_char(rec, collection):
    cid = rec['id']
    meta = json.loads((ROOT / rec['meta']).read_text(encoding='utf-8'))
    slots = rec.get('extraMoves') or {}
    extras = rec.get('extraMoveList') or []
    anims = rec.get('moveAnims') or {}
    rows = meta.get('moveRows') or []
    sources = meta.get('moveSources') or {}
    report = {
        'id': cid, 'name': rec.get('name'), 'collection': collection,
        'slots': len(slots), 'extras': len(extras), 'moves': BASE_MOVE_COUNT + len(extras),
        'candidates': (meta.get('moveScan') or {}).get('candidates'),
        'issues': [], 'warnings': [],
    }
    issues = report['issues']
    warnings = report['warnings']
    if rec.get('scaled'):
        warnings.append('scaled pack (move scan skipped)')
    if not slots and not extras:
        warnings.append('no source moves found (base 14 moves only)')
        return report
    if not rec.get('moveSheet'):
        issues.append('missing moveSheet path')
        return report
    sheet_path = ROOT / rec['moveSheet']
    if not sheet_path.exists():
        issues.append(f'missing move sheet PNG {rec["moveSheet"]}')
        return report
    try:
        png = Image.open(sheet_path).convert('RGBA')
    except Exception as exc:
        issues.append(f'bad move sheet PNG: {exc}')
        return report
    sw, sh = png.size
    palette = None
    base_sheet = rec.get('sheet')
    if base_sheet and (ROOT / base_sheet).exists():
        try:
            palette = sheet_palette(ROOT / base_sheet)
        except Exception:
            palette = None
    if len(rows) != len(slots) + len(extras):
        issues.append(f'row count {len(rows)} != slots {len(slots)} + extras {len(extras)}')
    used_rows = {}
    for slot, info in slots.items():
        if slot not in SLOT_MAP:
            issues.append(f'slot {slot} is not a special/super slot')
        anim = info.get('anim') if isinstance(info, dict) else None
        if anim not in anims:
            issues.append(f'slot {slot} anim {anim} missing from moveAnims')
        else:
            used_rows.setdefault(anims[anim]['row'], []).append(anim)
            if info.get('name') != info.get('name'):
                pass
            problem = name_problem(info.get('name'), anim)
            if problem:
                issues.append(f'slot {slot} ({anim}) name {info.get("name")!r}: {problem}')
    seen_ids = set()
    seen_cmds = {}
    for info in extras:
        mid = info.get('id')
        if not isinstance(mid, str) or not re.fullmatch(r'ex[1-9]\d*', mid):
            issues.append(f'bad extra move id {mid!r}')
            continue
        if mid in seen_ids:
            issues.append(f'duplicate extra move id {mid}')
        seen_ids.add(mid)
        anim = info.get('anim')
        if anim != mid:
            issues.append(f'{mid}: anim {anim!r} != id')
        if anim not in anims:
            issues.append(f'{mid}: anim missing from moveAnims')
        else:
            used_rows.setdefault(anims[anim]['row'], []).append(anim)
        if info.get('type') not in ('special', 'super'):
            issues.append(f'{mid}: bad type {info.get("type")!r}')
        cmd = info.get('cmd') or {}
        if not cmd.get('button') in BUTTONS:
            issues.append(f'{mid}: bad cmd button {cmd.get("button")!r}')
        if cmd.get('motion'):
            if cmd.get('motion') not in MOTIONS:
                issues.append(f'{mid}: bad cmd motion {cmd.get("motion")!r}')
            if cmd.get('direction') is not None:
                issues.append(f'{mid}: cmd has both motion and direction')
        elif cmd.get('direction') not in DIRECTIONS:
            issues.append(f'{mid}: bad cmd direction {cmd.get("direction")!r}')
        key = (cmd.get('motion'), cmd.get('direction'), cmd.get('button'))
        if key in seen_cmds:
            issues.append(f'{mid}: duplicate cmd {key} with {seen_cmds[key]}')
        seen_cmds[key] = mid
        if not info.get('input'):
            issues.append(f'{mid}: empty input label')
        if not isinstance(info.get('priority'), int):
            issues.append(f'{mid}: missing priority')
        problem = name_problem(info.get('name'), anim, extra=True)
        if problem:
            issues.append(f'{mid}: name {info.get("name")!r}: {problem}')
        if EXTRA_FALLBACK_RE.match(info.get('name') or ''):
            warnings.append(f'{mid}: fallback name {info.get("name")!r}')
    # Row ownership and geometry.
    if len(rows) != len(anims):
        issues.append(f'moveRows {len(rows)} != moveAnims {len(anims)}')
    for row_index, row in enumerate(rows):
        owners = used_rows.get(row_index, [])
        if len(owners) != 1:
            issues.append(f'row {row_index} used by {len(owners)} anims {owners}')
        frames = row.get('frames') or []
        if not frames:
            issues.append(f'row {row_index} has no frames')
            continue
        for fi, f in enumerate(frames):
            if not (f.get('w', 0) > 0 and f.get('h', 0) > 0):
                issues.append(f'row {row_index} frame {fi} bad size')
                break
            if f['x'] < 0 or f['y'] < 0 or f['x'] + f['w'] > sw or f['y'] + f['h'] > sh:
                issues.append(f'row {row_index} frame {fi} outside {sw}x{sh}')
                break
        if row_index not in [anims[a]['row'] for a in used_rows.get(row_index, []) if a in anims]:
            continue
        # Artwork metrics on the widest frame (most likely the action frame).
        widest = max(frames, key=lambda f: (f['w'] * f['h'], f['w']))
        metrics = visible_metrics(png, widest, palette)
        report.setdefault('rows', []).append({
            'row': row_index, 'anim': owners[0] if owners else None,
            'frames': len(frames), 'w': widest['w'], 'h': widest['h'], **metrics,
        })
        if metrics['visible'] == 0:
            issues.append(f'row {row_index} ({owners[0] if owners else "?"}) is fully transparent')
        elif metrics['visible'] < 0.05:
            warnings.append(f'row {row_index} ({owners[0] if owners else "?"}) very sparse visible area {metrics["visible"]}')
        if metrics.get('match') is not None and metrics['match'] < 0.5 and metrics['visible'] > 0:
            warnings.append(f'row {row_index} ({owners[0] if owners else "?"}) low character palette match {metrics["match"]}')
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--collection', choices=['kofa', 'mugen', 'all'], default='all')
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int, default=0)
    parser.add_argument('--ids', default='', help='comma-separated fighter ids')
    parser.add_argument('--out', type=Path, default=Path('build/audit_moves'))
    args = parser.parse_args()
    collections = ['kofa', 'mugen'] if args.collection == 'all' else [args.collection]
    wanted = {x.strip() for x in args.ids.split(',') if x.strip()}
    reports = []
    for collection in collections:
        chars = load_chars(collection)
        for index, rec in enumerate(chars):
            if wanted:
                if rec['id'] not in wanted:
                    continue
            elif not (args.start <= index < (args.end or len(chars))):
                continue
            reports.append(audit_char(rec, collection))
    args.out.mkdir(parents=True, exist_ok=True)
    tag = '-'.join(collections)
    if not wanted:
        tag += f'-{args.start}-{args.end or "end"}'
    out_path = args.out / f'meta-{tag}.json'
    out_path.write_text(json.dumps({'reports': reports}, indent=1, ensure_ascii=False), encoding='utf-8')
    total_issues = sum(len(r['issues']) for r in reports)
    total_warnings = sum(len(r['warnings']) for r in reports)
    movers = [r for r in reports if r['slots'] or r['extras']]
    hist = {}
    for r in reports:
        hist[r['moves']] = hist.get(r['moves'], 0) + 1
    no_moves = [r['id'] for r in reports if not r['slots'] and not r['extras']]
    print(f'{len(reports)} fighters: {len(movers)} with source moves, {len(no_moves)} without; '
          f'{total_issues} issues, {total_warnings} warnings')
    print(f'move histogram: {dict(sorted(hist.items()))}')
    for r in reports:
        for issue in r['issues']:
            print(f'ISSUE {r["id"]}: {issue}')
        for warning in r['warnings']:
            print(f'warn  {r["id"]}: {warning}')
    print(f'report: {out_path}')
    return 1 if total_issues else 0


if __name__ == '__main__':
    sys.exit(main())
