#!/usr/bin/env python3
"""Build labeled contact sheets for the live intro/crouch/run proof JPEGs.

Each fighter gets one row of three labeled 640x360 frame thumbnails
(intro, crouch, run). Sheets cover KOFA and SFA3 separately and are written
under shots/<collection>/contact-sheets/ with a manifest.json that maps every
sheet to its fighter ids and source JPEG paths.

Usage:
  python3 tools/make_live_pose_contact_sheets.py
  python3 tools/make_live_pose_contact_sheets.py --collection kofa
  python3 tools/make_live_pose_contact_sheets.py --sheet 1   # one preview sheet
"""

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
COLLECTIONS = {
    'kofa': {
        'title': 'KOFA',
        'live': ROOT / 'shots/kofa/live-results.json',
        'out': ROOT / 'shots/kofa/contact-sheets',
        'thumb_w': 160,
        'thumb_h': 90,
        'block_cols': 3,
        'rows_per_sheet': 12,
        'block_font': 13,
        'tag_font': 11,
        'header_font': 17,
    },
    'sfa': {
        'title': 'SFA3',
        'live': ROOT / 'shots/sfa/live-results.json',
        'out': ROOT / 'shots/sfa/contact-sheets',
        'thumb_w': 320,
        'thumb_h': 180,
        'block_cols': 1,
        'rows_per_sheet': 5,
        'block_font': 18,
        'tag_font': 14,
        'header_font': 20,
    },
}
POSES = ('intro', 'crouch', 'run')
POSE_LABELS = {'intro': 'INTRO', 'crouch': 'CROUCH', 'run': 'RUN'}

GAP = 4
BLOCK_LABEL_H = 20
ROW_GAP = 6
MARGIN = 10
HEADER_H = 34
BG = (14, 16, 20)
PANEL_BG = (24, 27, 33)
TEXT = (240, 236, 226)
MUTED = (170, 176, 186)
ACCENT = (255, 208, 96)
POSE_COLORS = {'intro': (255, 208, 96), 'crouch': (130, 220, 255), 'run': (150, 245, 170)}


def load_font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def fit_thumb(image, width, height):
    if image.size == (width, height):
        return image
    return image.resize((width, height), Image.Resampling.LANCZOS)


def build_sheet(cfg, rows, sheet_no, sheet_count, start, end, total, out_path):
    thumb_w = cfg['thumb_w']
    thumb_h = cfg['thumb_h']
    block_cols = cfg['block_cols']
    rows_per_sheet = cfg['rows_per_sheet']
    block_label_h = cfg['block_font'] + 7
    block_w = thumb_w * len(POSES) + GAP * (len(POSES) - 1)
    sheet_w = MARGIN * 2 + block_w * block_cols + MARGIN * (block_cols - 1)
    rows_used = math.ceil(len(rows) / block_cols)
    block_h = block_label_h + thumb_h
    sheet_h = HEADER_H + rows_used * block_h + max(0, rows_used - 1) * ROW_GAP + MARGIN

    sheet = Image.new('RGB', (sheet_w, sheet_h), BG)
    draw = ImageDraw.Draw(sheet)
    header_font = load_font(cfg['header_font'])
    block_font = load_font(cfg['block_font'])
    tag_font = load_font(cfg['tag_font'])

    header = (f"{cfg['title']} live pose proof - sheet {sheet_no:02d}/{sheet_count:02d} "
              f'- fighters {start}-{end} of {total}')
    draw.text((MARGIN, 8), header, fill=TEXT, font=header_font)
    draw.text((sheet_w - MARGIN - 160, 11), 'intro / crouch / run', fill=MUTED, font=tag_font)

    for index, entry in enumerate(rows):
        col = index // rows_per_sheet
        row = index % rows_per_sheet
        x0 = MARGIN + col * (block_w + MARGIN)
        y0 = HEADER_H + row * (block_h + ROW_GAP)
        draw.rectangle((x0, y0, x0 + block_w, y0 + block_h), fill=PANEL_BG)
        label = f"{entry['fighter']}  [{entry['name']}]"
        draw.text((x0 + 4, y0 + 2), label, fill=ACCENT, font=block_font)
        img_y = y0 + block_label_h
        for p_idx, pose in enumerate(POSES):
            img_x = x0 + p_idx * (thumb_w + GAP)
            shot_path = ROOT / entry['shots'][pose]
            with Image.open(shot_path) as image:
                sheet.paste(fit_thumb(image.convert('RGB'), thumb_w, thumb_h), (img_x, img_y))
            tag = POSE_LABELS[pose]
            tag_w = draw.textlength(tag, font=tag_font)
            pad = 3 if cfg['tag_font'] <= 12 else 5
            tag_h = cfg['tag_font'] + 7
            draw.rectangle((img_x + pad, img_y + pad, img_x + pad + tag_w + 8, img_y + pad + tag_h), fill=(0, 0, 0))
            draw.text((img_x + pad + 4, img_y + pad + 2), tag, fill=POSE_COLORS[pose], font=tag_font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, 'JPEG', quality=88, subsampling=0)
    return sheet_w, sheet_h


