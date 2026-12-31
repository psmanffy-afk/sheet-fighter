#!/usr/bin/env python3
"""Extract the real specials and supers of every KOFA / M.U.G.E.N fighter.

Each source pack carries its own moveset in the .cmd / .cns / .air files:
a `[Command]` block declares a motion input, a `[State -1]` block in the same
.cmd turns that command into a `ChangeState` value, and the target
`[Statedef N]` names the AIR action that draws the move. This tool follows
those links and keeps only moves whose AIR action renders clean, non-trivial
frames. Up to three specials (`sp1`..`sp3`) and two supers (`sup1`, `sup2`)
are packed into one extra atlas per fighter:

    assets/kofa/moves/<slug>.png     assets/mugen/moves/<slug>.png
    assets/kofa/meta/<slug>.json     assets/mugen/meta/<slug>.json

The fighter's existing 13-row pose atlas (`rows`) is never changed. The extra
rows are added to the same meta JSON as `moveRows`, and the roster entry gets
`moveSheet`, `moveAnims` and `extraMoves`. The browser game maps the real
moves onto the existing slots (qcbK, hcfP, rising, superP, superK) and falls
back to the generic sheet rows for every slot a fighter does not cover.

Re-running is incremental: a meta file with `moveScan` is skipped unless
`--force` is given. KOFA zips are cached in tmpdownloads/kofa/zips so a second
run does not download them again.
"""
import argparse
import concurrent.futures
import io
import json
import posixpath
import re
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_kofa as ik
import import_mugen as im

ROOT = Path(__file__).resolve().parents[1]
K_OUT = ROOT / 'assets/kofa'
M_OUT = ROOT / 'assets/mugen'
K_ZIPS = ROOT / 'tmpdownloads/kofa/zips'
M_PACKS = ROOT / 'tmpdownloads/newchars/extracted'
REPORT_DIR = ROOT / 'tmpdownloads'

ATLAS_WIDTH = ik.ATLAS_WIDTH
ATLAS_PAD = ik.ATLAS_PAD
MAX_MOVE_FRAMES = 12
MAX_MOVE_SIDE = 420
MIN_MOVE_FRACTION = 0.38

BUTTONS = {'a', 'b', 'c', 'x', 'y', 'z', '1', '2', '3', '4', '5', '6'}
BAD_NAME_RE = re.compile(
    r'(?i)\b(taunt|win|victory|intro|introduce|dodge|roll|dash|guard|block|run|jump|fall|land|'
    r'getup|lie|liedown|stand|idle|select|cutin|helper|effect|bg|portrait|entry|continue|'
    r'score|ai|cpu|com|demo|opening|ending|versus|game|over|knock|knockdown|damage|hurt|'
    r'default|normal|hitspark|spark|dust|shade|shadow|superjump|air)\b'
)
NAME_PUNCT = set(" '&-+!.・")
# Mojibake from text read with the wrong codec (UTF-8 bytes shown as Latin-1,
# broken dashes/quotes, or undecoded bytes). Such names fall back to the
# generic slot name instead of showing garbage.
MOJIBAKE_RE = re.compile(r'(?:Ã[\u0080-\u00bf]|Â[\u0080-\u00bf]|â€|ã[\u0080-\u00bf]|ï»¿|\ufffd)')
# Kana and CJK ideographs, without the middle dot ・ and long vowel mark ー.
CJK_LETTER_CLASS = '\u3041-\u30fa\u3400-\u9fff'
# Wrong-codec artifacts: a Latin letter and a CJK character glued together.
GLUE_SANDWICH_RE = re.compile(r'[A-Za-z][' + CJK_LETTER_CLASS + r'][A-Za-z]')
LATIN_BEFORE_CJK_RE = re.compile(r'(?<![A-Za-z])([A-Za-z]{2,})(?=[' + CJK_LETTER_CLASS + r'])')
LATIN_PREFIX_OK = {'max', 'ex', 'lv', 'ver'}
# Command or slot notation that sometimes sits in [State -1] labels.
NOTATION_RES = (
    re.compile(r'(?i)^s(?:up|p)?\d+$'),
    re.compile(r'(?i)^[a-z]{1,3}\d+$'),
    re.compile(r'(?i)^\d*(?:qcf|qcb|dp|hcf|hcb|charge|236|214|623|41236|63214|2626|2424|360|720)+[a-z0-9]*$'),
    re.compile(r'^[A-Za-z](?:・[A-Za-z])+$'),
)
MOTION_NAME_RE = re.compile(
    r'(?i)^(qcf|qcb|dp|hcf|hcb|charge|236|214|623|41236|412|63214|22|d|f|b|u|db|df|ub|uf)'
    r'[a-z0-9_]*$'
)
GENERIC_NAMES = {'ex', 'super', 'special', 'move', 'attack', 'combo', 'state', 'skill', 'cmd', 'command', 'x', 'y', 'z', 'a', 'b', 'c'}
JUNK_PREFIXES = ('tmp', 'temp', 'test', 'dummy', 'unnamed', 'noname', 'special', 'super', 'sample')
DIR_DIGITS = {'d': '2', 'df': '3', 'f': '6', 'uf': '9', 'u': '8', 'ub': '7', 'b': '4', 'db': '1'}
# Motion class -> browser move slot whose input matches the source command.
# qcf specials have no matching slot (qcfP keeps the base `special` row) and
# fill whichever special slot is still open.
PRIMARY_SLOT = {
    'dp': 'rising',
    'qcb': 'qcbK',
    'hcf': 'hcfP',
    'super236': 'superP',
    'super214': 'superK',
}

