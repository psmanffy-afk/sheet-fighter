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
import hashlib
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
# Command/motion notation that sometimes appears as a [State -1] label. Only
# reject strings that really look like notation: a motion keyword or number
# prefix, repeated direction tokens with separators, or a direction token plus
# digits. Ordinary words that happen to start with d/f/b/u (Double Reppuken,
# Buster, Fury Shingo) are real move names and must be kept.
MOTION_NAME_RE = re.compile(
    r'(?i)^(?:'
    r'(?:qcf|qcb|dp|hcf|hcb|charge)(?:x?\d)?[a-z0-9]*'
    r'|\d*(?:236|214|623|41236|412|63214|22|2626|2424|360|720)+[a-z0-9]*'
    r'|(?:[udbf]{1,2}[\s,+>/\-]*){2,}[abcxyz0-9]*'
    r'|[udbf]{1,2}\d+[a-z]*'
    r')$'
)
GENERIC_NAMES = {'ex', 'super', 'special', 'move', 'attack', 'combo', 'state', 'skill', 'cmd', 'command', 'changestate', 'selfstate', 'varset', 'x', 'y', 'z', 'a', 'b', 'c'}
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
    'kofa-shizumaru': {
        'ex7': 'Umbrella Shield',
    },
}
# (fighter id, AIR action) pairs whose source art is only a projectile/effect
# with no character body in any frame. The row stays mapped, but the browser
# game plays a cast pose and fires the row as a projectile instead of hiding
# the fighter. Filled from the visual defect audit (see tools/audit_move_visual.py).
EFFECT_ONLY_ACTIONS = {
    ('kofa-kloss', 32000),          # ex12: yellow/green burst, no Kloss body
    ('kofa-nakozuki', 8116),        # ex2: cyan/yellow spirit beast, no body
    ('kofa-shizumaru', 1601),       # ex7: umbrella shield disc, no body
    ('mugen-lb-okina', 1075),       # sp2: water splash, no Okina body
    ('mugen-kof-athena-2', 1010),   # sp2: fireball orb, no Athena body
    ('mugen-kof-athena-2', 2000),   # sup1: slash burst effect, no body
    ('mugen-kof-athena-2', 1015),   # ex2: pink/blue burst effect, no body
    ('mugen-kof-athena-2', 3020),   # ex14: Psychoball orb, no body
    ('kofa-another-iori', 2550),    # ex7: blue/white flame column, no Iori body
    ('kofa-curly-brace', 3000),     # sup2: white/yellow starburst, no body
    ('kofa-sandy', 1105),           # ex19: orange fireball orb, no Sandy body
    ('kofa-yagami-ad', 1750),       # ex12: purple lightning/flame only, no body
    ('kofa-yagami-ad', 1650),       # ex14: purple lightning wisps only, no body
    ('mugen-mvc-marrow', 1010),     # sp1: bone projectile, no Marrow body
    ('mugen-mvc-sonson', 1210),     # sp1: flying-creature projectile, no Sonson body
    ('mugen-kof-iori-2', 2550),     # ex7: blue/white flame column, no Iori body
    ('mugen-svc-another-iori-kofa', 2550),  # ex7: flame column, no Iori body
    ('mugen-svc-akuma', 1302),      # ex8: red storm only, no Akuma body
}

# Rows that are not fighter moves at all (UI banners and the like).
DROP_ACTIONS = {
    ('mugen-mvc-blanka', 8000),     # sup1: "DAN + BLANKA ATTACK!" banner, no body
}

