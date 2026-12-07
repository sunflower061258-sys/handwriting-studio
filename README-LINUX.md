# Handwriting Studio on Linux

This is the Linux port of [Handwriting Studio](../README.md). The handwriting
engine and the WebView UI are the original Python code; the Linux layer adds
packaging, window integration, and automated GUI testing.

Status: experimental. Tested on Ubuntu 24.04 (GNOME/X11, software rendering
with Mesa llvmpipe) and under Xvfb in CI. Wayland sessions run through XWayland.

---

## Requirements

- Ubuntu 24.04+ or Debian 12+ (WebKitGTK **4.1**)
- Python 3.10+
- System packages:

```bash
sudo apt install python3 python3-gi gir1.2-webkit2-4.1 libwebkit2gtk-4.1-0 \
  libgtk-3-0t64 fonts-noto-cjk xdg-utils
# optional clipboard CLI fallback:
sudo apt install xclip        # X11
sudo apt install wl-clipboard # Wayland
```

`libgtk-3-0` is the package name on Debian 12; Ubuntu 24.04 uses `libgtk-3-0t64`.

---

## Install

### Option A — `.deb` (system-wide)

```bash
bash scripts/build_deb.sh
sudo apt install ./dist/handwriting-studio_*_amd64.deb
handwriting-studio
```

The package installs to `/opt/handwriting-studio` and bundles its Python
environment. It depends on the system WebKitGTK/PyGObject rather than bundling
them.

### Option B — user-local (no root)

```bash
bash install.sh
handwriting-studio
```

Installs to `~/.local/share/handwriting-studio`, creates a launcher in
`~/.local/bin`, a desktop entry, and an icon. Make sure `~/.local/bin` is in
`PATH`.

### Option C — run from source

```bash
bash scripts/linux_setup.sh   # checks deps, creates .venv, installs Python deps
./run.sh
```

---

## User data

| Install type | Location |
|---|---|
| `.deb` / `install.sh` | `$XDG_DATA_HOME/HandwritingStudio` (`~/.local/share/HandwritingStudio`) |
| Run from source | repository root (dev convenience) |

This includes `glyph_bank/`, `config/`, `output/`, `patches/`, and `templates/`.

---

## Verify

Smoke test with real screenshots (works even if the window is covered):

```bash
HS_SMOKE_CAPTURE_DIR=/tmp/hs-smoke ./run.sh
cat /tmp/hs-smoke/smoke_report.json
```

Expected: `platform: "linux"`, `errors: []`, preview pages > 0, and five
`webkit_snapshot` screenshots. In CI this runs under `xvfb-run`.


## MCP server (AI agents)

The installers also provide `handwriting-studio-mcp`, a headless stdio MCP
server that renders Markdown/LaTeX to PDF and returns page images for
inspection — no GUI required.

```json
{
  "mcp": {
    "handwriting-studio": {
      "type": "local",
      "command": ["handwriting-studio-mcp"]
    }
  }
}
```

Tools: `get_status`, `analyze`, `render`, `get_page_image`, `list_outputs`, `list_glyphs`, `generate_patch_sheet`, `import_glyph_sheet`.
See [docs/mcp.md](docs/mcp.md) for parameters, Claude config, and security
notes.

---

## Linux-specific behavior

- **Window drag** uses GTK's native `begin_move_drag`, so it stays correct on
  multi-monitor setups (pywebview's built-in drag uses global screen coordinates
  and drifts on secondary monitors).
- **Maximize/restore** calls GTK `maximize()` / `unmaximize()` directly.
  pywebview's `restore()` only deiconifies and never unmaximizes.
- **Fonts**: the macOS font stack (`-apple-system`, SF Pro, PingFang) makes
  WebKitGTK spend seconds looking for missing fonts. On Linux the UI uses
  Noto Sans, which reduced first contentful paint from ~7.6 s to ~2 s on a
  software-rendered session.
- **Clipboard** is read through GTK first (X11 and Wayland), then `wl-paste` /
  `xclip`.
- **Smoke screenshots** use the WebKitGTK snapshot API from the GTK main loop,
  with a GDK root-window crop as fallback.

---

## Troubleshooting

**Blank window on a software renderer.** WebKitGTK may fail to composite on
some drivers. Try:

```bash
WEBKIT_DISABLE_COMPOSITING_MODE=1 ./run.sh
# or, on NVIDIA / hybrid systems:
WEBKIT_DISABLE_DMABUF_RENDERER=1 ./run.sh
```

**Wayland issues.** Run through XWayland:

```bash
GDK_BACKEND=x11 ./run.sh
```

**Clipboard paste does nothing.** The GTK clipboard path should work without
extra tools. If it does not, install `xclip` (X11) or `wl-clipboard` (Wayland).

**First render is slow.** The handwriting engine rasterizes pages with
numpy/scipy. On software rendering the first render can take tens of seconds;
subsequent renders reuse warm caches.

**"Address already in use" on launch.** Another instance is running and owns the
local preview server. Close it first.

---

## Uninstall

```bash
bash scripts/uninstall.sh          # keep user data
bash scripts/uninstall.sh --purge  # remove user data too
```

For the `.deb`: `sudo apt remove handwriting-studio`.

---

## License

GPL-3.0, same as upstream. This fork keeps the original copyright and adds the
Linux platform layer. Source must remain available under GPL-3.0.
