"""Extract named action strips from a labeled SFA3 arcade sheet.

The sheets use two checker greens and place a text label above each action.
Crops start below the label band, then split the strip at the widest gaps.
"""
import json
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

BG1 = np.array([88, 160, 112])
BG2 = np.array([126, 184, 146])
LABEL_H = 12

# Manual left-edge repairs for frames whose head sits in the previous column
# run: (sheet, action) -> frame index -> (dx, dw).
FRAME_TWEAKS = {
    ("ken_sfa3_arcade", "lp"): {1: (0, 0, -8, 8)},
    ("ken_sfa3_arcade", "hp"): {2: (0, 0, -8, 8)},
}

# The sheet's 6-frame Spiral Arrow ends on the extended drill. The source
# recovery is 21 frames after the active window, so keep the final drill pose
# for one extra derived frame (a hold, not a newly drawn source pose).
EXTRA_FRAMES = {
    ("cammy_sfa3", "special"): 1,
}

# Rows where the first column run contains two sprites. Explicit x ranges keep
# the punch/body-blow frame separate from the guard beside it.
MANUAL_BOXES = {
    ("dan_sfa3", "lp"): [(24, 110), (120, 195), (225, 340)],
    ("dan_sfa3", "hp"): [(450, 546), (550, 615), (645, 746), (750, 846)],
    ("karin_sfa3", "lp"): [(12, 130), (140, 260), (270, 390),
                            (400, 520), (530, 650)],
    ("karin_sfa3", "hp"): [(12, 100), (110, 200), (210, 300),
                            (310, 400), (410, 500), (510, 600),
                            (610, 650)],
    ("karin_sfa3", "kick"): [(12, 125), (135, 250), (275, 375),
                              (400, 500), (510, 625)],
    ("cammy_sfa3", "lp"): [(16, 125), (145, 245), (265, 365),
                            (385, 485), (505, 560)],
    ("cammy_sfa3", "hp"): [(540, 625), (630, 715), (720, 805),
                            (810, 895), (900, 985), (990, 1040)],
    ("cammy_sfa3", "kick"): [(16, 95), (100, 180), (185, 265), (270, 330)],
    ("cammy_sfa3", "special"): [(16, 115), (120, 220), (225, 325),
                                 (330, 430), (435, 535), (540, 620)],
    # The Yoga Fire projectile is a continuous strip. Split the first eight
    # fireball frames into equal source boxes instead of one wide strip.
    ("dhalsim_sfa3", "fireball"): [(24, 64), (66, 106), (108, 148),
                                     (150, 190), (192, 232), (234, 274),
                                     (276, 316), (318, 358)],
    # Six source sprites per row: guard, wind-up, reach, full stretch,
    # retract and end guard. Keep the full-limb pose in one box.
    ("dhalsim_sfa3", "hp"): [(24, 109), (118, 213), (222, 359),
                             (368, 604), (613, 750), (759, 899)],
    ("dhalsim_sfa3", "kick"): [(24, 100), (109, 164), (173, 294),
                               (303, 517), (526, 647), (656, 781)],
}

# name: (x0, x1, y0, y1, frame_count)
KEN_ACTIONS = {
    "idle": (24, 457, 24, 129, 6),
    "walk": (24, 504, 138, 241, 6),
    "jump": (630, 1090, 1192, 1315, 7),
    "lp": (31, 381, 266, 360, 4),
    "hp": (428, 914, 266, 360, 6),
    "kick": (24, 620, 520, 620, 6),  # SHORT
    "special": (24, 525, 2367, 2504, 7),
    "block": (24, 165, 3038, 3139, 2),
    "hurt": (24, 400, 3279, 3378, 4),
    "ko": (24, 624, 3387, 3509, 4),
    "win": (24, 368, 4137, 4266, 5),
    "taunt": (449, 824, 4137, 4266, 4),
    "back": (24, 504, 138, 241, 6),  # walk row, played in reverse
}

CAMMY_ACTIONS = {
    "idle": (16, 650, 147, 262, 8),
    "walk": (16, 620, 263, 383, 8),
    "back": (16, 650, 384, 505, 8),
    "jump": (16, 750, 1469, 1616, 9),
    "lp": (16, 560, 507, 618, 5),  # JAB
    "hp": (540, 1040, 507, 618, 6),  # STRONG
    "kick": (16, 330, 756, 884, 4),
    "special": (16, 620, 2252, 2363, 6),
    "block": (16, 165, 3322, 3430, 2),
    "hurt": (16, 350, 3560, 3678, 4),  # HIGH HIT
    "ko": (16, 600, 3678, 3802, 6),  # KNOCKED DOWN
    "win": (16, 400, 4311, 4432, 5),
    "taunt": (16, 600, 4196, 4310, 6),
}

