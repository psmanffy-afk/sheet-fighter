#!/usr/bin/env python3
"""Import KOFA M.U.G.E.N packs from the shared Drive manifest.

Each pack is downloaded directly from Drive, read from its .def/.air/.sff, and
reduced to the 13 animations the browser fighter needs. Sprites stay at source
resolution in one PNG atlas per character; the AIR offsets and SFF axes are
kept as per-frame origin offsets so every pose stays registered.
"""
import argparse
import concurrent.futures
import html
import io
import json
import posixpath
import re
import struct
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tools/kofa_drive.json'
OUT = ROOT / 'assets/kofa'
SHEETS = OUT / 'sheets'
META = OUT / 'meta'
PORTRAITS = OUT / 'portraits'

ROW_NAMES = [
    'idle', 'walk', 'back', 'jump', 'lp', 'hp', 'kick',
    'special', 'block', 'hurt', 'ko', 'win', 'taunt',
]

# Candidate M.U.G.E.N action numbers in priority order. KOFA packs share the
# standard 200/210/220/230 normal-action numbering, but some use the alternate
# 220 or 230 kick slot, so each state has a fallback chain.
CANDIDATES = {
    'idle': [0, 10, 11, 5],
    'walk': [20, 21, 5, 0],
    'back': [21, 20, 5, 0],
    # Action 40 is the one-frame jump-start crouch; 41+ are the airborne
    # jump animations used by the browser, so prefer 41 and keep 40 as a
    # last-resort fallback for packs that only have the startup frame.
    'jump': [41, 42, 43, 40, 50],
    'lp': [200, 205, 400, 430, 600],
    'hp': [210, 215, 205, 410, 420, 440],
    'kick': [220, 230, 225, 235, 240, 250, 430, 440],
    'special': [1000, 1100, 1050, 1200, 1400, 1600, 2000, 2100, 2200],
    # 40 is a last-resort static guard frame for packs whose block sprites are
    # missing (for example JOJ_Death 13, whose AIR block actions 150-152
    # reference absent SFF sprite groups 120-122).
    'block': [150, 151, 152, 153, 154, 155, 40],
    'hurt': [5000, 5001, 5002, 5030, 5010],
    'ko': [5100, 5101, 5102, 5110, 5111, 5120],
    'win': [180, 181, 182, 183, 184, 190, 195],
    'taunt': [195, 190, 191, 192, 193, 194, 180],
}

MAX_FRAMES = {
    'idle': 10, 'walk': 10, 'back': 8, 'jump': 8,
    'lp': 10, 'hp': 10, 'kick': 10, 'special': 12,
    'block': 2, 'hurt': 4, 'ko': 6, 'win': 8, 'taunt': 6,
}

# Some packs number their AIR actions differently from their CNS states. These
# are the standard M.U.G.E.N state slots for each browser row; a pack's
# [Statedef N] anim assignment is used to recover the real action. Sound and
# knockout rows are never remapped through CNS.
STATE_CANDIDATES = {
    'lp': [200, 205, 211, 201, 202, 203],
    'hp': [210, 215, 211, 216, 205, 212, 213],
    'kick': [220, 230, 231, 225, 235, 236, 240, 245, 246, 250, 430, 440],
    'special': [1000, 1100, 1050, 1200, 1400, 1600, 2000, 2100, 2200,
                3000, 3100, 3900, 4000, 500, 501, 503, 504, 505,
                6000, 6100, 6500, 7000],
    'win': [180, 181, 182, 183, 184, 190, 170],
    'taunt': [195],
}
CNS_EXTENSIONS = ('.cns', '.st', '.cmd')

# Explicit row overrides for KOFA packs whose default direct/CNS pass picks a
# non-attack or hitboxless AIR action. Each action below is a real attack with
# source Clsn1 boxes; the same declarative pattern is used by
# import_mugen.py ROW_OVERRIDES.
ROW_OVERRIDES = {
    'kofa-ai': {'kick': 230},
    'kofa-anji': {'lp': 300, 'hp': 320, 'kick': 340},
    'kofa-anonym': {'lp': 205, 'hp': 215, 'kick': 225},
    'kofa-bobby-ologun': {'kick': 235},
    'kofa-catwoman': {'kick': 230},
    'kofa-constans': {'hp': 215, 'kick': 235},
    'kofa-cyber-woo': {'hp': 215},
    'kofa-cyborg-n02': {'kick': 1100},
    'kofa-fio': {'lp': 6200, 'hp': 6202, 'kick': 6205},
    'kofa-jin-kazama': {'kick': 241},
    'kofa-johann': {'kick': 230},
    'kofa-mina': {'lp': 205, 'hp': 225, 'kick': 230},
    'kofa-mudman': {'kick': 235},
    'kofa-psyqhical': {'hp': 216},
    'kofa-valmer-rugal': {'kick': 230},
}

MAX_SPRITE_SIDE = 400
# Larger visible crops (960x768 SFF v2 canvases, boss sprites) use a separate
# crop-first mode so the canvas size does not reject a modest visible sprite.
MACRO_MAX_SIDE = 1024
MACRO_MAX_ORIGIN = 1500
OVERSIZE_TARGET_SIDE = 220
MAX_ORIGIN_OFFSET = 520
ATLAS_WIDTH = 1024
ATLAS_PAD = 2


class ImportErrorForPack(Exception):
    pass


