# MCP Server

`handwriting-studio-mcp` exposes the handwriting engine to AI agents over the
Model Context Protocol (stdio). It is headless: no GTK, no window, no network.

```
Agent (OpenCode / Claude)  ──stdio──▶  handwriting-studio-mcp
                                          │
                                          ├─ engine/ (Markdown, LaTeX, glyphs)
                                          └─ ~/.local/share/HandwritingStudio/output
```

## Install

The MCP server is included in both Linux installers:

```bash
bash install.sh                      # user-local
sudo apt install ./dist/handwriting-studio_*.deb
```

Launchers:

```bash
handwriting-studio       # GUI
handwriting-studio-mcp   # MCP server (stdio)
```

From a source checkout, use `./mcp.sh` after `bash scripts/linux_setup.sh`.

## Tools

| Tool | Purpose |
|---|---|
| `get_status` | Version, data paths, glyph coverage, output count |
| `analyze` | Preflight tokens, missing glyphs, coverage mode |
| `render` | Markdown/LaTeX → handwritten A4 PDF; returns the path |
| `get_page_image` | One PDF page → PNG image content (48–200 DPI) |
| `list_outputs` | Recent PDFs in the output directory |
| `list_glyphs` | Tokens in the personal glyph bank + variant counts |
| `generate_patch_sheet` | A4 patch sheet for missing tokens |
| `import_glyph_sheet` | Import a filled sheet into the glyph bank |

### `render` parameters

| Name | Default | Notes |
|---|---|---|
| `text` | — | Markdown + LaTeX (`$...$`, `$$...$$`, `bmatrix`, `align*`, tables, `[Blank N lines]`) |
| `paper_style` | `ruled` | `ruled`, `plain`, `dotgrid` |
| `font_scale_pct` | `100` | clamped 75–130 |
| `line_spacing_pct` | `100` | clamped 85–125 |
| `typos` | `0` | 0–5 intentional imperfections |
| `clean_ai` | `true` | strip LLM intro/outro fluff |
| `seed` | `20261204` | deterministic reroll |

`render` writes to the user data output directory and returns
`{ok, pdf_path, page_count, lines_rendered, hit_rate_pct, missing_tokens, ...}`.
On failure it returns `{ok: false, error: "..."}` instead of throwing.

`get_page_image` only accepts paths inside the output directory. This prevents
an agent from reading arbitrary files through the tool.

## Glyph workflow

The agent can drive the full "learn my handwriting" loop:

1. `analyze(text)` → `missing_tokens`.
2. `generate_patch_sheet(tokens=[...])` → prints an A4 sheet with the requested
   characters (3 variants each by default). Preview it with `get_page_image`.
3. The user prints/opens the sheet, fills the boxes with handwriting, and saves a
   PDF or image.
4. `import_glyph_sheet(pdf_path)` → slices the glyphs into the bank and updates
   `glyph_metrics.json` / `ink_profile.json`. The layout is auto-detected:
   - `<sheet>.json` next to the file,
   - `patches/custom_patch_layout.json` (written by `generate_patch_sheet`),
   - `sampling` / `patch` in the filename,
   - otherwise pass `layout_json_path` or `kind=sampling|patch|custom`.
5. `list_glyphs()` → confirm tokens and variants.

Imports merge variants by default; pass `replace_existing=true` to replace them.
A successful import also marks onboarding as dismissed for the GUI.

## Client configuration

### OpenCode

`opencode.json`:

```json
{
  "mcp": {
    "handwriting-studio": {
      "type": "local",
      "command": ["handwriting-studio-mcp"],
      "enabled": true
    }
  }
}
```

### Claude Desktop / Claude Code

```json
{
  "mcpServers": {
    "handwriting-studio": {
      "command": "handwriting-studio-mcp"
    }
  }
}
```

If the launcher is not in `PATH`, use the absolute path, e.g.
`/home/you/.local/bin/handwriting-studio-mcp`.

## Example agent flow

1. `get_status` → is a personal glyph bank installed?
2. `analyze` → check missing tokens / coverage mode.
3. `render` → create the PDF.
4. `get_page_image` page 1..N → visually inspect the result.
5. `list_outputs` → find prior PDFs.

## Data and privacy

- Reads and writes the same user data as the GUI:
  `$XDG_DATA_HOME/HandwritingStudio` (installed) or the repository root (dev).
- No network requests, no API keys, no telemetry.
- The MCP transport is stdio, so only the parent agent process can talk to it.
- Override the data directory with `HS_DATA_DIR` (useful for tests/containers).

## Testing

```bash
.venv/bin/python -m unittest discover -s tests -p "test_mcp*.py" -v
```

The suite covers each tool implementation plus a real stdio handshake that
lists tools, renders a note, and requests a page image.

## Not in v1

- Glyph sheet import (`import_filled_patch`) — planned.
- Batch rendering of multiple notes.
- Network/HTTP transport (stdio only).
- Built-in LLM calls; the agent supplies the text.