KARIN_ACTIONS = {
    "idle": (12, 900, 24, 139, 9),  # STANCE
    "walk": (12, 900, 139, 227, 13),  # WALK FORWARD
    "back": (12, 900, 227, 336, 13),  # WALK BACKWARD
    "jump": (12, 1180, 1703, 1836, 13),
    "lp": (12, 650, 336, 438, 5),  # JAB
    "hp": (12, 650, 438, 541, 7),  # STRONG
    "kick": (12, 700, 666, 757, 6),  # SHORT
    "special": (12, 1250, 3569, 3665, 11),  # HOU SHOU
    "block": (12, 107, 4850, 4945, 1),
    "hurt": (12, 600, 5076, 5178, 5),
    "ko": (12, 850, 5178, 5291, 7),
    "win": (12, 650, 6495, 6616, 7),
    "taunt": (12, 900, 5725, 5842, 11),
}

DAN_ACTIONS = {
    "idle": (24, 457, 24, 132, 7),
    "walk": (24, 425, 141, 244, 6),
    "jump": (24, 579, 824, 946, 8),
    "lp": (24, 420, 253, 364, 3),  # JAB
    "hp": (450, 930, 253, 364, 5),  # STRONG
    "kick": (24, 300, 373, 490, 3),  # SHORT only; FORWARD starts at x=300
    "special": (24, 448, 1502, 1630, 5),
    "block": (24, 162, 1639, 1741, 2),
    "hurt": (24, 348, 1891, 1991, 4),
    "ko": (24, 673, 2000, 2121, 4),
    "win": (24, 364, 2608, 2710, 4),
    "taunt": (594, 800, 2497, 2599, 3),
    "back": (24, 425, 141, 244, 6),  # walk row, played in reverse
}

# Dhalsim uses the same labelled SFA3 sheet series as the original four.
# The two long-limb rows are the far versions; the guide's far counts are
# 3/9/10 (JAB), 10/4/15 (STRETCHED STRONG), 8/4/12 (STRETCHED SHORT).
DHALSIM_ACTIONS = {
    "idle": (24, 700, 155, 265, 7),  # STANCE
    "walk": (24, 660, 274, 384, 6),  # WALK FORWARD; six safe poses
    "back": (830, 1160, 274, 384, 5),  # WALK BACKWARD; skip the clipped lead-in
    "jump": (24, 650, 1697, 1830, 7),  # FORWARD JUMP
    "lp": (24, 420, 393, 535, 4),  # JAB
    "hp": (24, 900, 544, 643, 6),  # STRETCHED STRONG
    "kick": (24, 800, 1022, 1142, 6),  # STRETCHED SHORT
    "special": (24, 350, 3225, 3352, 4),  # YOGA FIRE
    "fireball": (24, 358, 3343, 3381, 8),  # YOGA FIRE projectile strip (manual)
    "block": (24, 110, 4734, 4846, 1),  # GUARD
    "hurt": (24, 410, 4988, 5095, 3),  # HIGH HIT
    "ko": (24, 800, 5104, 5222, 7),  # KNOCKED DOWN
    "win": (24, 485, 5626, 5760, 7),  # VICTORY 1; seven distinct sprites
}


def get_mask(img):
    a = np.array(img).astype(int)
    d1 = np.abs(a - BG1).sum(axis=2)
    d2 = np.abs(a - BG2).sum(axis=2)
    return (d1 > 45) & (d2 > 45)


