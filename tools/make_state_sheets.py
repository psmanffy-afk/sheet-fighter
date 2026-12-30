"""Build the 13-state row-audit sheets from the corrected frame JSON."""
import json
from PIL import Image, ImageDraw, ImageFont

try:
    FONT = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 15)
    SMALL = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 12)
except Exception:
    FONT = ImageFont.load_default(size=15)
    SMALL = FONT

SPECS = {
    'ken': ('assets/raw/ken_sfa3_arcade.png', 'assets/frames/ken_sfa3_arcade.json', [
        ('idle', 0, 0, 5, 'STANCE', False),
        ('walk', 1, 0, 5, 'WALK FORWARD', False),
        ('back', 12, 0, 5, 'WALK FORWARD reversed (legacy row 12)', True),
        ('jump', 2, 0, 6, 'FORWARD JUMP', False),
        ('lp', 3, 0, 3, 'JAB', False),
        ('hp', 4, 0, 5, 'STRONG / FIERCE', False),
        ('kick', 5, 1, 4, 'SHORT', False),
        ('special', 6, 0, 6, 'SHOURYUU KEN', False),
        ('block', 7, 0, 1, 'GUARD', False),
        ('hurt', 8, 1, 3, 'HIGH HIT', False),
        ('ko', 9, 0, 3, 'KNOCKED DOWN', False),
        ('win', 10, 0, 4, 'VICTORY 1', False),
        ('taunt', 11, 1, 3, 'VICTORY 2 (sheet has no taunt row)', False),
    ]),
    'dan': ('assets/raw/dan_sfa3.png', 'assets/frames/dan_sfa3.json', [
        ('idle', 0, 0, 6, 'STANCE', False),
        ('walk', 1, 0, 5, 'WALK FORWARD', False),
        ('back', 12, 0, 5, 'WALK FORWARD reversed (legacy row 12)', True),
        ('jump', 2, 0, 7, 'JUMP', False),
        ('lp', 3, 0, 2, 'JAB', False),
        ('hp', 4, 0, 3, 'STRONG', False),
        ('kick', 5, 0, 2, 'SHORT', False),
        ('special', 6, 1, 4, 'KORYUU KEN', False),
        ('block', 7, 0, 1, 'GUARD', False),
        ('hurt', 8, 1, 3, 'HIGH HIT', False),
        ('ko', 9, 0, 3, 'KNOCKED DOWN', False),
        ('win', 10, 0, 3, 'VICTORY 2', False),
        ('taunt', 11, 1, 2, 'JUMP TAUNT', False),
    ]),
    'cammy': ('assets/raw/cammy_sfa3.png', 'assets/frames/cammy_sfa3.json', [
        ('idle', 0, 0, 7, 'STANCE', False),
        ('walk', 1, 0, 6, 'WALK FORWARD', False),
        ('back', 2, 0, 6, 'WALK BACKWARD', False),
        ('jump', 3, 0, 8, 'JUMP', False),
        ('lp', 4, 0, 3, 'JAB', False),
        ('hp', 5, 1, 5, 'STRONG', False),
        ('kick', 6, 1, 3, 'SHORT', False),
        ('special', 7, 0, 6, 'SPIRAL ARROW', False),
        ('block', 8, 0, 1, 'GUARD', False),
        ('hurt', 9, 1, 3, 'HIGH HIT', False),
        ('ko', 10, 2, 2, 'KNOCKED DOWN', False),
        ('win', 11, 1, 4, 'VICTORY 1', False),
        ('taunt', 12, 1, 5, 'TAUNT / INTRO 2', False),
    ]),
    'karin': ('assets/raw/karin_sfa3.png', 'assets/frames/karin_sfa3.json', [
        ('idle', 0, 1, 8, 'STANCE', False),
        ('walk', 1, 0, 12, 'WALK FORWARD', False),
        ('back', 2, 0, 12, 'WALK BACKWARD', False),
        ('jump', 3, 0, 12, 'JUMP', False),
        ('lp', 4, 0, 3, 'JAB', False),
        ('hp', 5, 0, 5, 'STRONG', False),
        ('kick', 6, 1, 4, 'SHORT', False),
        ('special', 7, 0, 10, 'HOU SHOU', False),
        ('block', 8, 0, 0, 'GUARD', False),
        ('hurt', 9, 1, 4, 'HEAD HIT', False),
        ('ko', 10, 4, 4, 'KNOCKED DOWN', False),
        ('win', 11, 0, 6, 'VICTORY 2', False),
        ('taunt', 12, 4, 7, 'INTRO 1 / TAUNT / VICTORY 1', False),
    ]),
    'dhalsim': ('assets/raw/dhalsim_sfa3.png', 'assets/frames/dhalsim_sfa3.json', [
        ('idle', 0, 0, 6, 'STANCE', False),
        ('walk', 1, 0, 5, 'WALK FORWARD', False),
        ('back', 2, 0, 4, 'WALK BACKWARD', False),
        ('jump', 3, 0, 6, 'FORWARD JUMP', False),
        ('lp', 4, 0, 3, 'JAB', False),
        ('hp', 5, 0, 5, 'STRETCHED STRONG', False),
        ('kick', 6, 0, 5, 'STRETCHED SHORT', False),
        ('special', 7, 0, 3, 'YOGA FIRE', False),
        ('block', 9, 0, 0, 'GUARD', False),
        ('hurt', 10, 0, 2, 'HIGH HIT', False),
        ('ko', 11, 0, 6, 'KNOCKED DOWN', False),
        ('win', 12, 0, 3, 'VICTORY 1', False),
        ('taunt', 12, 0, 3, 'VICTORY 1 (shared taunt)', False),
    ]),
}

