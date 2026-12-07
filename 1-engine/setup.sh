#!/usr/bin/env bash
# One-time (and after every plugin update) setup: puts the engine in ~/.acceler-vm-setup/venv and checks for Google Chrome.
# Works on macOS and Linux (the engine uses fcntl for a clipboard lock); Windows hosts are not supported.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${ACCELER_VM_SETUP_HOME:-$HOME/.acceler-vm-setup}"
PY="${PYTHON:-python3}"

command -v "$PY" >/dev/null || { echo "python3 not found"; exit 1; }
"$PY" - <<'PYCHK'
import sys
if sys.version_info < (3, 9):
    sys.exit("Python 3.9 or newer is required")
PYCHK

mkdir -p "$HOME_DIR"
"$PY" -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/pip" install --quiet --upgrade pip
"$HOME_DIR/venv/bin/pip" install --quiet --upgrade --force-reinstall --no-deps "$HERE/engine"
"$HOME_DIR/venv/bin/pip" install --quiet "$HERE/engine"

CHROME_OK=0
[ -d "/Applications/Google Chrome.app" ] && CHROME_OK=1
command -v google-chrome >/dev/null 2>&1 && CHROME_OK=1
command -v google-chrome-stable >/dev/null 2>&1 && CHROME_OK=1
if [ "$CHROME_OK" = 0 ]; then
  echo "WARNING: Google Chrome was not found. The engine drives the installed Chrome (Playwright channel 'chrome'); install it before running."
fi

echo "installed: $("$HOME_DIR/venv/bin/vmsetup" --version)"
echo "command:   $HOME_DIR/venv/bin/vmsetup"
