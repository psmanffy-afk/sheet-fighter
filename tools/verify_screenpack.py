#!/usr/bin/env python3
"""Verify KOF TM screenpack asset paths and archive accounting.

Checks that:
  * every file in the attached screenpack archive is listed in
    assets/kof-tm/archive-inventory.json as used or unusable with a reason,
  * the empty chars/ directory and empty select.def roster are recorded,
  * every exported asset is referenced by the game (CSS, HTML, stage manifest),
  * every CSS/HTML asset path under assets/kof-tm exists.

Run: python3 tools/verify_screenpack.py
"""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets' / 'kof-tm'
ARCHIVE = ROOT / '.cloud-attachments' / '29c42fe21557b2cf6e9a99cf6c7322e8d29a4e600e7bbfc1a7c164065d691ad4.zip'
GAME_DIR = 'KOF TM Special Ver Final'
EXPECTED_FILES = 223
EXPECTED_USED = 20

failures = []


def check(ok, message):
    if not ok:
        failures.append(message)


inventory = json.loads((ASSETS / 'archive-inventory.json').read_text(encoding='utf-8'))
manifest = json.loads((ASSETS / 'manifest.json').read_text(encoding='utf-8'))
stage = json.loads((ASSETS / 'stage' / 'vanish.json').read_text(encoding='utf-8'))
rows = inventory['files']
summary = inventory['summary']
archive_info = inventory['archive']
chars = archive_info['characters']

# 1. Archive coverage.
archive_files = None
if ARCHIVE.exists():
    with zipfile.ZipFile(ARCHIVE) as zf:
        names = zf.namelist()
        archive_files = sorted(n[len(GAME_DIR) + 1:] for n in names
                               if n.startswith(GAME_DIR + '/') and not n.endswith('/'))
        archive_dirs = sorted(n[len(GAME_DIR) + 1:].rstrip('/') for n in names
                              if n.startswith(GAME_DIR + '/') and n.endswith('/'))
    check(len(archive_files) == archive_info['files'] == EXPECTED_FILES,
          f'archive file count {len(archive_files)} != inventory {archive_info["files"]} != {EXPECTED_FILES}')
    check(len(archive_dirs) == archive_info['directories'],
          f'archive directory count {len(archive_dirs)} != inventory {archive_info["directories"]}')
    check(hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() == archive_info['sha256'],
          'archive sha256 differs from inventory')
    check(set(archive_files) == set(rows),
          f'archive files not fully accounted: missing={sorted(set(archive_files) - set(rows))[:5]} extra={sorted(set(rows) - set(archive_files))[:5]}')
    check('chars' in archive_dirs, 'chars/ directory missing from archive listing')
    check(not any(f.startswith('chars/') for f in archive_files), 'archive unexpectedly has files under chars/')
else:
    check(archive_info['files'] == len(rows) == EXPECTED_FILES,
          f'inventory file count {len(rows)} != {archive_info["files"]} != {EXPECTED_FILES}')

# 2. Every row has a valid status and concrete reason; used rows point at real assets.
exported = manifest['files']
exported_set = set(exported)
for rel, row in rows.items():
    check(row.get('status') in ('used', 'unusable'), f'{rel}: bad status {row.get("status")}')
    check(bool(row.get('reason', '').strip()), f'{rel}: missing reason')
    check(bool(row.get('category', '').strip()), f'{rel}: missing category')
    if row.get('status') == 'used':
        check(bool(row.get('gameAssets')), f'{rel}: used row has no gameAssets')
        for asset in row.get('gameAssets', []):
            check(asset in exported_set, f'{rel}: gameAsset {asset} not in manifest files')
            check((ASSETS / asset).is_file(), f'{rel}: gameAsset {asset} missing on disk')
counts = {
    'totalFiles': len(rows),
    'used': sum(1 for r in rows.values() if r.get('status') == 'used'),
    'unusable': sum(1 for r in rows.values() if r.get('status') == 'unusable'),
}
check(summary['totalFiles'] == counts['totalFiles'] == EXPECTED_FILES, 'summary totalFiles mismatch')
check(summary['used'] == counts['used'] == EXPECTED_USED, f'used count mismatch: {counts["used"]}')
check(summary['unusable'] == counts['unusable'], 'unusable count mismatch')
category_total = sum(summary['byCategory'].values())
check(category_total == len(rows), f'category total {category_total} != {len(rows)}')

# 3. Empty characters evidence.
check(chars['charsDirectoryEmpty'] is True and chars['characterFiles'] == 0,
      'chars/ must be recorded as empty')
check(chars['selectEmptySlots'] == 1568 and chars['selectRandomSlots'] == 1,
      f'select.def slot counts changed: {chars["selectEmptySlots"]} empty / {chars["selectRandomSlots"]} random')
check(chars['mugenLogCharacterErrors'] == 410,
      f'mugen.log character error count changed: {chars["mugenLogCharacterErrors"]}')

# 4. Exported files exist and match stage manifest.
check(stage['name'] == 'VANISH' and stage['groundY'] == 326, 'unexpected VANISH stage manifest')
check(all((ASSETS / 'stage' / name).is_file() for name in stage['images']), 'stage image missing on disk')
for name in stage['images']:
    check(f'stage/{name}' in exported_set, f'stage image stage/{name} not in manifest files')
for rel in exported:
    check((ASSETS / rel).is_file(), f'exported file missing on disk: {rel}')

# 5. Every exported graphic is referenced by the game, and every game reference exists.
css = (ROOT / 'css' / 'game.css').read_text(encoding='utf-8')
html = (ROOT / 'index.html').read_text(encoding='utf-8')
stage_js = (ROOT / 'js' / 'stage.js').read_text(encoding='utf-8')
refs = set()
for url in re.findall(r"url\('([^']+)'\)", css):
    if url.startswith('data:'):
        continue
    path = (ROOT / 'css' / url).resolve()
    check(path.is_file(), f'CSS asset missing: {url}')
    try:
        rel = path.relative_to(ASSETS).as_posix()
        refs.add(rel)
    except ValueError:
        pass
for src in re.findall(r'(?:src|href)="(assets/kof-tm/[^"]+)"', html):
    check((ROOT / src).is_file(), f'HTML asset missing: {src}')
    refs.add(src[len('assets/kof-tm/'):])
for match in re.findall(r"assets/kof-tm/([\w./-]+)", stage_js):
    if match.endswith('/'):
        continue
    check((ASSETS / match).is_file(), f'JS asset missing: {match}')
    refs.add(match)
check('stage/vanish.json' in refs, 'js/stage.js does not reference stage/vanish.json')
for rel in exported:
    if rel.startswith('stage/'):
        continue
    check(rel in refs, f'exported asset not referenced by game CSS/HTML: {rel}')

if failures:
    print(f'FAIL: {len(failures)} issue(s)')
    for message in failures[:80]:
        print(f' - {message}')
    sys.exit(1)

print(f'PASS: screenpack archive {counts["totalFiles"]}/{counts["totalFiles"]} files accounted '
      f'({counts["used"]} used source files, {counts["unusable"]} unusable with reasons); '
      f'chars/ empty; select.def 1568 empty + 1 randomselect; mugen.log 410 character-load errors; '
      f'{len(exported)} exported game files verified and referenced')
