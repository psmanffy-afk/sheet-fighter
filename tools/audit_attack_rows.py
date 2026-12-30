#!/usr/bin/env python3
"""Audit normal attack rows against source AIR/SFA3 attack hitboxes.

For every KOFA and M.U.G.E.N catalog entry, read the source AIR file using the
importer's own pack/AIR selection and check that the selected actions for lp, hp
and kick contain at least one Clsn1 hitbox. For SFA3, check the 30 generated
browser attack rows (lp/mp/hp/lk/mk/hk across five fighters) have positive
hitbox boxes and valid hitFrames. The special row is audited separately and
reported as outside the normal-attack criterion (some packs use hitboxless
projectile/summon specials).

Run:
  python3 tools/audit_attack_rows.py --roster mugen --packs-dir build/mugen/extracted
  python3 tools/audit_attack_rows.py --roster kofa
  python3 tools/audit_attack_rows.py --roster sfa
  python3 tools/audit_attack_rows.py --roster all
"""
import argparse
import concurrent.futures
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import import_kofa as ik
import import_mugen as im

ACT_RE = re.compile(r'\[\s*Begin\s+Action\s+(-?\d+)\s*\]', re.I)
FRAME_RE = re.compile(
    r'^\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)(?:\s*,\s*([^;]*))?'
)
ATTACK_ROWS = ('lp', 'hp', 'kick', 'special')
NORMAL_ROWS = ('lp', 'hp', 'kick')
SFA_JS = r"""
import { SFA_ROSTER } from './js/data.js';
const rows = ['lp', 'mp', 'hp', 'lk', 'mk', 'hk'];
let checked = 0;
const bad = [];
for (const f of SFA_ROSTER) {
  for (const row of rows) {
    checked++;
    const m = f.moves[row];
    const a = m && f.anims[m.anim];
    const hi = m && Array.isArray(m.hitFrames) ? m.hitFrames[1] : -1;
    const ok = m && a && m.box && m.box.w > 0 && m.box.h > 0 &&
      Array.isArray(m.hitFrames) && m.hitFrames.length === 2 &&
      m.hitFrames[0] >= 0 && hi >= m.hitFrames[0] &&
      m.hitFrames[0] >= a.from && hi <= (a.to ?? a.from);
    if (!ok) bad.push([f.id, row]);
  }
}
console.log(JSON.stringify({ fighters: SFA_ROSTER.length, checked, bad }));
"""


def default_packs_dir():
    """Prefer the pipeline extraction dir, then this workspace's local cache."""
    build = ROOT / 'build/mugen/extracted'
    if build.is_dir() and any(p.is_dir() for p in build.iterdir()):
        return build
    cache = ROOT / 'tmpdownloads/newchars/extracted'
    if cache.is_dir():
        return cache
    return build


class FolderZip:
    """Minimal zipfile-like reader so the audit reuses choose_pack_files()."""

    def __init__(self, folder):
        self.folder = folder
        self.files = {
            p.relative_to(folder).as_posix(): p
            for p in folder.rglob('*')
            if p.is_file() and p.suffix.lower() in im.PACK_EXTENSIONS
        }

    def namelist(self):
        return list(self.files)

    def read(self, name):
        return self.files[name].read_bytes()


def parse_air_blocks(text, first_only=False):
    """Return {action: [lines]} matching the importer duplicate policy."""
    blocks = {}
    cur = None
    skip = False
    for raw in text.splitlines():
        line = raw.split(';', 1)[0].strip()
        m = ACT_RE.match(line)
        if m:
            num = int(m.group(1))
            if first_only and num in blocks:
                cur = None
                skip = True
            else:
                blocks.setdefault(num, [])
                cur = num
                skip = False
            continue
        if cur is not None and not skip and line:
            blocks[cur].append(line)
    return blocks