# Slot -> browser move id. sp1..sp3 fill qcbK, hcfP, rising; sup1..sup2 fill
# superP, superK. qcfP keeps the base `special` row (the pack's own special
# action, or the projectile row for the pure-projectile packs), so the sheet's
# `special` row always stays in use.
SLOT_PLAN = [
    ('sp1', 'qcbK', 'special'),
    ('sp2', 'hcfP', 'special'),
    ('sp3', 'rising', 'special'),
    ('sup1', 'superP', 'super'),
    ('sup2', 'superK', 'super'),
]
FALLBACK_NAMES = {
    'sp1': 'Special Move',
    'sp2': 'Special Move 2',
    'sp3': 'Special Move 3',
    'sup1': 'Super Move',
    'sup2': 'Super Move 2',
}
# Per-pack display names for slots whose source CMD label clean_name() rejects
# (a word read as motion notation, or the word "air"). Only listed packs use
# these; all other packs keep the generic heuristic.
NAME_OVERRIDES = {
    'mugen-th-reimu-hakurei': {
        'qcbK': 'Big Hakurei Amulet',
        'rising': 'Ying Yang Ball Air',
    },
}


_CJK_GLUE_RE = re.compile(r'[A-Za-z][\u3041-\u30ff\u3400-\u9fff]|[\u3041-\u30ff\u3400-\u9fff][A-Za-z]')
_CP1252_JUNK_RE = re.compile(
    r'[\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc'
    r'\u2020-\u2022\u2030\u2039\u203a\u20ac\u2122\ufffd]'
)


def normalize_text(raw):
    return raw.replace('\r\n', '\n').replace('\r', '\n')


def decode_pack_text(raw):
    """Decode a M.U.G.E.N text file: UTF-8 first, then Shift-JIS or cp1252.

    Packs come from many editors: most .cmd/.cns files are Shift-JIS (cp932),
    some Western packs are cp1252, a few are UTF-8. Both single-byte codecs map
    almost every byte, so pick the decode with fewer wrong-codec artifacts:
    CJK characters glued inside ASCII words for a cp932 misread, or C1/symbol
    junk characters for a cp1252 misread.
    """
    if raw.startswith(b'\xef\xbb\xbf'):
        return raw.decode('utf-8-sig', 'replace')
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass
    # Mixed-encoding files exist (a UTF-8 file with one stray byte), so choose
    # the codec line by line: clean UTF-8 lines stay UTF-8.
    return '\n'.join(_decode_line(line) for line in raw.split(b'\n'))


