#!/usr/bin/env python3
"""Build rugen-engine stages from the Drive "Main assets" pack.

The shared Google Drive folder `Main assets`
(1mIf7UCAS4lDRjJIf7X8dcM1-KvWxhuy6) brings six pixel-art stage maps and the
DBZ Supersonic Warriors 2 soundtrack. The browser game already shows them;
this tool turns each map + one soundtrack battle track into a M.U.G.E.N /
rugen stage folder:

    rugen/stages/<slug>/<slug>.def   stage definition ([Info] .. [BGdef])
    rugen/stages/<slug>/<slug>.sff   SFF v2.0.1 sprite file (PNG RGBA, format 12)
    rugen/stages/<slug>/<slug>.mp3   stage music ([Music] bgmusic)

Drop the stage folders into rugen's `stages/` folder (tools/rugen_game.py
install does it) and rugen converts them to `.rgs` on launch.

The SFF layout copies `rugen_formats::sff::Sff::write_v2` (v2.0.1, PNG RGBA
sprites, no palette section), so rugen's own reader accepts the file.

Run:
  python3 tools/rugen_stages.py [--out rugen/stages] [--assets assets/dbz]
"""
import argparse
import json
import shutil
import struct
import zlib
from io import BytesIO
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / 'rugen' / 'stages'
DEFAULT_ASSETS = ROOT / 'assets' / 'dbz'

# Stage geometry, in 320x240 stage units (same framing as rugen's built-in
# stages: floor at y=190, art at 2x density drawn with scalestart = .5).
LOCALCOORD = (320, 240)
ZOFFSET = 190
ART_BOTTOM_Y = 248      # bottom edge of the map art at camera 0
TOP_PAD = 300           # flat sky rows above the art
BOTTOM_PAD = 240        # flat ground rows below the art
SIDE_PAD = 256          # mirrored side padding (each side) so the stage
                        # never shows an edge for the whole camera range
CAMERA_X = 208          # boundleft / boundright
BGM_VOLUME = 85


def _png_bytes(image):
    buf = BytesIO()
    image.save(buf, format='PNG', optimize=False)
    return buf.getvalue()


def write_sff_v2(sprites):
    """Serialize sprites as SFF v2.0.1 with PNG RGBA data (format 12, depth 32).

    `sprites` is a list of (group, number, PIL RGBA image, (offset_x, offset_y)).
    Layout follows rugen's `Sff::write_v2`: 512-byte header, sprite nodes,
    (no palette nodes), then the data section; each PNG entry starts with the
    uncompressed pixel byte count (width * height * 4).
    """
    header = bytearray(512)
    header[0:12] = b'ElecbyteSpr\x00'
    header[12:16] = bytes([0, 1, 0, 2])  # version 2.01
    ldata = bytearray()
    nodes = bytearray()
    for group, number, image, (ox, oy) in sprites:
        image = image.convert('RGBA')
        w, h = image.size
        pixels = image.tobytes()
        png = _png_bytes(image)
        ofs = len(ldata)
        ldata += struct.pack('<I', len(pixels))
        ldata += png
        nodes += struct.pack('<HHHHhhHBBIIHH', group, number, w, h, ox, oy, 0, 12, 32, ofs, len(png) + 4, 0, 0)
    out = bytearray(header)
    spr_ofs = len(out)
    out += nodes
    pal_ofs = len(out)
    ldata_ofs = len(out)
    out += ldata
    for at, value in (
        (36, spr_ofs), (40, len(sprites)), (44, pal_ofs), (48, 0),
        (52, ldata_ofs), (56, len(ldata)), (60, ldata_ofs + len(ldata)), (64, 0),
    ):
        out[at:at + 4] = struct.pack('<I', value)
    return bytes(out)


