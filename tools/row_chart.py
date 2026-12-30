"""Render chosen rows of a sheet at readable size with frame numbers."""
import sys
from PIL import Image, ImageDraw, ImageFont

RAW = "assets/raw"
OUT = "tmp_contact"


def strip(name, rows, page_name, per_page=4, width=1800):
    im = Image.open(f"{RAW}/{name}.png").convert("RGB")
    font = ImageFont.load_default(size=30)
    label_w = 150
    scale = (width - label_w) / im.width
    pages = []
    tiles = []
    for r in rows:
        y0, y1 = r["span"]
        crop = im.crop((0, y0 - 4, im.width, y1 + 22)).convert("RGB")
        draw0 = ImageDraw.Draw(crop)
        for n, f in enumerate(r["frames"]):
            draw0.text((f["x"] + 2, y1 - y0 + 2), str(n), font=font, fill=(255, 214, 64))
        th = max(1, int(crop.height * scale))
        tiles.append((r["index"], crop.resize((width - label_w, th), Image.LANCZOS), r["count"]))
    for p in range(0, len(tiles), per_page):
        group = tiles[p:p + per_page]
        page = Image.new("RGB", (width, sum(t[1].height + 10 for t in group) + 10), (20, 20, 20))
        draw = ImageDraw.Draw(page)
        y = 6
        for idx, tile, count in group:
            page.paste(tile, (label_w, y))
            draw.text((6, y + 4), f"row {idx}", font=font, fill=(255, 214, 64))
            draw.text((6, y + 40), f"{count} frames", font=font, fill=(210, 210, 210))
            y += tile.height + 10
        pages.append(page)
    for i, page in enumerate(pages):
        page.save(f"{OUT}/{page_name}_{i + 1}.png")
        print(f"{OUT}/{page_name}_{i + 1}.png")


if __name__ == "__main__":
    import json

    name = sys.argv[1]
    idx = [int(v) for v in sys.argv[2].split(",")]
    rows_in = json.load(open(f"assets/frames/{name}.json"))["rows"]
    rows = []
    for i in idx:
        b = rows_in[i]
        rows.append({"index": i, "span": (b["y0"], b["y1"]), "count": len(b["frames"]), "frames": b["frames"]})
    strip(name, rows, sys.argv[3], per_page=int(sys.argv[4]) if len(sys.argv) > 4 else 4)