# Tie-break order: cp1252 is last because a two-byte Shift-JIS/GBK sequence
# often decodes to two harmless-looking Latin-1 letters in cp1252.
PACK_CODECS = ('cp932', 'gbk', 'big5', 'euc-kr', 'cp1252')
_CONTROL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')
_HALF_KANA_RE = re.compile(r'[\uff61-\uff9f]')
_MOJI_PAIR_RE = re.compile(r'[ÃÂ][\u0080-\u00bf]')
_ACCENT_RUN_RE = re.compile(r'[\u00c0-\u00ff]{3,}')
_LATIN_RUN_RE = re.compile(r'[\u00c0-\u00ff]{3,}')


def _codec_cost(text, codec):
    """Count wrong-codec artifacts in a decoded line (lower is better)."""
    if codec == 'cp932':
        cost = 3 * text.count('\ufffd') + 2 * len(_HALF_KANA_RE.findall(text))
        cost += len(_CONTROL_RE.findall(text)) + len(_CJK_GLUE_RE.findall(text))
        return cost + 2 * len(_MOJI_PAIR_RE.findall(text))
    if codec == 'cp1252':
        cost = 3 * text.count('\ufffd') + len(_CP1252_JUNK_RE.findall(text))
        # Runs of three or more accented letters ("ëàíöåøïø") are Shift-JIS
        # kanji bytes misread as Western text, not real words.
        cost += 4 * len(_ACCENT_RUN_RE.findall(text))
        return cost + 2 * len(_MOJI_PAIR_RE.findall(text))
    # Legacy CJK codecs (gbk, big5, euc-kr): reward common characters that
    # re-encode inside the codec's common table and punish kana or rare
    # extension characters (typical of Shift-JIS text misread in this codec).
    cost = 3 * text.count('\ufffd')
    for ch in text:
        if '\u3040' <= ch <= '\u30ff':
            cost += 2
            continue
        if not ('\u3400' <= ch <= '\u9fff'):
            continue
        try:
            enc = ch.encode(codec)
        except UnicodeEncodeError:
            cost += 2
            continue
        if len(enc) != 2:
            cost += 2
            continue
        lead, trail = enc[0], enc[1]
        if codec == 'gbk':
            if not (0xb0 <= lead <= 0xf7 and 0xa1 <= trail <= 0xfe):
                cost += 2
        elif codec == 'big5':
            if not (0xa4 <= lead <= 0xc6):
                cost += 1
        elif not (0xb0 <= lead <= 0xc8 and 0xa1 <= trail <= 0xfe):
            cost += 2
    return cost


def _decode_line(raw):
    if raw.isascii():
        return raw.decode('ascii')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass
    best = None
    for codec in PACK_CODECS:
        text = raw.decode(codec, 'replace')
        cost = _codec_cost(text, codec)
        if best is None or cost < best[0]:
            best = (cost, text)
    return best[1]


def split_sections(text):
    """Yield (header, body) for every [Header] block in a M.U.G.E.N text file.

    M.U.G.E.N also allows a trailing comment after the closing bracket:
    `[Command];...` and `[State -1, Name];...` are common in real packs.
    """
    marks = list(re.finditer(r'(?m)^[ \t]*\[([^\]\r\n]+)\][ \t]*(?:;.*)?$', text))
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        yield mark.group(1).strip(), text[mark.end():end]


def parse_command_string(raw):
    """Return (direction tokens, button tokens, numeric motion tokens)."""
    compact = raw.strip().lower().replace(' ', '')
    if not compact:
        return 0, 0, 0
    dirs = buttons = nums = 0
    for token in re.split(r'[,+>]', compact):
        token = token.strip('~$<>/()')
        if not token:
            continue
        if re.fullmatch(r'\d+', token):
            nums += 1
        elif token in BUTTONS:
            buttons += 1
        elif re.fullmatch(r'[udbf]{1,3}', token):
            dirs += 1
    return dirs, buttons, nums


def is_motion_command(raw):
    dirs, buttons, nums = parse_command_string(raw)
    if buttons < 1:
        return False
    return dirs + 3 * nums >= 3 or ('$' in raw and dirs >= 2)