def slug_for(entry, used):
    raw = re.sub(r'\.zip$', '', entry['name'], flags=re.I)
    raw = re.sub(r'-kofa$', '', raw, flags=re.I)
    base = re.sub(r'[^a-z0-9]+', '-', raw.lower()).strip('-') or entry['id'][:8].lower()
    slug = 'kofa-' + base
    if slug in used:
        slug = f'{slug}-{entry["id"][:5].lower()}'
        n = 2
        while slug in used:
            slug = f'kofa-{base}-{n}'
            n += 1
    used.add(slug)
    return slug


def display_name(entry):
    raw = re.sub(r'\.zip$', '', entry['name'], flags=re.I)
    raw = re.sub(r'-kofa$', '', raw, flags=re.I)
    raw = raw.replace('-', ' ')
    raw = re.sub(r'\s+', ' ', raw).strip()
    return raw.upper()


def zip_opens(data):
    try:
        zipfile.ZipFile(io.BytesIO(data))
        return True
    except Exception:
        return False


def local_override(file_id, filename=None):
    """Two Drive uploads are partially corrupted; intact copies of the same
    MEGA-mirrored packs live in tools/kofa_local. Prefer them when present."""
    local_dir = Path(__file__).resolve().parent / 'kofa_local'
    candidates = [local_dir / f'{file_id}.zip']
    if filename:
        candidates.append(local_dir / filename)
    for path in candidates:
        if path.exists():
            data = path.read_bytes()
            if zip_opens(data):
                return data
    return None


def drive_download(file_id, retries=4, filename=None):
    local = local_override(file_id, filename)
    if local is not None:
        return local
    base = 'https://drive.google.com/uc?export=download&id=' + urllib.parse.quote(file_id)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                base, headers={'User-Agent': 'Mozilla/5.0 (KOFA sheet importer)'}
            )
            data = urllib.request.urlopen(req, timeout=120).read()
            # Most files start with PK, but two packs carry a leading binary
            # payload that the zip central directory ignores. Let ZipFile decide.
            if data[:2] == b'PK' or zip_opens(data):
                return data
            # Large public files return a Drive virus-scan confirmation form.
            text = data.decode('utf-8', 'replace')
            form = re.search(r'<form[^>]+action="([^"]+)"', text)
            if form:
                params = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', text))
                params['id'] = file_id
                action = html.unescape(form.group(1))
                url = action + '?' + urllib.parse.urlencode(params)
                data2 = urllib.request.urlopen(
                    urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}),
                    timeout=180,
                ).read()
                if data2[:2] == b'PK' or zip_opens(data2):
                    return data2
                raise ImportErrorForPack(f'Drive confirmation did not return a zip ({len(data2)} bytes)')
            raise ImportErrorForPack(f'Drive did not return a zip ({len(data)} bytes, {text[:80]!r})')
        except ImportErrorForPack:
            raise
        except Exception as exc:
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise ImportErrorForPack(f'download failed: {last!r}')


def resolve_member(dirname, value, names_lower):
    value = value.strip().strip('"').replace('\\', '/')
    if not value:
        return None
    norm = posixpath.normpath(posixpath.join(dirname, value)) if dirname else posixpath.normpath(value)
    return names_lower.get(norm.lower())


def choose_pack_files(zf):
    names = zf.namelist()
    names_lower = {n.lower(): n for n in names}
    defs = [n for n in names if n.lower().endswith('.def')]
    airs = [n for n in names if n.lower().endswith('.air')]
    sffs = [n for n in names if n.lower().endswith('.sff')]
    for d in sorted(defs, key=lambda n: (n.count('/'), len(n))):
        try:
            text = zf.read(d).decode('latin1', 'replace')
        except Exception:
            continue
        anim = re.search(r'(?im)^\s*anim\s*=\s*([^;\r\n]+)', text)
        spr = re.search(r'(?im)^\s*sprite\s*=\s*([^;\r\n]+)', text)
        if not (anim and spr):
            continue
        ddir = posixpath.dirname(d)
        air = resolve_member(ddir, anim.group(1), names_lower)
        sff = resolve_member(ddir, spr.group(1), names_lower)
        if air and sff:
            return air, sff
    if airs and sffs:
        for air in airs:
            stem = posixpath.splitext(air)[0].lower()
            for sff in sffs:
                if posixpath.splitext(sff)[0].lower() == stem:
                    return air, sff
        return airs[0], sffs[0]
    raise ImportErrorForPack(f'missing air/sff (airs={len(airs)}, sffs={len(sffs)})')


ACT_RE = re.compile(r'\[\s*Begin\s+Action\s+(-?\d+)\s*\]', re.I)


def parse_air(text):
    acts = {}
    cur = None
    for raw in text.splitlines():
        line = raw.split(';', 1)[0].strip()
        m = ACT_RE.match(line)
        if m:
            cur = int(m.group(1))
            acts.setdefault(cur, [])
            continue
        if cur is None or not line:
            continue
        parts = [p.strip() for p in line.split(',')]
        if len(parts) < 5:
            continue
        try:
            g, i, x, y, t = (int(parts[k]) for k in range(5))
        except ValueError:
            continue
        flags = parts[5].upper() if len(parts) > 5 else ''
        acts[cur].append((g, i, x, y, t, flags))
    return acts


