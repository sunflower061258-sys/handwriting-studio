"""Unit & GUI screenshot tests for Phase 2 custom patch service and Apple Liquid Glass UI."""

from __future__ import annotations
import json
import os
import shutil
import sys
import tempfile
import unittest

import pymupdf

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from engine import generate_custom_patch_template, import_filled_patch, list_glyph_bank_summary

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from gui.glyph_dialog import GlyphPatchDialog
    from gui.main_window import MainWindow
    from gui.theme import build_liquid_glass_qss, pick_ui_font
except ImportError as exc:  # legacy Qt GUI is an optional extra
    raise unittest.SkipTest(f"legacy PySide6 GUI tests unavailable: {exc}") from exc


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        app.setFont(pick_ui_font(10))
        app.setStyleSheet(build_liquid_glass_qss())
    return app


def _draw_synthetic_ink_on_pdf(src_pdf: str, layout_json: str, out_pdf: str) -> None:
    """Stamp dark organic black strokes inside every box of a generated custom patch PDF."""
    with open(layout_json, 'r', encoding='utf-8') as f:
        layout = json.load(f)

    doc = pymupdf.open(src_pdf)
    for page_idx, page_spec in enumerate(layout['pages']):
        page = doc[page_idx]
        shape = page.new_shape()
        for box in page_spec['boxes']:
            x0, y0, x1, y1 = box['rect_pt']
            cx = 0.5 * (x0 + x1)
            bl = float(box['baseline_y_pt'])
            xh = float(box['x_height_y_pt'])
            shape.draw_line(pymupdf.Point(cx - 4.0, xh + 2.0), pymupdf.Point(cx + 3.0, bl - 1.5))
            shape.finish(color=(0.02, 0.02, 0.02), width=2.2)
            shape.draw_line(pymupdf.Point(cx + 3.5, xh + 2.0), pymupdf.Point(cx - 2.5, bl - 1.0))
            shape.finish(color=(0.02, 0.02, 0.02), width=2.0)
        shape.commit()
    doc.save(out_pdf)
    doc.close()


class TestPhase2PatchServiceAndGui(unittest.TestCase):
    def test_custom_patch_generate_and_import_append_vs_replace(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bank_dir = os.path.join(tmpdir, 'glyph_bank')
            metrics_path = os.path.join(tmpdir, 'glyph_metrics.json')
            profile_path = os.path.join(tmpdir, 'ink_profile.json')

            # Copy minimal existing glyph_bank subset into temp dir to test isolation + replace
            src_bank = os.path.join(PROJECT_ROOT, 'glyph_bank')
            src_metrics = os.path.join(PROJECT_ROOT, 'glyph_metrics.json')
            if os.path.exists(src_metrics):
                shutil.copytree(src_bank, bank_dir)
                shutil.copy2(src_metrics, metrics_path)

            patch_pdf = os.path.join(tmpdir, 'custom.pdf')
            patch_layout = os.path.join(tmpdir, 'custom_layout.json')
            bundle = generate_custom_patch_template(
                tokens=['(', ')', '∫', 'the'],
                out_pdf=patch_pdf,
                out_layout_json=patch_layout,
                variants_per_token=3,
            )
            self.assertEqual(bundle.tokens, ['(', ')', '∫', 'the'])
            # 3 single-char * 3 + 1 word * 2 = 11 slots
            self.assertEqual(bundle.total_slots, 11)
            self.assertTrue(os.path.exists(patch_pdf))
            self.assertTrue(os.path.exists(patch_layout))

            filled_pdf = os.path.join(tmpdir, 'filled.pdf')
            _draw_synthetic_ink_on_pdf(patch_pdf, patch_layout, filled_pdf)

            # Append mode
            res1 = import_filled_patch(
                [filled_pdf],
                layout_json_path=patch_layout,
                glyph_bank_dir=bank_dir,
                metrics_path=metrics_path,
                profile_path=profile_path,
                replace_existing=False,
            )
            self.assertEqual(res1.aligned_pages, 1)
            self.assertEqual(res1.variants_added, 11)
            self.assertIn('∫', res1.tokens_updated)
            self.assertEqual(res1.replaced_tokens, [])

            # Re-import 'the' & '(' with replace_existing=True -> resets those tokens cleanly
            res2 = import_filled_patch(
                [filled_pdf],
                layout_json_path=patch_layout,
                glyph_bank_dir=bank_dir,
                metrics_path=metrics_path,
                profile_path=profile_path,
                replace_existing=True,
            )
            self.assertEqual(set(res2.replaced_tokens), {'(', ')', '∫', 'the'})
            summaries = {s['token']: s['variant_count'] for s in list_glyph_bank_summary(metrics_path, tmpdir)}
            self.assertEqual(summaries['('], 3)
            self.assertEqual(summaries['the'], 2)
            # Untouched user tokens remain intact if copied
            if os.path.exists(src_metrics):
                self.assertIn('a', summaries)

    def test_gui_render_and_visual_screenshots(self):
        app = _ensure_qapp()
        gui_prev_dir = os.path.join(PROJECT_ROOT, 'output', 'gui_preview')
        os.makedirs(gui_prev_dir, exist_ok=True)

        # Also export Page 1 of a custom patch sheet so visual verifier can check it
        custom_pdf = os.path.join(gui_prev_dir, 'custom_patch_sample.pdf')
        custom_json = os.path.join(gui_prev_dir, 'custom_patch_sample.json')
        generate_custom_patch_template(['(', ')', '∫', 'δ', 'N', 'the'], custom_pdf, custom_json)
        pdoc = pymupdf.open(custom_pdf)
        pdoc[0].get_pixmap(matrix=pymupdf.Matrix(150 / 72.0, 150 / 72.0), alpha=False).save(
            os.path.join(gui_prev_dir, 'custom_patch_page1.png')
        )
        pdoc.close()

        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = os.path.join(tmpdir, 'app_state.json')
            win = MainWindow(PROJECT_ROOT, state_path=state_file)
            demo_path = os.path.join(PROJECT_ROOT, 'samples', 'ai_homework_demo.md')
            with open(demo_path, 'r', encoding='utf-8') as f:
                win.answer_edit.setPlainText(f.read())

            win.show()
            app.processEvents()
            stats = win.render_now_sync()
            app.processEvents()

            self.assertGreaterEqual(stats.page_count, 2)
            self.assertGreater(stats.hit_rate, 0.90)
            self.assertEqual(win.preview_canvas.page_count(), stats.page_count)
            self.assertEqual(win.glyph_btn.badge_count(), len(stats.missing_tokens))

            # Capture high-DPI GUI screenshot
            main_shot = os.path.join(gui_prev_dir, 'main_window.png')
            win.grab().save(main_shot)
            self.assertTrue(os.path.exists(main_shot))

            # Instantiate GlyphPatchDialog and capture screenshot
            dlg = GlyphPatchDialog(
                project_root=PROJECT_ROOT,
                missing_tokens=stats.missing_tokens,
                parent=win,
            )
            dlg.show()
            app.processEvents()
            dlg_shot = os.path.join(gui_prev_dir, 'glyph_dialog.png')
            dlg.grab().save(dlg_shot)
            self.assertTrue(os.path.exists(dlg_shot))

            dlg.close()
            win.close()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