def direction_string(raw):
    """Direction order of a command as numpad digits (e.g. 'D, DF, F' -> '236')."""
    compact = raw.strip().lower().replace(' ', '')
    digits = []
    for token in re.split(r'[,+>]', compact):
        token = token.strip('~$<>/()')
        if token in DIR_DIGITS:
            digits.append(DIR_DIGITS[token])
    return ''.join(digits)


def motion_class(cmd_text, is_super):
    """Classify a command's motion so the move lands on the matching input."""
    seq = direction_string(cmd_text)
    if is_super:
        if seq in ('236236', '2626', '23236'):
            return 'super236'
        if seq in ('214214', '2424', '21214'):
            return 'super214'
        return None
    if seq == '623':
        return 'dp'
    if seq in ('214', '24'):
        return 'qcb'
    if seq in ('41236', '63214'):
        return 'hcf'
    if seq in ('236', '26'):
        return 'qcf'
    return None


def parse_statedefs(text):
    """Map state number -> {anim, next states} for every [Statedef N]."""
    states = {}
    cur = None
    for header, body in split_sections(text):
        match = re.match(r'statedef\s+(-?\d+)', header, re.I)
        if match:
            cur = int(match.group(1))
            states.setdefault(cur, {'anim': None, 'next': []})
            anim = re.search(r'(?im)^[ \t]*anim[ \t]*=[ \t]*(-?\d+)[ \t]*(?:;.*)?$', body)
            if anim and states[cur]['anim'] is None:
                states[cur]['anim'] = int(anim.group(1))
            continue
        if cur is None:
            continue
        kind = re.search(r'(?im)^[ \t]*type[ \t]*=[ \t]*(\w+)', body)
        if not kind:
            continue
        kind_name = kind.group(1).lower()
        if kind_name in ('changestate', 'selfstate'):
            value = re.search(r'(?im)^[ \t]*value[ \t]*=[ \t]*(\d+)', body)
            if value:
                states[cur]['next'].append(int(value.group(1)))
        elif kind_name in ('changeanim', 'changeanim2') and states[cur]['anim'] is None:
            # Some packs set the move animation inside a [State N, k] block
            # (type = ChangeAnim, value = action) instead of `anim =` in the
            # [Statedef N] header. The first ChangeAnim is the move's action.
            value = re.search(r'(?im)^[ \t]*value[ \t]*=[ \t]*(-?\d+)', body)
            if value and int(value.group(1)) > 0:
                states[cur]['anim'] = int(value.group(1))
    return states


def resolve_anim(state, states, depth=0, seen=None):
    seen = set() if seen is None else seen
    if state in seen or depth > 3:
        return None
    seen.add(state)
    info = states.get(state)
    if not info:
        return None
    if info['anim'] is not None and info['anim'] > 0:
        return info['anim']
    for nxt in info['next'][:4]:
        anim = resolve_anim(nxt, states, depth + 1, seen)
        if anim:
            return anim
    return None


def parse_moveset(cmd_texts, state_texts):
    """Return ordered candidate moves declared by the pack's own CMD/CNS."""
    commands = {}
    raw_states = []
    for text in cmd_texts:
        for header, body in split_sections(text):
            low = header.lower()
            if low == 'command':
                name = re.search(r'(?im)^[ \t]*name[ \t]*=[ \t]*"([^"]*)"', body)
                cmd = re.search(r'(?im)^[ \t]*command[ \t]*=[ \t]*(.+)$', body)
                if name and cmd:
                    commands.setdefault(name.group(1).strip().lower(), []).append(cmd.group(1).strip())
            elif re.match(r'state\s+-1\b', low):
                kind = re.search(r'(?im)^[ \t]*type[ \t]*=[ \t]*(\w+)', body)
                value = re.search(r'(?im)^[ \t]*value[ \t]*=[ \t]*(\d+)', body)
                if not kind or kind.group(1).lower() != 'changestate' or not value:
                    continue
                used = [c.strip().lower() for c in re.findall(r'(?i)command\s*=\s*"([^"]+)"', body)]
                if not used:
                    continue
                power = re.search(r'(?i)power\s*>=?\s*(\d+)', body)
                label = header.split(',', 1)[1].strip() if ',' in header else ''
                raw_states.append({
                    'target': int(value.group(1)),
                    'cmds': used,
                    'power': int(power.group(1)) if power else None,
                    'label': label,
                })
    states = {}
    for text in state_texts:
        for key, value in parse_statedefs(text).items():
            if key not in states:
                states[key] = value
            else:
                if states[key]['anim'] is None:
                    states[key]['anim'] = value['anim']
                states[key]['next'].extend(value['next'])
    seen_targets = set()
    out = []
    for item in raw_states:
        target = item['target']
        if target in seen_targets:
            continue
        motion = None
        cmd_text = ''
        for command_name in item['cmds']:
            for raw in commands.get(command_name, []):
                if is_motion_command(raw):
                    motion = command_name
                    cmd_text = raw
                    break
            if motion:
                break
        if not motion:
            continue
        info = states.get(target)
        if not info:
            continue
        anim = resolve_anim(target, states)
        if not anim or anim <= 0:
            continue
        is_super = (item['power'] is not None and item['power'] >= 1000) or (2000 <= target < 5000)
        seen_targets.add(target)
        out.append({
            'state': target,
            'anim': anim,
            'cmd': motion,
            'cmd_text': cmd_text,
            'label': item['label'],
            'power': item['power'],
            'super': is_super,
        })
    return out


