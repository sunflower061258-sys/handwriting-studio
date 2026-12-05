"""Unit tests for 2-page starter template import and first-time onboarding API."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

import pymupdf

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app_glass import GlassApi
from engine import import_filled_patch, list_glyph_bank_summary


def _draw_synthetic_ink_on_sampling_template(
    src_pdf: str,
    layout_json: str,
    out_pdf: str,
) -> None:
    """Stamp dark organic strokes inside every box on both pages of sampling_template.pdf."""
    with open(layout_json, 'r', encoding='utf-8') as f:
        layout = json.load(f)

    doc = pymupdf.open(src_pdf)
    pages_spec = layout['sampling_template']['pages']
    for page_idx, page_spec in enumerate(pages_spec):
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


class TestStarterTemplateAndOnboarding(unittest.TestCase):
    def test_import_2page_sampling_template(self):
        src_pdf = os.path.join(PROJECT_ROOT, 'sampling_template.pdf')
        layout_json = os.path.join(PROJECT_ROOT, 'template_layout.json')
        self.assertTrue(os.path.exists(src_pdf))
        self.assertTrue(os.path.exists(layout_json))

        with tempfile.TemporaryDirectory() as tmpdir:
            filled_pdf = os.path.join(tmpdir, 'filled_sampling.pdf')
            _draw_synthetic_ink_on_sampling_template(src_pdf, layout_json, filled_pdf)

            bank_dir = os.path.join(tmpdir, 'glyph_bank')
            metrics_path = os.path.join(tmpdir, 'glyph_metrics.json')
            profile_path = os.path.join(tmpdir, 'ink_profile.json')

            res = import_filled_patch(
                [filled_pdf],
                layout_json_path=layout_json,
                glyph_bank_dir=bank_dir,
                metrics_path=metrics_path,
                profile_path=profile_path,
                replace_existing=True,
                template_kind='sampling',
            )
            self.assertEqual(res.pages_processed, 2)
            self.assertEqual(res.aligned_pages, 2)
            self.assertGreater(res.variants_added, 100)
            self.assertTrue(os.path.exists(metrics_path))
            self.assertTrue(os.path.exists(profile_path))

            summary = list_glyph_bank_summary(metrics_path=metrics_path, base_dir=tmpdir)
            self.assertGreater(len(summary), 50)

    def test_glass_api_first_run_onboarding_and_starter_import(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            api = GlassApi(project_root=tmpdir)

            init1 = api.get_initial_state()
            self.assertFalse(init1['has_personal_glyphs'])
            self.assertEqual(init1['personal_glyph_count'], 0)
            self.assertTrue(init1['should_show_onboarding'])
            self.assertTrue(init1['starter_template_exists'])
            self.assertTrue(os.path.exists(os.path.join(tmpdir, 'templates', 'sampling_template.pdf')))
            self.assertTrue(os.path.exists(os.path.join(tmpdir, 'templates', 'template_layout.json')))

            dismiss_res = api.dismiss_onboarding(True)
            self.assertTrue(dismiss_res['ok'])
            self.assertTrue(dismiss_res['onboarding_dismissed'])

            init2 = api.get_initial_state()
            self.assertFalse(init2['should_show_onboarding'])
            self.assertFalse(init2['has_personal_glyphs'])

            filled_pdf = os.path.join(tmpdir, 'filled_starter.pdf')
            _draw_synthetic_ink_on_sampling_template(
                api.starter_pdf_path,
                api.starter_layout_path,
                filled_pdf,
            )

            import_res = api._run_starter_import([filled_pdf], replace_existing=True)
            self.assertTrue(import_res['ok'], import_res)
            self.assertEqual(import_res['aligned_pages'], 2)
            self.assertGreater(import_res['variants_added'], 100)
            self.assertTrue(import_res['has_personal_glyphs'])
            self.assertGreater(import_res['personal_glyph_count'], 50)

            init3 = api.get_initial_state()
            self.assertTrue(init3['has_personal_glyphs'])
            self.assertFalse(init3['should_show_onboarding'])


if __name__ == '__main__':
    unittest.main()
