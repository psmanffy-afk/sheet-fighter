#!/usr/bin/env python3
"""Build paginated pose-proof sheets for the imported M.U.G.E.N roster."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pose_proof import (
    PROOF_POSES, STATUS_COLORS, frame_pick_local, load_alias_doc, proof_cell_action,
    proof_effective_for, proof_legend, proof_statuses, proof_summary, row_reuse_source,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'shots/mugen'
CATALOG = ROOT / 'assets/mugen/index.json'
PAGE_ROWS = 18
CELL_W, CELL_H = 150, 100
HEADER_H = 17
LABEL_W = 300
LEGEND_H = 18
PROOF_BACKGROUND = (52, 60, 76)
PROOF_HEADER_BACKGROUND = (22, 27, 38)
PROOF_PAGE_BACKGROUND = (8, 10, 14)

FONT_PATH = ROOT / 'tools/browser_libs/fonts/DejaVuSans-Bold.ttf'
try:
    FONT = ImageFont.truetype(str(FONT_PATH), 14)
    SMALL = ImageFont.truetype(str(FONT_PATH), 10)
except Exception:
    FONT = ImageFont.load_default(size=14)
    SMALL = ImageFont.load_default(size=10)

# A few selected actions have both clean fighter frames and effect-heavy or
# oversized frames. Pick a clean frame by index into the packed row instead of
# the largest-area frame. Indices are zero-based.
FRAME_PICKS = {
    ('mugen-dbz-piccolo', 'special'): 1,
    ('mugen-mvc-strider-hiryu-dark', 'taunt'): 3,
    ('mugen-kof-k9999', 'win'): 2,
    ('mugen-kof-mukai', 'win'): 0,
    ('mugen-kof-mai-ex', 'win'): 0,
    ('mugen-kof-mai-dark', 'win'): 0,
    ('mugen-mvc-war-machine', 'win'): 0,
    ('mugen-mvc-war-machine', 'special'): 0,
    ('mugen-mvc-megaman-x', 'special'): 9,
    ('mugen-joj-midler', 'win'): 0,
    ('mugen-mvc-zangief-mech', 'taunt'): 2,
    ('mugen-ggx-dizzy', 'taunt'): 0,
    ('mugen-ggx-slayer-ex', 'win'): 0,
    ('mugen-kof-angel', 'special'): 2,
    ('mugen-svc-akof-angel', 'special'): 2,
    ('mugen-mvc-chunli-shadow', 'special'): 2,
    ('mugen-mvc-cutman', 'win'): 0,
    ('mugen-mvc-blackheart', 'block'): 1,
    ('mugen-svc-a-mizuchi-kofa', 'win'): 0,
    ('mugen-mvc-war-machine-mega', 'win'): 0,
    ('mugen-mvc-war-machine-mega', 'special'): 0,
    ('mugen-mvc-spiderman-black', 'taunt'): 0,
    ('mugen-kof-whip', 'special'): 10,
    ('mugen-kof-whip', 'hp'): 1,
    ('mugen-kof-whip', 'win'): 0,
    ('mugen-kof-whip', 'lp'): 1,
    ('mugen-kof-yashiro-ex', 'special'): 1,
    ('mugen-kof-yashiro-orochi', 'special'): 1,
    ('mugen-lb-musashi', 'lp'): 2,
    ('mugen-mvc-anakaris', 'taunt'): 0,
    ('mugen-cvs-anakaris', 'taunt'): 0,
    ('mugen-bbb-agito', 'hp'): 0,
    ('mugen-joj-vanilla', 'special'): 0,
    ('mugen-mvc-strider-hiryu-hyper', 'special'): 8,
    ('mugen-svc-alou-kofa', 'kick'): 0,
    ('mugen-ds-pyron', 'win'): 0,
    ('mugen-svc-ada-wong-kofa', 'win'): 0,
    ('mugen-mvc-magneto', 'hp'): 1,
    ('mugen-mvc-servbot', 'hp'): 3,
    ('mugen-mvc-servbot', 'kick'): 1,
    ('mugen-mvc-thanos', 'hp'): 3,
    ('mugen-kof-rugal-shin', 'kick'): 6,
    ('mugen-mvc-anita', 'kick'): 0,
    ('mugen-lb-kaede', 'kick'): 3,
    ('mugen-ah2-mildred', 'lp'): 5,
    ('mugen-ah2-mildred', 'hp'): 5,
    ('mugen-ah2-mildred', 'kick'): 1,
}


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + '…', font=font) > max_width:
        text = text[:-1]
    return text + '…'


def best_frame_index(frames, anim):
    assert frames, 'empty frame list'
    if anim in ('idle', 'walk', 'back', 'block'):
        heights = sorted(f['h'] for f in frames)
        target = heights[len(heights) // 2]
        return min(range(len(frames)), key=lambda i: (abs(frames[i]['h'] - target), -frames[i]['w'] * frames[i]['h']))
    if anim in ('ko', 'hurt'):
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
    bbox = crop.getchannel('A').getbbox()
    if bbox:
        crop = crop.crop(bbox)
    pose_h = CELL_H - HEADER_H
    scale = min((CELL_W - 8) / max(1, crop.width), (pose_h - 8) / max(1, crop.height))
    nw, nh = max(1, int(crop.width * scale)), max(1, int(crop.height * scale))
    thumb = crop.resize((nw, nh), Image.Resampling.NEAREST)
    cell = Image.new('RGB', (CELL_W, CELL_H), PROOF_BACKGROUND)
    cell.paste(PROOF_HEADER_BACKGROUND, (0, 0, CELL_W, HEADER_H))
    cell.paste(thumb, ((CELL_W - nw) // 2, HEADER_H + (pose_h - nh) // 2), thumb)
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
        page = Image.new('RGB', (LABEL_W + CELL_W * len(PROOF_POSES), LEGEND_H + PAGE_ROWS * CELL_H + 8),
                         PROOF_PAGE_BACKGROUND)
        draw = ImageDraw.Draw(page)
        draw.rectangle((0, 0, page.width, LEGEND_H), fill=PROOF_HEADER_BACKGROUND)
        draw.text((8, 3), fit_text(draw, legend, SMALL, page.width - 16), font=SMALL, fill=(220, 225, 235))
        for r, rec in enumerate(group):
            y = LEGEND_H + r * CELL_H + 4
            meta = json.loads((ROOT / rec['meta']).read_text())
            atlas = Image.open(ROOT / rec['sheet']).convert('RGBA')
            aliases = alias_doc['aliases'].get(rec['id'], [])
            row_src = row_reuse_source(aliases)
            statuses = proof_statuses(rec, alias_doc)
            text_w = LABEL_W - 16
            draw.text((8, y + 7), fit_text(draw, rec['name'], FONT, text_w), font=FONT,
                      fill=(255, 255, 255))
            draw.text((8, y + 27), fit_text(draw, rec['id'], SMALL, text_w), font=SMALL,
                      fill=(255, 176, 32))
            draw.text((8, y + 46), fit_text(
                draw, f"{rec['folder']} · {sum(rec['counts'].values())} frames", SMALL, text_w),
                font=SMALL, fill=(163, 173, 186))
            draw.text((8, y + 64), fit_text(draw, f"air {rec['air_file']}", SMALL, text_w),
                      font=SMALL, fill=(163, 173, 186))
            draw.text((8, y + 82), fit_text(
                draw, f"atlas {meta['width']}x{meta['height']} · {rec['sff_file']}", SMALL, text_w),
                font=SMALL, fill=(163, 173, 186))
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
                label = f'{anim}→r{row_idx} · {action_label}' if remapped else f'{anim} · {action_label}'
                status = statuses[anim]
                if status != 'strict':
                    label += f' · {status[0].upper()}'
                draw.text((x + 4, y + 3), fit_text(draw, label, SMALL, CELL_W - 8),
                          font=SMALL, fill=(255, 120, 110) if status == 'fallback' else (255, 220, 120))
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
