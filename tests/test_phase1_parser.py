"""Unit & E2E tests for Phase 1 Markdown + LaTeX handwriting parser & renderer."""

from __future__ import annotations
import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from engine import (
    Accent,
    BlankSpaceBlock,
    Boxed,
    CrossOut,
    Delim,
    DisplayMathBlock,
    Frac,
    Matrix,
    ProblemHeaderBlock,
    ProseBlock,
    RenderContext,
    RenderOptions,
    Row,
    Script,
    Space,
    Sqrt,
    SubHeaderBlock,
    Text,
    analyze_markdown,
    clean_ai_response,
    parse_inline_markdown_math,
    parse_latex,
    parse_latex_block,
    parse_markdown_document,
    render_markdown_to_pdf,
)
from engine.doc_renderer import wrap_equation_node, wrap_prose_nodes


def _collect_types(node) -> list[str]:
    names = [type(node).__name__]
    if isinstance(node, Row):
        for it in node.items:
            names.extend(_collect_types(it))
    elif isinstance(node, Frac):
        names.extend(_collect_types(node.num))
        names.extend(_collect_types(node.den))
    elif isinstance(node, Sqrt):
        names.extend(_collect_types(node.inner))
        if node.index is not None:
            names.extend(_collect_types(node.index))
    elif isinstance(node, (Accent, Boxed, CrossOut, Delim)):
        inner = node.inner if hasattr(node, 'inner') else node.base
        names.extend(_collect_types(inner))
    elif isinstance(node, Script):
        names.extend(_collect_types(node.base))
        if node.sub:
            names.extend(_collect_types(node.sub))
        if node.sup:
            names.extend(_collect_types(node.sup))
    elif isinstance(node, Matrix):
        for r in node.grid.rows:
            for c in r:
                names.extend(_collect_types(c))
    return names


def _flatten_text(node) -> str:
    if isinstance(node, Text):
        return node.text
    if isinstance(node, Space):
        return ' '
    if isinstance(node, Row):
        return ''.join(_flatten_text(it) for it in node.items)
    if isinstance(node, Script):
        s = _flatten_text(node.base)
        if node.sub:
            s += '_' + _flatten_text(node.sub)
        if node.sup:
            s += '^' + _flatten_text(node.sup)
        return s
    return ''


class TestLatexParser(unittest.TestCase):
    def test_frac_and_unary_minus_spacing_guardrail(self):
        node = parse_latex(r'-\frac{a}{b}')
        self.assertIsInstance(node, Row)
        self.assertGreaterEqual(len(node.items), 3)
        self.assertIsInstance(node.items[0], Text)
        self.assertEqual(node.items[0].text, '-')
        self.assertIsInstance(node.items[1], Space)
        self.assertAlmostEqual(node.items[1].em, 0.14, places=2)
        self.assertIsInstance(node.items[2], Frac)

        # Unbraced single-token fraction argument
        short = parse_latex(r'\frac12')
        self.assertIsInstance(short, Frac)

    def test_sqrt_and_nth_root(self):
        s2 = parse_latex(r'\sqrt{x+1}')
        self.assertIsInstance(s2, Sqrt)
        self.assertIsNone(s2.index)

        s3 = parse_latex(r'\sqrt[3]{27}')
        self.assertIsInstance(s3, Sqrt)
        self.assertIsNotNone(s3.index)
        self.assertEqual(_flatten_text(s3.index), '3')

    def test_all_six_accents(self):
        for cmd, kind in [
            (r'\dot{x}', 'dot'),
            (r'\ddot{\theta}', 'ddot'),
            (r'\bar{X}', 'bar'),
            (r'\hat{n}', 'hat'),
            (r'\vec{v}', 'vec'),
            (r'\tilde{u}', 'tilde'),
        ]:
            node = parse_latex(cmd)
            self.assertIsInstance(node, Accent)
            self.assertEqual(node.kind, kind)

    def test_boxed_cancel_and_left_right_delims(self):
        bx = parse_latex(r'\boxed{x = 5}')
        self.assertIsInstance(bx, Boxed)

        cn = parse_latex(r'\cancel{old}')
        self.assertIsInstance(cn, CrossOut)

        dl = parse_latex(r'\left(\frac{a}{b}\right)')
        self.assertIsInstance(dl, Delim)
        self.assertEqual((dl.left, dl.right), ('(', ')'))

        dl_half = parse_latex(r'\left. \frac{dy}{dx} \right|_{x=0}')
        self.assertIsInstance(dl_half, Script)
        self.assertIsInstance(dl_half.base, Delim)
        self.assertEqual((dl_half.base.left, dl_half.base.right), ('', '|'))

    def test_matrices_cases_and_align_block(self):
        bm = parse_latex(r'\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}')
        self.assertIsInstance(bm, Matrix)
        self.assertEqual((bm.delim.left, bm.delim.right), ('[', ']'))
        self.assertEqual(len(bm.grid.rows), 2)

        cs = parse_latex(r'f(x) = \begin{cases} x^2, & x \ge 0 \\ -x, & x < 0 \end{cases}')
        self.assertIn('Matrix', _collect_types(cs))

        lines = parse_latex_block(r'\begin{align*} a &= 1 + 2 \\ b &= \sqrt{3} \end{align*}')
        self.assertEqual(len(lines), 2)
        self.assertIn('=', _flatten_text(lines[0]))

    def test_scripts_greek_and_malformed_resilience(self):
        sc = parse_latex(r'X_1^{(2)} + \omega_n^2 \cos(\theta)')
        types = _collect_types(sc)
        self.assertIn('Script', types)
        flat = _flatten_text(sc)
        self.assertIn('ω', flat)
        self.assertIn('θ', flat)
        self.assertIn('cos', flat)

        # Unclosed braces / unknown commands must not raise
        malformed = parse_latex(r'\frac{1 + \unknowncmd{x')
        self.assertIsNotNone(malformed)


