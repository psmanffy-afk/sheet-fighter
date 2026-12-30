"""Render every animation in js/data.js for review, one page per character.

Reads the anim map exported by tools/dump_anims.mjs so the preview always
matches the game data instead of a hand copy.
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAW = "assets/raw"
FRAMES = "assets/frames"
OUT = "tmp_contact"
MAX_W = 1760
PAGE_H = 1500


def keyed(meta_path, sheet_path):
    meta = json.load(open(meta_path))
    arr = np.array(Image.open(sheet_path).convert("RGBA"))
    bg = np.array(meta["bg"], dtype=int)
    dist = np.abs(arr[:, :, :3].astype(int) - bg).sum(axis=2)
    alpha = np.where(dist <= 22, 0, np.where(dist >= 58, 255, ((dist - 22) / 36 * 255))).astype(np.uint8)
    arr[:, :, 3] = alpha
    return meta, Image.fromarray(arr, "RGBA")


def make_strip(sheet, frames, font):
    scale = 1.0
    width = sum(f["w"] + 6 for f in frames) + 12
    if width > MAX_W - 300:
        scale = (MAX_W - 300) / width
    crops = []
    for f in frames:
        crop = sheet.crop((f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]))
        if scale < 1:
            crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))), Image.LANCZOS)
        crops.append(crop)
    height = max(c.height for c in crops) if crops else 10
    strip = Image.new("RGB", (MAX_W, height + 8), (196, 196, 196))
    x = 296
    for crop in crops:
        strip.paste(crop, (x, 4), crop)
        x += crop.width + 6
    return strip


def main(char_id):
    os.makedirs(OUT, exist_ok=True)
    entry = json.load(open(f"{OUT}/anims.json"))[char_id]
    anims = entry["anims"]
    meta, sheet = keyed(entry["meta"], entry["sheet"])
    font = ImageFont.load_default(size=20)
    label_font = ImageFont.load_default(size=18)
    pages = []
    page = Image.new("RGB", (MAX_W, PAGE_H), (30, 30, 30))
    draw = ImageDraw.Draw(page)
    y = 8
    draw.text((10, y), f"{char_id} - {len(anims)} animations", font=font, fill=(255, 214, 64))
    y += 30
    for name, spec in anims.items():
        row = meta["rows"][spec["row"]]
        start = spec.get("from", 0)
        end = min(spec.get("to", len(row["frames"]) - 1), len(row["frames"]) - 1)
        frames = row["frames"][start:end + 1]
        if spec.get("reverse"):
            frames = list(reversed(frames))
        strip = make_strip(sheet, frames, font)
        if y + strip.height + 8 > PAGE_H - 10:
            pages.append(page)
            page = Image.new("RGB", (MAX_W, PAGE_H), (30, 30, 30))
            draw = ImageDraw.Draw(page)
            y = 8
        label = f"{name}  r{spec['row']}  {start}-{end}  {len(frames)}f  {spec.get('fps', 12)}fps"
        if spec.get("loop"):
            label += "  loop"
        draw.text((10, y + 4), label, font=label_font, fill=(240, 240, 240))
        page.paste(strip, (0, y + 24))
        draw.line((0, y + strip.height + 26, MAX_W, y + strip.height + 26), fill=(70, 70, 70))
        y += strip.height + 34
    pages.append(page)
    for i, p in enumerate(pages):
        path = f"{OUT}/{char_id}_anims_{i + 1}.png"
        p.save(path)
        print(path, p.size)


if __name__ == "__main__":
    for arg in sys.argv[1:] or json.load(open(f"{OUT}/anims.json")).keys():
        main(arg)
