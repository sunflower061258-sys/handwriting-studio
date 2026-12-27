#!/usr/bin/env bash
# Remove the user-local install. User data is kept unless --purge is given.
set -euo pipefail

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/handwriting-studio"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$DATA_HOME/applications"
ICON="$DATA_HOME/icons/hicolor/512x512/apps/handwriting-studio.png"

rm -rf "$APP_DIR"
rm -f "$BIN_DIR/handwriting-studio" "$BIN_DIR/handwriting-studio-mcp" "$APPS_DIR/handwriting-studio.desktop" "$ICON"

if [[ "${1:-}" == "--purge" ]]; then
  rm -rf "$DATA_HOME/HandwritingStudio"
  echo "Removed application and user data."
else
  echo "Application removed. User data kept at $DATA_HOME/HandwritingStudio"
  echo "Use --purge to remove user data as well."
fi
