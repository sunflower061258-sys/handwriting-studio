"""Tests for the headless MCP tool implementations."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import pymupdf  # noqa: E402

try:
    import mcp_server  # noqa: E402
except ImportError as exc:  # optional MCP server dependency
    raise unittest.SkipTest(f"optional mcp package unavailable: {exc}") from exc


def _fill_patch_sheet(pdf_path: str, layout_path: str, out_path: str) -> None:
    """Draw a simple ink stroke in every box to simulate a filled sheet."""
    with open(layout_path, "r", encoding="utf-8") as fh:
        layout = json.load(fh)
    doc = pymupdf.open(pdf_path)
    try:
        for page_spec in layout["pages"]:
            page = doc[int(page_spec["page"]) - 1]
            for box in page_spec["boxes"]:
                x0, _y0, _x1, _y1 = box["rect_pt"]
                base = box["baseline_y_pt"]
                xh = box["x_height_y_pt"]
                points = [
                    (x0 + 8, base),
                    (x0 + 22, base - xh * 0.75),
                    (x0 + 36, base),
                    (x0 + 50, base - xh * 0.55),
                    (x0 + 66, base),
                    (x0 + 80, base - xh * 0.30),
                ]
                page.draw_polyline(points, color=(0, 0, 0), width=2.4)
        doc.save(out_path)
    finally:
        doc.close()


class TestMcpTools(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="hs-mcp-test-")
        self._old = os.environ.get("HS_DATA_DIR")
        os.environ["HS_DATA_DIR"] = self.tmp

    def tearDown(self) -> None:
        if self._old is None:
            os.environ.pop("HS_DATA_DIR", None)
        else:
            os.environ["HS_DATA_DIR"] = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_status_uses_data_dir(self) -> None:
        status = mcp_server.get_status_impl()
        self.assertTrue(status["ok"])
        self.assertEqual(status["user_data_root"], os.path.abspath(self.tmp))
        self.assertFalse(status["has_personal_glyphs"])
        self.assertEqual(status["paper_styles"], ["ruled", "plain", "dotgrid"])

    def test_analyze_reports_vector_mode(self) -> None:
        result = mcp_server.analyze_impl("Hello $x^2$\n\n# Q1\nTest")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["coverage_mode"], "vector_fallback")
        self.assertGreaterEqual(result["blocks_parsed"], 1)

    def test_render_list_and_image(self) -> None:
        result = mcp_server.render_impl("Hello MCP\n\n# Q1\nTest $x^2$")
        self.assertTrue(result["ok"], result)
        self.assertGreaterEqual(result["page_count"], 1)
        self.assertTrue(os.path.isfile(result["pdf_path"]))
        self.assertTrue(result["pdf_path"].startswith(os.path.join(self.tmp, "output")))

        listing = mcp_server.list_outputs_impl()
        self.assertTrue(listing["ok"])
        self.assertIn(
            os.path.basename(result["pdf_path"]),
            {item["name"] for item in listing["outputs"]},
        )

        image = mcp_server.get_page_image_impl(result["pdf_path"], page=1, dpi=72)
        self.assertTrue(os.path.isfile(image["path"]))
        with open(image["path"], "rb") as fh:
            self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")

    def test_list_glyphs_empty(self) -> None:
        result = mcp_server.list_glyphs_impl()
        self.assertTrue(result["ok"])
        self.assertFalse(result["has_personal_glyphs"])
        self.assertEqual(result["count"], 0)

    def test_generate_patch_sheet_and_preview(self) -> None:
        bundle = mcp_server.generate_patch_sheet_impl(["alpha", "beta"])
        self.assertTrue(bundle["ok"], bundle)
        self.assertTrue(os.path.isfile(bundle["pdf_path"]))
        self.assertTrue(os.path.isfile(bundle["layout_path"]))
        self.assertGreater(bundle["total_slots"], 0)
        self.assertTrue(
            os.path.isfile(os.path.join(self.tmp, "patches", "custom_patch_layout.json"))
        )

        image = mcp_server.get_page_image_impl(bundle["pdf_path"], page=1, dpi=72)
        self.assertTrue(os.path.isfile(image["path"]))

    def test_import_glyph_sheet_roundtrip(self) -> None:
        bundle = mcp_server.generate_patch_sheet_impl(["α", "β"])
        filled = os.path.join(self.tmp, "filled.pdf")
        _fill_patch_sheet(bundle["pdf_path"], bundle["layout_path"], filled)

        result = mcp_server.import_glyph_sheet_impl(filled)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["sheet_kind"], "custom")
        self.assertGreaterEqual(result["variants_added"], 4)
        self.assertEqual(result["glyph_token_count"], 2)

        listing = mcp_server.list_glyphs_impl()
        self.assertTrue(listing["has_personal_glyphs"])
        self.assertEqual({item["token"] for item in listing["tokens"]}, {"α", "β"})
        with open(os.path.join(self.tmp, "config", "app_state.json"), encoding="utf-8") as fh:
            state = json.load(fh)
        self.assertTrue(state["onboarding_dismissed"])

    def test_import_missing_sheet(self) -> None:
        result = mcp_server.import_glyph_sheet_impl("/tmp/does-not-exist.pdf")
        self.assertFalse(result["ok"])
        self.assertIn("not found", result["error"])

    def test_empty_text_is_rejected(self) -> None:
        self.assertFalse(mcp_server.render_impl("   ")["ok"])
        self.assertFalse(mcp_server.analyze_impl("")["ok"])

    def test_image_outside_allowed_dirs_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            mcp_server.get_page_image_impl("/etc/hosts", page=1)


if __name__ == "__main__":
    unittest.main()
