#!/usr/bin/env python3
"""Build the Sheet Fighter user theme for rugen-engine.

The theme builds on rugen's bundled "ink" theme and brings the browser
version's art and music to the native title and select screens:

  ui/sheet_title_bg.webp   browser title art (assets/kof-tm/ui/title.png)
  ui/sheet_select_bg.webp  browser select art (assets/kof-tm/ui/select.png)
  ui/sheet_logo.webp       "SHEET FIGHTER" wordmark in the browser's Anton font
  ui/title.toml            ink title screen on the new art (light, outlined text)
  ui/select.toml           ink select screen on the new art (same treatment)
  system.def               ink screenpack with the Drive title/versus music
  theme.toml               name "Sheet Fighter", base "ink"

The rest of the interface (options, controls, vs, results, stages, pause)
falls back to the ink theme, so it keeps its readable paper style.

Run:
  python3 tools/rugen_theme.py --ink <unpacked rugen>/motif/themes/ink
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'rugen' / 'themes' / 'sheet-fighter'
INK = ROOT / 'tmpdownloads' / 'rugen' / 'bin' / 'rugen-0.8.0-linux-x86_64' / 'motif' / 'themes' / 'ink'
TITLE_ART = ROOT / 'assets' / 'kof-tm' / 'ui' / 'title.png'
SELECT_ART = ROOT / 'assets' / 'kof-tm' / 'ui' / 'select.png'
MUSIC = ROOT / 'assets' / 'dbz' / 'music'
THEME_NAME = 'Sheet Fighter'

# On the dark browser art the ink theme's dark text disappears, so these
# labels switch to the paper bank with a dark outline.
TITLE_LIGHT_TEXT = ['{item.desc}', '{arenas.counts}']
SELECT_LIGHT_TEXT = [
    '{roster_line}', '@select.page_page_count', '@select.esc_clears',
    '@common.vs', '@select.sides_may_use_different_modes', '@select.pick  ',
    '@common.back',
]
OUTLINE = 'outline = [0.03, 0.02, 0.02, 1.0]'
OUTLINE_W = 'outline_w = 3'


def widen(path, size=(1280, 720)):
    """Scale a 4:3 screen to 16:9 by adding mirrored side strips, then dim it."""
    image = Image.open(path).convert('RGB')
    width, height = image.size
    scale = size[1] / height
    image = image.resize((round(width * scale), size[1]), Image.Resampling.LANCZOS)
    if image.width > size[0]:
        left = (image.width - size[0]) // 2
        image = image.crop((left, 0, left + size[0], size[1]))
    pad = (size[0] - image.width) // 2
    canvas = Image.new('RGB', size)
    if pad > 0:
        left_strip = image.crop((image.width - pad, 0, image.width, size[1])).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        right_strip = image.crop((0, 0, pad, size[1])).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        canvas.paste(left_strip, (0, 0))
        canvas.paste(image, (pad, 0))
        canvas.paste(right_strip, (pad + image.width, 0))
    else:
        canvas.paste(image, (0, 0))
    shade = Image.new('RGB', size, (10, 7, 7))
    return Image.blend(canvas, shade, 0.24)


def retint(text, marker):
    """Give the text node with `marker` the paper bank plus a dark outline."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == f'text = "{marker}"':
            for j in range(i + 1, min(len(lines), i + 24)):
                if lines[j].strip() in ('bank = 9', 'bank = 10'):
                    indent = re.match(r'\s*', lines[j]).group(0)
                    lines[j] = f'{indent}bank = 11'
                    lines.insert(j + 1, f'{indent}{OUTLINE}')
                    lines.insert(j + 2, f'{indent}{OUTLINE_W}')
                    return '\n'.join(lines) + '\n'
                if lines[j].strip().startswith('[[node'):
                    break
    raise SystemExit(f'rugen_theme: text marker not found: {marker}')


