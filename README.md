[English](README.md) | [繁體中文](README_ZH-TW.md)

# Handwriting Studio

**Personal Handwriting Synthesis & A4 Typography Studio**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyWebView](https://img.shields.io/badge/PyWebView-Edge%20WebView2%20%7C%20WKWebView-0A6CFF)](https://pywebview.flowrl.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-1D1D1F)](https://github.com/)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

Handwriting Studio turns AI-generated or hand-authored Markdown + LaTeX solutions into natural, print-ready A4 handwritten PDFs on ruled, plain, or dot-grid paper. Built with a zero-framework Apple Atelier desktop interface over a decoupled Python vector typesetting and glyph synthesis engine.

---

## Preview

| English Interface | Traditional Chinese Interface |
| :---: | :---: |
| ![Handwriting Studio (English UI)](docs/screenshots/hero-en.png) | ![Handwriting Studio (Traditional Chinese UI)](docs/screenshots/hero-tc.png) |

---

## Highlights & Architecture

- **Hybrid Handwriting Synthesis Engine (`engine/`)**: Combines real handwriting PNG slices (`glyph_bank/`) with ink-profile calibration, morphological stroke matching, and procedural Bezier vector handwriting (`mode='vector'` works out of the box with zero personal slices).
- **Zero-Framework Apple Atelier UI (`ui.html` + `app_glass.py`)**: Single-file native frameless 3-column workbench powered by `pywebview` (Edge WebView2 on Windows, Cocoa WKWebView on macOS) with live A4 preview, adjustable glass translucency, and runtime trilingual switching (`EN` / Simplified / Traditional Chinese).
- **Rich Markdown & LaTeX Typesetting**: Supports `$...$`, `$$...$$`, `\(...\)`, `\[...\]`, `bmatrix`, `align*`, Markdown tables, question headers (`Q1`–`Qn`), and `[Blank N lines]` diagram space reservations.
- **Zero-Config Glyph Patch Center**: Automatically flags missing characters/symbols, generates custom A4 300-DPI cyan/pink sampling sheets, and aligns, de-guides, and imports filled iPad/paper scans via corner fiducial markers.
- **Privacy-First Packaging**: Bundled releases exclude all personal handwriting data (`glyph_bank/`, `glyph_metrics.json`, `ink_profile.json`, `references/`, `config/`, `output/`) and store runtime user data cleanly in `user_data/` (Windows portable) or `~/Library/Application Support/HandwritingStudio/` (macOS).

---

## Quick Start for Users

1. **Download**: Open the [GitHub Releases](../../releases) page and download the archive for your system:
   - **Windows**: `HandwritingStudio_V2.1_Win64_Portable.zip`
   - **macOS (Apple Silicon / Intel)**: `HandwritingStudio_V2.1_macOS_arm64.zip` or `.dmg`
2. **Extract & Launch**:
   - **Windows**: Extract the entire ZIP folder (do not drag only the `.exe` out) and double-click `HandwritingStudio.exe`.
   - **macOS**: Open the archive/DMG and drag `Handwriting Studio.app` into `/Applications`.
3. **Import Your Own Handwriting (Optional)**:
   - Vector handwriting works immediately on first launch.
   - To add your own style, open the **Glyphs** modal inside the app (or use `templates/sampling_template.pdf`), write cleanly inside the cyan boxes using dark ink (keep the 4 black corner squares uncovered), then drag and drop the filled PDF/PNG back into the **Glyphs** modal.

> [!IMPORTANT]
> **Windows SmartScreen Notice**: Because this open-source binary is not signed with a paid EV certificate, Windows Defender SmartScreen may show *"Windows protected your PC"*. Click **More info** -> **Run anyway** to launch safely.
>
> **macOS Gatekeeper Notice**: Right-click (Control-click) `Handwriting Studio.app` -> **Open** -> **Open**, or run `xattr -cr "/Applications/Handwriting Studio.app"` in Terminal. Your personal glyph bank and settings are stored persistently in `~/Library/Application Support/HandwritingStudio/`.

---

## Developer Setup & Packaging

### Run from Source

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe app_glass.py
```

```bash
# macOS (Terminal)
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-desktop.txt
python3 app_glass.py
```

*(Install `-r requirements.txt` instead if you also need legacy `PySide6-Essentials` tools.)*

### Build Standalone Releases

```powershell
# Windows portable (--onedir + privacy audit + ZIP)
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\build_release.bat
```

```bash
# macOS (.app + privacy audit + .zip + .dmg)
python3 -m pip install -r requirements-desktop.txt pyinstaller
chmod +x build_release_macos.sh
./build_release_macos.sh
```

Push a version tag (e.g., `v2.3.1`) or run **Build Dual-Platform Releases** in GitHub Actions (`.github/workflows/release.yml`) to build both Windows and macOS releases automatically in the cloud.

---

## Directory Structure

```text
handwriting-studio/
├── app_glass.py                # Cross-platform pywebview entry point (Win & macOS)
├── ui.html                     # Zero-framework 3-column Apple Atelier UI
├── runtime_paths.py            # Dev / PyInstaller frozen path & user-data resolver
├── generate_template.py        # A4 300-DPI glyph sampling sheet generator
├── extract_glyphs.py           # Fiducial-aligned glyph slicer & ink profiler
├── requirements.txt            # Full Python dependencies
├── requirements-desktop.txt    # Minimal desktop app dependencies
├── HandwritingStudio.spec      # Unified Windows & macOS PyInstaller spec
├── build_release.bat           # Windows portable build & privacy audit script
├── build_release_macos.sh      # macOS .app / .zip / .dmg build & privacy audit script
├── installer.iss               # Optional Inno Setup 6 Windows installer script
├── sampling_template.pdf       # Blank 2-page A4 handwriting sampling sheet
├── patch_template.pdf          # Blank 1-page 40-slot hot-patch sheet
├── template_layout.json        # Canonical template box & baseline metadata
├── assets/                     # Multi-size application icon (app_icon.ico / .png)
├── samples/                    # Built-in Markdown + LaTeX sample note
├── docs/screenshots/           # README screenshot assets
├── release/                    # Plain-text Windows & macOS user guides
├── engine/                     # Markdown/LaTeX parser, glyph bank & ink renderer
├── tests/                      # Automated unit tests
└── .github/workflows/          # Dual-platform GitHub Actions build pipeline
```

---

## License

Licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See [LICENSE](LICENSE) for the full license text.