def _name_char_ok(ch):
    if ch.isalnum() or ch in NAME_PUNCT:
        return True
    # Combining marks and modifier letters (e.g. the Japanese long vowel mark ー).
    return unicodedata.category(ch) in ('Mn', 'Lm')


def _name_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in text)


def clean_name(label, command, fallback):
    """Return a display name for a move, or `fallback` when nothing is safe.

    Accepts plain ASCII names (title-cased) and simple names in other scripts
    (Japanese, Korean, accented Latin, ...): letters and digits in any script
    plus basic punctuation, 2-26 characters, narrow enough for the move list.
    Mojibake, control characters, junk words, motion names and over-long text
    are rejected so the caller keeps the safe generic name.
    """
    for raw in (label, command):
        if not raw:
            continue
        text = unicodedata.normalize('NFKC', raw.strip().strip('"\'').replace('_', ' '))
        text = re.sub(r'\s+', ' ', text).strip()
        if not (2 <= len(text) <= 26) or _name_width(text) > 30:
            continue
        # Lead with a letter, not a digit: "26a", "2626c", "1500 Me" and
        # "641236 Xy" are command or state notation, not move names.
        if not text[0].isalpha() or not any(ch.isalpha() for ch in text):
            continue
        if any((not _name_char_ok(ch)) and not ch.isspace() for ch in text):
            continue
        if MOJIBAKE_RE.search(text):
            continue
        # A name made only of Latin-1 accent letters is a misread double-byte
        # character (e.g. "ÊÞ"), never a real move name.
        if all('\u00c0' <= ch <= '\u00ff' for ch in text):
            continue
        ascii_only = all(ord(ch) < 128 for ch in text)
        low = text.lower()
        compact = low.replace(' ', '')
        compact_alnum = re.sub(r'[^a-z0-9]', '', low)
        if compact in GENERIC_NAMES or compact.startswith(JUNK_PREFIXES):
            continue
        if len(compact) < 2 or (ascii_only and len(compact) < 3):
            continue
        if BAD_NAME_RE.search(low):
            continue
        if ascii_only and MOTION_NAME_RE.match(compact):
            continue
        if any(rx.match(compact) or rx.match(compact_alnum) for rx in NOTATION_RES):
            continue
        if not ascii_only:
            # Safe fallback for wrong-codec text: drop names where a Latin
            # letter is glued to a CJK character like "m馘ium" or "Chut縊".
            if GLUE_SANDWICH_RE.search(text):
                continue
            if any(not run.isupper() and run.lower() not in LATIN_PREFIX_OK for run in LATIN_BEFORE_CJK_RE.findall(text)):
                continue
            if _LATIN_RUN_RE.search(text):
                continue
        if ascii_only and (text.isupper() or text.islower()):
            text = ' '.join(w[:1].upper() + w[1:].lower() if w.isalpha() else w for w in text.split(' '))
        return text
    return fallback