def build_logo(out_webp):
    png = ROOT / 'build' / 'sheet_logo.png'
    png.parent.mkdir(parents=True, exist_ok=True)
    env = dict(__import__('os').environ)
    fonts = ROOT / 'build' / 'fonts.conf'
    libs = ROOT / 'tools' / 'browser_libs' / 'lib'
    if fonts.is_file():
        env['FONTCONFIG_FILE'] = str(fonts)
    if libs.is_dir():
        env['LD_LIBRARY_PATH'] = str(libs)
    try:
        subprocess.run(['node', 'tools/rugen_logo.mjs', str(png)], cwd=ROOT, check=True, timeout=180, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        if out_webp.exists():
            print(f'logo: kept the existing {out_webp.name} ({exc})')
            return
        raise SystemExit(f'rugen_theme: cannot render the logo: {exc}')
    logo = Image.open(png).convert('RGBA')
    if logo.size != (546, 182):
        logo = logo.resize((546, 182), Image.Resampling.LANCZOS)
    logo.save(out_webp, 'WEBP', quality=92, method=6)


def patch_title(text):
    text = text.replace('background = [0.95, 0.94, 0.89, 1.0]', 'background = [0.05, 0.035, 0.035, 1.0]')
    text = text.replace('image = "ui/home_bg.webp"', 'image = "ui/sheet_title_bg.webp"')
    text = text.replace('image = "ui/logo_home.webp"', 'image = "ui/sheet_logo.webp"')
    for marker in TITLE_LIGHT_TEXT:
        text = retint(text, marker)
    return text


def patch_select(text):
    text = text.replace('background = [0.95, 0.94, 0.89, 1.0]', 'background = [0.05, 0.035, 0.035, 1.0]')
    text = text.replace('image = "ui/sel_bg.webp"', 'image = "ui/sheet_select_bg.webp"')
    for marker in SELECT_LIGHT_TEXT:
        text = retint(text, marker)
    return text


def patch_system(text):
    block = (
        '[Music]\n'
        'title.bgm = sound/title-theme.mp3\n'
        'title.bgm.volume = 80\n'
        'select.bgm = sound/versus.mp3\n'
        'select.bgm.volume = 80\n'
        'vs.bgm = sound/versus.mp3\n'
        'vs.bgm.volume = 80\n'
    )
    new, n = re.subn(r'\[Music\]\ntitle\.bgm =.*?vs\.bgm =\n', block, text, flags=re.S)
    if n != 1:
        raise SystemExit('rugen_theme: cannot patch the [Music] block of system.def')
    return new


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ink', type=Path, default=INK, help='the ink theme folder of an unpacked rugen release')
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--no-logo', action='store_true', help='keep the existing logo image')
    args = parser.parse_args()
    ink = args.ink.expanduser().resolve()
    out = args.out.resolve()
    if not (ink / 'system.def').is_file():
        raise SystemExit(f'rugen_theme: {ink} is not the ink theme (no system.def); pass --ink <rugen>/motif/themes/ink')
    for music in ('title-theme.mp3', 'versus.mp3'):
        if not (MUSIC / music).is_file():
            raise SystemExit(f'rugen_theme: missing {MUSIC / music}')
    (out / 'ui').mkdir(parents=True, exist_ok=True)
    widen(TITLE_ART).save(out / 'ui' / 'sheet_title_bg.webp', 'WEBP', quality=86, method=6)
    widen(SELECT_ART).save(out / 'ui' / 'sheet_select_bg.webp', 'WEBP', quality=86, method=6)
    if not args.no_logo:
        build_logo(out / 'ui' / 'sheet_logo.webp')
    (out / 'ui' / 'title.toml').write_text(patch_title((ink / 'ui' / 'title.toml').read_text(encoding='utf-8')), encoding='utf-8')
    (out / 'ui' / 'select.toml').write_text(patch_select((ink / 'ui' / 'select.toml').read_text(encoding='utf-8')), encoding='utf-8')
    (out / 'system.def').write_text(patch_system((ink / 'system.def').read_text(encoding='utf-8')), encoding='utf-8')
    (out / 'theme.toml').write_text(f'name = "{THEME_NAME}"\nbase = "ink"\n', encoding='utf-8')
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file())
    print('theme:', out)
    for name in files:
        print('  ', name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