def decode_pcx(payload):
    if len(payload) < 128 or payload[0] != 10:
        raise ImportErrorForPack('not a PCX payload')
    hdr = payload[:128]
    xmin, ymin, xmax, ymax = struct.unpack_from('<HHHH', hdr, 4)
    w = xmax - xmin + 1
    h = ymax - ymin + 1
    bpp = hdr[3]
    planes = hdr[65]
    bpl = struct.unpack_from('<H', hdr, 66)[0]
    if bpp != 8 or planes != 1 or w < 1 or h < 1 or w > 1024 or h > 1024:
        raise ImportErrorForPack(f'unsupported PCX {w}x{h} {bpp}bpp {planes} planes')
    total = bpl * h
    out = bytearray()
    pos = 128
    n = len(payload)
    while pos < n and len(out) < total:
        v = payload[pos]
        pos += 1
        if (v & 0xC0) == 0xC0:
            count = v & 0x3F
            if pos < n:
                out.extend([payload[pos]] * count)
                pos += 1
        else:
            out.append(v)
    if len(out) < total:
        raise ImportErrorForPack('truncated PCX')
    # Pixel rows are padded to bytesPerLine; crop that padding off.
    if bpl != w:
        rows = bytearray()
        for y in range(h):
            rows.extend(out[y * bpl:y * bpl + w])
        out = rows
    return w, h, bytes(out)


class SffV1:
    def __init__(self, data):
        if data[:12] != b'ElecbyteSpr\x00':
            raise ImportErrorForPack('not an Elecbyte SFF')
        ver = data[12:16]
        if ver[3] >= 2:
            raise ImportErrorForPack(f'SFF v2 unsupported ({ver.hex()})')
        self.data = data
        self.group_count, self.image_count = struct.unpack_from('<II', data, 16)
        first = struct.unpack_from('<I', data, 24)[0]
        self.subheader_size = struct.unpack_from('<I', data, 28)[0]
        if self.subheader_size < 32:
            raise ImportErrorForPack('bad SFF subheader size')
        self.entries = []
        self.by_key = {}
        self.by_index = {}
        o = first
        last_pal = None
        for idx in range(min(self.image_count, 20000)):
            if o <= 0 or o + 32 > len(data):
                break
            nx, ln, ax, ay, g, i, link = struct.unpack_from('<IIhhHHH', data, o)
            # Byte 19 onwards is free-form comment data in some packs; the
            # shared-palette flag is the single byte at offset 18.
            flag = data[o + 18]
            payload = data[o + 32:o + 32 + ln]
            # SFF v1 keeps one shared palette: flag==1 means reuse it, and
            # only flag==0 sprites own an embedded 768-byte PCX palette.
            pal = last_pal
            if ln > 0 and flag == 0 and len(payload) >= 769:
                cut = payload.rfind(b'\x0c', 128, len(payload) - 768)
                if cut >= 0 and cut + 769 <= len(payload):
                    pal = payload[cut + 1:cut + 769]
                else:
                    pal = payload[-768:]
            if pal is not None:
                last_pal = pal
            ent = {
                'index': idx, 'next': nx, 'length': ln, 'ax': ax, 'ay': ay,
                'group': g, 'item': i, 'link': link, 'flag': flag,
                'payload': payload, 'pal': last_pal,
                'data_index': None,
            }
            self.entries.append(ent)
            self.by_index[idx] = ent
            self.by_key[(g, i)] = ent
            o = nx
        self.cache = {}

    def source_entry(self, ent):
        seen = set()
        cur = ent
        while cur['length'] == 0:
            if cur['index'] in seen:
                raise ImportErrorForPack('looping SFF sprite link')
            seen.add(cur['index'])
            li = cur['link']
            target = self.by_index.get(li)
            if target is None and li > 0:
                target = self.by_index.get(li - 1)
            if target is None:
                raise ImportErrorForPack('broken SFF sprite link')
            cur = target
        return cur

    def sprite_rgba(self, ent):
        key = (ent['group'], ent['item'])
        if key in self.cache:
            return self.cache[key]
        src = self.source_entry(ent)
        w, h, pix = decode_pcx(src['payload'])
        pal = src['pal'] or ent['pal']
        if not pal or len(pal) < 768:
            raise ImportErrorForPack('sprite has no palette')
        pim = Image.frombytes('P', (w, h), pix)
        pim.putpalette(pal)
        rgba = pim.convert('RGBA')
        alpha = Image.frombytes('L', (w, h), pix).point(lambda v: 255 if v else 0)
        rgba.putalpha(alpha)
        self.cache[key] = rgba
        return rgba