def extract_frames(acts, sff, anim_id, idle_h):
    """Decode usable frames for one AIR action, cropping only when needed."""
    for macro in (False, True):
        frames = im.refine_frames(acts, sff, anim_id, MAX_MOVE_FRAMES, macro=macro)
        if len(frames) < 2:
            continue
        dims = [max(f['img'].width, f['img'].height) for f in frames]
        if max(dims) > MAX_MOVE_SIDE:
            continue
        if max(dims) < max(20, int(MIN_MOVE_FRACTION * idle_h)):
            continue
        return frames
    return None


def build_atlas(rows):
    """Pack (anim name, frames) rows into one RGBA atlas, 1024 px wide."""
    flat = []
    for index, (_, frames) in enumerate(rows):
        for frame in frames:
            flat.append((index, frame))
    order = sorted(range(len(flat)), key=lambda k: (-flat[k][1]['img'].height, -flat[k][1]['img'].width))
    pos = {}
    x = y = row_h = 0
    used_w = 0
    for k in order:
        image = flat[k][1]['img']
        if x + image.width > ATLAS_WIDTH and x > 0:
            x = 0
            y += row_h + ATLAS_PAD
            row_h = 0
        pos[k] = (x, y)
        x += image.width + ATLAS_PAD
        used_w = max(used_w, x - ATLAS_PAD)
        row_h = max(row_h, image.height)
    height = y + row_h
    atlas = Image.new('RGBA', (max(1, used_w), max(1, height)), (0, 0, 0, 0))
    for k, (px, py) in pos.items():
        atlas.alpha_composite(flat[k][1]['img'], (px, py))
    out_rows = [[] for _ in rows]
    for k, (row, frame) in enumerate(flat):
        px, py = pos[k]
        out_rows[row].append({
            'x': px, 'y': py, 'w': frame['img'].width, 'h': frame['img'].height,
            'ox': frame['ox'], 'oy': frame['oy'],
        })
    return atlas, [{'frames': r} for r in out_rows]


def load_source_bytes(collection, entry):
    """Return the pack bytes (and the importer download path for KOFA)."""
    if collection == 'mugen':
        folder = im.find_pack_folder(
            M_PACKS, entry['folder'], entry.get('archive') or entry.get('source_file'))
        data, _ = im.pack_zip(folder)
        return data
    name = Path(entry.get('source_file') or f"{entry['id']}.zip").name
    cached = K_ZIPS / name
    if cached.exists():
        data = cached.read_bytes()
        try:
            zipfile.ZipFile(io.BytesIO(data))
            return data
        except zipfile.BadZipFile:
            pass
    data = ik.drive_download(entry['drive_id'], filename=name)
    K_ZIPS.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data


def read_pack(collection, entry):
    """Open a pack zip and return (zf, acts, sff, cmd texts, state texts)."""
    data = load_source_bytes(collection, entry)
    zf = zipfile.ZipFile(io.BytesIO(data))
    if collection == 'mugen':
        chosen = im.choose_pack_files(zf, entry['folder'])
        air_name, sff_name = chosen['air'], chosen['sff']
    else:
        air_name, sff_name = ik.choose_pack_files(zf)
    air_text = zf.read(air_name).decode('latin1', 'replace')
    if collection == 'mugen':
        acts = im.parse_air_first(air_text)
        sff = ik.open_sff(zf.read(sff_name))
        sff, _ = im.apply_primary_palette(sff, acts, im.PALETTE_OVERRIDES.get(entry['id']))
    else:
        acts = ik.parse_air(air_text)
        sff = ik.open_sff(zf.read(sff_name))
    cmd_names = set()
    for name in zf.namelist():
        if name.lower().endswith('.cmd'):
            cmd_names.add(name)
    if collection == 'mugen':
        def_name = chosen.get('def')
        if def_name:
            names_lower = {n.lower(): n for n in zf.namelist()}
            def_text = zf.read(def_name).decode('latin1', 'replace')
            for match in re.finditer(r'(?im)^\s*cmd\s*=\s*([^;\r\n]+)', def_text):
                target = ik.resolve_member(posixpath.dirname(def_name), match.group(1), names_lower)
                if target:
                    cmd_names.add(target)
    cmd_texts = []
    state_texts = []
    for name in zf.namelist():
        low = name.lower()
        if name in cmd_names:
            cmd_texts.append(normalize_text(decode_pack_text(zf.read(name))))
        if low.endswith(('.cns', '.st')):
            state_texts.append(normalize_text(decode_pack_text(zf.read(name))))
    return zf, acts, sff, cmd_texts, state_texts


