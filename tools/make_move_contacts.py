#!/usr/bin/env python3
"""Build visual contact sheets for the extra source moves of a roster slice.

Each fighter row shows one representative frame (largest frame) of every extra
move row. Reviewers use the pages to spot effect-only, wrong-character, blank
or broken move artwork. Pages are written to the output folder with an index
and a text listing.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = 6
CELL_W, CELL_H = 132, 128
LABEL_W = 220
HEADER_H = 22
ROW_H = 138
BG = (14, 18, 26)
CELL_BG = (24, 30, 42)

try:
    FONT = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 13)
    SMALL = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 10)
except Exception:
    FONT = ImageFont.load_default(size=13)
    SMALL = FONT


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + '…', font=font) > max_width:
        text = text[:-1]
    return text + '…'


def paste_frame(cell, png, frame):
    crop = png.crop((frame['x'], frame['y'], frame['x'] + frame['w'], frame['y'] + frame['h']))
    avail_w, avail_h = CELL_W - 10, CELL_H - 26
    scale = min(avail_w / max(1, crop.width), avail_h / max(1, crop.height), 1.6)
    nw, nh = max(1, int(crop.width * scale)), max(1, int(crop.height * scale))
    thumb = crop.resize((nw, nh), Image.Resampling.NEAREST)
    cell.paste(thumb, ((CELL_W - nw) // 2, (avail_h - nh) // 2 + 2), thumb)


def build_page(group, collection, page_no):
    page = Image.new('RGB', (LABEL_W + CELL_W * COLUMNS, HEADER_H + ROW_H * len(group)), (8, 10, 14))
    draw = ImageDraw.Draw(page)
    draw.rectangle((0, 0, page.width, HEADER_H), fill=(22, 27, 38))
    draw.text((8, 4), f'{collection.upper()} extra source moves · page {page_no} · first/most visible frame of each extra move', font=SMALL, fill=(220, 225, 235))
    entries = []
    for r, rec in enumerate(group):
        y = HEADER_H + r * ROW_H + 4
        meta = json.loads((ROOT / rec['meta']).read_text(encoding='utf-8'))
        extras = rec.get('extraMoveList') or []
        draw.text((8, y + 6), fit_text(draw, rec.get('name') or rec['id'], FONT, LABEL_W - 12), font=FONT, fill=(255, 255, 255))
        draw.text((8, y + 26), rec['id'], font=SMALL, fill=(255, 176, 32))
        draw.text((8, y + 42), f'{14 + len(extras)} moves · {len(rec.get("extraMoves") or {})} slots + {len(extras)} extras', font=SMALL, fill=(163, 173, 186))
        entries.append({'id': rec['id'], 'extras': len(extras)})
        if not extras:
            draw.text((8, y + 62), 'no extra source moves', font=SMALL, fill=(150, 110, 110))
            continue
        sheet_rel = rec.get('moveSheet')
        if not sheet_rel or not (ROOT / sheet_rel).exists():
            draw.text((8, y + 62), 'MISSING MOVE SHEET', font=SMALL, fill=(255, 90, 90))
            continue
        png = Image.open(ROOT / sheet_rel).convert('RGBA')
        rows = meta.get('moveRows') or []
        anims = rec.get('moveAnims') or {}
        for c, info in enumerate(extras[:COLUMNS]):
            x = LABEL_W + c * CELL_W
            cell = Image.new('RGB', (CELL_W - 4, CELL_H - 4), CELL_BG)
            anim = info.get('anim')
            spec = anims.get(anim)
            row_frames = rows[spec['row']].get('frames') if spec and spec['row'] < len(rows) else None
            if row_frames:
                best = max(row_frames, key=lambda f: (f['w'] * f['h'], f['w']))
                paste_frame(cell, png, best)
            page.paste(cell, (x + 2, y + 2))
            label = f'{info.get("id")} {info.get("name", "")}'
            draw.text((x + 6, y + CELL_H - 18), fit_text(draw, label, SMALL, CELL_W - 12), font=SMALL, fill=(230, 226, 190))
        if len(extras) > COLUMNS:
            draw.text((LABEL_W + 6, y + ROW_H - 16), f'+{len(extras) - COLUMNS} more extras in meta', font=SMALL, fill=(170, 170, 170))
    return page, entries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--collection', choices=['kofa', 'mugen', 'all'], default='all')
    parser.add_argument('--start', type=int, default=0)
    parser.add_argument('--end', type=int, default=0)
    parser.add_argument('--per-page', type=int, default=7)
    parser.add_argument('--out', type=Path, default=Path('build/audit_moves'))
    args = parser.parse_args()
    collections = ['kofa', 'mugen'] if args.collection == 'all' else [args.collection]
    args.out.mkdir(parents=True, exist_ok=True)
    for collection in collections:
        chars = json.loads((ROOT / f'assets/{collection}/index.json').read_text(encoding='utf-8'))['characters']
        end = args.end or len(chars)
        group = chars[args.start:end]
        prefix = f'contacts-{collection}-{args.start}'
        index = []
        page_no = 0
        for offset in range(0, len(group), args.per_page):
            chunk = group[offset:offset + args.per_page]
            page, entries = build_page(chunk, collection, page_no)
            path = args.out / f'{prefix}-{page_no:03d}.png'
            page.save(path, optimize=True)
            index.append({'page': page_no, 'file': path.name, 'fighters': entries})
            page_no += 1
        (args.out / f'{prefix}-index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
        print(f'{collection}[{args.start}:{end}]: {len(group)} fighters, {page_no} pages in {args.out}')


if __name__ == '__main__':
    main()