def action_info(lines):
    """Return (frame_refs, clsn1_boxes, clsn2_boxes, clsn1_frames)."""
    refs = []
    c1 = c2 = 0
    pending_c1 = pending_c2 = 0
    c1_frames = 0
    for line in lines:
        m = re.match(r'Clsn1\s*:\s*(\d+)', line, re.I)
        if m:
            pending_c1 = int(m.group(1))
            continue
        m = re.match(r'Clsn2\s*:\s*(\d+)', line, re.I)
        if m:
            pending_c2 = int(m.group(1))
            continue
        if re.match(r'Clsn1(?:Default)?\s*\[', line, re.I):
            c1 += 1
            continue
        if re.match(r'Clsn2(?:Default)?\s*\[', line, re.I):
            c2 += 1
            continue
        m = FRAME_RE.match(line)
        if m:
            refs.append((
                int(m.group(1)), int(m.group(2)), int(m.group(3)),
                int(m.group(4)), int(m.group(5)), (m.group(6) or '').strip(),
            ))
            if pending_c1 > 0:
                c1_frames += 1
            pending_c1 = pending_c2 = 0
    if c1 == 0 and any(re.match(r'Clsn1\s*:\s*[1-9]', line, re.I) for line in lines):
        c1 = 1
    return refs, c1, c2, c1_frames


def audit_air(air_text, actions, first_only=False):
    blocks = parse_air_blocks(air_text, first_only=first_only)
    out = {}
    for row in ATTACK_ROWS:
        action = actions.get(row)
        lines = blocks.get(action) if isinstance(action, int) else None
        if lines is None:
            out[row] = {
                'action': action, 'exists': False, 'frames': 0,
                'clsn1': 0, 'clsn2': 0, 'clsn1_frames': 0,
            }
            continue
        refs, c1, c2, c1f = action_info(lines)
        out[row] = {
            'action': action, 'exists': True, 'frames': len(refs),
            'clsn1': c1, 'clsn2': c2, 'clsn1_frames': c1f,
        }
    return out


def audit_mugen(packs_dir):
    catalog = json.loads((ROOT / 'assets/mugen/index.json').read_text(encoding='utf-8'))
    manifest = {
        e['id']: e for e in json.loads((ROOT / 'tools/mugen_sources.json').read_text(encoding='utf-8'))
    }
    results = []
    for rec in catalog['characters']:
        entry = manifest[rec['id']]
        try:
            folder = im.find_pack_folder(packs_dir, entry['folder'], entry.get('archive'))
            folder_zip = FolderZip(folder)
            chosen = im.choose_pack_files(folder_zip, entry['folder'])
            air_name = chosen['air']
            text = folder_zip.read(air_name).decode('latin1', 'replace')
            res = audit_air(text, rec['actions'], first_only=True)
            bad = {row: value for row, value in res.items() if value['clsn1'] <= 0}
            results.append({'id': rec['id'], 'air': air_name, 'rows': res, 'bad': bad})
        except Exception as exc:
            results.append({'id': rec['id'], 'error': f'{type(exc).__name__}: {exc}'})
    return results


def audit_kofa(workers=8, limit=0):
    catalog = json.loads((ROOT / 'assets/kofa/index.json').read_text(encoding='utf-8'))
    manifest = {
        e['id']: e for e in json.loads((ROOT / 'tools/kofa_drive.json').read_text(encoding='utf-8'))
    }
    entries = []
    for rec in catalog['characters']:
        entry = manifest.get(rec.get('drive_id'))
        if not entry:
            entry = next(
                (x for x in manifest.values() if x['name'] == rec.get('source_file')), None
            )
        entries.append((rec, entry))
    if limit:
        entries = entries[:limit]

    def one(item):
        rec, entry = item
        if not entry:
            return {'id': rec['id'], 'error': 'no manifest entry'}
        try:
            data = ik.drive_download(entry['id'], filename=entry['name'])
            zf = zipfile.ZipFile(io.BytesIO(data))
            air_name, _sff_name = ik.choose_pack_files(zf)
            text = zf.read(air_name).decode('latin1', 'replace')
            res = audit_air(text, rec['actions'], first_only=False)
            bad = {row: value for row, value in res.items() if value['clsn1'] <= 0}
            return {'id': rec['id'], 'air': air_name, 'rows': res, 'bad': bad}
        except Exception as exc:
            return {'id': rec['id'], 'error': f'{type(exc).__name__}: {exc}'}

    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for index, record in enumerate(pool.map(one, entries), 1):
            out.append(record)
            if index % 100 == 0:
                print(f'kofa {index}/{len(entries)}', flush=True)
    return out


