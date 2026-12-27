#!/usr/bin/env bash
# Linux bootstrap for Handwriting Studio.
# Creates a venv (reusing system PyGObject/WebKitGTK), installs Python deps,
# and verifies the desktop stack. Safe to re-run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VENV="$ROOT/.venv"
PY="${PYTHON:-python3}"
MIN_PY_MINOR=10

say()  { printf '%s\n' "$*"; }
warn() { printf '\033[33m[warn]\033[0m %s\n' "$*" >&2; }
fail() { printf '\033[31m[fail]\033[0m %s\n' "$*" >&2; }
ok()   { printf '\033[32m[ok]\033[0m %s\n' "$*"; }

missing=()
add_missing() { missing+=("$1"); }

# ---------------------------------------------------------------- python
if ! command -v "$PY" >/dev/null 2>&1; then
  fail "python3 not found. Install with: sudo apt install python3"
  exit 1
fi
PYVER="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PYMAJOR="${PYVER%%.*}"
PYMINOR="${PYVER##*.}"
if [[ "$PYMAJOR" -lt 3 || ( "$PYMAJOR" -eq 3 && "$PYMINOR" -lt "$MIN_PY_MINOR" ) ]]; then
  fail "Python $PYVER is too old; requires >= 3.$MIN_PY_MINOR."
  exit 1
fi
ok "Python $PYVER"

# ------------------------------------------------------- system desktop deps
if command -v "$PY" >/dev/null 2>&1 && "$PY" -c 'import gi' >/dev/null 2>&1; then
  ok "PyGObject (python3-gi)"
else
  add_missing python3-gi
fi

if "$PY" - <<'PY' >/dev/null 2>&1
import gi
gi.require_version("WebKit2", "4.1")
from gi.repository import WebKit2  # noqa: F401
PY
then
  ok "WebKitGTK 4.1 (gir1.2-webkit2-4.1)"
else
  add_missing gir1.2-webkit2-4.1
fi

# Note: pipefail + `grep -q` can SIGPIPE ldconfig, so capture once.
LDCONFIG_OUT="$(ldconfig -p 2>/dev/null || true)"
if grep -q 'libgtk-3\.so\.0' <<<"$LDCONFIG_OUT"; then
  ok "GTK 3 runtime"
else
  add_missing libgtk-3-0
fi

if grep -q 'libwebkit2gtk-4\.1\.so\.0' <<<"$LDCONFIG_OUT"; then
  ok "WebKitGTK 4.1 runtime"
else
  add_missing libwebkit2gtk-4.1-0
fi

# Clipboard is optional; the UI degrades to an empty paste.
if [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]] || [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
  command -v wl-paste >/dev/null 2>&1 || warn "wl-paste not found (optional: sudo apt install wl-clipboard)"
else
  command -v xclip >/dev/null 2>&1 || warn "xclip not found (optional: sudo apt install xclip)"
fi

if (( ${#missing[@]} > 0 )); then
  fail "Missing system dependencies: ${missing[*]}"
  say ""
  say "Run:"
  say "  sudo apt install ${missing[*]}"
  say ""
  say "If libgtk-3-0 is not found on Ubuntu 24.04, try libgtk-3-0t64."
  exit 1
fi

# ------------------------------------------------------------------- venv
if [[ "${1:-}" == "--check" ]]; then
  ok "All system dependencies satisfied."
  exit 0
fi

say "Creating / updating venv in .venv (reusing system PyGObject)..."
# shellcheck source=scripts/ensure_venv.sh
source "$ROOT/scripts/ensure_venv.sh"
ensure_venv "$VENV" "$ROOT/requirements-linux.txt"
ok "Python dependencies installed"

# ------------------------------------------------------------------- done
say ""
say "Done. Run:"
say "  ./run.sh"
say ""
say "GUI smoke test (optional, requires a display):"
say "  HS_SMOKE_CAPTURE_DIR=/tmp/hs-smoke ./run.sh"
say ""
say "MCP server (stdio):"
say "  ./mcp.sh"
