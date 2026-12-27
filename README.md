[English](README.md) | [繁體中文](README_ZH-TW.md)

# Handwriting Studio

**Write AI or Typed Notes in *Your Own* Handwriting — Personal Handwriting Mimicry & A4 PDF Studio**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyWebView](https://img.shields.io/badge/PyWebView-Edge%20WebView2%20%7C%20WKWebView-0A6CFF)](https://pywebview.flowrl.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-1D1D1F)](https://github.com/)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

Handwriting Studio **mimics your real personal handwriting** to turn AI-generated or hand-authored Markdown + LaTeX solutions into natural, print-ready A4 handwritten PDFs on ruled, plain, or dot-grid paper.

---

## See It in Action (Markdown / LaTeX -> Your Handwriting)

![Handwriting Studio Showcase — Left: Markdown & LaTeX Source, Center: Mimicked Personal Handwriting A4 Output](docs/screenshots/hero-showcase.png)

*Left: Raw Markdown + LaTeX equations. Center: Rendered A4 PDF mimicking the user's real handwriting captured from `sampling_template.pdf`.*

---

## First-Time Setup: Capture Your Own Handwriting (Required)

> [!IMPORTANT]
> **Why you must fill `sampling_template.pdf` on first launch:**
> For privacy, release downloads exclude the author's personal handwriting and start with a fallback vector pen. To make Handwriting Studio write in **your own handwriting**, fill the 2-page starter template **`sampling_template.pdf`** once!

![First-Time Setup Wizard and Blank Starter Template](docs/screenshots/first-time-setup.png)

1. **Choose Language & Open Template**: On first launch, the **Setup Wizard** prompts you to pick your language (`English` / `繁體中文` / `简体中文`) first, then gives one-click access to **`sampling_template.pdf`** (also placed right in the root folder beside the app).
2. **Write in Dark Ink**: Write naturally inside the cyan boxes on an iPad (GoodNotes / Notability), tablet, or printed paper. Keep the **4 black corner squares** uncovered.
3. **Drag & Drop to Import**: Drop the filled 2-page PDF (or page images) straight into the Setup Wizard (or the **Glyphs** modal). Your personal glyph bank and ink profile are sliced and saved automatically.

---

## Highlights & Architecture

- **Hybrid Handwriting Synthesis Engine (`engine/`)**: Combines real handwriting PNG slices (`glyph_bank/`) with ink-profile calibration, morphological stroke matching, and procedural Bezier vector handwriting (`mode='vector'` works out of the box with zero personal slices).
- **Zero-Framework Apple Atelier UI (`ui.html` + `app_glass.py`)**: Single-file native frameless 3-column workbench powered by `pywebview` (Edge WebView2 on Windows, Cocoa WKWebView on macOS) with live A4 preview, adjustable glass translucency, and runtime trilingual switching (`EN` / Simplified / Traditional Chinese).
- **Rich Markdown & LaTeX Typesetting**: Supports `$...$`, `$$...$$`, `\(...\)`, `\[...\]`, `bmatrix`, `align*`, Markdown tables, question headers (`Q1`–`Qn`), and `[Blank N lines]` diagram space reservations.
- **Zero-Config Glyph Patch Center**: Automatically flags missing characters/symbols, generates custom A4 300-DPI cyan/pink sampling sheets, and aligns, de-guides, and imports filled iPad/paper scans via corner fiducial markers.
- **MCP Server for AI Agents (`mcp_server.py`)**: stdio tools to render notes, preflight glyph coverage, and inspect pages without the GUI. See [docs/mcp.md](docs/mcp.md).
- **Privacy-First Packaging**: Bundled releases exclude all personal handwriting data (`glyph_bank/`, `glyph_metrics.json`, `ink_profile.json`, `references/`, `config/`, `output/`) and store runtime user data cleanly in `user_data/` (Windows portable) or `~/Library/Application Support/HandwritingStudio/` (macOS).

---

## Quick Start for Users

1. **Download**: Open the [GitHub Releases](../../releases) page and download the archive for your system:
   - **Windows**: `HandwritingStudio_V2.4_Win64_Portable.zip`
   - **macOS (Apple Silicon / Intel)**: `HandwritingStudio_V2.4_macOS_arm64.zip` or `.dmg`
2. **Extract & Launch**:
   - **Windows**: Extract the entire ZIP folder (do not drag only the `.exe` out) and double-click `HandwritingStudio.exe`.
   - **macOS**: Open the archive/DMG and drag `Handwriting Studio.app` into `/Applications`.
3. **Complete the 3-Step Handwriting Setup**:
   - Select your preferred UI language in the welcome card, open `sampling_template.pdf` (located in the extracted root folder or inside the wizard), fill it once in dark ink, and drop it back into the wizard.
   - *(Optional)* You can click **Try Default Vector Ink First** to test the layout immediately and import your handwriting later via the top banner or **Glyphs**.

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

```
# Linux (.deb + smoke test), Ubuntu 24.04+
bash scripts/linux_setup.sh
bash scripts/build_deb.sh
```

Push a version tag (e.g., `v2.3.1`) or run **Build Dual-Platform Releases** in GitHub Actions (`.github/workflows/release.yml`) to build both Windows and macOS releases automatically in the cloud.

---

## Directory Structure

```text
handwriting-studio/
├── app_glass.py                # Cross-platform pywebview entry point (Win, macOS & Linux)
├── ui.html                     # Zero-framework 3-column Apple Atelier UI
├── mcp_server.py               # MCP (stdio) server for AI agents
├── mcp.sh                      # MCP launcher (Linux source checkout)
├── scripts/                    # Linux setup, packaging, and CI helpers
├── README-LINUX.md             # Linux install and troubleshooting guide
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