# Free browser inputs for extra source moves. Base slots already take
# 236+P, 214+K, 623+HP, 41236+P, 236236+P, 214214+K, 6+HP, 2+HK and the six
# plain buttons, so the pool avoids those combinations. Families are ordered
# so a longer motion is checked before a motion that can match its suffix.
ARROWS = {'1': '↙', '2': '↓', '3': '↘', '4': '←', '6': '→', '7': '↖', '8': '↑', '9': '↗'}
EXTRA_FAMILY_MOTION = {
    'super236': '236236', 'super214': '214214', 'hcb': '63214', 'hcf': '41236',
    'dp': '623', 'qcb': '214', 'qcf': '236',
}
EXTRA_FAMILY_BUTTONS = {
    'super236': ['LK', 'MK', 'HK'],
    'super214': ['LP', 'MP', 'HP'],
    'hcb': ['LP', 'MP', 'HP'],
    'hcf': ['LK', 'MK', 'HK'],
    'dp': ['LP', 'MP', 'LK', 'MK', 'HK'],
    'qcb': ['LP', 'MP', 'HP'],
    'qcf': ['LK', 'MK', 'HK'],
}
ALL_BUTTONS = ['LP', 'MP', 'HP', 'LK', 'MK', 'HK']
EXTRA_DIRECTION_BUTTONS = {
    '6': ['LP', 'MP', 'LK', 'MK', 'HK'],
    '2': ['LP', 'MP', 'LK', 'MK'],
}
# Diagonals come before the cardinal directions they also satisfy: the game
# accepts a down-forward press for "6" and a down-left/down-forward press for
# "2", so exact diagonal moves (3, 1, 7, 9) must be checked first.
EXTRA_DIRECTIONS = ['3', '1', '7', '9', '6', '2', '4', '8']


def input_label(motion, direction, button):
    seq = motion or direction or ''
    arrows = ' '.join(ARROWS[digit] for digit in seq if digit in ARROWS)
    return f'{arrows} + {button}' if arrows else button


def extra_command_pool():
    pool = []
    priority = 0
    for family, buttons in EXTRA_FAMILY_BUTTONS.items():
        motion = EXTRA_FAMILY_MOTION[family]
        for button in buttons:
            pool.append({
                'family': family, 'priority': priority, 'motion': motion, 'direction': None,
                'button': button, 'input': input_label(motion, None, button),
            })
        priority += 1
    for direction in EXTRA_DIRECTIONS:
        for button in EXTRA_DIRECTION_BUTTONS.get(direction, ALL_BUTTONS):
            pool.append({
                'family': 'direction', 'priority': priority, 'motion': None, 'direction': direction,
                'button': button, 'input': input_label(None, direction, button),
            })
        priority += 1
    return pool


def assign_extra_commands(extras):
    """Give every extra source move one unique, reachable browser command."""
    pool = extra_command_pool()
    assigned = {}
    for index, (cand, _frames) in enumerate(extras):
        family = motion_family(cand['cmd_text'], cand['super'])
        for choice in pool:
            if choice['family'] == family:
                assigned[index] = choice
                pool.remove(choice)
                break
    for index in range(len(extras)):
        if index in assigned:
            continue
        if not pool:
            raise RuntimeError('extra command pool exhausted')
        assigned[index] = pool.pop(0)
    return assigned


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


# Motion notation used by some packs (QCF_x, DP_y, ...) mapped to numpad
# digits so motion commands in that style are read like comma-separated ones.
MOTION_ALIASES = {
    'qcf': '236', 'qcb': '214', 'dp': '623', 'hcf': '41236', 'hcb': '63214',
    'qcf2': '236236', 'qcb2': '214214', 'qcfx2': '236236', 'qcbx2': '214214',
    'rdp': '2424', 'ddp': '2626', '360': '360', '720': '720',
}
NUMPAD_MOTIONS = ('236236', '214214', '41236', '63214', '2626', '2424', '236', '214', '623', '360', '720')


def command_tokens(raw):
    """Split a M.U.G.E.N command into lower-case tokens.

    Commands use comma/plus/arrow separators (D, DF, F, x) or short motion
    notation (QCF_x); both are split into direction and button tokens. A
    trailing run of button tokens is the button part, so `D, DF, F, b` keeps
    `b` as button B instead of reading it as the back direction.
    """
    compact = raw.strip().lower().replace(' ', '')
    if not compact:
        return []
    tokens = []
    for chunk in re.split(r'[,+>]', compact):
        for piece in chunk.split('_'):
            piece = piece.strip('~$<>/()')
            if piece:
                tokens.append(piece)
    return tokens


