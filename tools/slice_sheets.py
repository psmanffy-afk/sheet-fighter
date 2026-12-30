"""Find animation rows and sprite frames in a flat-background MUGEN sheet.

Writes a JSON frame map per sheet and labeled contact sheets for review.
"""
import json
import os
import sys
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAW = "assets/raw"
OUT = "assets/frames"
CONTACT = "tmp_contact"

TOLERANCE = 26
MIN_FRAME_W = 16
MIN_FRAME_H = 22


def runs(mask):
    out = []
    start = None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        if not v and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(mask) - 1))
    return out


def background_color(arr):
    flat = arr[:, :, :3].reshape(-1, 3)
    counted = Counter(map(tuple, flat[::53]))
    return np.array(counted.most_common(1)[0][0], dtype=int)


def foreground(arr, bg):
    rgb = arr[:, :, :3].astype(int)
    fg = np.abs(rgb - bg).sum(axis=2) > TOLERANCE
    # Some SFF exports paint thick black bars between rows. Treat rows that are
    # mostly flat background or mostly black as separators, not as sprite parts.
    black = (rgb[:, :, 0] < 12) & (rgb[:, :, 1] < 12) & (rgb[:, :, 2] < 12)
    separator = (fg.sum(axis=1) < 30) | (black.mean(axis=1) > 0.9)
    fg[separator] = False
    # Pure black padding bars stay out of the frame boxes; outlines inside a
    # sprite are still drawn because the box only trims the outside padding.
    fg &= ~black
    # Drop isolated pixels so JPEG-ish noise and dust do not become frames.
    keep = np.zeros_like(fg)
    keep[1:-1, 1:-1] = (
        fg[1:-1, 1:-1]
        & (fg[:-2, 1:-1] | fg[2:, 1:-1] | fg[1:-1, :-2] | fg[1:-1, 2:])
    )
    return keep


def bands_of(fg):
    bands = []
    for y0, y1 in runs(fg.any(axis=1)):
        if y1 - y0 + 1 < 12:
            continue
        sub = fg[y0:y1 + 1]
        spans = runs(sub.any(axis=0))
        frames = []
        for x0, x1 in spans:
            if x1 - x0 + 1 < MIN_FRAME_W:
                continue
            rows = np.where(sub[:, x0:x1 + 1].any(axis=1))[0]
            top, bottom = y0 + rows.min(), y0 + rows.max()
            if bottom - top + 1 < MIN_FRAME_H:
                continue
            frames.append({"x": int(x0), "y": int(top), "w": int(x1 - x0 + 1), "h": int(bottom - top + 1)})
        if not frames:
            continue
        frames = split_merged(sub, y0, frames)
        if frames:
            bands.append({"y0": int(y0), "y1": int(y1), "frames": frames})
    return bands


def split_merged(sub, y0, frames):
    """Wide blobs are touching sprites. Cut them at the row's typical sprite width."""
    if not frames:
        return frames
    widths = sorted(f["w"] for f in frames)
    median_w = widths[len(widths) // 2]
    if median_w < 12:
        return frames
    out = []
    for f in frames:
        if f["w"] <= median_w * 2.1:
            out.append(f)
            continue
        count = max(2, round(f["w"] / median_w))
        step = f["w"] / count
        for k in range(count):
            x0 = int(f["x"] + k * step)
            x1 = int(min(f["x"] + f["w"], f["x"] + (k + 1) * step)) - 1
            if x1 - x0 < 8:
                continue
            block = sub[:, x0:x1 + 1]
            rows = np.where(block.any(axis=1))[0]
            if not len(rows):
                continue
            cols = np.where(block.any(axis=0))[0]
            left = x0 + int(cols.min())
            right = x0 + int(cols.max())
            out.append({
                "x": left,
                "y": int(y0 + rows.min()),
                "w": int(right - left + 1),
                "h": int(rows.max() - rows.min() + 1),
            })
    return out


def contact(sheet_name, bands, page_rows=10):
    im = Image.open(f"{RAW}/{sheet_name}.png").convert("RGB")
    font = ImageFont.load_default(size=26)
    label_w = 210
    target_w = 1900
    scale = (target_w - label_w) / im.width
    tiles = []
    for i, band in enumerate(bands):
        crop = im.crop((0, band["y0"], im.width, band["y1"] + 1))
        th = max(1, int(crop.height * scale))
        tiles.append((i, crop.resize((target_w - label_w, th), Image.LANCZOS), len(band["frames"])))
    pages = []
    for p in range(0, len(tiles), page_rows):
        group = tiles[p:p + page_rows]
        page = Image.new("RGB", (target_w, sum(t[1].height for t in group) + 8 * len(group)), (18, 18, 18))
        draw = ImageDraw.Draw(page)
        y = 4
        for i, tile, count in group:
            page.paste(tile, (label_w, y))
            draw.text((8, y + 4), f"row {i}", font=font, fill=(255, 214, 64))
            draw.text((8, y + 34), f"{count} frames", font=font, fill=(200, 200, 200))
            draw.line((0, y - 2, target_w, y - 2), fill=(70, 70, 70))
            y += tile.height + 8
        pages.append(page)
    for n, page in enumerate(pages):
        page.save(f"{CONTACT}/{sheet_name}_p{n + 1}.png")


def main(names):
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CONTACT, exist_ok=True)
    for name in names:
        arr = np.array(Image.open(f"{RAW}/{name}.png").convert("RGBA"))
        bg = background_color(arr)
        fg = foreground(arr, bg)
        bands = bands_of(fg)
        data = {
            "sheet": f"assets/raw/{name}.png",
            "width": int(arr.shape[1]),
            "height": int(arr.shape[0]),
            "bg": [int(v) for v in bg],
            "rows": bands,
        }
        with open(f"{OUT}/{name}.json", "w") as fh:
            json.dump(data, fh)
        contact(name, bands)
        print(name, "rows:", len(bands), "frames:", sum(len(b["frames"]) for b in bands))


if __name__ == "__main__":
    main(sys.argv[1:] or ["rugal", "goku", "goku_gt_ssj4", "trunks", "gotenks", "luffy", "akatsuki", "gohan"])