logs = []
for fid, (sheet_path, meta_path, states) in SPECS.items():
    src = Image.open(sheet_path).convert('RGBA')
    meta = json.load(open(meta_path))
    rows = []
    for state, row, start, end, label, reverse in states:
        frames = meta['rows'][row]['frames'][start:end + 1]
        if reverse:
            frames = list(reversed(frames))
        imgs = []
        for fr in frames:
            crop = src.crop((fr['x'], fr['y'], fr['x'] + fr['w'], fr['y'] + fr['h'])).convert('RGBA')
            # The source sheets use a bright green key. Remove it so the
            # state audit shows the sprite on the dark panel, like the game.
            px = crop.load()
            keys = ((88, 160, 112), (126, 184, 146))
            for yy in range(crop.height):
                for xx in range(crop.width):
                    r, g, b, a = px[xx, yy]
                    if any(abs(r - kr) <= 10 and abs(g - kg) <= 10 and abs(b - kb) <= 10
                           for kr, kg, kb in keys):
                        px[xx, yy] = (0, 0, 0, 0)
            crop = crop.resize((max(1, int(crop.width * 1.15)), max(1, int(crop.height * 1.15))), Image.NEAREST)
            imgs.append(crop)
        w = sum(im.width + 8 for im in imgs) + 250
        h = max([im.height for im in imgs] + [52]) + 10
        cell = Image.new('RGBA', (max(w, 900), h), (16, 20, 28, 255))
        d = ImageDraw.Draw(cell)
        d.text((10, 8), f'{state.upper()}  row {row}  {label}', font=FONT, fill=(255, 255, 255, 255))
        d.text((10, 30), f'anim frames {start}-{end}' + (' reversed' if reverse else '') + f'  |  {len(frames)} shown', font=SMALL, fill=(255, 220, 120, 255))
        x = 250
        for im in imgs:
            cell.alpha_composite(im, (x, 8))
            x += im.width + 8
        rows.append(cell)
        logs.append({
            'fighter': fid, 'state': state, 'row': row, 'label': label,
            'anim': f'{start}-{end}' + (' reversed' if reverse else ''),
            'shown': len(frames), 'sheet': sheet_path, 'meta': meta_path,
            'status': 'row-audit',
        })
    width = max(r.width for r in rows)
    height = sum(r.height for r in rows)
    out = Image.new('RGBA', (width, height), (8, 10, 14, 255))
    y = 0
    for r in rows:
        out.alpha_composite(r, (0, y))
        y += r.height
    path = f'shots/sfa/states-{fid}.png'
    out.convert('RGB').save(path)
    print(path, out.size)

json.dump(logs, open('shots/sfa/state-logs.json', 'w'), indent=1)
print('logs', len(logs))
