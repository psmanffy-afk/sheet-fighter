"""One card per animation row: first frame and middle frame, labelled.

Cheaper to read than full-width strips when a sheet has many rows.
"""
import json
import sys

from PIL import Image, ImageDraw, ImageFont

RAW = "assets/raw"
OUT = "tmp_contact"


def build(name, per_page=16, zoom=0.8):
    meta = json.load(open(f"assets/frames/{name}.json"))
    sheet = Image.open(f"{RAW}/{name}.png").convert("RGB")
    font = ImageFont.load_default(size=22)
    cards = []
    for i, row in enumerate(meta["rows"]):
        frames = row["frames"]
        picks = [frames[0], frames[len(frames) // 2]]
        h = max(f["h"] for f in picks)
        w = sum(f["w"] for f in picks) + 30
        card = Image.new("RGB", (max(w, 380), h + 14), (20, 20, 20))
        draw = ImageDraw.Draw(card)
        x = 6
        for f in picks:
            crop = sheet.crop((f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]))
            card.paste(crop, (x, 8))
            x += f["w"] + 12
        draw.text((6, 0), f"r{i}  {len(frames)}f", font=font, fill=(255, 214, 64))
        cards.append(card)
    pages = [cards[i:i + per_page] for i in range(0, len(cards), per_page)]
    for p, group in enumerate(pages):
        height = sum(int(c.height * zoom) + 6 for c in group)
        width = max(int(c.width * zoom) for c in group)
        page = Image.new("RGB", (width, height), (12, 12, 12))
        y = 0
        for c in group:
            small = c.resize((int(c.width * zoom), int(c.height * zoom)), Image.LANCZOS)
            page.paste(small, (0, y))
            y += small.height + 6
        path = f"{OUT}/{name}_cards_{p + 1}.png"
        page.save(path)
        print(path, page.size)


if __name__ == "__main__":
    build(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 16, float(sys.argv[3]) if len(sys.argv) > 3 else 0.8)
