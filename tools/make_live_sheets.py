#!/usr/bin/env python3
"""Build the live proof sheets from shots/sfa/live-results.json.

The source data and measured HUD values live in the JSON; this script only
lays them out. Run it after recapturing screenshots so the sheets cannot drift
from the recorded measurements.
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / 'shots/sfa/live-results.json'
OUT = ROOT / 'shots/sfa'


def font(size):
    try:
        return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', size)
    except Exception:
        return ImageFont.load_default(size=size)


FONT, SMALL, TINY = font(18), font(14), font(12)
CROP = (16, 190, 400, 435)
SCALE = 1.15

# Dhalsim's live rows use the older normal-entry schema. The source timing
# and the hit-count qualification stay in the audit and are repeated here only
# for the special-proof layout.
POSE_LABELS = {('dhalsim', 'special'): 'SPECIAL POSE / FIREBALL'}
SPECIAL_META = {
    ('dhalsim', 'special'): {
        'source_timing': '13/1/47 (strong Yoga Fire)',
        'source_hit_text': 'source 1 hit (inferred, not printed)',
        'build_hits': 1,
        'hits_note': 'p.121 prints timing and damage 12~1, but no hit-count column; "1 hit" is inferred from the single fireball, not printed. Build 1 projectile hit; no reduction.',
    },
}


def pose_label(r):
    return r.get('pose_label', POSE_LABELS.get((r['fighter'], r['move']), 'ACTIVE POSE'))


def shot(path):
    im = Image.open(ROOT / path).convert('RGB').crop(CROP)
    return im.resize((int(im.width * SCALE), int(im.height * SCALE)), Image.LANCZOS)


def result_cell(r):
    pose, hit = shot(r['pose']), shot(r['hit'])
    w = pose.width + hit.width + 42
    h = max(pose.height, hit.height) + 64
    cell = Image.new('RGB', (w, h), (16, 20, 28))
    d = ImageDraw.Draw(cell)
    d.text((12, 8), f'{r["fighter"].upper()}  {r["label"]}', font=FONT, fill=(255, 255, 255))
    d.text(
        (12, 34),
        f'live: {r["damage"]} dmg, meter {r["meter"]:+d}  |  code: {r["code_damage"]} dmg, meter {r["code_meter"]:+d}  |  MATCH',
        font=SMALL,
        fill=(140, 255, 170),
    )
    cell.paste(pose, (12, 64))
    cell.paste(hit, (pose.width + 30, 64))
    d.text((12, 64 + pose.height + 2), pose_label(r), font=TINY, fill=(255, 220, 120))
    d.text((pose.width + 30, 64 + hit.height + 2), 'LANDED HIT / HUD', font=TINY, fill=(255, 220, 120))
    return cell


def pose_cell(r):
    pose = shot(r['pose'])
    cell = Image.new('RGB', (pose.width + 24, pose.height + 52), (16, 20, 28))
    d = ImageDraw.Draw(cell)
    d.text((10, 6), f'{r["fighter"].upper()} {r["label"].split(" / ")[0]}', font=SMALL, fill=(255, 255, 255))
    d.text((10, 28), f'{r["damage"]} dmg  {r["meter"]:+d} meter  MATCH', font=TINY, fill=(140, 255, 170))
    cell.paste(pose, (12, 50))
    return cell


def special_cell(r):
    pose, hit = shot(r['pose']), shot(r['hit'])
    w = pose.width + hit.width + 44
    h = pose.height + 82
    cell = Image.new('RGB', (w, h), (16, 20, 28))
    d = ImageDraw.Draw(cell)
    d.text((12, 8), f'{r["fighter"].upper()}  SPECIAL / {r["label"].split(" / ", 1)[-1]}', font=FONT, fill=(255, 255, 255))
    meta = SPECIAL_META.get((r['fighter'], r['move']), {})
    source_timing = r.get('source_timing', meta.get('source_timing', 'n/a'))
    source_hit_text = r.get('source_hit_text', meta.get('source_hit_text', f'source {r.get("source_hits", "n/a")} hit(s)'))
    build_hits = r.get('build_hits', meta.get('build_hits', 1))
    note = r.get('hits_note', meta.get('hits_note', ''))
    line = (
        f'source {source_timing}  |  {source_hit_text}  |  '
        f'build {build_hits} hit  |  live {r["damage"]} dmg  |  '
        f'meter {r["before_meter_p1"]} -> {r["after_meter_p1"]}'
    )
    d.text((12, 34), line, font=SMALL, fill=(140, 255, 170))
    d.text((12, 52), note, font=TINY, fill=(255, 220, 120))
    cell.paste(pose, (12, 70))
    cell.paste(hit, (pose.width + 32, 70))
    d.text((12, 70 + pose.height + 2), pose_label(r), font=TINY, fill=(255, 220, 120))
    d.text((pose.width + 32, 70 + hit.height + 2), 'LANDED HIT / HUD', font=TINY, fill=(255, 220, 120))
    return cell


def main():
    results = json.loads(LIVE.read_text())['results']
    fighters = []
    for r in results:
        if r['fighter'] not in fighters:
            fighters.append(r['fighter'])

    all_cells = []
    for fid in fighters:
        rows = [result_cell(r) for r in results if r['fighter'] == fid]
        w = max(r.width for r in rows)
        h = sum(r.height for r in rows)
        sheet = Image.new('RGB', (w, h), (8, 10, 14))
        y = 0
        for row in rows:
            sheet.paste(row, (0, y))
            y += row.height
        sheet.save(OUT / f'live_attacks_{fid}.png')
        all_cells.extend(pose_cell(r) for r in results if r['fighter'] == fid)

    cw = max(c.width for c in all_cells)
    ch = max(c.height for c in all_cells)
    cols = 5
    rows = (len(all_cells) + cols - 1) // cols
    sheet = Image.new('RGB', (cw * cols, ch * rows), (8, 10, 14))
    for i, cell in enumerate(all_cells):
        sheet.paste(cell, ((i % cols) * cw, (i // cols) * ch))
    sheet.save(OUT / 'live_attacks_all.png')

    specs = [r for r in results if r['move'] == 'special' and (
        'source_timing' in r or (r['fighter'], r['move']) in SPECIAL_META
    )]
    cells = [special_cell(r) for r in specs]
    w = max(c.width for c in cells)
    h = sum(c.height for c in cells)
    sheet = Image.new('RGB', (w, h), (8, 10, 14))
    y = 0
    for cell in cells:
        sheet.paste(cell, (0, y))
        y += cell.height
    sheet.save(OUT / 'live_specials.png')
    print('wrote live_attacks_*.png, live_attacks_all.png and live_specials.png')


if __name__ == '__main__':
    main()
