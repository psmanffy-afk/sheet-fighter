#!/usr/bin/env python3
"""Build paginated pose-proof sheets for the imported KOFA roster."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pose_proof import (
    PROOF_POSES, STATUS_COLORS, frame_pick_local, load_alias_doc, proof_cell_action,
    proof_effective_for, proof_legend, proof_statuses, proof_summary, row_reuse_source,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'shots/kofa'
CATALOG = ROOT / 'assets/kofa/index.json'
PAGE_ROWS = 18
CELL_W, CELL_H = 150, 92
LABEL_W = 250
LEGEND_H = 18
PROOF_BACKGROUND = (16, 20, 28)

# Cleaner frame indices into the packed row when the largest-area frame is
# an effect-only or blurred frame instead of the fighter body.
FRAME_PICKS = {
    ('kofa-cyborg-n02', 'kick'): 4,
    ('kofa-angel', 'special'): 2,
    ('kofa-bad-shingo', 'special'): 4,
    ('kofa-bao', 'special'): 1,
    ('kofa-bobby-ologun', 'taunt'): 0,
    ('kofa-charlie', 'idle'): 1,
    ('kofa-domino', 'special'): 0,
    ('kofa-enja', 'special'): 2,
    ('kofa-iori-nikaido', 'taunt'): 0,
    ('kofa-izuko', 'taunt'): 1,
    ('kofa-jagaoh-jazu', 'taunt'): 0,
    ('kofa-jyazu', 'taunt'): 0,
    ('kofa-orochi-bloo', 'hurt'): 1,
    ('kofa-orochi-bloo', 'special'): 4,
    ('kofa-orochi-bloo', 'win'): 1,
    ('kofa-princess-athena', 'special'): 0,
    ('kofa-yashiro', 'special'): 0,
    ('kofa-yuko', 'special'): 0,
}

try:
    FONT = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 14)
    SMALL = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 10)
except Exception:
    FONT = ImageFont.load_default(size=14)
    SMALL = FONT


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + '…', font=font) > max_width:
        text = text[:-1]
    return text + '…'


def best_frame_index(frames, anim):
    assert frames, 'empty frame list'
    if anim in ('idle', 'walk', 'ko', 'hurt', 'block'):
        return 0
    return max(range(len(frames)), key=lambda i: (frames[i]['w'] * frames[i]['h'], frames[i]['w']))


def proof_cell_frame(rec, anim, meta, alias_doc):
    row_idx, start, end = proof_effective_for(alias_doc, rec['id'], anim)
    all_frames = meta['rows'][row_idx]['frames']
    frames = all_frames[start:end + 1]
    assert frames, f'empty effective frames {rec["id"]} {anim}'
    pick = FRAME_PICKS.get((rec['id'], anim))
    local = frame_pick_local(pick, start, end, len(all_frames), f'{rec["id"]} {anim}')
    if local is None:
        local = best_frame_index(frames, anim)
    return {'row': row_idx, 'from': start, 'to': end, 'frame': start + local,
            'rect': frames[local]}


def fit_pose(atlas, frame):
    crop = atlas.crop((frame['x'], frame['y'], frame['x'] + frame['w'], frame['y'] + frame['h']))
    scale = min((CELL_W - 8) / crop.width, (CELL_H - 8) / crop.height)
    nw, nh = max(1, int(crop.width * scale)), max(1, int(crop.height * scale))
    thumb = crop.resize((nw, nh), Image.Resampling.NEAREST)
    cell = Image.new('RGB', (CELL_W, CELL_H), PROOF_BACKGROUND)
    cell.paste(thumb, ((CELL_W - nw) // 2, (CELL_H - nh) // 2), thumb)
    return cell


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(CATALOG.read_text())
    chars = catalog['characters']
    alias_doc = load_alias_doc()
    summary = proof_summary(chars, alias_doc)
    index = []
    total_pages = (len(chars) + PAGE_ROWS - 1) // PAGE_ROWS
    legend = proof_legend(summary)
    for page_no in range(total_pages):
        group = chars[page_no * PAGE_ROWS:(page_no + 1) * PAGE_ROWS]
        page = Image.new('RGB', (LABEL_W + CELL_W * len(PROOF_POSES), LEGEND_H + PAGE_ROWS * CELL_H + 8), (8, 10, 14))
        draw = ImageDraw.Draw(page)
        draw.rectangle((0, 0, page.width, LEGEND_H), fill=(22, 27, 38))
        draw.text((8, 3), fit_text(draw, legend, SMALL, page.width - 16), font=SMALL, fill=(220, 225, 235))
        for r, rec in enumerate(group):
            y = LEGEND_H + r * CELL_H + 4
            meta = json.loads((ROOT / rec['meta']).read_text())
            atlas = Image.open(ROOT / rec['sheet']).convert('RGBA')
            aliases = alias_doc['aliases'].get(rec['id'], [])
            row_src = row_reuse_source(aliases)
            statuses = proof_statuses(rec, alias_doc)
            draw.text((8, y + 8), rec['name'][:26], font=FONT, fill=(255, 255, 255))
            draw.text((8, y + 30), rec['id'], font=FONT, fill=(255, 176, 32))
            draw.text((8, y + 50), f"{rec['folder']} folder · {sum(rec['counts'].values())} frames", font=SMALL, fill=(163, 173, 186))
            draw.text((8, y + 65), f"atlas {meta['width']}x{meta['height']}", font=SMALL, fill=(163, 173, 186))
            frame_indices = []
            for c, anim in enumerate(PROOF_POSES):
                info = proof_cell_frame(rec, anim, meta, alias_doc)
                row_idx = info['row']
                frame = info['rect']
                frame_indices.append(info['frame'])
                x = LABEL_W + c * CELL_W
                cell = fit_pose(atlas, frame)
                page.paste(cell, (x, y))
                remapped, action_label = proof_cell_action(rec, anim, row_idx, row_src)
                label = f'{anim}→r{row_idx} · {action_label}' if remapped else f'{anim} r{row_idx} · {action_label}'
                status = statuses[anim]
                if status != 'strict':
                    label += f' · {status[0].upper()}'
                draw.text((x + 4, y + 2), fit_text(draw, label, SMALL, CELL_W - 8), font=SMALL,
                          fill=(255, 120, 110) if status == 'fallback' else (255, 220, 120))
                draw.rectangle((x, y, x + CELL_W - 1, y + CELL_H - 1), outline=STATUS_COLORS[status])
            index.append({'id': rec['id'], 'name': rec['name'], 'page': page_no + 1, 'row': r + 1,
                          'status': statuses, 'frame_index': frame_indices})
            atlas.close()
        path = OUT / f'poses-{page_no + 1:03d}.png'
        page.save(path, optimize=True)
        print(path.name, len(group), 'characters')
    (OUT / 'pose-index.json').write_text(json.dumps({'pages': total_pages, 'summary': summary, 'cells': index}, indent=1))
    print('summary', summary)
    print('wrote', total_pages, 'pages for', len(chars), 'characters')


if __name__ == '__main__':
    main()
