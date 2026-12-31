#!/usr/bin/env python3
"""Visual-quality audit for every mapped source move row (slots sp1..sup2 + extras).

For a roster slice this reads each fighter's move sheet, measures every frame of
every source move row (slots and extras), and flags suspicious artwork:

  blank            no frame has visible pixels
  tiny             largest frame is under 1% of the idle pose area
  low-palette      less than 50% of visible pixels match the character's sheet colours
  no-character      less than 15% match (likely an effect/projectile-only row)
  duplicate-row    the whole row is pixel-identical to an earlier row of the fighter
  single-pose      every frame is identical (static art)
  one-frame        the row has only one frame
  height-outlier   visible height is far from the idle height

Use --render DIR to write one inspection image per flagged fighter (each flagged
move row shows up to 6 evenly spaced frames). This is a review helper; the
release verifier stays tools/verify_movesets.mjs.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import audit_move_meta as amm  # noqa: E402

CELL_W, CELL_H = 128, 118
LABEL_W = 250
ROW_H = 128
BG = (14, 18, 26)
CELL_BG = (24, 30, 42)

try:
    FONT = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 13)
    SMALL = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 10)
except Exception:
    FONT = ImageFont.load_default(size=13)
    SMALL = FONT


def frame_stats(png, frame, palette):
    crop = png.crop((frame['x'], frame['y'], frame['x'] + frame['w'], frame['y'] + frame['h'])).convert('RGBA')
    alpha = crop.getchannel('A').point(lambda a: 255 if a > 24 else 0)
    bbox = alpha.getbbox()
    digest = hashlib.sha1(crop.tobytes()).hexdigest()[:16]
    if not bbox:
        return {'px': 0, 'bw': 0, 'bh': 0, 'match': 0.0, 'digest': digest}
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    small = crop.resize((min(64, crop.width), min(64, crop.height)), Image.Resampling.NEAREST)
    opaque = matched = 0
    for r, g, b, a in small.getdata():
        if a > 48:
            opaque += 1
            if (r >> 4, g >> 4, b >> 4) in palette:
                matched += 1
    return {
        'px': bw * bh, 'bw': bw, 'bh': bh,
        'match': round(matched / opaque, 3) if opaque else 0.0,
        'digest': digest,
    }


def idle_reference(meta, rec):
    rows = meta.get('rows') or []
    area = 0
    if rows:
        for frame in (rows[0].get('frames') or [])[:4]:
            area = max(area, int(frame.get('w', 0)) * int(frame.get('h', 0)))
    return max(area, 1)


def audit_char(idx, rec, render_dir=None):
    meta_path = ROOT / rec['meta']
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    entry = meta.get('entry') or {}
    anims = entry.get('moveAnims') or {}
    rows = meta.get('moveRows') or []
    out = {'idx': idx, 'id': rec['id'], 'name': rec.get('name'), 'rows': {}, 'flags': []}
    if not anims:
        return out
    sheet_path = ROOT / entry.get('moveSheet', '')
    if not entry.get('moveSheet') or not sheet_path.exists():
        out['flags'].append('missing-move-sheet')
        return out
    png = Image.open(sheet_path).convert('RGBA')
    base_sheet = ROOT / rec.get('sheet', '')
    palette = amm.sheet_palette(base_sheet) if rec.get('sheet') and base_sheet.exists() else set()
    idle_h = int((meta.get('rows') or [{}])[0].get('frames', [{}])[0].get('h', 100) or 100)
    idle_area = idle_reference(meta, rec)
    seen_hashes = {}
    extra_by_anim = {info.get('anim'): info for info in (entry.get('extraMoveList') or [])}
    for key, spec in anims.items():
        row_index = spec.get('row')
        if row_index is None or row_index >= len(rows):
            out['flags'].append(f'{key}:missing-row')
            continue
        frames = rows[row_index].get('frames') or []
        stats = [frame_stats(png, f, palette) for f in frames]
        nonempty = [s for s in stats if s['px'] > 0]
        row_hash = hashlib.sha1(''.join(s['digest'] for s in stats).encode()).hexdigest()[:16]
        best = max(stats, key=lambda s: (s['px'], s['bw'] * s['bh'])) if stats else {'px': 0, 'bw': 0, 'bh': 0, 'match': 0.0}
        match = max((s['match'] for s in nonempty), default=0.0)
        # best frame's match is not always the most representative, so use the
        # largest frame with opaque pixels for palette scoring when possible.
        top = max(nonempty, key=lambda s: s['px']) if nonempty else None
        if top is not None:
            match = top['match']
        distinct = len({s['digest'] for s in stats})
        info = {
            'row': row_index, 'frames': len(stats), 'nonempty': len(nonempty),
            'max_px': best['px'], 'max_w': best['bw'], 'max_h': best['bh'],
            'palette_match': match, 'row_hash': row_hash, 'distinct_frames': distinct,
            'name': (extra_by_anim.get(key) or {}).get('name'),
            'flags': [],
        }
        flags = info['flags']
        if not nonempty:
            flags.append('blank')
        else:
            if best['px'] < max(1, int(0.01 * idle_area)):
                flags.append('tiny')
            if match < 0.5:
                flags.append('low-palette')
            if match < 0.15:
                flags.append('no-character')
            if row_hash in seen_hashes:
                flags.append(f'duplicate-of-{seen_hashes[row_hash]}')
            if best['bh'] and (best['bh'] < 0.35 * idle_h or best['bh'] > 2.2 * idle_h):
                flags.append('height-outlier')
        if len(stats) == 1:
            flags.append('one-frame')
        elif distinct == 1:
            flags.append('single-pose')
        if row_hash not in seen_hashes:
            seen_hashes[row_hash] = key
        out['rows'][key] = info
        for flag in flags:
            out['flags'].append(f'{key}:{flag}')
    if render_dir and out['flags']:
        render_char(out, entry, anims, png, meta, Path(render_dir))
    return out


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + '…', font=font) > max_width:
        text = text[:-1]
    return text + '…'


def render_char(out, entry, anims, png, meta, render_dir):
    render_dir.mkdir(parents=True, exist_ok=True)
    flagged = []
    for key in anims:
        info = out['rows'].get(key)
        if info and info['flags']:
            flagged.append((key, info))
    if not flagged:
        return
    rows = meta.get('moveRows') or []
    cols = 6
    height = 22 + ROW_H * len(flagged)
    page = Image.new('RGB', (LABEL_W + CELL_W * cols, height), (8, 10, 14))
    draw = ImageDraw.Draw(page)
    draw.rectangle((0, 0, page.width, 22), fill=(22, 27, 38))
    draw.text((8, 4), f"{out['id']} — visual flags ({out['name'] or ''})", font=SMALL, fill=(220, 225, 235))
    for r, (key, info) in enumerate(flagged):
        y = 22 + r * ROW_H
        draw.text((8, y + 8), key, font=FONT, fill=(255, 255, 255))
        draw.text((8, y + 28), fit_text(draw, str(info.get('name') or ''), SMALL, LABEL_W - 12), font=SMALL, fill=(230, 226, 190))
        draw.text((8, y + 44), fit_text(draw, ', '.join(info['flags']), SMALL, LABEL_W - 12), font=SMALL, fill=(255, 150, 120))
        draw.text((8, y + 60), f"{info['frames']}f match {info['palette_match']} max {info['max_w']}x{info['max_h']}", font=SMALL, fill=(163, 173, 186))
        frames = rows[info['row']].get('frames') or []
        if not frames:
            continue
        if len(frames) > cols:
            picks = [round(i * (len(frames) - 1) / (cols - 1)) for i in range(cols)]
        else:
            picks = list(range(len(frames)))
        for c, fi in enumerate(picks):
            frame = frames[fi]
            crop = png.crop((frame['x'], frame['y'], frame['x'] + frame['w'], frame['y'] + frame['h']))
            avail_w, avail_h = CELL_W - 10, CELL_H - 24
            scale = min(avail_w / max(1, crop.width), avail_h / max(1, crop.height), 1.2)
            nw, nh = max(1, int(crop.width * scale)), max(1, int(crop.height * scale))
            thumb = crop.resize((nw, nh), Image.Resampling.NEAREST)
            x = LABEL_W + c * CELL_W
            cell = Image.new('RGB', (CELL_W - 4, CELL_H - 4), CELL_BG)
            cell.paste(thumb, ((CELL_W - 4 - nw) // 2, (CELL_H - 4 - nh) // 2), thumb)
            page.paste(cell, (x + 2, y + 2))
            draw.text((x + 6, y + CELL_H - 18), f'frame {fi}', font=SMALL, fill=(150, 160, 175))
    page.save(render_dir / f"render-{out['id']}.png", optimize=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--collection', choices=['kofa', 'mugen', 'all'], default='all')
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int, default=0)
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--render', type=Path, default=None, help='write inspection PNGs for flagged fighters')
    parser.add_argument('--quiet', action='store_true')
    args = parser.parse_args()
    collections = ['kofa', 'mugen'] if args.collection == 'all' else [args.collection]
    reports = []
    for collection in collections:
        chars = json.loads((ROOT / f'assets/{collection}/index.json').read_text(encoding='utf-8'))['characters']
        end = args.end or len(chars)
        for idx in range(args.start, min(end, len(chars))):
            rec = chars[idx]
            report = audit_char(idx, rec, args.render)
            report['collection'] = collection
            reports.append(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({'reports': reports}, indent=1), encoding='utf-8')
    total_rows = sum(len(r['rows']) for r in reports)
    flagged_chars = [r for r in reports if r['flags']]
    flag_counts = {}
    for report in flagged_chars:
        for key in report['rows']:
            for flag in report['rows'][key]['flags']:
                name = flag.split('-of-')[0]
                flag_counts[name] = flag_counts.get(name, 0) + 1
    print(f'Visual audit: {len(reports)} fighters, {total_rows} source rows, '
          f'{len(flagged_chars)} fighters with flags, {sum(flag_counts.values())} row flags')
    print('flag counts:', json.dumps(flag_counts, sort_keys=True))
    if not args.quiet:
        for report in flagged_chars:
            print(f"flag  {report['collection']}[{report['idx']}] {report['id']}: {'; '.join(report['flags'])}")


if __name__ == '__main__':
    main()
