"""Zoomed, numbered frames for one row of a sheet, wrapped into lines.

Usage: python tools/frame_zoom.py <name> <row> [scale] [per_line]
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

RAW = "assets/raw"
OUT = "tmp_contact"


def build(name, row, scale=2.0, per_line=10):
    os.makedirs(OUT, exist_ok=True)
    meta = json.load(open(f"assets/frames/{name}.json"))
    band = meta["rows"][row]
    sheet = Image.open(f"{RAW}/{name}.png").convert("RGB")
    font = ImageFont.load_default(size=20)
    frames = band["frames"]
    cells = []
    for n, f in enumerate(frames):
        crop = sheet.crop((f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]))
        crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))), Image.LANCZOS)
        cells.append((n, crop))
    cell_w = max(c.width for _, c in cells) + 14
    cell_h = max(c.height for _, c in cells) + 26
    columns = min(per_line, len(cells))
    lines = (len(cells) + columns - 1) // columns
    page = Image.new("RGB", (cell_w * columns, cell_h * lines + 4), (26, 26, 26))
    draw = ImageDraw.Draw(page)
    for i, (n, crop) in enumerate(cells):
        x = (i % columns) * cell_w
        y = (i // columns) * cell_h + 4
        page.paste(crop, (x + 6, y + 18))
        draw.text((x + 6, y), f"{n}", font=font, fill=(255, 214, 64))
        draw.rectangle((x + 4, y + 16, x + 6 + crop.width, y + 18 + crop.height), outline=(90, 90, 90))
    path = f"{OUT}/{name}_r{row}_zoom.png"
    page.save(path)
    print(path, page.size)


if __name__ == "__main__":
    build(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 2.0,
          int(sys.argv[4]) if len(sys.argv) > 4 else 10)