class TestMarkdownAndCleaner(unittest.TestCase):
    def test_clean_ai_response(self):
        raw = (
            "好的，下面为您详细解答这道题：\n\n"
            "# Q1: Vibration\n"
            "Assuming motion $x(t) = X \\cos(\\omega t)$.\n\n"
            "---\n"
            "希望这对你有帮助！如果还有其他问题欢迎随时问我。\n"
        )
        cleaned = clean_ai_response(raw)
        self.assertNotIn('好的，下面为您详细解答', cleaned)
        self.assertNotIn('希望这对你有帮助', cleaned)
        self.assertIn('# Q1: Vibration', cleaned)
        self.assertIn('$x(t)', cleaned)

        raw_en = (
            "Sure! Here is the step-by-step solution:\n"
            "Problem 2: Find $y$.\n"
            "Hope this helps! Let me know if you have any questions."
        )
        cleaned_en = clean_ai_response(raw_en)
        self.assertFalse(cleaned_en.startswith('Sure!'))
        self.assertFalse(cleaned_en.endswith('questions.'))
        self.assertIn('Problem 2', cleaned_en)

    def test_currency_vs_inline_math_and_markdown_stripping(self):
        nodes = parse_inline_markdown_math(
            r'The cost is **$50 and $100** while \(x = \frac{1}{2}\) and $y_1 = 3$.'
        )
        flat = ''.join(_flatten_text(n) for n in nodes)
        self.assertIn('$50 and $100', flat)
        self.assertNotIn('**', flat)
        types = [t for n in nodes for t in _collect_types(n)]
        self.assertIn('Frac', types)
        self.assertIn('Script', types)

    def test_document_blocks_headers_blank_space_table_code(self):
        md = (
            "## Q1: Eigenvalues\n"
            "**Step 1: Setup**\n"
            "Compute matrix:\n"
            "\\[ A = \\begin{bmatrix} 2 & -1 \\\\ -1 & 2 \\end{bmatrix} \\]\n"
            "[留白 5 行]\n"
            "| Mode | Frequency |\n"
            "| --- | --- |\n"
            "| 1 | $\\omega_1 = 1$ |\n"
            "```python\n"
            "x = 1\n"
            "```\n"
            "[blank 3 lines]\n"
        )
        blocks = parse_markdown_document(md, clean_ai=True)
        self.assertIsInstance(blocks[0], ProblemHeaderBlock)
        self.assertEqual(blocks[0].label, 'Q1')
        self.assertEqual(blocks[0].subtitle, 'Eigenvalues')
        self.assertIsInstance(blocks[1], SubHeaderBlock)
        self.assertTrue(any(isinstance(b, DisplayMathBlock) for b in blocks))
        blanks = [b for b in blocks if isinstance(b, BlankSpaceBlock)]
        self.assertEqual([b.lines for b in blanks], [5, 3])
        table_rows = [b for b in blocks if isinstance(b, ProseBlock) and b.table_cells is not None]
        self.assertEqual(len(table_rows), 2)
        self.assertTrue(any(isinstance(b, ProseBlock) for b in blocks))


class TestWrappingAndEndToEndRender(unittest.TestCase):
    def test_prose_and_equation_wrapping(self):
        ctx = RenderContext(mode='vector')
        long_prose = parse_inline_markdown_math(
            'Assuming small oscillations around the static equilibrium position '
            'with stiffness $k$ and mass $m$, we obtain the coupled system of '
            'differential equations describing harmonic motion across both modes.'
        )
        wrapped = wrap_prose_nodes(long_prose, max_width=400.0, size=10.6, ctx=ctx)
        self.assertGreaterEqual(len(wrapped), 2)
        for row in wrapped:
            self.assertLessEqual(row.measure(10.6, ctx=ctx)[0], 415.0)

        long_eq = parse_latex(
            r'm \ddot{x}_1 + 2 k x_1 - k x_2 + c \dot{x}_1 = F_0 \cos(\omega t) + F_1 \sin(2 \omega t) + F_2'
        )
        eq_lines = wrap_equation_node(long_eq, max_width=230.0, size=10.8, ctx=ctx)
        self.assertGreaterEqual(len(eq_lines), 2)

    def test_analyze_and_render_pdf_vector_and_scaled(self):
        sample = (
            "Sure! Here is the solution:\n\n"
            "# Q1: Free Vibration\n"
            "For harmonic motion $x(t) = X \\cos(\\omega t + \\phi)$:\n"
            "$$\n"
            "\\omega_1 = \\sqrt{\\frac{k}{m}}, \\qquad \\boxed{X_2 = 2 X_1}\n"
            "$$\n"
            "[留白 4 行]\n"
            "Hope this helps!\n"
        )
        opts = RenderOptions(
            paper_style='dotgrid',
            mode='vector',
            font_scale=0.92,
            line_spacing_scale=1.10,
            clean_ai=True,
        )
        blocks, pre_stats = analyze_markdown(sample, opts)
        self.assertGreaterEqual(len(blocks), 4)
        self.assertGreaterEqual(pre_stats.blocks_parsed, 4)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_pdf = os.path.join(tmpdir, 'out.pdf')
            prev_dir = os.path.join(tmpdir, 'preview')
            stats = render_markdown_to_pdf(sample, out_pdf, options=opts, preview_dir=prev_dir, preview_dpi=100)
            self.assertFalse(stats.aborted)
            self.assertGreaterEqual(stats.page_count, 1)
            self.assertTrue(os.path.exists(out_pdf))
            self.assertTrue(os.path.exists(os.path.join(prev_dir, 'page_1.png')))


if __name__ == '__main__':
    unittest.main()