def audit_sfa():
    proc = subprocess.run(
        ['node', '--input-type=module', '-e', SFA_JS],
        cwd=ROOT, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        return {'error': (proc.stderr or proc.stdout).strip()}
    return json.loads(proc.stdout.strip().splitlines()[-1])


def summarize(label, results):
    errors = [r for r in results if r.get('error')]
    bad_normal = []
    bad_special = 0
    for r in results:
        if r.get('error'):
            continue
        for row in NORMAL_ROWS:
            info = r['rows'].get(row)
            if info and info['clsn1'] <= 0:
                bad_normal.append((r['id'], row, info['action'], info['clsn1']))
        info = r['rows'].get('special')
        if info and info['clsn1'] <= 0:
            bad_special += 1
    print(
        f'{label}: checked {len(results)} fighters, {len(results) * len(NORMAL_ROWS)} normal rows '
        f'(lp/hp/kick), errors {len(errors)}, hitboxless normal rows {len(bad_normal)}',
        flush=True,
    )
    print(
        f'{label}: special rows without Clsn1 (outside normal-attack scope): {bad_special}',
        flush=True,
    )
    for error in errors[:20]:
        print('  ERROR', error, flush=True)
    for item in bad_normal[:100]:
        print('  BAD', item, flush=True)
    return {
        'fighters_checked': len(results),
        'normal_rows_checked': len(results) * len(NORMAL_ROWS),
        'errors': errors,
        'bad_normal_rows': bad_normal,
        'special_rows_without_clsn1': bad_special,
    }


def summarize_sfa(result):
    if result.get('error'):
        print(f'sfa: ERROR {result["error"]}', flush=True)
        return {'fighters_checked': 0, 'normal_rows_checked': 0, 'errors': [result],
                'bad_normal_rows': []}
    bad = result.get('bad', [])
    print(
        f'sfa: checked {result["fighters"]} fighters, {result["checked"]} browser attack rows '
        f'(lp/mp/hp/lk/mk/hk), errors 0, hitboxless normal rows {len(bad)}',
        flush=True,
    )
    for item in bad[:100]:
        print('  BAD', item, flush=True)
    return {
        'fighters_checked': result['fighters'],
        'normal_rows_checked': result['checked'],
        'errors': [],
        'bad_normal_rows': bad,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roster', choices=('mugen', 'kofa', 'sfa', 'all'), default='all')
    parser.add_argument('--packs-dir', type=Path, default=None)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--limit', type=int, default=0, help='KOFA entry limit for quick runs')
    parser.add_argument('--json', type=Path, help='write full audit results JSON')
    args = parser.parse_args()

    results = []
    summaries = {}
    if args.roster in ('mugen', 'all'):
        packs_dir = args.packs_dir or default_packs_dir()
        print(f'mugen packs dir: {packs_dir}', flush=True)
        mugen = audit_mugen(packs_dir)
        results.extend({'roster': 'mugen', **r} for r in mugen)
        summaries['mugen'] = summarize('mugen', mugen)
    if args.roster in ('kofa', 'all'):
        kofa = audit_kofa(workers=args.workers, limit=args.limit)
        results.extend({'roster': 'kofa', **r} for r in kofa)
        summaries['kofa'] = summarize('kofa', kofa)
    if args.roster in ('sfa', 'all'):
        summaries['sfa'] = summarize_sfa(audit_sfa())
    if args.json:
        args.json.write_text(
            json.dumps({'summaries': summaries, 'results': results}, indent=1),
            encoding='utf-8',
        )
        print(f'wrote {args.json}', flush=True)
    failed = any(
        summary['errors'] or summary['bad_normal_rows']
        for summary in summaries.values()
    )
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