def process_one(job):
    collection, entry, force = job
    slug = entry['id']
    meta_path = ROOT / entry['meta']
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    if meta.get('moveScan') and not force:
        return {'id': slug, 'status': 'skipped', 'moves': len(meta.get('moveRows', []))}
    if collection == 'mugen' and entry.get('scaled'):
        return {'id': slug, 'status': 'skipped-scaled', 'moves': 0}
    try:
        _, acts, sff, cmd_texts, state_texts = read_pack(collection, entry)
        candidates = parse_moveset(cmd_texts, state_texts)
    except Exception as exc:
        return {'id': slug, 'status': 'fail', 'moves': 0, 'error': f'{type(exc).__name__}: {exc}'}

    idle_h = int(meta['rows'][0]['frames'][0]['h'])
    base_actions = set()
    for value in entry.get('actions', {}).values():
        if isinstance(value, int):
            base_actions.add(value)
    pools = {'special': [], 'super': []}
    used_anims = set()
    used_sigs = set()
    for cand in candidates:
        if cand['anim'] in used_anims or cand['anim'] in base_actions:
            continue
        frames = extract_frames(acts, sff, cand['anim'], idle_h)
        if not frames:
            continue
        signature = tuple((f['img'].size, f['img'].tobytes()) for f in frames[:3])
        if signature in used_sigs:
            continue
        used_anims.add(cand['anim'])
        used_sigs.add(signature)
        pools['super' if cand['super'] else 'special'].append((cand, frames))

    # 1) Put every move whose source motion has a matching input on that slot
    #    (623 -> rising, 214 -> qcbK, 41236/63214 -> hcfP, 236236 -> superP,
    #    214214 -> superK). 2) Fill still-open slots with the remaining moves
    #    in CMD order (qcf specials and other motions without a slot).
    move_to_slot = {move_id: slot for slot, move_id, _ in SLOT_PLAN}
    chosen = {}
    for pool in (pools['special'], pools['super']):
        for cand, frames in pool:
            slot = move_to_slot.get(PRIMARY_SLOT.get(motion_class(cand['cmd_text'], cand['super'])))
            if slot and slot not in chosen:
                chosen[slot] = (cand, frames)
    taken = {id(item[0]) for item in chosen.values()}
    for pool, slots in ((pools['special'], ['sp1', 'sp2', 'sp3']), (pools['super'], ['sup1', 'sup2'])):
        for slot in slots:
            if slot in chosen:
                continue
            for item in pool:
                if id(item[0]) in taken:
                    continue
                chosen[slot] = item
                taken.add(id(item[0]))
                break

    rows = []
    move_anims = {}
    extra_moves = {}
    sources = {}
    for slot, move_id, _pool_name in SLOT_PLAN:
        item = chosen.get(slot)
        if not item:
            continue
        cand, frames = item
        rows.append((slot, frames))
        move_anims[slot] = {'row': len(rows) - 1, 'from': 0, 'to': len(frames) - 1, 'fps': 12, 'extra': True}
        name_override = NAME_OVERRIDES.get(entry['id'], {}).get(move_id)
        extra_moves[move_id] = {
            'anim': slot,
            'name': name_override or clean_name(cand['label'], cand['cmd'], FALLBACK_NAMES[slot]),
        }
        sources[slot] = {
            'state': cand['state'], 'action': cand['anim'], 'command': cand['cmd_text'],
            'power': cand['power'], 'super': cand['super'],
            'motion': motion_class(cand['cmd_text'], cand['super']),
        }

    meta['moveScan'] = {'version': 6, 'moves': len(rows), 'candidates': len(candidates)}
    if rows:
        atlas, move_rows = build_atlas(rows)
        moves_dir = (K_OUT if collection == 'kofa' else M_OUT) / 'moves'
        moves_dir.mkdir(parents=True, exist_ok=True)
        atlas.save(moves_dir / f'{slug}.png', optimize=True)
        entry = meta['entry']
        entry['moveSheet'] = f'assets/{collection}/moves/{slug}.png'
        entry['moveAnims'] = move_anims
        entry['extraMoves'] = extra_moves
        meta['moveRows'] = move_rows
        meta['moveSources'] = sources
    else:
        entry = meta['entry']
        for key in ('moveSheet', 'moveAnims', 'extraMoves'):
            entry.pop(key, None)
        meta.pop('moveRows', None)
        meta.pop('moveSources', None)
    meta_path.write_text(json.dumps(meta, separators=(',', ':')), encoding='utf-8')
    return {'id': slug, 'status': 'ok' if rows else 'none', 'moves': len(rows), 'candidates': len(candidates)}