def frame_boxes(mask, x0, x1, y0, y1, count):
    """Split the strip into runs, then attach detached parts to the nearest run.

    A punching arm can be a separate column run from its head. Runs set the
    frame count; connected components are assigned to the nearest run centre
    so the head stays with the punch instead of the previous guard frame.
    """
    top = y0 + LABEL_H
    sub = mask[top:y1 + 1, x0:x1 + 1]
    cols = sub.any(axis=0)
    runs = []
    start = None
    for i, value in enumerate(cols):
        if value and start is None:
            start = i
        if not value and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(cols) - 1))
    runs = [r for r in runs if r[1] - r[0] >= 3]

    while len(runs) < count:
        widest = max(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0])
        a, b = runs[widest]
        part = sub[:, a:b + 1]
        gaps = []
        gap_start = None
        for i, value in enumerate(part.any(axis=0)):
            if not value and gap_start is None:
                gap_start = i
            if value and gap_start is not None:
                if gap_start > 0 and i < part.shape[1]:
                    gaps.append((i - gap_start, gap_start, i - 1))
                gap_start = None
        if gaps:
            _, ga, gb = max(gaps)
            runs[widest:widest + 1] = [(a, a + ga - 1), (a + gb + 1, b)]
        else:
            mid = (a + b) // 2
            runs[widest:widest + 1] = [(a, mid), (mid + 1, b)]
    while len(runs) > count:
        gaps = [(runs[i + 1][0] - runs[i][1], i) for i in range(len(runs) - 1)]
        _, i = min(gaps)
        runs[i:i + 2] = [(runs[i][0], runs[i + 1][1])]

    labels, n = ndimage.label(sub, structure=np.ones((3, 3), dtype=int))
    comps = []
    for i in range(1, n + 1):
        ys, xs = np.where(labels == i)
        if len(xs) < 12:
            continue
        xa, xb = int(xs.min()), int(xs.max())
        ya, yb = int(ys.min()), int(ys.max())
        h = yb - ya + 1
        w = xb - xa + 1
        if ya <= 2 and h <= 14:
            continue
        if h <= 6 and w <= 40:
            continue
        comps.append([xa, xb, ya, yb, len(xs)])

    assigned = [[] for _ in runs]
    for c in comps:
        cx = (c[0] + c[1]) / 2
        idx = min(range(len(runs)), key=lambda i: abs(cx - (runs[i][0] + runs[i][1]) / 2))
        assigned[idx].append(c)

    boxes = []
    for i, (a, b) in enumerate(runs):
        if assigned[i]:
            xa = min(c[0] for c in assigned[i])
            xb = max(c[1] for c in assigned[i])
            yb = max(c[3] for c in assigned[i])
        else:
            xa, xb, yb = a, b, sub.shape[0] - 1
        x = x0 + xa
        w = xb - xa + 1
        y = top
        h = yb + 1
        if w > 0 and h > 0:
            boxes.append({"x": x, "y": y, "w": w, "h": h})
    return boxes


def build(name, actions):
    sheet = f"assets/raw/{name}.png"
    img = Image.open(sheet).convert("RGB")
    mask = get_mask(img)
    rows = []
    for action, (x0, x1, y0, y1, count) in actions.items():
        top = y0 + LABEL_H
        if (name, action) in MANUAL_BOXES:
            boxes = []
            for xa, xb in MANUAL_BOXES[(name, action)]:
                part = mask[top:y1 + 1, xa:xb + 1]
                ys = np.where(part.any(axis=1))[0]
                yb = int(ys.max()) if len(ys) else (y1 - top)
                boxes.append({"x": xa, "y": top, "w": xb - xa + 1, "h": yb + 1})
        else:
            boxes = frame_boxes(mask, x0, x1, y0, y1, count)
        for idx, (dx, dw, dy, dh) in FRAME_TWEAKS.get((name, action), {}).items():
            if idx < len(boxes):
                boxes[idx]["x"] += dx
                boxes[idx]["w"] += dw
                boxes[idx]["y"] += dy
                boxes[idx]["h"] += dh
        for _ in range(EXTRA_FRAMES.get((name, action), 0)):
            boxes.append(dict(boxes[-1]))
        rows.append({"action": action, "frames": boxes})
        print(name, action, len(boxes), "frames")
    data = {
        "sheet": sheet,
        "width": img.width,
        "height": img.height,
        "bg": [88, 160, 112],
        "bg2": [126, 184, 146],
        "rows": [{"y0": 0, "y1": 0, "frames": row["frames"]} for row in rows],
        "actions": {row["action"]: i for i, row in enumerate(rows)},
    }
    out = f"assets/frames/{name}.json"
    with open(out, "w") as fh:
        json.dump(data, fh)
    print("wrote", out)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    if which in ("ken", "both"):
        build("ken_sfa3_arcade", KEN_ACTIONS)
    if which in ("dan", "both"):
        build("dan_sfa3", DAN_ACTIONS)
    if which in ("cammy", "both"):
        build("cammy_sfa3", CAMMY_ACTIONS)
    if which in ("karin", "both"):
        build("karin_sfa3", KARIN_ACTIONS)
    if which in ("dhalsim", "all"):
        build("dhalsim_sfa3", DHALSIM_ACTIONS)