UNAMBIGUOUS_BUTTONS = {'a', 'c', 'x', 'y', 'z', '1', '2', '3', '4', '5', '6'}


def split_dir_buttons(tokens):
    """Return (direction tokens, trailing button tokens).

    `b` is both the back direction and button B. It is a button only when it
    ends the command (`D, DF, F, b`) or sits in a trailing button run (`a+b`).
    When another button follows it (`D, B, D, B, a`) it is a direction.
    """
    cut = len(tokens)
    while cut > 0 and tokens[cut - 1] in UNAMBIGUOUS_BUTTONS:
        cut -= 1
    if cut == len(tokens) and cut > 0 and tokens[cut - 1] == 'b':
        cut -= 1
        while cut > 0 and tokens[cut - 1] in BUTTONS:
            cut -= 1
    return tokens[:cut], tokens[cut:]


def parse_command_string(raw):
    """Return (direction tokens, button tokens, numeric motion tokens)."""
    tokens = command_tokens(raw)
    if not tokens:
        return 0, 0, 0
    dir_tokens, button_tokens = split_dir_buttons(tokens)
    dirs = nums = 0
    for token in dir_tokens:
        if token in MOTION_ALIASES:
            dirs += 3
        elif token in DIR_DIGITS or re.fullmatch(r'[udbf]{1,3}', token):
            dirs += 1
        elif token in NUMPAD_MOTIONS:
            nums += 1
        elif re.fullmatch(r'\d+', token):
            nums += 1
    return dirs, len(button_tokens), nums


def is_motion_command(raw):
    dirs, buttons, nums = parse_command_string(raw)
    if buttons < 1:
        return False
    # Quarter-circles are often written with only two directions (D, F, x or
    # B, D, DB, x), so two direction tokens plus a button are a motion too.
    return dirs + 3 * nums >= 3 or dirs >= 2


def direction_string(raw):
    """Direction order of a command as numpad digits (e.g. 'D, DF, F' -> '236')."""
    tokens = command_tokens(raw)
    dir_tokens, _buttons = split_dir_buttons(tokens)
    digits = []
    for token in dir_tokens:
        if token in DIR_DIGITS:
            digits.append(DIR_DIGITS[token])
        elif token in MOTION_ALIASES:
            digits.append(MOTION_ALIASES[token])
        elif token in NUMPAD_MOTIONS:
            digits.append(token)
    return ''.join(digits)


def motion_family(cmd_text, is_super):
    """Classify the source motion into a browser command family."""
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
    if seq == '41236':
        return 'hcf'
    if seq in ('63214', '641236'):
        return 'hcb'
    if seq in ('236', '26'):
        return 'qcf'
    return None


def motion_class(cmd_text, is_super):
    """Classify a command's motion so the move lands on the matching input."""
    family = motion_family(cmd_text, is_super)
    # The slot table has one half-circle slot; both half-circles map to hcfP.
    return 'hcf' if family == 'hcb' else family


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


def _var_assignments(body):
    """Return (var number, numeric value) pairs assigned in a Varset block."""
    out = []
    for match in re.finditer(r'(?im)^[ \t]*var\((\d+)\)[ \t]*=[ \t]*(-?\d+)[ \t]*(?:;.*)?$', body):
        out.append((int(match.group(1)), int(match.group(2))))
    return out


def _var_conditions(body):
    """Return (var number, low, high) trigger ranges in a ChangeState block."""
    out = []
    for match in re.finditer(r'(?im)^[ \t]*trigger\w*[ \t]*=[ \t]*var\((\d+)\)[ \t]*=[ \t]*(\[[^\]]+\]|-?\d+)', body):
        number = int(match.group(1))
        token = match.group(2).strip()
        if token.startswith('['):
            bounds = [int(x) for x in re.findall(r'-?\d+', token)]
            if len(bounds) >= 2:
                out.append((number, min(bounds[0], bounds[1]), max(bounds[0], bounds[1])))
        else:
            out.append((number, int(token), int(token)))
    return out


