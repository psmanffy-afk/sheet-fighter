#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VENV="${TOOLS_VENV:-$ROOT/.venv-tools}"

if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --disable-pip-version-check -r tools/requirements.txt
fi

TARGET="${1:-dhalsim}"
"$VENV/bin/python" tools/extract_labeled_rows.py "$TARGET"
"$VENV/bin/python" tools/make_state_sheets.py
"$VENV/bin/python" tools/make_live_sheets.py
"$VENV/bin/python" tools/verify_live_results.py
"$VENV/bin/python" tools/verify_mugen_roster.py
"$VENV/bin/python" tools/verify_kofa_roster.py
