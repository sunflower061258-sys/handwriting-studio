#!/usr/bin/env python3
"""Handwriting Studio MCP server (stdio).

Renders Markdown/LaTeX notes into handwritten A4 PDFs using the same engine and
user data as the desktop app. Headless: does not import GTK or pywebview.

Run:  python mcp_server.py
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import sys
import threading
import time
from typing import Any, Dict, List, Optional

import pymupdf
from mcp.server.mcpserver import Image, MCPServer

from engine import (
    RenderOptions,
    analyze_markdown,
    generate_custom_patch_template,
    import_filled_patch,
    list_glyph_bank_summary,
    render_markdown_to_pdf,
)
from runtime_paths import get_user_data_root

APP_NAME = "Handwriting Studio"
VERSION = "2.4.1-linux.4"
DEFAULT_SEED = 20261204
PAPER_STYLES = ("ruled", "plain", "dotgrid")
SHEET_KINDS = ("auto", "sampling", "patch", "custom")
SHEET_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".webp")

_RENDER_LOCK = threading.Lock()

log = logging.getLogger("handwriting-studio-mcp")
# stdout is the MCP transport: log to stderr only.
logging.basicConfig(
    level=os.environ.get("HS_MCP_LOG_LEVEL", "WARNING").upper(),
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

mcp = MCPServer(
    "handwriting-studio",
    version=VERSION,
    instructions=(
        "Render Markdown/LaTeX notes as handwritten A4 PDFs. Call get_status to "
        "check glyph coverage, analyze to preflight text, render to create a PDF, "
        "get_page_image to inspect a page, and list_outputs to find previous files. "
        "Glyph tools: list_glyphs, generate_patch_sheet, import_glyph_sheet."
    ),
)


# --------------------------------------------------------------------------- paths
def _data_root() -> str:
    """User data root; HS_DATA_DIR overrides for tests/containers."""
    override = os.environ.get("HS_DATA_DIR", "").strip()
    if override:
        root = os.path.abspath(os.path.expanduser(override))
    else:
        root = os.path.abspath(get_user_data_root())
    os.makedirs(root, exist_ok=True)
    return root


def _paths() -> Dict[str, str]:
    root = _data_root()
    output = os.path.join(root, "output")
    paths = {
        "root": root,
        "glyph_bank": os.path.join(root, "glyph_bank"),
        "metrics": os.path.join(root, "glyph_metrics.json"),
        "profile": os.path.join(root, "ink_profile.json"),
        "output": output,
        "previews": os.path.join(output, "previews"),
        "patches": os.path.join(root, "patches"),
        "templates": os.path.join(root, "templates"),
        "config": os.path.join(root, "config"),
    }
    for key in ("glyph_bank", "output", "previews", "patches", "templates", "config"):
        os.makedirs(paths[key], exist_ok=True)
    return paths


def _slug(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line and not line.startswith(("$$", "\\[", "---", "|")):
            break
    else:
        line = "note"
    slug = re.sub(r"[^A-Za-z0-9]+", "-", line).strip("-").lower()[:40]
    return slug or "note"


def _unique_output_path(output_dir: str, text: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}-{_slug(text)}"
    candidate = os.path.join(output_dir, f"{base}.pdf")
    index = 2
    while os.path.exists(candidate):
        candidate = os.path.join(output_dir, f"{base}-{index}.pdf")
        index += 1
    return candidate


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _render_options(
    paper_style: str,
    font_scale_pct: float,
    line_spacing_pct: float,
    typos: int,
    clean_ai: bool,
    seed: Optional[int],
) -> RenderOptions:
    style = (paper_style or "ruled").strip().lower()
    if style not in PAPER_STYLES:
        raise ValueError(f"paper_style must be one of {PAPER_STYLES}, got {paper_style!r}")
    return RenderOptions(
        paper_style=style,
        mode="auto",
        font_scale=round(_clamp(float(font_scale_pct), 75.0, 130.0) / 100.0, 2),
        line_spacing_scale=round(_clamp(float(line_spacing_pct), 85.0, 125.0) / 100.0, 2),
        typo_count=max(0, min(5, int(typos))),
        clean_ai=bool(clean_ai),
        seed=int(seed) if seed is not None else DEFAULT_SEED,
        glyph_bank_dir=_paths()["glyph_bank"],
        fallback_mode="auto",
    )


def _missing(missing: Any) -> List[List[Any]]:
    return [[str(tok), int(count)] for tok, count in (missing or [])]


def _bundled_layout() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "template_layout.json")


def _starter_layout(paths: Dict[str, str]) -> str:
    candidate = os.path.join(paths["templates"], "template_layout.json")
    return candidate if os.path.exists(candidate) else _bundled_layout()


def _resolve_sheet_layout(
    sheet_path: str,
    layout_json_path: Optional[str],
    kind: str,
    paths: Dict[str, str],
) -> tuple[str, str]:
    """Return (layout_json, template_kind) for a filled sheet."""
    resolved_kind = (kind or "auto").strip().lower()
    if resolved_kind not in SHEET_KINDS:
        raise ValueError(f"kind must be one of {SHEET_KINDS}, got {kind!r}")

    if layout_json_path:
        layout = os.path.abspath(os.path.expanduser(str(layout_json_path)))
        if not os.path.isfile(layout):
            raise ValueError(f"layout_json_path not found: {layout}")
        return layout, resolved_kind

    same_stem = os.path.splitext(sheet_path)[0] + ".json"
    patches_layout = os.path.join(paths["patches"], "custom_patch_layout.json")

    if resolved_kind == "sampling":
        return _starter_layout(paths), "sampling"
    if resolved_kind == "patch":
        return _bundled_layout(), "patch"
    if resolved_kind == "custom":
        if os.path.isfile(same_stem):
            return same_stem, "custom"
        if os.path.isfile(patches_layout):
            return patches_layout, "custom"
        raise ValueError("No custom layout found; pass layout_json_path.")

    # auto
    if os.path.isfile(same_stem):
        return same_stem, "custom"
    name = os.path.basename(sheet_path).lower()
    if "sampling" in name:
        return _starter_layout(paths), "sampling"
    if "patch" in name and os.path.isfile(patches_layout):
        return patches_layout, "custom"
    if "patch" in name:
        return _bundled_layout(), "patch"
    if os.path.isfile(patches_layout):
        return patches_layout, "custom"
    raise ValueError(
        "Cannot infer the sheet layout. Pass layout_json_path, or kind=sampling|patch|custom."
    )


def _dismiss_onboarding(paths: Dict[str, str]) -> None:
    state_path = os.path.join(paths["config"], "app_state.json")
    data: Dict[str, Any] = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}
    data["onboarding_dismissed"] = True
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, state_path)


# --------------------------------------------------------------------------- tools
def get_status_impl() -> Dict[str, Any]:
    paths = _paths()
    has_personal = os.path.exists(paths["metrics"])
    tokens: List[dict] = []
    if has_personal:
        try:
            tokens = list_glyph_bank_summary(metrics_path=paths["metrics"], base_dir=paths["root"])
        except Exception as exc:
            log.warning("glyph summary failed: %r", exc)
    variants = sum(int(item.get("variant_count", 0)) for item in tokens)
    outputs = [f for f in os.listdir(paths["output"]) if f.lower().endswith(".pdf")]
    return {
        "ok": True,
        "app": APP_NAME,
        "version": VERSION,
        "platform": platform.platform(),
        "user_data_root": paths["root"],
        "glyph_bank_dir": paths["glyph_bank"],
        "output_dir": paths["output"],
        "patches_dir": paths["patches"],
        "has_personal_glyphs": has_personal,
        "glyph_token_count": len(tokens),
        "glyph_variant_count": variants,
        "paper_styles": list(PAPER_STYLES),
        "default_seed": DEFAULT_SEED,
        "output_pdf_count": len(outputs),
    }


def analyze_impl(
    text: str,
    paper_style: str = "ruled",
    font_scale_pct: float = 100.0,
    line_spacing_pct: float = 100.0,
    typos: int = 0,
    clean_ai: bool = True,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    if not text or not text.strip():
        return {"ok": False, "error": "text is empty"}
    try:
        options = _render_options(
            paper_style, font_scale_pct, line_spacing_pct, typos, clean_ai, seed
        )
        paths = _paths()
        has_personal = os.path.exists(paths["metrics"])
        blocks, stats = analyze_markdown(text, options)
        return {
            "ok": True,
            "coverage_mode": "personal_glyphs" if has_personal else "vector_fallback",
            "has_personal_glyphs": has_personal,
            "blocks_parsed": int(stats.blocks_parsed),
            "block_count": len(blocks),
            "total_tokens": int(stats.total_tokens),
            "user_hit_tokens": int(stats.user_hit_tokens),
            "hit_rate_pct": round(float(stats.hit_rate) * 100.0, 1),
            "missing_tokens": _missing(stats.missing_tokens),
            "paper_style": options.paper_style,
            "seed": options.seed,
        }
    except Exception as exc:
        log.exception("analyze failed")
        return {"ok": False, "error": str(exc)}


def render_impl(
    text: str,
    paper_style: str = "ruled",
    font_scale_pct: float = 100.0,
    line_spacing_pct: float = 100.0,
    typos: int = 0,
    clean_ai: bool = True,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    if not text or not text.strip():
        return {"ok": False, "error": "text is empty"}
    paths = _paths()
    started = time.perf_counter()
    try:
        options = _render_options(
            paper_style, font_scale_pct, line_spacing_pct, typos, clean_ai, seed
        )
        out_pdf = _unique_output_path(paths["output"], text)
        with _RENDER_LOCK:
            stats = render_markdown_to_pdf(text, out_pdf=out_pdf, options=options)
        if stats.aborted:
            return {"ok": False, "error": "render aborted"}
        return {
            "ok": True,
            "pdf_path": out_pdf,
            "page_count": int(stats.page_count),
            "lines_rendered": int(stats.lines_rendered),
            "hit_rate_pct": round(float(stats.hit_rate) * 100.0, 1),
            "missing_tokens": _missing(stats.missing_tokens),
            "paper_style": options.paper_style,
            "seed": options.seed,
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
        }
    except Exception as exc:
        log.exception("render failed")
        return {"ok": False, "error": str(exc)}


def get_page_image_impl(pdf_path: str, page: int = 1, dpi: int = 110) -> Dict[str, Any]:
    paths = _paths()
    if not pdf_path or not str(pdf_path).strip():
        raise ValueError("pdf_path is required")
    target = os.path.realpath(os.path.expanduser(str(pdf_path)))
    allowed_roots = [os.path.realpath(paths["output"]), os.path.realpath(paths["patches"])]
    if not any(target == root or target.startswith(root + os.sep) for root in allowed_roots):
        raise ValueError(
            "pdf_path must be inside the Handwriting Studio output or patches directory"
        )
    if not os.path.exists(target):
        raise ValueError(f"PDF not found: {target}")
    if not target.lower().endswith(".pdf"):
        raise ValueError("pdf_path must point to a .pdf file")

    safe_dpi = int(_clamp(int(dpi), 48, 200))
    with pymupdf.open(target) as doc:
        count = len(doc)
        if count <= 0:
            raise ValueError("PDF has no pages")
        page_no = int(page)
        if page_no < 1 or page_no > count:
            raise ValueError(f"page must be between 1 and {count}")
        zoom = safe_dpi / 72.0
        pix = doc[page_no - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        stem = os.path.splitext(os.path.basename(target))[0]
        out_png = os.path.join(paths["previews"], f"{stem}-p{page_no}-{safe_dpi}dpi.png")
        pix.save(out_png)
    return {
        "path": out_png,
        "page": page_no,
        "page_count": count,
        "dpi": safe_dpi,
        "pdf_path": target,
    }


def list_outputs_impl(limit: int = 10) -> Dict[str, Any]:
    paths = _paths()
    count = max(1, min(50, int(limit)))
    entries = []
    for name in os.listdir(paths["output"]):
        if not name.lower().endswith(".pdf"):
            continue
        full = os.path.join(paths["output"], name)
        if not os.path.isfile(full):
            continue
        try:
            stat = os.stat(full)
            with pymupdf.open(full) as doc:
                pages = len(doc)
        except Exception:
            continue
        entries.append(
            {
                "name": name,
                "path": full,
                "size_bytes": int(stat.st_size),
                "modified": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(stat.st_mtime)),
                "page_count": pages,
            }
        )
    entries.sort(key=lambda item: item["modified"], reverse=True)
    return {"ok": True, "count": len(entries), "outputs": entries[:count]}


def list_glyphs_impl(limit: int = 100) -> Dict[str, Any]:
    paths = _paths()
    if not os.path.exists(paths["metrics"]):
        return {"ok": True, "has_personal_glyphs": False, "count": 0, "tokens": []}
    try:
        summary = list_glyph_bank_summary(metrics_path=paths["metrics"], base_dir=paths["root"])
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    count = max(1, min(500, int(limit)))
    tokens = [
        {
            "token": item["token"],
            "variant_count": int(item["variant_count"]),
            "sample_file": item.get("sample_file", ""),
        }
        for item in summary[:count]
    ]
    return {
        "ok": True,
        "has_personal_glyphs": True,
        "count": len(summary),
        "returned": len(tokens),
        "tokens": tokens,
    }


def generate_patch_sheet_impl(tokens: List[str], variants_per_token: int = 3) -> Dict[str, Any]:
    clean = [str(token).strip() for token in (tokens or []) if str(token).strip()]
    if not clean:
        return {"ok": False, "error": "tokens is empty"}
    if len(clean) > 200:
        return {"ok": False, "error": "too many tokens (max 200 per sheet)"}
    paths = _paths()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_pdf = os.path.join(paths["patches"], f"patch-{stamp}.pdf")
    out_layout = os.path.join(paths["patches"], f"patch-{stamp}.json")
    try:
        bundle = generate_custom_patch_template(
            tokens=clean,
            out_pdf=out_pdf,
            out_layout_json=out_layout,
            variants_per_token=max(1, min(5, int(variants_per_token))),
        )
        # Keep the GUI and auto-detection pointed at the latest custom sheet.
        shutil.copyfile(
            bundle.layout_json_path,
            os.path.join(paths["patches"], "custom_patch_layout.json"),
        )
        return {
            "ok": True,
            "pdf_path": bundle.pdf_path,
            "layout_path": bundle.layout_json_path,
            "token_count": len(bundle.tokens),
            "tokens": list(bundle.tokens),
            "total_slots": int(bundle.total_slots),
            "page_count": int(bundle.page_count),
            "next_step": (
                "Print or open the sheet, fill the boxes with handwriting, then call "
                "import_glyph_sheet with the filled PDF. get_page_image can preview the sheet."
            ),
        }
    except Exception as exc:
        log.exception("generate_patch_sheet failed")
        return {"ok": False, "error": str(exc)}


def import_glyph_sheet_impl(
    pdf_path: str,
    layout_json_path: Optional[str] = None,
    kind: str = "auto",
    replace_existing: bool = False,
) -> Dict[str, Any]:
    if not pdf_path or not str(pdf_path).strip():
        return {"ok": False, "error": "pdf_path is required"}
    source = os.path.abspath(os.path.expanduser(str(pdf_path)))
    if not os.path.isfile(source):
        return {"ok": False, "error": f"file not found: {source}"}
    if os.path.splitext(source)[1].lower() not in SHEET_EXTS:
        return {"ok": False, "error": f"unsupported sheet type (expected {SHEET_EXTS})"}

    paths = _paths()
    try:
        layout, sheet_kind = _resolve_sheet_layout(source, layout_json_path, kind, paths)
        result = import_filled_patch(
            [source],
            layout_json_path=layout,
            glyph_bank_dir=paths["glyph_bank"],
            metrics_path=paths["metrics"],
            profile_path=paths["profile"],
            replace_existing=bool(replace_existing),
            template_kind=sheet_kind,
        )
        if int(result.variants_added) > 0:
            _dismiss_onboarding(paths)
        tokens = list_glyph_bank_summary(metrics_path=paths["metrics"], base_dir=paths["root"])
        updated = list(result.tokens_updated)
        return {
            "ok": True,
            "sheet_kind": sheet_kind,
            "layout_path": layout,
            "pages_processed": int(result.pages_processed),
            "aligned_pages": int(result.aligned_pages),
            "variants_added": int(result.variants_added),
            "tokens_updated_count": len(updated),
            "tokens_updated": updated[:100],
            "replaced_tokens": list(result.replaced_tokens)[:100],
            "warnings": list(result.warnings),
            "glyph_token_count": len(tokens),
            "has_personal_glyphs": len(tokens) > 0,
        }
    except Exception as exc:
        log.exception("import_glyph_sheet failed")
        return {"ok": False, "error": str(exc)}


# --------------------------------------------------------------------------- MCP tools
@mcp.tool()
def get_status() -> dict:
    """Return app version, user data paths, glyph bank coverage, and output count."""
    return get_status_impl()


@mcp.tool()
def analyze(
    text: str,
    paper_style: str = "ruled",
    font_scale_pct: float = 100.0,
    line_spacing_pct: float = 100.0,
    typos: int = 0,
    clean_ai: bool = True,
    seed: int | None = None,
) -> dict:
    """Preflight Markdown/LaTeX without writing a PDF.

    Returns parsed block count, token coverage, missing glyphs, and the active
    paper style/seed. Use it before render to check if personal glyphs cover the
    text. paper_style: ruled | plain | dotgrid.
    """
    return analyze_impl(
        text, paper_style, font_scale_pct, line_spacing_pct, typos, clean_ai, seed
    )


@mcp.tool()
def render(
    text: str,
    paper_style: str = "ruled",
    font_scale_pct: float = 100.0,
    line_spacing_pct: float = 100.0,
    typos: int = 0,
    clean_ai: bool = True,
    seed: int | None = None,
) -> dict:
    """Render Markdown/LaTeX to a handwritten A4 PDF and return its path.

    Supports $...$, $$...$$, \\(...\\), \\[...\\], bmatrix, align*, Markdown
    tables, question headers (Q1..Qn), and [Blank N lines]. paper_style:
    ruled | plain | dotgrid. Output is written to the user data output dir.
    """
    return render_impl(
        text, paper_style, font_scale_pct, line_spacing_pct, typos, clean_ai, seed
    )


@mcp.tool()
def get_page_image(pdf_path: str, page: int = 1, dpi: int = 110) -> Image:
    """Render one page of a generated PDF as a PNG image for inspection.

    pdf_path must be inside the Handwriting Studio output or patches directory
    (as returned by render, generate_patch_sheet, or list_outputs). page is
    1-based; dpi is clamped to 48..200.
    """
    result = get_page_image_impl(pdf_path, page, dpi)
    return Image(path=result["path"], format="png")


@mcp.tool()
def list_outputs(limit: int = 10) -> dict:
    """List recently generated PDFs in the output directory (newest first)."""
    return list_outputs_impl(limit)


@mcp.tool()
def list_glyphs(limit: int = 100) -> dict:
    """List tokens in the personal glyph bank with variant counts.

    Use it after import_glyph_sheet to confirm what was learned, or to see which
    characters already have personal handwriting samples.
    """
    return list_glyphs_impl(limit)


@mcp.tool()
def generate_patch_sheet(tokens: list[str], variants_per_token: int = 3) -> dict:
    """Generate an A4 patch sheet for missing tokens.

    Returns a PDF plus its layout JSON. Print or open the PDF, fill the cyan
    boxes with the requested characters, then call import_glyph_sheet with the
    filled file. Use analyze to find missing tokens first.
    """
    return generate_patch_sheet_impl(tokens, variants_per_token)


@mcp.tool()
def import_glyph_sheet(
    pdf_path: str,
    layout_json_path: str | None = None,
    kind: str = "auto",
    replace_existing: bool = False,
) -> dict:
    """Import a filled sampling template or patch sheet into the glyph bank.

    kind: auto | sampling | patch | custom. For a generated custom patch, the
    layout JSON next to the PDF is detected automatically. Pass layout_json_path
    for other sheets. Existing variants are merged unless replace_existing=true.
    """
    return import_glyph_sheet_impl(pdf_path, layout_json_path, kind, replace_existing)


if __name__ == "__main__":
    log.info("starting %s MCP server v%s", APP_NAME, VERSION)
    mcp.run(transport="stdio")