def load_entries(collection):
    index_path = (K_OUT if collection == 'kofa' else M_OUT) / 'index.json'
    return json.loads(index_path.read_text(encoding='utf-8'))['characters']


def rebuild(collection):
    if collection == 'kofa':
        return ik.rebuild_catalog(ik.slugged_manifest())
    return im.rebuild_catalog(json.loads(im.MANIFEST.read_text(encoding='utf-8')))


def run_collection(collection, args):
    entries = load_entries(collection)
    if args.only:
        wanted = set(args.only)
        entries = [e for e in entries if e['id'] in wanted]
    if args.limit:
        entries = entries[:args.limit]
    jobs = [(collection, e, args.force) for e in entries]
    print(f'[{collection}] scanning {len(jobs)} fighters with {args.workers} workers', flush=True)
    started = time.time()
    results = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_one, job): job[1]['id'] for job in jobs}
        done = 0
        for fut in concurrent.futures.as_completed(futures):
            slug = futures[fut]
            done += 1
            try:
                result = fut.result()
            except Exception as exc:
                result = {'id': slug, 'status': 'fail', 'moves': 0, 'error': f'{type(exc).__name__}: {exc}'}
            results.append(result)
            if result['status'] == 'fail':
                print(f'[{collection} {done}/{len(jobs)}] FAIL {slug}: {result.get("error")}', flush=True)
            elif done % 25 == 0 or args.only or args.limit:
                print(f'[{collection} {done}/{len(jobs)}] last={slug} {result["status"]} moves={result["moves"]}', flush=True)
    if not args.only and not args.limit:
        ordered = rebuild(collection)
        print(f'[{collection}] roster rebuilt: {len(ordered)} entries', flush=True)
    by_status = {}
    for result in results:
        by_status[result['status']] = by_status.get(result['status'], 0) + 1
    ok = [r for r in results if r['status'] == 'ok']
    elapsed = round(time.time() - started, 1)
    summary = {
        'collection': collection, 'scanned': len(results), 'status': by_status,
        'with_moves': len(ok), 'moves_total': sum(r['moves'] for r in ok),
        'elapsed_seconds': elapsed,
        'failures': [r for r in results if r['status'] == 'fail'][:200],
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f'moves-report-{collection}.json').write_text(json.dumps({**summary, 'results': results}, indent=1), encoding='utf-8')
    print(f'[{collection}] done in {elapsed}s: {by_status}, fighters with real moves {len(ok)}, extra move rows {summary["moves_total"]}', flush=True)
    return summary


def main():
    global M_PACKS
    parser = argparse.ArgumentParser()
    parser.add_argument('--collection', choices=['kofa', 'mugen', 'all'], required=True)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--only', action='append', default=[])
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--packs-dir', type=Path, default=M_PACKS,
                        help='extracted M.U.G.E.N pack directory (default: tmpdownloads/newchars/extracted)')
    args = parser.parse_args()
    M_PACKS = args.packs_dir.resolve()
    collections = ['mugen', 'kofa'] if args.collection == 'all' else [args.collection]
    failed = False
    for collection in collections:
        summary = run_collection(collection, args)
        if summary['status'].get('fail') and not args.only and not args.limit:
            failed = True
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
