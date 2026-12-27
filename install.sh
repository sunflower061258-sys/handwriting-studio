#!/usr/bin/env bash
# Install Handwriting Studio for the current user (no root required).
# Usage: bash install.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/handwriting-studio"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/512x512/apps"

say()  { printf '%s\n' "$*"; }
ok()   { printf '\033[32m[ok]\033[0m %s\n' "$*"; }
fail() { printf '\033[31m[fail]\033[0m %s\n' "$*" >&2; }

if ! bash "$ROOT/scripts/linux_setup.sh" --check >/dev/null; then
  fail "Missing required system dependencies."
  bash "$ROOT/scripts/linux_setup.sh" --check || true
  exit 1
fi

say "Installing to $APP_DIR ..."
mkdir -p "$APP_DIR"
for item in \
  app_glass.py \
  ui.html \
  runtime_paths.py \
  extract_glyphs.py \
  generate_template.py \
  mcp_server.py \
  mcp.sh \
  requirements-linux.txt \
  engine \
  assets \
  samples \
  sampling_template.pdf \
  patch_template.pdf \
  template_layout.json \
  requirements-desktop.txt \
  LICENSE \
  README.md \
  README-LINUX.md; do
  cp -a "$ROOT/$item" "$APP_DIR/"
done
# Marks an installed copy: runtime data goes to XDG instead of the app dir.
touch "$APP_DIR/.installed"
ok "Application files copied"

say "Setting up Python environment..."
# shellcheck source=scripts/ensure_venv.sh
source "$ROOT/scripts/ensure_venv.sh"
ensure_venv "$APP_DIR/.venv" "$APP_DIR/requirements-linux.txt"
ok "Python dependencies ready"

mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/handwriting-studio" <<EOF
#!/usr/bin/env bash
exec "$APP_DIR/.venv/bin/python" "$APP_DIR/app_glass.py" "\$@"
EOF
chmod +x "$BIN_DIR/handwriting-studio"
cat > "$BIN_DIR/handwriting-studio-mcp" <<EOF
#!/usr/bin/env bash
exec "$APP_DIR/.venv/bin/python" "$APP_DIR/mcp_server.py" "\$@"
EOF
chmod +x "$BIN_DIR/handwriting-studio-mcp"
ok "Launcher: $BIN_DIR/handwriting-studio"
ok "MCP launcher: $BIN_DIR/handwriting-studio-mcp"

mkdir -p "$APPS_DIR" "$ICON_DIR"
cp "$ROOT/assets/app_icon.png" "$ICON_DIR/handwriting-studio.png"
cat > "$APPS_DIR/handwriting-studio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Handwriting Studio
Comment=Personal handwriting synthesis and A4 PDF studio
Exec="$BIN_DIR/handwriting-studio"
Icon=handwriting-studio
Terminal=false
Categories=Office;
StartupNotify=true
StartupWMClass=handwriting-studio
EOF
chmod 644 "$APPS_DIR/handwriting-studio.desktop"

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true

say ""
ok "Installed."
say "Run: handwriting-studio"
say "User data: $DATA_HOME/HandwritingStudio"
say ""
say "If the command is not found, make sure \$HOME/.local/bin is in your PATH."
say "Uninstall: bash scripts/uninstall.sh"
