#!/usr/bin/env bash
# Build a self-contained .deb (bundled venv, system WebKitGTK/PyGObject).
# Usage: bash scripts/build_deb.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="${VERSION:-2.4.1+linux.4}"
ARCH="$(dpkg --print-architecture)"
BUILD="$ROOT/build/deb"
APP="$BUILD/opt/handwriting-studio"
DIST="$ROOT/dist"

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "venv belum ada. Jalankan dulu: bash scripts/linux_setup.sh" >&2
  exit 1
fi

rm -rf "$BUILD"
mkdir -p "$APP" "$BUILD/DEBIAN" "$BUILD/usr/bin" \
  "$BUILD/usr/share/applications" \
  "$BUILD/usr/share/icons/hicolor/512x512/apps"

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
  run.sh \
  LICENSE \
  README.md \
  README-LINUX.md; do
  cp -a "$ROOT/$item" "$APP/"
done
touch "$APP/.installed"

cp -a "$ROOT/.venv" "$APP/.venv"
rm -rf "$APP/.venv/lib/python"*/site-packages/pip
# Precompile the app so the first launch is not slowed down by bytecode writes.
"$APP/.venv/bin/python" -m compileall -q "$APP" >/dev/null 2>&1 || true

ln -s /opt/handwriting-studio/run.sh "$BUILD/usr/bin/handwriting-studio"
ln -s /opt/handwriting-studio/mcp.sh "$BUILD/usr/bin/handwriting-studio-mcp"

cp "$ROOT/assets/app_icon.png" "$BUILD/usr/share/icons/hicolor/512x512/apps/handwriting-studio.png"
cat > "$BUILD/usr/share/applications/handwriting-studio.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Handwriting Studio
Comment=Personal handwriting synthesis and A4 PDF studio
Exec=/usr/bin/handwriting-studio
Icon=handwriting-studio
Terminal=false
Categories=Office;
StartupNotify=true
StartupWMClass=handwriting-studio
EOF

SIZE_KB="$(du -sk "$APP" | cut -f1)"
cat > "$BUILD/DEBIAN/control" <<EOF
Package: handwriting-studio
Version: $VERSION
Section: graphics
Priority: optional
Architecture: $ARCH
Installed-Size: $SIZE_KB
Depends: python3 (>= 3.10), python3-gi, gir1.2-webkit2-4.1, libwebkit2gtk-4.1-0, libgtk-3-0t64 | libgtk-3-0, fonts-noto-cjk, xdg-utils
Recommends: xclip | wl-clipboard
Maintainer: Handwriting Studio Linux port <noreply@example.com>
Homepage: https://github.com/sunflower061258-sys/handwriting-studio
Description: Personal handwriting synthesis and A4 PDF studio
 Handwriting Studio renders Markdown and LaTeX notes in a personal
 handwriting style as print-ready A4 PDFs. This package is the Linux port
 of the upstream Windows/macOS application.
EOF

cat > "$BUILD/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 755 "$BUILD/DEBIAN/postinst"

mkdir -p "$DIST"
OUT="$DIST/handwriting-studio_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$BUILD" "$OUT" >/dev/null
echo "Built: $OUT"
ls -lh "$OUT"