class SffV2:
    """Minimal SFF v2 reader: raw, RLE8, RLE5, LZ5 and PNG sprites."""

    def __init__(self, data):
        if data[:12] != b'ElecbyteSpr\x00':
            raise ImportErrorForPack('not an Elecbyte SFF')
        self.data = data
        self.sprite_off, self.sprite_count, self.pal_off, self.pal_count = struct.unpack_from('<IIII', data, 36)
        self.ldata_off, self.ldata_len, self.tdata_off, self.tdata_len = struct.unpack_from('<IIII', data, 52)
        self.palettes = []
        for idx in range(min(self.pal_count, 4096)):
            g, i, ncols, link, off, length = struct.unpack_from('<HHHHII', data, self.pal_off + idx * 16)
            self.palettes.append({
                'group': g, 'item': i, 'ncols': ncols, 'link': link,
                'offset': off, 'length': length, 'index': idx,
            })
        self.entries = []
        self.by_key = {}
        self.by_index = {}
        for idx in range(min(self.sprite_count, 30000)):
            at = self.sprite_off + idx * 28
            if at + 28 > len(data):
                break
            g, i, w, h, ax, ay, link_idx, fmt, depth, off, length, pal, flags = struct.unpack_from(
                '<HHHHhhHBBIIHH', data, at)
            ent = {
                'index': idx, 'group': g, 'item': i, 'width': w, 'height': h,
                'ax': ax, 'ay': ay, 'link': link_idx, 'format': fmt, 'depth': depth,
                'offset': off, 'length': length, 'palette': pal, 'flags': flags,
                'length_v1': length,
            }
            self.entries.append(ent)
            self.by_index[idx] = ent
            self.by_key[(g, i)] = ent
        self.cache = {}

    def palette_rgba(self, index):
        seen = set()
        while True:
            if index is None or index < 0 or index >= len(self.palettes):
                raise ImportErrorForPack('missing SFF v2 palette')
            pal = self.palettes[index]
            if not pal['link'] or pal['link'] in seen:
                break
            seen.add(index)
            index = pal['link']
        raw = self.data[self.ldata_off + pal['offset']:self.ldata_off + pal['offset'] + pal['length']]
        if len(raw) < 3:
            raise ImportErrorForPack('empty SFF v2 palette')
        return raw

    def source_entry(self, ent):
        seen = set()
        cur = ent
        while cur['format'] == 1 or cur['length'] == 0 or cur['offset'] == 0:
            if cur['index'] in seen:
                raise ImportErrorForPack('looping SFF v2 sprite link')
            seen.add(cur['index'])
            li = cur['link']
            target = self.by_index.get(li)
            if target is None and li > 0:
                target = self.by_index.get(li - 1)
            if target is None:
                raise ImportErrorForPack('broken SFF v2 sprite link')
            cur = target
        return cur

    @staticmethod
    def _rle8(payload, out_size):
        out = bytearray()
        i = 0
        while i < len(payload) and len(out) < out_size:
            v = payload[i]
            i += 1
            if (v & 0xC0) == 0x40:
                n = v & 0x3F
                if i < len(payload):
                    out.extend([payload[i]] * n)
                    i += 1
            else:
                out.append(v)
        out = out[:out_size]
        if len(out) < out_size:
            out.extend(bytes(out_size - len(out)))
        return bytes(out)

    @staticmethod
    def _rle5(stream, out_size):
        if not stream:
            return bytes(out_size)
        p = bytearray(out_size)
        i = j = 0
        n = len(stream)
        while j < out_size:
            rl = stream[i]
            if i < n - 1:
                i += 1
            dl = stream[i] & 0x7F
            c = 0
            if stream[i] >> 7:
                if i < n - 1:
                    i += 1
                c = stream[i]
            if i < n - 1:
                i += 1
            while True:
                if j < out_size:
                    p[j] = c
                    j += 1
                rl -= 1
                if rl < 0:
                    dl -= 1
                    if dl < 0:
                        break
                    c = stream[i] & 0x1F
                    rl = stream[i] >> 5
                    if i < n - 1:
                        i += 1
        return bytes(p)

    @staticmethod
    def _lz5(stream, out_size):
        if not stream:
            return bytes(out_size)
        p = bytearray(out_size)
        i = j = 0
        n = len(stream)
        cts = 0
        rb = 0
        rbc = 0
        ct = stream[0]
        if i < n - 1:
            i += 1
        guard = 0
        while j < out_size and guard < out_size * 8 + 100000:
            guard += 1
            d = stream[i] if i < n else 0
            if i < n - 1:
                i += 1
            if ct & (1 << cts):
                if (d & 0x3F) == 0:
                    d = ((d << 2) | (stream[i] if i < n else 0)) + 1
                    if i < n - 1:
                        i += 1
                    run = (stream[i] if i < n else 0) + 2
                    if i < n - 1:
                        i += 1
                else:
                    rb |= (d & 0xC0) >> rbc
                    rbc += 2
                    run = d & 0x3F
                    if rbc < 8:
                        d = (stream[i] if i < n else 0) + 1
                        if i < n - 1:
                            i += 1
                    else:
                        d = rb + 1
                        rb = 0
                        rbc = 0
                while True:
                    if j < out_size:
                        src = j - d
                        p[j] = p[src] if 0 <= src < j else 0
                        j += 1
                    run -= 1
                    if run < 0:
                        break
            else:
                if (d & 0xE0) == 0:
                    run = (stream[i] if i < n else 0) + 8
                    if i < n - 1:
                        i += 1
                else:
                    run = d >> 5
                    d &= 0x1F
                while run > 0:
                    if j < out_size:
                        p[j] = d & 0xFF
                        j += 1
                    run -= 1
            cts += 1
            if cts >= 8:
                ct = stream[i] if i < n else 0
                cts = 0
                if i < n - 1:
                    i += 1
        return bytes(p)

    def _indexed_image(self, ent, src, payload):
        w, h = src['width'], src['height']
        fmt = src['format']
        if fmt == 2:
            pix = self._rle8(payload, w * h)
        elif fmt == 3:
            pix = self._rle5(payload, w * h)
        elif fmt == 4:
            pix = self._lz5(payload, w * h)
        elif fmt == 0:
            pix = payload[:w * h]
            if len(pix) < w * h:
                raise ImportErrorForPack('short raw SFF v2 sprite')
        elif fmt == 10:
            im = Image.open(io.BytesIO(payload))
            im.load()
            pix = im.tobytes()
        else:
            raise ImportErrorForPack(f'unsupported indexed SFF v2 format {fmt}')
        im = Image.frombytes('P', (w, h), pix)
        pal = self.palette_rgba(src['palette'])
        if len(pal) >= 1024:
            rgb = bytes(x for k in range(256) for x in pal[k * 4:k * 4 + 3])
        else:
            rgb = bytes(x for k in range(256) for x in (pal[k * 4:k * 4 + 3] if k * 4 + 3 <= len(pal) else bytes(3)))
        im.putpalette(rgb)
        rgba = im.convert('RGBA')
        # M.U.G.E.N indexed sprites use palette index 0 as transparent.
        alpha = Image.frombytes('L', (w, h), pix).point(lambda v: 0 if v == 0 else 255)
        rgba.putalpha(alpha)
        return rgba

    def sprite_rgba(self, ent):
        key = (ent['group'], ent['item'])
        if key in self.cache:
            return self.cache[key]
        src = self.source_entry(ent)
        base = self.tdata_off if (src['flags'] & 1) else self.ldata_off
        payload = self.data[base + src['offset']:base + src['offset'] + src['length']]
        fmt = src['format']
        w, h = src['width'], src['height']
        if w < 1 or h < 1:
            raise ImportErrorForPack('empty SFF v2 sprite')
        if fmt == 0:
            rgba = self._indexed_image(src, src, payload)
        elif fmt in (2, 3, 4, 10):
            # Compressed/PNG v2 payloads start with the uncompressed byte count.
            rgba = self._indexed_image(src, src, payload[4:])
        elif fmt in (11, 12):
            rgba = Image.open(io.BytesIO(payload[4:])).convert('RGBA')
        else:
            raise ImportErrorForPack(f'unsupported SFF v2 format {fmt}')
        self.cache[key] = rgba
        return rgba