def parse_moveset(cmd_texts, state_texts, acts=None):
    """Return ordered candidate moves declared by the pack's own CMD/CNS.

    Command-triggered ChangeState / SelfState blocks are read from every CMD
    section whose header starts with "state" (not "statedef"), because many
    packs label them `[State SP]`, `[State HP]`, `[State 1000]` or similar.
    State files additionally contribute `[State -1]` command blocks. Varset
    routing (command -> var(n) = value -> ChangeState value = var(n)) is
    followed in both files. A target whose Statedef has no usable anim falls
    back to the AIR action with the same number as the target state.
    """
    commands = {}
    raw_states = []
    var_sets = {}      # (var number, value) -> command names assigned by Varset
    var_targets = []   # (var number, low, high) for ChangeState value = var(n)

    def process_text(text, any_state_header):
        for header, body in split_sections(text):
            low = header.lower().strip()
            if low == 'command':
                if any_state_header:
                    name = re.search(r'(?im)^[ \t]*name[ \t]*=[ \t]*"([^"]*)"', body)
                    cmd = re.search(r'(?im)^[ \t]*command[ \t]*=[ \t]*(.+)$', body)
                    if name and cmd:
                        commands.setdefault(name.group(1).strip().lower(), []).append(cmd.group(1).strip())
                continue
            if not re.match(r'state\b', low) or re.match(r'statedef\b', low):
                continue
            if not any_state_header and not re.match(r'state\s*-\s*1\b', low):
                continue
            kind = re.search(r'(?im)^[ \t]*type[ \t]*=[ \t]*(\w+)', body)
            if not kind:
                continue
            kind_name = kind.group(1).lower()
            # Packs route many commands through Varset blocks: a command sets
            # var(50) = 1500, then a ChangeState with value = var(50) and
            # trigger var(50) = 1500 changes to state 1500. Follow that chain.
            if kind_name == 'varset':
                used = [c.strip().lower() for c in re.findall(r'(?i)command\s*=\s*"([^"]+)"', body)]
                if used:
                    for var_number, value in _var_assignments(body):
                        var_sets.setdefault((var_number, value), []).extend(used)
                continue
            if kind_name not in ('changestate', 'selfstate'):
                continue
            label = header.split(',', 1)[1].strip() if ',' in header else ''
            if label.lower() in ('changestate', 'selfstate', 'varset', 'change', '0', '-1'):
                label = ''
            var_value = re.search(r'(?im)^[ \t]*value[ \t]*=[ \t]*var\((\d+)\)[ \t]*(?:;.*)?$', body)
            if var_value:
                var_number = int(var_value.group(1))
                for number, low_bound, high_bound in _var_conditions(body):
                    if number == var_number:
                        var_targets.append((var_number, low_bound, high_bound))
                continue
            value = re.search(r'(?im)^[ \t]*value[ \t]*=[ \t]*(\d+)', body)
            if not value:
                continue
            used = [c.strip().lower() for c in re.findall(r'(?i)command\s*=\s*"([^"]+)"', body)]
            if not used:
                continue
            power = re.search(r'(?i)power\s*>=?\s*(\d+)', body)
            raw_states.append({
                'target': int(value.group(1)),
                'cmds': used,
                'power': int(power.group(1)) if power else None,
                'label': label,
            })

    for text in cmd_texts:
        process_text(text, True)
    for text in state_texts:
        process_text(text, False)
    for var_number, low_bound, high_bound in var_targets:
        for (set_var, target), cmd_names in var_sets.items():
            if set_var != var_number or not (low_bound <= target <= high_bound):
                continue
            raw_states.append({
                'target': target,
                'cmds': cmd_names,
                'power': None,
                'label': cmd_names[0] if cmd_names else '',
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
        anim = resolve_anim(target, states)
        if not anim or anim <= 0:
            # Runtime ChangeAnim or no Statedef source: use the AIR action with
            # the same number as the target state when the pack has one.
            if acts is None or target in acts:
                anim = target
            else:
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


def extract_frames(acts, sff, anim_id, idle_h, factor=1.0):
    """Decode usable frames for one AIR action, cropping only when needed.

    `factor` matches the uniform downscale used for scaled M.U.G.E.N packs so
    move rows draw at the same sprite size as the 13 pose rows.
    """
    for macro in (False, True):
        frames = im.refine_frames(acts, sff, anim_id, MAX_MOVE_FRAMES, macro=macro)
        # A one-frame strike (or single-frame summon) is still a real move.
        if not frames:
            continue
        if factor != 1.0:
            for frame in frames:
                image = frame['img']
                nw = max(1, int(round(image.width * factor)))
                nh = max(1, int(round(image.height * factor)))
                frame['img'] = image.resize((nw, nh), Image.Resampling.LANCZOS)
                frame['ox'] = int(round(frame.get('ox', 0) * factor))
                frame['oy'] = int(round(frame.get('oy', 0) * factor))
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
    try:
        _, acts, sff, cmd_texts, state_texts = read_pack(collection, entry)
        candidates = parse_moveset(cmd_texts, state_texts, acts)
    except Exception as exc:
        return {'id': slug, 'status': 'fail', 'moves': 0, 'error': f'{type(exc).__name__}: {exc}'}

    idle_h = int(meta['rows'][0]['frames'][0]['h'])
    scale_factor = 1.0
    if entry.get('scaled'):
        raw_idle = im.refine_frames(acts, sff, entry.get('actions', {}).get('idle'), 4, macro=True)
        if raw_idle:
            heights = sorted(f['img'].height for f in raw_idle)
            raw_h = heights[len(heights) // 2]
            if raw_h > 0 and idle_h > 0:
                scale_factor = idle_h / raw_h
    base_actions = set()
    for value in entry.get('actions', {}).values():
        if isinstance(value, int):
            base_actions.add(value)
    valid = []
    used_anims = set()
    used_sigs = set()
    for cand in candidates:
        if cand['anim'] in used_anims or cand['anim'] in base_actions:
            continue
        if (entry['id'], cand['anim']) in DROP_ACTIONS:
            continue
        frames = extract_frames(acts, sff, cand['anim'], idle_h, scale_factor)
        if not frames:
            continue
        # Fingerprint every frame, not just the first three: strength variants
        # with identical full animations stay deduped, while moves that differ
        # in later frames are kept as separate moves.
        digest = hashlib.sha1()
        for frame in frames:
            image = frame['img']
            digest.update(f'{image.width}x{image.height}:'.encode())
            digest.update(image.tobytes())
        signature = digest.digest()
        if signature in used_sigs:
            continue
        used_anims.add(cand['anim'])
        used_sigs.add(signature)
        valid.append((cand, frames))

    pools = {
        'special': [(c, f) for c, f in valid if not c['super']],
        'super': [(c, f) for c, f in valid if c['super']],
    }
    # 1) Put every move whose source motion has a matching input on that slot
    #    (623 -> rising, 214 -> qcbK, 41236/63214 -> hcfP, 236236 -> superP,
    #    214214 -> superK). 2) Fill still-open slots with the next moves in CMD
    #    order. 3) Every remaining unique valid move gets its own move id and
    #    its own free input, so the full source move set is in the game.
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
    remaining = [item for item in valid if id(item[0]) not in taken]
    extra_commands = assign_extra_commands(remaining)

    rows = []
    move_anims = {}
    extra_moves = {}
    extra_move_list = []
    sources = {}
    for slot, move_id, _pool_name in SLOT_PLAN:
        item = chosen.get(slot)
        if not item:
            continue
        cand, frames = item
        rows.append((slot, frames))
        move_anims[slot] = {'row': len(rows) - 1, 'from': 0, 'to': len(frames) - 1, 'fps': 12, 'extra': True}
        name_override = NAME_OVERRIDES.get(entry['id'], {}).get(move_id)
        effect_only = (entry['id'], cand['anim']) in EFFECT_ONLY_ACTIONS
        extra_moves[move_id] = {
            'anim': slot,
            'name': name_override or clean_name(cand['label'], cand['cmd'], FALLBACK_NAMES[slot]),
        }
        if effect_only:
            extra_moves[move_id]['projectile'] = True
        sources[slot] = {
            'state': cand['state'], 'action': cand['anim'], 'command': cand['cmd_text'],
            'power': cand['power'], 'super': cand['super'],
            'motion': motion_class(cand['cmd_text'], cand['super']),
        }
        if effect_only:
            sources[slot]['projectile'] = True
    special_fallback = super_fallback = 0
    for index, (cand, frames) in enumerate(remaining):
        anim = f'ex{index + 1}'
        choice = extra_commands[index]
        rows.append((anim, frames))
        move_anims[anim] = {'row': len(rows) - 1, 'from': 0, 'to': len(frames) - 1, 'fps': 12, 'extra': True}
        if cand['super']:
            super_fallback += 1
            fallback = 'Super Move' if super_fallback == 1 else f'Super Move {super_fallback}'
        else:
            special_fallback += 1
            fallback = 'Special Move' if special_fallback == 1 else f'Special Move {special_fallback}'
        name_override = NAME_OVERRIDES.get(entry['id'], {}).get(anim)
        name = name_override or clean_name(cand['label'], cand['cmd'], fallback)
        cmd = ({'motion': choice['motion'], 'button': choice['button']} if choice['motion']
               else {'direction': choice['direction'], 'button': choice['button']})
        effect_only = (entry['id'], cand['anim']) in EFFECT_ONLY_ACTIONS
        extra_info = {
            'id': anim, 'anim': anim, 'name': name,
            'type': 'super' if cand['super'] else 'special',
            'input': choice['input'], 'cmd': cmd, 'priority': choice['priority'],
        }
        if effect_only:
            extra_info['projectile'] = True
        extra_move_list.append(extra_info)
        sources[anim] = {
            'state': cand['state'], 'action': cand['anim'], 'command': cand['cmd_text'],
            'power': cand['power'], 'super': cand['super'],
            'motion': motion_family(cand['cmd_text'], cand['super']),
        }
        if effect_only:
            sources[anim]['projectile'] = True

    meta['moveScan'] = {
        'version': 7, 'moves': len(rows), 'slots': len(extra_moves),
        'extras': len(extra_move_list), 'candidates': len(candidates),
    }
    if rows:
        atlas, move_rows = build_atlas(rows)
        moves_dir = (K_OUT if collection == 'kofa' else M_OUT) / 'moves'
        moves_dir.mkdir(parents=True, exist_ok=True)
        atlas.save(moves_dir / f'{slug}.png', optimize=True)
        entry = meta['entry']
        entry['moveSheet'] = f'assets/{collection}/moves/{slug}.png'
        entry['moveAnims'] = move_anims
        entry['extraMoves'] = extra_moves
        if extra_move_list:
            entry['extraMoveList'] = extra_move_list
        else:
            entry.pop('extraMoveList', None)
        meta['moveRows'] = move_rows
        meta['moveSources'] = sources
    else:
        entry = meta['entry']
        for key in ('moveSheet', 'moveAnims', 'extraMoves', 'extraMoveList'):
            entry.pop(key, None)
        meta.pop('moveRows', None)
        meta.pop('moveSources', None)
    meta_path.write_text(json.dumps(meta, separators=(',', ':')), encoding='utf-8')
    return {'id': slug, 'status': 'ok' if rows else 'none', 'moves': len(rows),
            'extras': len(extra_move_list), 'candidates': len(candidates)}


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
        'extras_total': sum(r.get('extras', 0) for r in ok),
        'elapsed_seconds': elapsed,
        'failures': [r for r in results if r['status'] == 'fail'][:200],
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / f'moves-report-{collection}.json').write_text(json.dumps({**summary, 'results': results}, indent=1), encoding='utf-8')
    print(f'[{collection}] done in {elapsed}s: {by_status}, fighters with real moves {len(ok)}, '
          f'move rows {summary["moves_total"]} (extra moves {summary["extras_total"]})', flush=True)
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