def load_collection(collection):
    cfg = COLLECTIONS[collection]
    doc = json.loads(cfg['live'].read_text(encoding='utf-8'))
    rows = []
    for row in doc['pose_results']:
        shots = {}
        for pose in POSES:
            rel = (row.get(pose) or {}).get('shot')
            if not isinstance(rel, str):
                raise SystemExit(f"{row.get('fighter')}: missing {pose} shot path")
            shots[pose] = rel
        rows.append({'fighter': row['fighter'], 'name': row.get('name', ''), 'shots': shots})
    return cfg, rows


def generate_collection(collection, sheet_filter=None, limit=None):
    cfg, rows = load_collection(collection)
    if limit:
        rows = rows[:limit]
    out_dir = cfg['out']
    out_dir.mkdir(parents=True, exist_ok=True)
    total = len(rows)
    per_sheet = cfg['block_cols'] * cfg['rows_per_sheet']
    sheet_count = math.ceil(total / per_sheet)
    manifest = {
        'collection': collection,
        'title': cfg['title'],
        'source': str(cfg['live'].relative_to(ROOT)),
        'fighters': total,
        'sheet_size': per_sheet,
        'sheet_count': sheet_count,
        'poses': list(POSES),
        'sheets': [],
    }
    selected = [sheet_filter] if sheet_filter else list(range(1, sheet_count + 1))
    for sheet_no in selected:
        start_idx = (sheet_no - 1) * per_sheet
        end_idx = min(total, start_idx + per_sheet)
        chunk = rows[start_idx:end_idx]
        if not chunk:
            continue
        filename = f'{collection}-sheet-{sheet_no:02d}.jpg'
        out_path = out_dir / filename
        w, h = build_sheet(cfg, chunk, sheet_no, sheet_count,
                           start_idx + 1, end_idx, total, out_path)
        manifest['sheets'].append({
            'sheet': sheet_no,
            'file': filename,
            'width': w,
            'height': h,
            'fighters': chunk,
        })
        print(f'{out_path.relative_to(ROOT)}: {len(chunk)} fighters, {w}x{h}', flush=True)
    if not sheet_filter:
        (out_dir / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
        print(f"{out_dir.relative_to(ROOT)}/manifest.json: {sheet_count} sheets, {total} fighters", flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection', choices=sorted(COLLECTIONS), action='append')
    parser.add_argument('--sheet', type=int, help='build only one 1-based sheet (preview)')
    parser.add_argument('--limit', type=int, help='limit fighters for preview')
    args = parser.parse_args()
    collections = args.collection or sorted(COLLECTIONS)
    for collection in collections:
        generate_collection(collection, sheet_filter=args.sheet, limit=args.limit)


if __name__ == '__main__':
    main()