def _flat_canvas(image, side_pad, top_pad, bottom_pad):
    """2x nearest-neighbour canvas: mirrored side pads, flat sky/ground pads.

    Side pads mirror the map edges so the stage is seamless for the whole
    camera range (the map sits centered, axis on the middle of the sprite).
    Top and bottom pads repeat the first / last map row colour so zooming out
    never shows a hole.
    """
    w, h = image.size
    sky = image.getpixel((w // 2, 0))
    ground = image.getpixel((w // 2, h - 1))
    width = w + 2 * side_pad
    height = top_pad + h + bottom_pad
    canvas = Image.new('RGBA', (width, height), sky)
    # bottom pad: flat ground colour
    ground_row = Image.new('RGBA', (width, bottom_pad), ground)
    canvas.paste(ground_row, (0, top_pad + h))
    # side pads: mirrored strip of the map (left pad mirrors the map right
    # side, right pad mirrors the map left side) -- continuous at both seams
    left_src = image.crop((w - side_pad, 0, w, h)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    right_src = image.crop((0, 0, side_pad, h)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    canvas.paste(left_src, (0, top_pad))
    canvas.paste(image, (side_pad, top_pad))
    canvas.paste(right_src, (side_pad + w, top_pad))
    big = canvas.resize((width * 2, height * 2), Image.Resampling.NEAREST)
    return big, sky, ground, width, height


def build_stage(slug, display_name, gif_path, mp3_path, out_dir):
    image = Image.open(gif_path).convert('RGBA')
    w, h = image.size
    big, sky, ground, width, height = _flat_canvas(image, SIDE_PAD, TOP_PAD, BOTTOM_PAD)
    # Axis: horizontal centre of the sprite, top edge at y=0.
    sff = write_sff_v2([(0, 0, big, (width, 0))])
    art_bottom = ART_BOTTOM_Y
    top_y = art_bottom - h - TOP_PAD
    def_lines = [
        f'; rugen stage built from the Drive "Main assets" pack: {display_name}',
        '; art: a stage map from the Drive folder; music: a soundtrack battle track.',
        '; Generated by tools/rugen_stages.py -- edit that tool, not this file.',
        '[Info]',
        f'name = "{display_name}"',
        f'displayname = "{display_name}"',
        'author = "Sheet Fighter / Drive Main assets"',
        'mugenversion = 1.1',
        '',
        '[Camera]',
        'startx = 0',
        'starty = 0',
        f'boundleft = -{CAMERA_X}',
        f'boundright = {CAMERA_X}',
        'boundhigh = -120',
        'boundlow = 0',
        'verticalfollow = .8',
        'floortension = 0',
        'tension = 60',
        'zoomout = .82',
        'zoomin = 1.15',
        '',
        '[PlayerInfo]',
        'p1startx = -70',
        'p1starty = 0',
        'p1facing = 1',
        'p2startx = 70',
        'p2starty = 0',
        'p2facing = -1',
        'leftbound = -1000',
        'rightbound = 1000',
        '',
        '[Bound]',
        'screenleft = 15',
        'screenright = 15',
        '',
        '[StageInfo]',
        f'zoffset = {ZOFFSET}',
        'autoturn = 1',
        'resetbg = 1',
        f'localcoord = {LOCALCOORD[0]}, {LOCALCOORD[1]}',
        'xscale = 1',
        'yscale = 1',
        '',
        '[Shadow]',
        'intensity = 128',
        'color = 0,0,0',
        'yscale = .4',
        '',
        '[Reflection]',
        'intensity = 0',
        '',
        '[Music]',
        f'bgmusic = {slug}.mp3',
        f'bgmvolume = {BGM_VOLUME}',
        '',
        '[BGdef]',
        f'spr = {slug}.sff',
        'debugbg = 0',
        f'bgclearcolor = {sky[0]},{sky[1]},{sky[2]}',
        '',
        '[BG scene]',
        'type = normal',
        'spriteno = 0, 0',
        f'start = 0, {top_y}',
        'delta = 1, 1',
        'tile = 0, 0',
        'scalestart = .5, .5',
        '',
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f'{slug}.sff').write_bytes(sff)
    (out_dir / f'{slug}.def').write_text('\n'.join(def_lines), encoding='utf-8')
    shutil.copyfile(mp3_path, out_dir / f'{slug}.mp3')
    return {'slug': slug, 'name': display_name, 'sff_bytes': len(sff), 'sprite': big.size,
            'sky': sky, 'ground': ground, 'top_y': top_y,
            'def': f'rugen/stages/{slug}/{slug}.def'}


def build_all(out_dir=DEFAULT_OUT, assets=DEFAULT_ASSETS, only=None):
    manifest = json.loads((assets / 'manifest.json').read_text(encoding='utf-8'))
    tracks = manifest['music']['tracks']
    battle = [tracks[i]['file'] for i in manifest['music']['battleTracks']]
    report = []
    for index, stage_map in enumerate(manifest['maps']):
        slug = stage_map['key']
        if only and slug not in only:
            continue
        gif_path = ROOT / stage_map['file']
        mp3_path = ROOT / battle[index % len(battle)]
        info = build_stage(slug, stage_map['name'], gif_path, mp3_path, out_dir / slug)
        info['music'] = battle[index % len(battle)]
        report.append(info)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--assets', type=Path, default=DEFAULT_ASSETS)
    parser.add_argument('--only', action='append', default=[])
    args = parser.parse_args()
    report = build_all(args.out, args.assets, set(args.only) or None)
    (ROOT / 'tmpdownloads').mkdir(exist_ok=True)
    (ROOT / 'tmpdownloads' / 'rugen-stages.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    for info in report:
        print(f"{info['slug']:22} {info['name']:18} sprite {info['sprite'][0]}x{info['sprite'][1]} sff {info['sff_bytes'] // 1024} KB music {Path(info['music']).name}")


if __name__ == '__main__':
    main()