def open_sff(data):
    if data[:12] != b'ElecbyteSpr\x00':
        raise ImportErrorForPack('not an Elecbyte SFF')
    if data[15] >= 2:
        return SffV2(data)
    return SffV1(data)


def clean_action_frames(acts, sff, action, max_frames, macro=False):
    """Decode usable frames for one AIR action.

    macro=False keeps the original canvas-size gate used by the existing KOFA
    and M.U.G.E.N imports. macro=True crops to the visible sprite first, which
    rescues high-resolution SFF v2 packs (960x768 canvases) and packs with
    large transparent margins; the caller then applies one uniform scale to
    the whole selected fighter so all frames keep their relative sizes.
    """
    raw = acts.get(action)
    if not raw:
        return []
    frames = []
    prev_key = None
    for g, i, x, y, ticks, flags in raw:
        ent = sff.by_key.get((g, i))
        if ent is None:
            continue
        try:
            img = sff.sprite_rgba(ent)
        except Exception:
            continue
        w, h = img.size
        if w < 1 or h < 1:
            continue
        if not macro and (w > MAX_SPRITE_SIDE or h > MAX_SPRITE_SIDE):
            continue
        ox = x - ent['ax']
        oy = y - ent['ay']
        if not macro and (abs(ox) > MAX_ORIGIN_OFFSET or abs(oy) > MAX_ORIGIN_OFFSET):
            continue
        bbox = img.getbbox()
        if not bbox:
            continue
        # 1x1 opaque placeholder sprites (for example hibiki's trailing idle
        # frames) are not usable pose artwork; drop them before packing.
        if (bbox[2] - bbox[0]) <= 1 and (bbox[3] - bbox[1]) <= 1:
            continue
        key = (g, i, ox, oy, flags)
        if key == prev_key:
            continue
        prev_key = key
        if macro:
            bx, by, right, bottom = bbox
            bw = right - bx
            bh = bottom - by
            if bw > MACRO_MAX_SIDE or bh > MACRO_MAX_SIDE:
                continue
            if 'H' in flags:
                cropped = img.crop(bbox).transpose(Image.FLIP_LEFT_RIGHT)
                ox += w - right
            else:
                cropped = img.crop(bbox)
                ox += bx
            if 'V' in flags:
                cropped = cropped.transpose(Image.FLIP_TOP_BOTTOM)
                oy += h - bottom
            else:
                oy += by
            if abs(ox) > MACRO_MAX_ORIGIN or abs(oy) > MACRO_MAX_ORIGIN:
                continue
        else:
            # Legacy branch preserved for reproducible existing imports. Its
            # four-value unpack keeps the historical origin rule used when the
            # existing KOFA/M.U.G.E.N atlases were generated.
            bx, by, bw, bh = bbox
            if 'H' in flags:
                cropped = img.crop(bbox).transpose(Image.FLIP_LEFT_RIGHT)
                ox += w - bx - bw
            else:
                cropped = img.crop(bbox)
                ox += bx
            if 'V' in flags:
                cropped = cropped.transpose(Image.FLIP_TOP_BOTTOM)
                oy += h - by - bh
            else:
                oy += by
        frames.append({'img': cropped, 'ox': int(ox), 'oy': int(oy), 'action': action})
    if len(frames) > max_frames:
        if max_frames == 1:
            frames = [frames[len(frames) // 2]]
        else:
            idxs = sorted(set(round(k * (len(frames) - 1) / (max_frames - 1)) for k in range(max_frames)))
            frames = [frames[k] for k in idxs]
    return frames


def cns_anim_expr_values(expr):
    """Return integer animation numbers from an anim assignment expression.

    Handles plain integers and both branches of simple ifelse(...) values;
    arithmetic or variable expressions are deliberately not guessed.
    """
    expr = expr.strip().split(';')[0].strip()
    if re.fullmatch(r'-?\d+', expr):
        return [int(expr)]
    m = re.match(r'ifelse\s*\((.*)\)\s*$', expr, re.I)
    if not m:
        return []
    depth = 0
    parts = []
    cur = ''
    for ch in m.group(1):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    parts.append(cur)
    values = []
    for part in parts[1:]:
        values.extend(cns_anim_expr_values(part))
    return values


def parse_cns_states(zf):
    """Read [Statedef N] blocks into {N: {'anims': [...], 'next': [...]}}.

    Only constant anim assignments (and ifelse branches) and constant
    ChangeState targets are kept. Later states can use those targets when the
    entry state has no initial anim (for example a win state that redirects).
    """
    states = {}
    for name in zf.namelist():
        if not name.lower().endswith(CNS_EXTENSIONS):
            continue
        try:
            text = zf.read(name).decode('latin1', 'replace')
        except Exception:
            continue
        for block in re.split(r'(?=\[\s*Statedef\s+\d+\b)', text, flags=re.I):
            m = re.match(r'\[\s*Statedef\s+(\d+)\b', block, re.I)
            if not m:
                continue
            num = int(m.group(1))
            entry = states.setdefault(num, {'anims': [], 'next': []})
            for am in re.finditer(r'^\s*anim\s*=\s*([^\r\n;]+)', block, re.I | re.M):
                for value in cns_anim_expr_values(am.group(1)):
                    if value >= 0 and value not in entry['anims']:
                        entry['anims'].append(value)
            for sub in re.split(r'(?=\[\s*State\s+\d+\b)', block, flags=re.I)[1:]:
                if not re.search(r'^\s*type\s*=\s*ChangeState\b', sub, re.I | re.M):
                    continue
                vm = re.search(r'^\s*value\s*=\s*(-?\d+)', sub, re.I | re.M)
                if vm:
                    value = int(vm.group(1))
                    if value not in entry['next']:
                        entry['next'].append(value)
    return states


def state_anim_chain(nums, states, seen=None):
    """Return anim numbers reachable from state numbers in order."""
    if seen is None:
        seen = set()
    result = []
    for num in nums:
        if num in seen:
            continue
        seen.add(num)
        entry = states.get(num)
        if not entry:
            continue
        if entry['anims']:
            result.extend(entry['anims'])
        elif entry['next']:
            result.extend(state_anim_chain(entry['next'], states, seen))
    return result


def cns_action_for(anim, acts, sff, states, macro=False):
    """Try each standard state for a row; return (action, state, tried, present)."""
    max_n = MAX_FRAMES[anim]
    present = [st for st in STATE_CANDIDATES.get(anim, []) if st in states]
    tried = []
    for st in present:
        actions = []
        for value in state_anim_chain([st], states):
            if value >= 0 and value not in actions:
                actions.append(value)
                if value not in tried:
                    tried.append(value)
        for action in actions:
            frames = clean_action_frames(acts, sff, action, max_n, macro=macro)
            if frames:
                return action, st, tried, present
    return None, None, tried, present


def fallback_reason(anim, acts, cns_tried, cns_present):
    cns_states = STATE_CANDIDATES.get(anim, [])
    if not cns_states:
        cns_part = f'no CNS state mapping for {anim}'
    elif not cns_present:
        cns_part = f'no CNS Statedef for {anim} state(s) {cns_states}'
    elif cns_tried:
        cns_part = f'CNS Statedef {cns_present} maps only to AIR actions {cns_tried} with no usable frames'
    else:
        cns_part = f'CNS Statedef {cns_present} has no constant anim mapping'
    direct_present = [a for a in CANDIDATES[anim] if a in acts]
    if direct_present:
        air_part = f'AIR candidate action(s) {direct_present} have no usable frames'
    else:
        air_part = f'AIR has no candidate action from {CANDIDATES[anim]}'
    return f'{cns_part}; {air_part}'


def direct_action_for(anim, acts, sff, macro=False):
    """Pick the existing direct AIR action for a row, or None."""
    max_n = MAX_FRAMES[anim]
    for action in CANDIDATES[anim]:
        frames = clean_action_frames(acts, sff, action, max_n, macro=macro)
        if frames:
            return action, frames
    if anim == 'special':
        extras = [a for a in sorted(acts) if 1000 <= a <= 1999 and a not in CANDIDATES['special']]
        for action in extras[:8]:
            frames = clean_action_frames(acts, sff, action, max_n, macro=macro)
            if frames and max(max(f['img'].width, f['img'].height) for f in frames) <= 360:
                return action, frames
    return None


def pick_actions(acts, sff, states=None, macro=False):
    """Select 13 rows with a reproducible two-pass policy.

    Pass 1 uses the direct AIR candidates for every pack. Only a pack that has
    at least one fallback row gets its lp/hp/kick rows realigned through CNS
    states; this keeps the 974 packs without fallbacks on their existing direct
    mappings while fixing packs whose AIR action numbers are shuffled. Special,
    win and taunt rows consult CNS only when their direct AIR mapping failed.
    """
    states = states or {}
    selected = {anim: direct_action_for(anim, acts, sff, macro=macro) for anim in ROW_NAMES}
    cns_actions = {}
    fallback_reasons = {}
    has_fallback = any(selected[anim] is None for anim in ROW_NAMES)
    if has_fallback:
        for anim in ('lp', 'hp', 'kick'):
            cns = cns_action_for(anim, acts, sff, states, macro=macro)
            if cns[0] is not None:
                selected[anim] = (cns[0], clean_action_frames(acts, sff, cns[0], MAX_FRAMES[anim], macro=macro))
                cns_actions[anim] = {'state': cns[1], 'anim': cns[0]}
    for anim in ('special', 'win', 'taunt'):
        if selected[anim] is None:
            cns = cns_action_for(anim, acts, sff, states, macro=macro)
            if cns[0] is not None:
                selected[anim] = (cns[0], clean_action_frames(acts, sff, cns[0], MAX_FRAMES[anim], macro=macro))
                cns_actions[anim] = {'state': cns[1], 'anim': cns[0]}
    # A complete 13-row character needs at least idle plus an attack pose.
    if selected['idle'] is None:
        for anim in ROW_NAMES:
            if selected[anim]:
                selected['idle'] = selected[anim]
                selected['idle'][1][0]['action'] = 'fallback'
                break
    if selected['idle'] is None:
        raise ImportErrorForPack('no usable ids/actions with sprites')
    for anim in ROW_NAMES:
        if selected[anim] is None:
            selected[anim] = ('fallback idle', [dict(f) for f in selected['idle'][1]])
            if anim in STATE_CANDIDATES:
                _, _, tried, present = cns_action_for(anim, acts, sff, states, macro=macro)
            else:
                tried, present = [], []
            fallback_reasons[anim] = fallback_reason(anim, acts, tried, present)
    return selected, cns_actions, fallback_reasons


def pack_atlas(selected):
    flat = []
    for anim in ROW_NAMES:
        action, frames = selected[anim]
        for fr in frames:
            flat.append({'anim': anim, 'action': action, **fr})
    order = sorted(range(len(flat)), key=lambda k: (-flat[k]['img'].height, -flat[k]['img'].width))
    pos = {}
    x = y = row_h = 0
    used_w = 0
    for k in order:
        im = flat[k]['img']
        if x + im.width > ATLAS_WIDTH and x > 0:
            x = 0
            y += row_h + ATLAS_PAD
            row_h = 0
        pos[k] = (x, y)
        x += im.width + ATLAS_PAD
        used_w = max(used_w, x - ATLAS_PAD)
        row_h = max(row_h, im.height)
    height = y + row_h
    atlas = Image.new('RGBA', (max(1, used_w), max(1, height)), (0, 0, 0, 0))
    for k, (px, py) in pos.items():
        atlas.alpha_composite(flat[k]['img'], (px, py))
    rows = [[] for _ in ROW_NAMES]
    for k, fr in enumerate(flat):
        px, py = pos[k]
        rows[ROW_NAMES.index(fr['anim'])].append({
            'x': px, 'y': py, 'w': fr['img'].width, 'h': fr['img'].height,
            'ox': fr['ox'], 'oy': fr['oy'],
        })
    return atlas, [{'frames': r} for r in rows]


def make_portrait(idle_frame, path):
    im = idle_frame['img']
    max_w, max_h = 236, 124
    scale = min(max_w / im.width, max_h / im.height)
    scale = min(max(scale, 0.5), 2.4)
    nw, nh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
    thumb = im.resize((nw, nh), Image.NEAREST)
    bg = Image.new('RGB', (260, 144), (22, 32, 43))
    draw = ImageDraw.Draw(bg)
    draw.rectangle((0, 132, 260, 144), fill=(15, 23, 32))
    bg.paste(thumb, ((260 - nw) // 2, 132 - nh), thumb)
    bg.save(path, optimize=True)


def first_action_entry(entry, manifest):
    return {
        'id': entry['slug'],
        'name': entry['name'],
        'folder': entry['folder'],
        'source_file': entry['source_file'],
        'drive_id': entry['drive_id'],
    }


def process_entry(manifest_entry, slug, force=False):
    meta_path = META / f'{slug}.json'
    sheet_path = SHEETS / f'{slug}.png'
    portrait_path = PORTRAITS / f'{slug}.png'
    if not force and meta_path.exists() and sheet_path.exists() and portrait_path.exists():
        record = json.loads(meta_path.read_text(encoding='utf-8')).get('entry')
        if record:
            return {'status': 'skipped', 'slug': slug, 'record': record}

    data = drive_download(manifest_entry['id'], filename=manifest_entry.get('source_file'))
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ImportErrorForPack(f'bad zip: {exc}') from exc
    air_name, sff_name = choose_pack_files(zf)
    air_text = zf.read(air_name).decode('latin1', 'replace')
    acts = parse_air(air_text)
    sff = open_sff(zf.read(sff_name))
    states = parse_cns_states(zf)
    selected, cns_actions, fallback_reasons = pick_actions(acts, sff, states)
    overrides_used = {}
    for anim, action in ROW_OVERRIDES.get(slug, {}).items():
        if action not in acts:
            continue
        frames = clean_action_frames(acts, sff, action, MAX_FRAMES[anim])
        if not frames:
            continue
        selected[anim] = (action, frames)
        overrides_used[anim] = action
        cns_actions.pop(anim, None)
        fallback_reasons.pop(anim, None)
    atlas, rows = pack_atlas(selected)
    SHEETS.mkdir(parents=True, exist_ok=True)
    META.mkdir(parents=True, exist_ok=True)
    PORTRAITS.mkdir(parents=True, exist_ok=True)
    atlas.save(sheet_path, optimize=True)
    idle_frame = selected['idle'][1][0]
    make_portrait(idle_frame, portrait_path)

    counts = {anim: len(selected[anim][1]) for anim in ROW_NAMES}
    actions = {anim: selected[anim][0] for anim in ROW_NAMES}
    idle_h = idle_frame['img'].height
    scale = round(min(2.4, max(0.9, 142.0 / max(40, idle_h))), 2)
    record = {
        'id': slug,
        'name': manifest_entry['name'],
        'folder': manifest_entry['folder'],
        'source_file': manifest_entry['source_file'],
        'drive_id': manifest_entry['drive_id'],
        'sheet': f'assets/kofa/sheets/{slug}.png',
        'meta': f'assets/kofa/meta/{slug}.json',
        'portrait': f'assets/kofa/portraits/{slug}.png',
        'scale': scale,
        'counts': counts,
        'actions': actions,
        'sprite_bytes': len(data),
        'air_file': posixpath.basename(air_name),
        'sff_file': posixpath.basename(sff_name),
    }
    if cns_actions:
        record['cns_actions'] = cns_actions
    if overrides_used:
        record['action_overrides'] = overrides_used
    if fallback_reasons:
        record['fallback_reasons'] = fallback_reasons
    meta = {
        'sheet': record['sheet'],
        'width': atlas.width,
        'height': atlas.height,
        'alpha': True,
        'entry': record,
        'rows': rows,
    }
    meta_path.write_text(json.dumps(meta, separators=(',', ':')), encoding='utf-8')
    return {'status': 'ok', 'slug': slug, 'record': record}


def slugged_manifest():
    manifest = json.loads(MANIFEST.read_text())
    used = set()
    out = []
    for entry in manifest:
        slug = slug_for(entry, used)
        e = dict(entry)
        e['slug'] = slug
        e['name'] = display_name(entry)
        e['source_file'] = entry['name']
        e['drive_id'] = entry['id']
        out.append(e)
    return out


def rebuild_catalog(manifest):
    records = []
    for path in sorted(META.glob('kofa-*.json')):
        try:
            meta = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        entry = meta.get('entry')
        if entry and entry.get('id'):
            records.append(entry)
    by_id = {r['id']: r for r in records}
    ordered = [by_id[e['slug']] for e in manifest if e['slug'] in by_id]
    catalog = {
        'source': {
            'name': 'KOFA / KOF AllStar M.U.G.E.N packs',
            'folder_id': '1tIaGyicJyOceZ0wBE2BZHAYOSjNeict6',
            'manifest': 'tools/kofa_drive.json',
            'expected': len(manifest),
        },
        'count': len(ordered),
        'characters': ordered,
    }
    (OUT / 'index.json').write_text(json.dumps(catalog, indent=1), encoding='utf-8')
    js = ('// Generated by tools/import_kofa.py. Do not edit by hand.\n'
          'export const KOFA_ROSTER = ' + json.dumps(ordered, separators=(',', ':')) + ';\n')
    (ROOT / 'js/kofa-roster.js').write_text(js, encoding='utf-8')
    return ordered


def main():
    global MANIFEST
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--only', action='append', default=[])
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--manifest', type=Path, default=MANIFEST)
    args = ap.parse_args()

    MANIFEST = args.manifest
    entries = slugged_manifest()
    if args.only:
        wanted = set(args.only)
        entries = [e for e in entries if e['slug'] in wanted or e['drive_id'] in wanted]
    if args.limit:
        entries = entries[:args.limit]
    print(f'importing {len(entries)} of {len(slugged_manifest())} KOFA packs with {args.workers} workers', flush=True)

    failures = []
    done = 0
    started = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_entry, e, e['slug'], args.force): e for e in entries}
        for fut in concurrent.futures.as_completed(futures):
            e = futures[fut]
            done += 1
            try:
                result = fut.result()
                status = result['status']
                if status == 'ok':
                    rec = result['record']
                    print(f'[{done}/{len(entries)}] ok {e["slug"]} ({rec["sprite_bytes"]}B zip, {sum(rec["counts"].values())} frames)', flush=True)
                elif done % 25 == 0:
                    print(f'[{done}/{len(entries)}] resumed, {done} checked', flush=True)
            except Exception as exc:
                msg = f'{type(exc).__name__}: {exc}'
                failures.append({'slug': e['slug'], 'file': e['name'], 'drive_id': e['drive_id'], 'error': msg})
                print(f'[{done}/{len(entries)}] FAIL {e["slug"]}: {msg}', flush=True)
    # Write failures for retry bookkeeping. Empty list means every pack worked.
    if not args.only and not args.limit:
        (OUT / 'failures.json').write_text(json.dumps(failures, indent=1), encoding='utf-8')
    ordered = rebuild_catalog(slugged_manifest())
    print(f'done: {len(ordered)} characters in catalog, {len(failures)} failures, {time.time()-started:.1f}s', flush=True)
    if failures:
        for f in failures[:25]:
            print('  retry:', f['slug'], f['error'], flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
