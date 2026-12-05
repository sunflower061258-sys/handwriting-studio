#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "=================================================="
echo "  Handwriting Studio V2.4 - macOS Release Build"
echo "=================================================="

if [ -x ".venv/bin/python3" ]; then
  PYTHON_EXE=".venv/bin/python3"
elif [ -x ".venv/bin/python" ]; then
  PYTHON_EXE=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_EXE="$(command -v python3)"
else
  echo "[ERROR] python3 executable not found."
  exit 1
fi

echo "[1/7] Checking Python, PyInstaller, and pywebview..."
"$PYTHON_EXE" -c "import sys; print('Python:', sys.executable, sys.version.split()[0])"
if ! "$PYTHON_EXE" -m PyInstaller --version >/dev/null 2>&1; then
  echo "[ERROR] PyInstaller is not installed in $PYTHON_EXE."
  echo "Install dependencies first:"
  echo "  $PYTHON_EXE -m pip install -r requirements-desktop.txt pyinstaller"
  exit 1
fi
if ! "$PYTHON_EXE" -c "import webview" >/dev/null 2>&1; then
  echo "[ERROR] pywebview is not installed in $PYTHON_EXE."
  exit 1
fi

echo "[2/7] Checking macOS application icon (.icns)..."
if [ ! -f "assets/app_icon.png" ]; then
  "$PYTHON_EXE" "assets/make_icon.py"
fi

if [ ! -f "assets/app_icon.icns" ]; then
  if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
    ICONSET_DIR="build/app_icon.iconset"
    rm -rf "$ICONSET_DIR"
    mkdir -p "$ICONSET_DIR"
    sips -z 16 16     "assets/app_icon.png" --out "$ICONSET_DIR/icon_16x16.png" >/dev/null
    sips -z 32 32     "assets/app_icon.png" --out "$ICONSET_DIR/icon_16x16@2x.png" >/dev/null
    sips -z 32 32     "assets/app_icon.png" --out "$ICONSET_DIR/icon_32x32.png" >/dev/null
    sips -z 64 64     "assets/app_icon.png" --out "$ICONSET_DIR/icon_32x32@2x.png" >/dev/null
    sips -z 128 128   "assets/app_icon.png" --out "$ICONSET_DIR/icon_128x128.png" >/dev/null
    sips -z 256 256   "assets/app_icon.png" --out "$ICONSET_DIR/icon_128x128@2x.png" >/dev/null
    sips -z 256 256   "assets/app_icon.png" --out "$ICONSET_DIR/icon_256x256.png" >/dev/null
    sips -z 512 512   "assets/app_icon.png" --out "$ICONSET_DIR/icon_256x256@2x.png" >/dev/null
    sips -z 512 512   "assets/app_icon.png" --out "$ICONSET_DIR/icon_512x512.png" >/dev/null
    cp "assets/app_icon.png" "$ICONSET_DIR/icon_512x512@2x.png"
    iconutil -c icns "$ICONSET_DIR" -o "assets/app_icon.icns"
    rm -rf "$ICONSET_DIR"
    echo "Generated assets/app_icon.icns via sips + iconutil."
  else
    echo "[WARN] sips/iconutil unavailable; PyInstaller will fall back to assets/app_icon.png."
  fi
fi

echo "[3/7] Cleaning previous build/dist output..."
rm -rf "build/HandwritingStudio" "dist/HandwritingStudio" "dist/Handwriting Studio.app" "dist/HandwritingStudio_macOS"

echo "[4/7] Running PyInstaller (macOS .app bundle)..."
"$PYTHON_EXE" -m PyInstaller --clean --noconfirm HandwritingStudio.spec
APP_BUNDLE="dist/Handwriting Studio.app"
if [ ! -d "$APP_BUNDLE" ]; then
  echo "[ERROR] Missing expected macOS bundle: $APP_BUNDLE"
  exit 1
fi

echo "[5/7] Running privacy audit on $APP_BUNDLE..."
"$PYTHON_EXE" -c "import fnmatch, os, sys
root = 'dist/Handwriting Studio.app'
bad_exact = {'glyph_metrics.json', 'ink_profile.json', 'filled_template.pdf', 'app_state.json'}
bad_globs = ['var_*.png', 'Homework_*.pdf', 'reference_style.*']
hits = [os.path.join(r, f) for r, _, fs in os.walk(root) for f in fs if f in bad_exact or any(fnmatch.fnmatch(f, p) for p in bad_globs)]
if hits:
    print('\n'.join(hits))
    sys.exit(1)
print('Privacy audit passed: 0 personal handwriting files in .app bundle.')"

echo "[6/7] Staging macOS distribution folder..."
STAGE_DIR="dist/HandwritingStudio_macOS"
mkdir -p "$STAGE_DIR/templates"
if command -v ditto >/dev/null 2>&1; then
  ditto "$APP_BUNDLE" "$STAGE_DIR/Handwriting Studio.app"
else
  cp -a "$APP_BUNDLE" "$STAGE_DIR/Handwriting Studio.app"
fi

for tpl in sampling_template.pdf patch_template.pdf template_layout.json; do
  if [ -f "$tpl" ]; then
    cp -f "$tpl" "$STAGE_DIR/templates/"
  fi
done
[ -f "sampling_template.pdf" ] && cp -f "sampling_template.pdf" "$STAGE_DIR/sampling_template.pdf"
[ -f "README.md" ] && cp -f "README.md" "$STAGE_DIR/README.md"
[ -f "release/README_macOS.txt" ] && cp -f "release/README_macOS.txt" "$STAGE_DIR/README.txt"

echo "[7/7] Creating macOS release archive (and DMG if available)..."
mkdir -p "release"
ARCH_RAW="$(uname -m)"
if [ "$ARCH_RAW" = "arm64" ]; then
  ARCH_TAG="arm64"
else
  ARCH_TAG="x86_64"
fi

ZIP_PATH="release/HandwritingStudio_V2.4_macOS_${ARCH_TAG}.zip"
DMG_PATH="release/HandwritingStudio_V2.4_macOS_${ARCH_TAG}.dmg"
rm -f "$ZIP_PATH" "$DMG_PATH"

if command -v ditto >/dev/null 2>&1; then
  ditto -c -k --sequesterRsrc --keepParent "$STAGE_DIR" "$ZIP_PATH"
else
  (cd dist && zip -qry "../$ZIP_PATH" "HandwritingStudio_macOS")
fi

if command -v hdiutil >/dev/null 2>&1; then
  if ! hdiutil create -volname "Handwriting Studio" -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_PATH"; then
    echo "[WARN] hdiutil failed to create DMG; continuing with ZIP artifact."
    rm -f "$DMG_PATH"
  fi
fi

echo
echo "[SUCCESS] macOS build complete!"
"$PYTHON_EXE" -c "import os
for label, p in [('App bundle', 'dist/Handwriting Studio.app'), ('Release ZIP', '$ZIP_PATH'), ('Release DMG', '$DMG_PATH')]:
    if os.path.exists(p):
        if os.path.isdir(p):
            sz = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs if not os.path.islink(os.path.join(r, f)))
        else:
            sz = os.path.getsize(p)
        print(f'{label}: {os.path.abspath(p)} ({sz / 1048576:.2f} MB)')"
