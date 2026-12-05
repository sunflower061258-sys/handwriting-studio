"""
Unified fine-pen vector ink renderer, personal-glyph-bank hybrid renderer,
hand-drawn Bezier math-layout AST, and A4 notebook PDF generator using PyMuPDF.
"""

from __future__ import annotations
from dataclasses import dataclass
import io
import math
import os
import random
import re
from typing import Dict, List, Optional, Sequence, Tuple

import pymupdf
from PIL import Image

from .glyph_bank import GlyphBank, GlyphSlice
from .glyphs import (
    GLYPHS,
    Point,
    perturb_control_points,
    sample_catmull_rom,
    sample_organic_bezier,
)

_MATH_ALPHA_TOKENS = frozenset({
    'ml', 'mgl', 'dt', 'kN', 'kg', 'eq', 'det',
    'cos', 'sin', 'tan', 'cot', 'sec', 'csc',
    'arcsin', 'arccos', 'arctan', 'sinh', 'cosh', 'tanh',
    'ln', 'log', 'exp', 'lim', 'max', 'min', 'sup', 'inf',
    'arg', 'deg', 'dim', 'ker', 'rank', 'tr', 'mod',
    'rad', 'mm', 'cm', 'Hz', 'Pa', 'kPa', 'MPa', 'GPa',
})


def _is_prose_alpha_run(tok: str) -> bool:
    return len(tok) >= 2 and tok.isascii() and tok.isalpha() and tok not in _MATH_ALPHA_TOKENS


INK_COLOR = (26 / 255.0, 28 / 255.0, 32 / 255.0)  # #1A1C20 deep charcoal
PAPER_COLOR = (1.0, 1.0, 1.0)
RULE_COLOR = (0.85, 0.85, 0.85)
DOT_GRID_COLOR = (0.82, 0.82, 0.82)

A4_W = 595.28
A4_H = 841.89
RULE_START_Y = 58.0
RULE_SPACING = 20.0
NUM_RULES = 37  # 58 + 36 * 20 = 778 pt

PROSE_X_STRETCH = 1.28
MATH_X_STRETCH = 1.14


@dataclass
class RenderContext:
    """Shared per-page rendering state for vector and hybrid glyph-bank modes."""
    page: Optional[pymupdf.Page] = None
    shape: Optional[pymupdf.Shape] = None
    mode: str = 'vector'
    bank: Optional[GlyphBank] = None
    ink_color: Tuple[float, float, float] = INK_COLOR
    stroke_width_ratio: float = 0.096
    pt_per_px_scale: float = 0.52


def calc_pen_width(size: float, bold_factor: float = 1.0) -> float:
    """Unified 0.4-0.5 mm fine gel-pen / Apple Pencil width for both prose and math."""
    return max(0.58, 0.98 * ((size / 10.6) ** 0.78)) * bold_factor


def _active_ink_color(ctx: Optional[RenderContext]) -> Tuple[float, float, float]:
    if ctx is not None and ctx.mode == 'hybrid':
        return ctx.ink_color
    return INK_COLOR


def _active_pen_width(
    size: float,
    bold_factor: float = 1.0,
    ctx: Optional[RenderContext] = None,
) -> float:
    if ctx is not None and ctx.mode == 'hybrid':
        base = max(0.56, (ctx.pt_per_px_scale * size) * ctx.stroke_width_ratio)
        return base * bold_factor
    return calc_pen_width(size, bold_factor)


def preprocess_homework_text(text: str) -> str:
    """Strip textbook formatting artifacts (list prefixes, derivation arrows, slash units)."""
    out = re.sub(r'^(?:[-•]|\d+\.)\s+(?=[A-Z])', '', text)
    out = re.sub(r'\s*⇒\s*', '     ', out)
    out = out.replace('rad/s', 'rad s^-1')
    out = out.replace('N/m', 'N m^-1')
    return out


def _line_baseline_offset(
    x: float,
    origin_x: float,
    slope: float,
    phase1: float,
    phase2: float,
) -> float:
    """Low-frequency smooth baseline drift clamped within +-1.4 pt of the ruled line."""
    dx = x - origin_x
    val = (
        dx * slope
        + 0.72 * math.sin(phase1 + dx * 0.011)
        + 0.42 * math.sin(phase2 + dx * 0.023)
    )
    return max(-1.4, min(1.4, val))


def draw_ink_stroke(
    shape: pymupdf.Shape,
    pts: List[Point],
    base_width: float,
    rng: random.Random,
    taper: bool = True,
    scribble_mode: bool = False,
    ink_color: Optional[Tuple[float, float, float]] = None,
) -> None:
    """Draw a unified charcoal/profile-matched gel-pen stroke with gentle pressure dynamics."""
    del scribble_mode
    if not pts:
        return
    base_col = ink_color if ink_color is not None else INK_COLOR
    shade = rng.uniform(-0.014, 0.014)
    col = tuple(max(0.0, min(1.0, c + shade)) for c in base_col)

    if len(pts) == 1:
        shape.draw_circle(pymupdf.Point(pts[0][0], pts[0][1]), base_width * 0.52)
        shape.finish(color=col, fill=col, width=0)
        return

    stroke_mult = rng.uniform(0.92, 1.08)
    phase = rng.uniform(0.0, 2.0 * math.pi)
    n = len(pts) - 1

    for i in range(n):
        p0 = pts[i]
        p1 = pts[i + 1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        seg_len = math.hypot(dx, dy)
        if seg_len < 1e-4:
            continue

        t = (i + 0.5) / n
        if taper:
            if t < 0.10:
                p_factor = 0.78 + (t / 0.10) * 0.22
            elif t > 0.85:
                p_factor = 1.0 - ((t - 0.85) / 0.15) * 0.28
            else:
                p_factor = 1.0 + 0.045 * math.sin(phase + t * 4.5)
        else:
            p_factor = 1.0 + 0.035 * math.sin(phase + t * 4.0)

        sin_dir = dy / seg_len
        dir_factor = 1.0 + (0.11 * sin_dir if sin_dir >= 0 else 0.09 * sin_dir)
        micro_var = rng.uniform(-0.04, 0.04)
        w = min(
            base_width * 1.20,
            max(0.50, base_width * stroke_mult * p_factor * dir_factor * (1.0 + micro_var)),
        )

        shape.draw_line(pymupdf.Point(p0[0], p0[1]), pymupdf.Point(p1[0], p1[1]))
        shape.finish(
            color=col,
            width=w,
            lineCap=1,
            lineJoin=1,
        )


def draw_dot(
    shape: pymupdf.Shape,
    x: float,
    y: float,
    radius: float,
    rng: random.Random,
    ink_color: Optional[Tuple[float, float, float]] = None,
    oval: bool = False,
) -> None:
    """Draw a slightly organic pen dot (or micro-ellipse when oval=True)."""
    base_col = ink_color if ink_color is not None else INK_COLOR
    rx = radius * rng.uniform(0.92, 1.08)
    shade = rng.uniform(-0.014, 0.014)
    col = tuple(max(0.0, min(1.0, c + shade)) for c in base_col)
    if oval:
        ry = radius * rng.uniform(0.76, 0.96)
        ang = rng.uniform(-0.5, 0.5)
        dx = math.cos(ang) * (rx * 0.42)
        dy = math.sin(ang) * (rx * 0.42)
        shape.draw_line(pymupdf.Point(x - dx, y - dy), pymupdf.Point(x + dx, y + dy))
        shape.finish(color=col, width=max(0.6, ry * 1.95), lineCap=1)
        return
    shape.draw_circle(pymupdf.Point(x, y), rx)
    shape.finish(color=col, fill=col, width=0)


class MathNode:
    """Base class for recursive math/text layout AST."""

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        raise NotImplementedError

    def render(
        self,
        shape: pymupdf.Shape,
        x: float,
        baseline_y: float,
        size: float,
        rng: random.Random,
        line_wave_phase: float = 0.0,
        line_slope: float = 0.0,
        line_origin_x: float = 40.0,
        line_wave_phase2: float = 0.0,
        ctx: Optional[RenderContext] = None,
    ) -> float:
        raise NotImplementedError


class Space(MathNode):
    def __init__(self, em: float = 0.32):
        self.em = em

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        del ctx
        return (self.em * size, 0.0, 0.0)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        del shape, x, baseline_y, rng, line_wave_phase, line_slope, line_origin_x, line_wave_phase2, ctx
        return self.em * size


class Text(MathNode):
    """Handwritten text supporting both legacy vector strokes and hybrid personal glyph slices."""

    def __init__(
        self,
        text: str,
        bold_factor: float = 1.0,
        slant: float = 0.03,
        spacing: float = 1.04,
    ):
        self.text = text
        self.bold_factor = bold_factor
        self.slant = slant
        self.spacing = spacing

    def _glyph_def(self, ch: str):
        if ch in GLYPHS:
            return GLYPHS[ch]
        alias = {
            '−': '-',
            '–': '-',
            '—': '-',
            '·': '.',
            '∗': '*',
            '’': "'",
            '‘': "'",
            '“': '"',
            '”': '"',
        }
        if ch in alias and alias[ch] in GLYPHS:
            return GLYPHS[alias[ch]]
        return GLYPHS[' ']

    @staticmethod
    def _char_x_stretch(ch: str) -> float:
        return PROSE_X_STRETCH if (ch.isascii() and ch.isalpha()) else MATH_X_STRETCH

    @staticmethod
    def _hybrid_token_advance_px(tok: str, next_tok: Optional[str], width_px: int) -> float:
        """Expected horizontal advance in 300-DPI px for hybrid glyph placement."""
        is_alpha_tok = tok.isascii() and tok.isalpha()
        next_is_alpha = next_tok is not None and next_tok.isascii() and next_tok.isalpha()
        if is_alpha_tok and next_is_alpha and len(tok) == 1:
            return max(width_px * 0.56, width_px - 4.7)
        if is_alpha_tok and next_is_alpha:
            return max(width_px * 0.62, width_px - 4.0)
        return max(width_px * 0.72, width_px - 1.4)

    def _measure_hybrid(self, size: float, ctx: RenderContext) -> Tuple[float, float, float]:
        assert ctx.bank is not None
        if not self.text:
            return (0.0, 0.0, 0.0)
        tokens = ctx.bank.tokenize_greedy(self.text)
        pt_per_px = (ctx.pt_per_px_scale * size) / max(1.0, ctx.bank.ink_profile.x_height_px)
        probe_rng = random.Random(0)

        w = 0.0
        max_asc = 0.50 * size
        max_desc = 0.06 * size
        n = len(tokens)
        for idx, tok in enumerate(tokens):
            if tok == ' ':
                prev_t = tokens[idx - 1] if idx > 0 else ''
                next_t = tokens[idx + 1] if idx + 1 < n else ''
                if prev_t in '=+-±≈<>,' or next_t in '=+-±≈<>':
                    w += 0.30 * size
                else:
                    w += 0.42 * size
                continue

            sl = ctx.bank.sample_slice(tok, probe_rng)
            next_t = tokens[idx + 1] if idx + 1 < n else None
            adv_px = self._hybrid_token_advance_px(tok, next_t, sl.width)
            w += adv_px * pt_per_px * self.spacing

            ink_asc_px = max(4.0, sl.baseline_from_top_px - 2.0)
            ink_desc_px = max(0.0, sl.baseline_offset - 2.0)
            max_asc = max(max_asc, ink_asc_px * pt_per_px)
            max_desc = max(max_desc, ink_desc_px * pt_per_px)
        return (w, max_asc, max_desc)

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        if ctx is not None and ctx.mode == 'hybrid' and ctx.bank is not None:
            return self._measure_hybrid(size, ctx)
        if not self.text:
            return (0.0, 0.0, 0.0)
        w = 0.0
        max_asc = 0.54 * size
        max_desc = 0.08 * size
        n = len(self.text)
        for idx, ch in enumerate(self.text):
            if ch == ' ':
                prev_ch = self.text[idx - 1] if idx > 0 else ''
                next_ch = self.text[idx + 1] if idx + 1 < n else ''
                if prev_ch in '=+-±≈⇒<>,' or next_ch in '=+-±≈⇒<>':
                    w += 0.32 * size
                else:
                    w += 0.44 * size
                continue
            adv, _ = self._glyph_def(ch)
            w += adv * self._char_x_stretch(ch) * size * self.spacing
            if ch in 'ABCDEFGHIJKLMNOPQRSTUVWXYZbdfhkltθΔ∂√()[]{}|/0123456789':
                max_asc = max(max_asc, 0.94 * size)
            elif ch in 'ij':
                max_asc = max(max_asc, 0.80 * size)
            if ch in 'gjpqyφ()[]{}|/Q,;':
                max_desc = max(max_desc, 0.32 * size)
        return (w, max_asc, max_desc)

    def _render_hybrid(
        self,
        x: float,
        baseline_y: float,
        size: float,
        rng: random.Random,
        line_wave_phase: float,
        line_slope: float,
        line_origin_x: float,
        line_wave_phase2: float,
        ctx: RenderContext,
    ) -> float:
        assert ctx.bank is not None and ctx.page is not None
        tokens = ctx.bank.tokenize_greedy(self.text)
        pt_per_px = (ctx.pt_per_px_scale * size) / max(1.0, ctx.bank.ink_profile.x_height_px)
        cur_x = x
        n = len(tokens)
        word_dy = 0.0

        for idx, tok in enumerate(tokens):
            if tok == ' ':
                prev_t = tokens[idx - 1] if idx > 0 else ''
                next_t = tokens[idx + 1] if idx + 1 < n else ''
                if prev_t in '=+-±≈<>,' or next_t in '=+-±≈<>':
                    cur_x += rng.uniform(0.26, 0.35) * size
                else:
                    cur_x += rng.uniform(0.36, 0.49) * size
                word_dy = rng.uniform(-0.22, 0.22) * (size / 10.6)
                continue

            sl: GlyphSlice = ctx.bank.sample_slice(tok, rng)
            scale_jit = rng.uniform(0.975, 1.025)
            s = pt_per_px * scale_jit
            rot_deg = rng.uniform(-1.5, 1.5)  # +deg = CCW

            if abs(rot_deg) > 0.12:
                rot_img = sl.image.rotate(rot_deg, resample=Image.Resampling.BICUBIC, expand=True)
                w_new, h_new = rot_img.size
                theta = math.radians(rot_deg)
                new_bl_from_top = h_new * 0.5 + (sl.baseline_from_top_px - sl.height * 0.5) * math.cos(theta)
                buf = io.BytesIO()
                rot_img.save(buf, format='PNG')
                png_bytes = buf.getvalue()
            else:
                w_new, h_new = sl.width, sl.height
                new_bl_from_top = sl.baseline_from_top_px
                png_bytes = sl.to_png_bytes()

            base_off = _line_baseline_offset(
                cur_x,
                line_origin_x,
                line_slope,
                line_wave_phase,
                line_wave_phase2,
            )
            jitter_y = rng.uniform(-0.22, 0.22) * (size / 10.6)
            y_base = baseline_y + base_off + word_dy + jitter_y

            x_draw = cur_x - 0.5 * (w_new - sl.width) * s
            y_top = y_base - new_bl_from_top * s
            rect = pymupdf.Rect(x_draw, y_top, x_draw + w_new * s, y_top + h_new * s)
            ctx.page.insert_image(rect, stream=png_bytes, keep_proportion=False, overlay=True)

            next_t = tokens[idx + 1] if idx + 1 < n else None
            is_alpha_tok = tok.isascii() and tok.isalpha()
            next_is_alpha = next_t is not None and next_t.isascii() and next_t.isalpha()
            if is_alpha_tok and next_is_alpha:
                # Tight cursive intra-word kerning (-1 to -2 px beyond trim padding)
                kern_px = rng.uniform(-2.0, -1.0)
                pad_trim = 3.2 if len(tok) == 1 else 2.6
                adv_px = max(sl.width * 0.55, sl.width - pad_trim + kern_px)
            else:
                adv_px = max(sl.width * 0.70, sl.width - 2.2 + rng.uniform(0.4, 1.6))

            cur_x += adv_px * s * self.spacing

        return cur_x - x

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        if ctx is not None and ctx.mode == 'hybrid' and ctx.bank is not None and ctx.page is not None:
            return self._render_hybrid(
                x,
                baseline_y,
                size,
                rng,
                line_wave_phase,
                line_slope,
                line_origin_x,
                line_wave_phase2,
                ctx,
            )

        cur_x = x
        scale_ratio = size / 9.4
        base_pen = _active_pen_width(size, self.bold_factor, ctx)
        ink_col = _active_ink_color(ctx)
        ctrl_amp = 0.022 if size >= 8.0 else 0.015

        i = 0
        n = len(self.text)
        while i < n:
            if self.text[i] == ' ':
                prev_ch = self.text[i - 1] if i > 0 else ''
                next_ch = self.text[i + 1] if i + 1 < n else ''
                if prev_ch in '=+-±≈⇒<>,' or next_ch in '=+-±≈⇒<>':
                    space_w = rng.uniform(0.27, 0.36) * size
                else:
                    space_w = rng.uniform(0.38, 0.50) * size
                cur_x += space_w
                i += 1
                continue

            if self.text[i].isascii() and self.text[i].isalpha():
                j = i
                while j < n and self.text[j].isascii() and self.text[j].isalpha():
                    j += 1
                chunk = self.text[i:j]
            else:
                j = i
                while j < n and self.text[j] != ' ' and not (self.text[j].isascii() and self.text[j].isalpha()):
                    j += 1
                chunk = self.text[i:j]

            word_scale = rng.uniform(0.97, 1.03)
            word_dy = rng.uniform(-0.22, 0.22) * scale_ratio
            word_rot_deg = rng.uniform(-1.0, 1.0)

            for ch in chunk:
                adv, variants = self._glyph_def(ch)
                variant = rng.choice(variants)
                x_st = self._char_x_stretch(ch)

                char_scale_x = size * x_st * word_scale * rng.uniform(0.96, 1.04)
                char_scale_y = size * word_scale * rng.uniform(0.96, 1.04)
                char_slant = self.slant + rng.uniform(-0.025, 0.025)
                rot_rad = math.radians(word_rot_deg + rng.uniform(-1.4, 1.4))
                cos_r = math.cos(rot_rad)
                sin_r = math.sin(rot_rad)
                cx_g = adv * 0.5
                cy_g = 0.25

                jitter_y = rng.uniform(-0.20, 0.20) * scale_ratio
                base_off = _line_baseline_offset(
                    cur_x,
                    line_origin_x,
                    line_slope,
                    line_wave_phase,
                    line_wave_phase2,
                )
                y_base = baseline_y + base_off + word_dy + jitter_y

                for stroke in variant:
                    if isinstance(stroke, tuple) and stroke[0] == 'dot':
                        _, gx, gy = stroke
                        dx_g, dy_g = gx - cx_g, gy - cy_g
                        rx_g = cx_g + dx_g * cos_r - dy_g * sin_r
                        ry_g = cy_g + dx_g * sin_r + dy_g * cos_r
                        px = cur_x + (rx_g + ry_g * char_slant) * char_scale_x + rng.uniform(-0.2, 0.2)
                        py = y_base - ry_g * char_scale_y + rng.uniform(-0.2, 0.2)
                        draw_dot(shape, px, py, radius=base_pen * 0.62, rng=rng, ink_color=ink_col)
                    else:
                        jittered = perturb_control_points(stroke, rng, amp=ctrl_amp)
                        sampled = sample_catmull_rom(jittered, samples_per_seg=5)
                        pdf_pts: List[Point] = []
                        for gx, gy in sampled:
                            dx_g, dy_g = gx - cx_g, gy - cy_g
                            rx_g = cx_g + dx_g * cos_r - dy_g * sin_r
                            ry_g = cy_g + dx_g * sin_r + dy_g * cos_r
                            px = cur_x + (rx_g + ry_g * char_slant) * char_scale_x
                            py = y_base - ry_g * char_scale_y
                            pdf_pts.append((px, py))
                        draw_ink_stroke(shape, pdf_pts, base_pen, rng, taper=True, ink_color=ink_col)

                kern_jit = rng.uniform(0.95, 1.06)
                cur_x += adv * x_st * size * self.spacing * kern_jit

            i = j

        return cur_x - x


class Row(MathNode):
    """Horizontal concatenation of AST nodes on a common baseline."""

    def __init__(self, items: Sequence[MathNode], gap: float = 0.0):
        self.items = list(items)
        self.gap = gap

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        if not self.items:
            return (0.0, 0.0, 0.0)
        total_w = 0.0
        max_asc = 0.0
        max_desc = 0.0
        for i, item in enumerate(self.items):
            w, asc, desc = item.measure(size, ctx=ctx)
            total_w += w
            if i < len(self.items) - 1:
                total_w += self.gap * size
            max_asc = max(max_asc, asc)
            max_desc = max(max_desc, desc)
        return (total_w, max_asc, max_desc)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        cur_x = x
        for i, item in enumerate(self.items):
            actual_w = item.render(
                shape,
                cur_x,
                baseline_y,
                size,
                rng,
                line_wave_phase,
                line_slope,
                line_origin_x,
                line_wave_phase2,
                ctx=ctx,
            )
            cur_x += actual_w
            if i < len(self.items) - 1:
                cur_x += self.gap * size
        return cur_x - x


class Frac(MathNode):
    """Handwritten fraction with organic Bezier fraction bar."""

    def __init__(self, num: MathNode, den: MathNode, sub_scale: float = 0.78):
        self.num = num
        self.den = den
        self.sub_scale = sub_scale

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        sub_sz = size * self.sub_scale
        nw, nasc, ndesc = self.num.measure(sub_sz, ctx=ctx)
        dw, dasc, ddesc = self.den.measure(sub_sz, ctx=ctx)
        pad_x = 0.14 * size
        w = max(nw, dw) + 2 * pad_x
        axis_h = 0.30 * size
        gap = 0.18 * size
        asc = axis_h + gap + ndesc + nasc
        desc = max(0.0, gap + dasc + ddesc - axis_h)
        return (w, asc, desc)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        sub_sz = size * self.sub_scale
        nw, _, ndesc = self.num.measure(sub_sz, ctx=ctx)
        dw, dasc, _ = self.den.measure(sub_sz, ctx=ctx)
        pad_x = 0.14 * size
        w = max(nw, dw) + 2 * pad_x

        local_base = baseline_y + _line_baseline_offset(
            x,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )

        axis_y = local_base - 0.30 * size
        gap = 0.18 * size

        num_x = x + (w - nw) * 0.5 + rng.uniform(-0.8, 0.8)
        num_y = axis_y - gap - ndesc + rng.uniform(-0.25, 0.25)
        self.num.render(shape, num_x, num_y, sub_sz, rng, line_wave_phase, 0.0, num_x, line_wave_phase2, ctx=ctx)

        den_x = x + (w - dw) * 0.5 + rng.uniform(-0.8, 0.8)
        den_y = axis_y + gap + dasc + rng.uniform(-0.25, 0.25)
        self.den.render(shape, den_x, den_y, sub_sz, rng, line_wave_phase, 0.0, den_x, line_wave_phase2, ctx=ctx)

        bar_pen = _active_pen_width(size, 0.94, ctx)
        ink_col = _active_ink_color(ctx)
        bx0 = x + rng.uniform(-0.04 * size, 0.08 * size)
        bx1 = x + w + rng.uniform(-0.08 * size, 0.06 * size)
        tilt_l = rng.uniform(-0.9, 0.9)
        tilt_r = rng.uniform(-0.9, 0.9)
        bar_pts = sample_organic_bezier(
            (bx0, axis_y + tilt_l),
            (bx1, axis_y + tilt_r),
            rng,
            bow_amp=1.05,
            steps=10,
        )
        draw_ink_stroke(shape, bar_pts, bar_pen, rng, taper=True, ink_color=ink_col)
        return w


class Sqrt(MathNode):
    """Hand-drawn square root radical with organic Bezier overbar and optional root index."""

    def __init__(self, inner: MathNode, index: Optional[MathNode] = None):
        self.inner = inner
        self.index = index

    def _index_pad(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        if self.index is None:
            return (0.0, 0.0, 0.0)
        iw, iasc, idesc = self.index.measure(size * 0.54, ctx=ctx)
        pad_x = max(0.0, iw - 0.14 * size)
        return (pad_x, iw, iasc + idesc)

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        idx_pad, _, _ = self._index_pad(size, ctx=ctx)
        rad_w = 0.52 * size
        pad_r = 0.14 * size
        top_pad = 0.18 * size
        return (idx_pad + rad_w + iw + pad_r, iasc + top_pad, max(idesc, 0.06 * size))

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        idx_pad, idx_w, _ = self._index_pad(size, ctx=ctx)
        rad_w = 0.52 * size
        pad_r = 0.14 * size
        top_pad = 0.18 * size

        local_base = baseline_y + _line_baseline_offset(
            x,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )

        top_y = local_base - iasc - top_pad
        bot_y = local_base + max(0.04 * size, idesc * 0.68)
        mid_y = local_base - 0.34 * size

        rx = x + idx_pad
        if self.index is not None:
            idx_x = rx - idx_w + 0.18 * size
            idx_y = mid_y - 0.14 * size
            self.index.render(
                shape,
                idx_x,
                idx_y,
                size * 0.54,
                rng,
                line_wave_phase,
                0.0,
                idx_x,
                line_wave_phase2,
                ctx=ctx,
            )

        actual_iw = self.inner.render(
            shape,
            rx + rad_w,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )

        pen = _active_pen_width(size, 0.94, ctx)
        ink_col = _active_ink_color(ctx)
        overhang = rng.uniform(-1.8, 2.8)
        tilt_r = rng.uniform(-1.4, 1.2)
        p0 = (rx + rng.uniform(0.0, 0.06 * size), mid_y + rng.uniform(-0.7, 0.7))
        p1 = (rx + 0.14 * size + rng.uniform(-0.4, 0.4), mid_y - 0.07 * size)
        p2 = (rx + 0.25 * size + rng.uniform(-0.4, 0.4), bot_y + rng.uniform(-0.5, 0.5))
        p3 = (rx + 0.44 * size + rng.uniform(-0.4, 0.4), top_y + rng.uniform(-0.6, 0.6))
        p4 = (rx + rad_w + max(iw, actual_iw) + pad_r * 0.65 + overhang, top_y + tilt_r)

        tick_pts = (
            sample_organic_bezier(p0, p1, rng, bow_amp=0.35, steps=4)[:-1]
            + sample_organic_bezier(p1, p2, rng, bow_amp=0.45, steps=5)[:-1]
            + sample_organic_bezier(p2, p3, rng, bow_amp=0.65, steps=7)
        )
        draw_ink_stroke(shape, tick_pts, pen, rng, taper=True, ink_color=ink_col)
        bar_pts = sample_organic_bezier(p3, p4, rng, bow_amp=1.05, steps=10)
        draw_ink_stroke(shape, bar_pts, pen, rng, taper=True, ink_color=ink_col)

        return idx_pad + rad_w + max(iw, actual_iw) + pad_r


class Script(MathNode):
    """Subscript and/or superscript with natural hand placement micro-variation."""

    def __init__(
        self,
        base: MathNode,
        sub: Optional[MathNode] = None,
        sup: Optional[MathNode] = None,
        sub_scale: float = 0.68,
    ):
        self.base = base
        self.sub = sub
        self.sup = sup
        self.sub_scale = sub_scale

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        bw, basc, bdesc = self.base.measure(size, ctx=ctx)
        sub_sz = size * self.sub_scale
        sw, _, sdesc = self.sub.measure(sub_sz, ctx=ctx) if self.sub else (0.0, 0.0, 0.0)
        pw, pasc, _ = self.sup.measure(sub_sz, ctx=ctx) if self.sup else (0.0, 0.0, 0.0)

        gap_x = 0.03 * size
        right_w = max(sw, pw)
        w = bw + gap_x + right_w if right_w > 0 else bw

        sub_drop = 0.27 * size
        sup_rise = max(0.54 * size, basc * 0.63)

        asc = max(basc, sup_rise + pasc) if self.sup else basc
        desc = max(bdesc, sub_drop + sdesc) if self.sub else bdesc
        return (w, asc, desc)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        bw_meas, basc, _ = self.base.measure(size, ctx=ctx)
        bw_actual = self.base.render(
            shape,
            x,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )

        sub_sz = size * self.sub_scale
        sx = x + max(bw_meas, bw_actual) + rng.uniform(0.03 * size, 0.07 * size)

        sw = 0.0
        pw = 0.0
        if self.sub:
            sub_y = baseline_y + 0.27 * size + rng.uniform(-0.25, 0.25)
            sw = self.sub.render(
                shape,
                sx,
                sub_y,
                sub_sz,
                rng,
                line_wave_phase,
                line_slope,
                line_origin_x,
                line_wave_phase2,
                ctx=ctx,
            )
        if self.sup:
            sup_rise = max(0.55 * size, basc * 0.64) + rng.uniform(-0.25, 0.25)
            sup_y = baseline_y - sup_rise
            pw = self.sup.render(
                shape,
                sx,
                sup_y,
                sub_sz,
                rng,
                line_wave_phase,
                line_slope,
                line_origin_x,
                line_wave_phase2,
                ctx=ctx,
            )

        return (sx - x) + max(sw, pw)


class Accent(MathNode):
    """
    Handwritten accent above a base node:
      - 'dot'   : single organic micro-ellipse dot
      - 'ddot'  : double organic micro-ellipse dots
      - 'bar'   : slightly bowed short horizontal overbar
      - 'hat'   : hand-drawn circumflex ^
      - 'vec'   : hand-drawn vector arrow
      - 'tilde' : gentle hand-drawn tilde ~
    """

    def __init__(self, base: MathNode, kind: str = 'dot'):
        if kind not in ('dot', 'ddot', 'bar', 'hat', 'vec', 'tilde'):
            raise ValueError(f'Unsupported accent kind: {kind!r}')
        self.base = base
        self.kind = kind

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        bw, basc, bdesc = self.base.measure(size, ctx=ctx)
        extra_h = 0.30 * size if self.kind in ('dot', 'ddot', 'bar') else 0.36 * size
        return (bw, basc + extra_h, bdesc)

    def _effective_top_offset(self, size: float, ctx: Optional[RenderContext] = None) -> float:
        if isinstance(self.base, Accent):
            return self.base._effective_top_offset(size, ctx=ctx) + 0.31 * size
        if ctx is not None and ctx.mode == 'hybrid' and ctx.bank is not None:
            _, basc, _ = self.base.measure(size, ctx=ctx)
            return basc
        if isinstance(self.base, Text) and len(self.base.text) == 1:
            ch = self.base.text
            if ch in 'xqr':
                return 0.56 * size
            if ch in 'θt':
                return 0.88 * size
            if ch.isupper():
                return 0.92 * size
            return 0.70 * size
        _, basc, _ = self.base.measure(size, ctx=ctx)
        return basc

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        bw = self.base.render(
            shape,
            x,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )

        local_base = baseline_y + _line_baseline_offset(
            x,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )

        top_offset = self._effective_top_offset(size, ctx=ctx)
        pen = _active_pen_width(size, 0.94, ctx)
        ink_col = _active_ink_color(ctx)
        cx = x + bw * 0.50 + rng.uniform(-0.35, 0.35)

        if self.kind == 'dot':
            dy = local_base - top_offset - 0.21 * size + rng.uniform(-0.2, 0.2)
            draw_dot(shape, cx, dy, radius=pen * 0.85, rng=rng, ink_color=ink_col, oval=True)
        elif self.kind == 'ddot':
            dy = local_base - top_offset - 0.21 * size + rng.uniform(-0.2, 0.2)
            spread = max(1.6, 0.14 * size)
            draw_dot(shape, cx - spread, dy + rng.uniform(-0.18, 0.18), radius=pen * 0.78, rng=rng, ink_color=ink_col, oval=True)
            draw_dot(shape, cx + spread, dy + rng.uniform(-0.18, 0.18), radius=pen * 0.78, rng=rng, ink_color=ink_col, oval=True)
        elif self.kind == 'tilde':
            ty = local_base - top_offset - 0.19 * size + rng.uniform(-0.2, 0.2)
            half_w = max(0.21 * size, min(0.38 * size, bw * 0.44))
            amp = 0.06 * size
            pts = [
                (cx - half_w, ty + amp * 0.6),
                (cx - half_w * 0.33, ty - amp),
                (cx + half_w * 0.33, ty + amp),
                (cx + half_w, ty - amp * 0.6),
            ]
            draw_ink_stroke(shape, sample_catmull_rom(pts, 4), pen * 0.90, rng, taper=True, ink_color=ink_col)
        elif self.kind == 'bar':
            by = local_base - top_offset - 0.20 * size + rng.uniform(-0.2, 0.2)
            bx0 = x + max(0.02 * size, bw * 0.10)
            bx1 = x + bw - max(0.02 * size, bw * 0.08)
            if bx1 - bx0 < 0.34 * size:
                bx0 = cx - 0.18 * size
                bx1 = cx + 0.18 * size
            tilt = rng.uniform(-0.5, 0.5)
            bar_pts = sample_organic_bezier((bx0, by), (bx1, by + tilt), rng, bow_amp=0.45, steps=6)
            draw_ink_stroke(shape, bar_pts, pen * 0.92, rng, taper=True, ink_color=ink_col)
        elif self.kind == 'hat':
            base_y_hat = local_base - top_offset - 0.12 * size
            half_w = max(0.20 * size, min(0.36 * size, bw * 0.40))
            apex_y = base_y_hat - 0.19 * size + rng.uniform(-0.2, 0.2)
            apex_x = cx + rng.uniform(-0.25, 0.25)
            p_left = (cx - half_w, base_y_hat + rng.uniform(-0.2, 0.2))
            p_apex = (apex_x, apex_y)
            p_right = (cx + half_w, base_y_hat + rng.uniform(-0.2, 0.2))
            left_pts = sample_organic_bezier(p_left, p_apex, rng, bow_amp=0.25, steps=4)
            right_pts = sample_organic_bezier(p_apex, p_right, rng, bow_amp=0.25, steps=4)
            draw_ink_stroke(shape, left_pts, pen * 0.90, rng, taper=False, ink_color=ink_col)
            draw_ink_stroke(shape, right_pts, pen * 0.90, rng, taper=False, ink_color=ink_col)
        elif self.kind == 'vec':
            ay = local_base - top_offset - 0.27 * size + rng.uniform(-0.25, 0.25)
            ax0 = x + max(0.02 * size, bw * 0.08)
            ax1 = x + bw - max(0.0, bw * 0.04)
            if ax1 - ax0 < 0.40 * size:
                ax0 = cx - 0.23 * size
                ax1 = cx + 0.25 * size
            tilt = rng.uniform(-0.7, 0.7)
            shaft = sample_organic_bezier((ax0, ay), (ax1, ay + tilt), rng, bow_amp=0.35, steps=6)
            draw_ink_stroke(shape, shaft, pen * 0.90, rng, taper=False, ink_color=ink_col)
            head_sz = 0.14 * size
            head = [
                (ax1 - head_sz, ay + tilt - head_sz * 0.75),
                (ax1, ay + tilt),
                (ax1 - head_sz, ay + tilt + head_sz * 0.75),
            ]
            draw_ink_stroke(shape, head, pen * 0.90, rng, taper=False, ink_color=ink_col)
        return bw


class CrossOut(MathNode):
    """Wraps a mistaken word/node and draws two natural parallel diagonal slashes (//) across it."""

    def __init__(self, inner: MathNode):
        self.inner = inner

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        return self.inner.measure(size, ctx=ctx)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        mw, asc, desc = self.inner.measure(size, ctx=ctx)
        actual_w = self.inner.render(
            shape,
            x,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )
        w = max(mw, actual_w, 0.6 * size)
        local_base = baseline_y + _line_baseline_offset(
            x + 0.5 * w,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )
        pen = _active_pen_width(size, 0.92, ctx)
        ink_col = _active_ink_color(ctx)

        top_y = local_base - max(asc * 0.95, 0.64 * size)
        bot_y = local_base + max(desc * 0.90, 0.24 * size)
        cx = x + w * 0.5
        span = max(4.5, min(w * 0.48, 1.2 * size))

        for offset_x in (-span * 0.45, span * 0.45):
            sx_bot = cx + offset_x - 0.34 * size + rng.uniform(-0.8, 0.8)
            sx_top = cx + offset_x + 0.42 * size + rng.uniform(-0.8, 0.8)
            pts = sample_organic_bezier(
                (sx_bot, bot_y + rng.uniform(-0.6, 0.6)),
                (sx_top, top_y + rng.uniform(-0.6, 0.6)),
                rng,
                bow_amp=0.65,
                steps=7,
            )
            draw_ink_stroke(shape, pts, pen, rng, taper=True, ink_color=ink_col)
        return actual_w


class Boxed(MathNode):
    """Wraps a final answer node inside an imperfect hand-drawn rectangular box."""

    def __init__(self, inner: MathNode):
        self.inner = inner

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        pad_x = 0.24 * size
        pad_y = 0.16 * size
        return (iw + 2 * pad_x, iasc + pad_y, idesc + pad_y)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        pad_x = 0.24 * size
        pad_y = 0.16 * size
        actual_w = self.inner.render(
            shape,
            x + pad_x,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )
        w = max(iw, actual_w) + 2 * pad_x
        local_base = baseline_y + _line_baseline_offset(
            x + 0.5 * w,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )
        x0 = x + rng.uniform(-0.7, 0.5)
        x1 = x + w + rng.uniform(-0.5, 0.7)
        y0 = local_base - iasc - pad_y + rng.uniform(-0.6, 0.4)
        y1 = local_base + idesc + pad_y + rng.uniform(-0.4, 0.6)

        pen = _active_pen_width(size, 0.90, ctx)
        ink_col = _active_ink_color(ctx)
        corners = [
            ((x0, y0 + rng.uniform(-0.5, 0.5)), (x1, y0 + rng.uniform(-0.5, 0.5))),
            ((x1 + rng.uniform(-0.4, 0.4), y0), (x1 + rng.uniform(-0.4, 0.4), y1)),
            ((x1, y1 + rng.uniform(-0.5, 0.5)), (x0, y1 + rng.uniform(-0.5, 0.5))),
            ((x0 + rng.uniform(-0.4, 0.4), y1), (x0 + rng.uniform(-0.4, 0.4), y0)),
        ]
        for p_start, p_end in corners:
            pts = sample_organic_bezier(p_start, p_end, rng, bow_amp=0.70, steps=9)
            draw_ink_stroke(shape, pts, pen, rng, taper=True, ink_color=ink_col)
        return w


class Delim(MathNode):
    """Asymmetric hand-drawn Bezier delimiters: (), [], {}, ||."""

    def __init__(self, inner: MathNode, left: str = '(', right: str = ')'):
        self.inner = inner
        self.left = left
        self.right = right

    def _delim_width(self, kind: str, span_h: float, size: float) -> float:
        if not kind:
            return 0.0
        scale_w = max(1.0, min(1.75, span_h / (1.3 * size)))
        return 0.36 * size * scale_w

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        span_h = iasc + idesc
        lw = self._delim_width(self.left, span_h, size)
        rw = self._delim_width(self.right, span_h, size)
        pad = 0.06 * size
        return (lw + rw + iw + (2 * pad if (lw or rw) else 0.0), iasc + 0.08 * size, idesc + 0.08 * size)

    def _draw_delim(
        self,
        shape: pymupdf.Shape,
        kind: str,
        x: float,
        w: float,
        top_y: float,
        bot_y: float,
        size: float,
        rng: random.Random,
        ctx: Optional[RenderContext] = None,
    ) -> None:
        if not kind:
            return
        pen = _active_pen_width(size, 0.94, ctx)
        ink_col = _active_ink_color(ctx)
        ty = top_y + rng.uniform(-1.3, 1.3)
        by = bot_y + rng.uniform(-1.3, 1.3)
        h = max(4.0, by - ty)
        mid_y = 0.5 * (ty + by) + rng.uniform(-1.0, 1.0)
        slant_dx = h * rng.uniform(-0.055, 0.055)

        if kind in ('(', ')'):
            curve = min(w * 0.68, 0.24 * size + h * 0.04) * rng.uniform(0.84, 1.16)
            if kind == '(':
                x_out = x + w * 0.78
                x_in = x_out - curve
                pts = [
                    (x_out + slant_dx * 0.5, ty),
                    (x_in + curve * 0.25 + rng.uniform(-0.4, 0.4), ty + h * 0.23),
                    (x_in + rng.uniform(-0.4, 0.4), mid_y),
                    (x_in + curve * 0.25 + rng.uniform(-0.4, 0.4), ty + h * 0.78),
                    (x_out - slant_dx * 0.5, by),
                ]
            else:
                x_out = x + w * 0.22
                x_in = x_out + curve
                pts = [
                    (x_out + slant_dx * 0.5, ty),
                    (x_in - curve * 0.25 + rng.uniform(-0.4, 0.4), ty + h * 0.23),
                    (x_in + rng.uniform(-0.4, 0.4), mid_y),
                    (x_in - curve * 0.25 + rng.uniform(-0.4, 0.4), ty + h * 0.78),
                    (x_out - slant_dx * 0.5, by),
                ]
            draw_ink_stroke(shape, sample_catmull_rom(pts, 5), pen, rng, taper=True, ink_color=ink_col)

        elif kind in ('[', ']'):
            hook_t = min(w * 0.70, 0.26 * size) * rng.uniform(0.76, 1.24)
            hook_b = min(w * 0.70, 0.26 * size) * rng.uniform(0.76, 1.24)
            bow_amp = min(1.5, 0.05 * h)
            if kind == '[':
                xv = x + w * 0.28
                p_top = (xv + slant_dx * 0.45, ty)
                p_bot = (xv - slant_dx * 0.45, by)
                pts_top = sample_organic_bezier((xv + hook_t, ty + rng.uniform(-0.9, 0.9)), p_top, rng, bow_amp=0.35, steps=5)
                pts_vert = sample_organic_bezier(p_top, p_bot, rng, bow_amp=bow_amp, steps=10)
                pts_bot = sample_organic_bezier(p_bot, (xv + hook_b, by + rng.uniform(-0.9, 0.9)), rng, bow_amp=0.35, steps=5)
            else:
                xv = x + w * 0.72
                p_top = (xv + slant_dx * 0.45, ty)
                p_bot = (xv - slant_dx * 0.45, by)
                pts_top = sample_organic_bezier((xv - hook_t, ty + rng.uniform(-0.9, 0.9)), p_top, rng, bow_amp=0.35, steps=5)
                pts_vert = sample_organic_bezier(p_top, p_bot, rng, bow_amp=bow_amp, steps=10)
                pts_bot = sample_organic_bezier(p_bot, (xv - hook_b, by + rng.uniform(-0.9, 0.9)), rng, bow_amp=0.35, steps=5)
            draw_ink_stroke(shape, pts_top, pen, rng, taper=False, ink_color=ink_col)
            draw_ink_stroke(shape, pts_vert, pen, rng, taper=True, ink_color=ink_col)
            draw_ink_stroke(shape, pts_bot, pen, rng, taper=False, ink_color=ink_col)

        elif kind in ('{', '}'):
            mid_y_brace = 0.5 * (ty + by) + rng.uniform(-1.3, 1.3)
            if kind == '{':
                xr_t = x + w * 0.80 + rng.uniform(-0.6, 0.6)
                xr_b = x + w * 0.78 + rng.uniform(-0.6, 0.6)
                xm_t = x + w * 0.47 + rng.uniform(-0.8, 0.8)
                xm_b = x + w * 0.49 + rng.uniform(-0.8, 0.8)
                xl = x + w * 0.16 + rng.uniform(-0.7, 0.7)
                pts_top = [(xr_t, ty), (xm_t, ty + h * 0.09), (xm_t, mid_y_brace - h * 0.09), (xl, mid_y_brace)]
                pts_bot = [(xl, mid_y_brace), (xm_b, mid_y_brace + h * 0.09), (xm_b, by - h * 0.09), (xr_b, by)]
            else:
                xl_t = x + w * 0.20 + rng.uniform(-0.6, 0.6)
                xl_b = x + w * 0.22 + rng.uniform(-0.6, 0.6)
                xm_t = x + w * 0.53 + rng.uniform(-0.8, 0.8)
                xm_b = x + w * 0.51 + rng.uniform(-0.8, 0.8)
                xr = x + w * 0.84 + rng.uniform(-0.7, 0.7)
                pts_top = [(xl_t, ty), (xm_t, ty + h * 0.09), (xm_t, mid_y_brace - h * 0.09), (xr, mid_y_brace)]
                pts_bot = [(xr, mid_y_brace), (xm_b, mid_y_brace + h * 0.09), (xm_b, by - h * 0.09), (xl_b, by)]
            draw_ink_stroke(shape, sample_catmull_rom(pts_top, 5), pen, rng, taper=True, ink_color=ink_col)
            draw_ink_stroke(shape, sample_catmull_rom(pts_bot, 5), pen, rng, taper=True, ink_color=ink_col)

        elif kind == '|':
            xv = x + w * 0.5
            pts = sample_organic_bezier(
                (xv + slant_dx * 0.4, ty),
                (xv - slant_dx * 0.4, by),
                rng,
                bow_amp=min(1.0, 0.03 * h),
                steps=8,
            )
            draw_ink_stroke(shape, pts, pen, rng, taper=True, ink_color=ink_col)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        iw, iasc, idesc = self.inner.measure(size, ctx=ctx)
        span_h = iasc + idesc
        lw = self._delim_width(self.left, span_h, size)
        rw = self._delim_width(self.right, span_h, size)
        pad = 0.06 * size if (lw or rw) else 0.0

        local_base = baseline_y + _line_baseline_offset(
            x,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )

        top_y = local_base - iasc - 0.04 * size
        bot_y = local_base + idesc + 0.04 * size

        self._draw_delim(shape, self.left, x, lw, top_y, bot_y, size, rng, ctx=ctx)
        inner_x = x + lw + pad
        actual_iw = self.inner.render(
            shape,
            inner_x,
            baseline_y,
            size,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )
        right_x = inner_x + max(iw, actual_iw) + pad
        self._draw_delim(shape, self.right, right_x, rw, top_y, bot_y, size, rng, ctx=ctx)
        return (right_x + rw) - x


class _MatrixGrid(MathNode):
    """Internal grid layout for matrices/column vectors with organic cell jitter."""

    def __init__(self, rows: List[List[MathNode]], col_gap: float = 0.68, row_gap: float = 0.48):
        self.rows = rows
        self.col_gap = col_gap
        self.row_gap = row_gap

    def _grid_metrics(self, size: float, ctx: Optional[RenderContext] = None):
        nrows = len(self.rows)
        ncols = max(len(r) for r in self.rows) if nrows else 0
        col_w = [0.0] * ncols
        row_asc = [0.0] * nrows
        row_desc = [0.0] * nrows
        cell_dims: List[List[Tuple[float, float, float]]] = []

        for r_i, row in enumerate(self.rows):
            rd = []
            for c_i, cell in enumerate(row):
                cw, casc, cdesc = cell.measure(size, ctx=ctx)
                col_w[c_i] = max(col_w[c_i], cw)
                row_asc[r_i] = max(row_asc[r_i], casc)
                row_desc[r_i] = max(row_desc[r_i], cdesc)
                rd.append((cw, casc, cdesc))
            cell_dims.append(rd)

        total_w = sum(col_w) + max(0, ncols - 1) * (self.col_gap * size)
        row_h = [row_asc[i] + row_desc[i] for i in range(nrows)]
        total_h = sum(row_h) + max(0, nrows - 1) * (self.row_gap * size)
        return col_w, row_asc, row_desc, cell_dims, total_w, total_h

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        _, _, _, _, total_w, total_h = self._grid_metrics(size, ctx=ctx)
        axis_offset = 0.30 * size
        asc = axis_offset + total_h * 0.5
        desc = max(0.0, total_h * 0.5 - axis_offset)
        return (total_w, asc, desc)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        col_w, row_asc, row_desc, cell_dims, total_w, total_h = self._grid_metrics(size, ctx=ctx)
        local_base = baseline_y + _line_baseline_offset(
            x,
            line_origin_x,
            line_slope,
            line_wave_phase,
            line_wave_phase2,
        )
        axis_y = local_base - 0.30 * size
        cur_y = axis_y - total_h * 0.5

        for r_i, row in enumerate(self.rows):
            row_base_y = cur_y + row_asc[r_i]
            cur_x = x
            for c_i, cell in enumerate(row):
                cw, _, _ = cell_dims[r_i][c_i]
                cx = cur_x + (col_w[c_i] - cw) * 0.5 + rng.uniform(-1.05, 1.05)
                cy = row_base_y + rng.uniform(-0.85, 0.85)
                cell.render(shape, cx, cy, size, rng, line_wave_phase, 0.0, cx, line_wave_phase2, ctx=ctx)
                cur_x += col_w[c_i] + self.col_gap * size
            cur_y += row_asc[r_i] + row_desc[r_i] + self.row_gap * size

        return total_w


class Matrix(MathNode):
    """Matrix or column vector wrapped in asymmetric hand-drawn delimiters."""

    def __init__(
        self,
        rows: List[List[MathNode]],
        left: str = '[',
        right: str = ']',
        col_gap: float = 0.68,
        row_gap: float = 0.48,
        inner_scale: float = 0.92,
    ):
        self.grid = _MatrixGrid(rows, col_gap=col_gap, row_gap=row_gap)
        self.delim = Delim(self.grid, left=left, right=right)
        self.inner_scale = inner_scale

    def measure(self, size: float, ctx: Optional[RenderContext] = None) -> Tuple[float, float, float]:
        return self.delim.measure(size * self.inner_scale, ctx=ctx)

    def render(
        self,
        shape,
        x,
        baseline_y,
        size,
        rng,
        line_wave_phase=0.0,
        line_slope=0.0,
        line_origin_x=40.0,
        line_wave_phase2=0.0,
        ctx=None,
    ) -> float:
        return self.delim.render(
            shape,
            x,
            baseline_y,
            size * self.inner_scale,
            rng,
            line_wave_phase,
            line_slope,
            line_origin_x,
            line_wave_phase2,
            ctx=ctx,
        )


def _make_slip_word(word: str, rng: random.Random) -> str:
    """Create a plausible short pen-slip false start for CrossOut."""
    k = max(2, min(len(word) - 1, rng.randint(3, 5)))
    prefix = word[:k]
    last = prefix[-1]
    alt = 'e' if last != 'e' else 'a'
    return prefix[:-1] + alt


def _try_inject_crossout(node: MathNode, rng: random.Random) -> Optional[MathNode]:
    """Return a shallow-copied Row with one eligible prose word crossed out and rewritten."""
    if not isinstance(node, Row):
        return None
    for idx, item in enumerate(node.items):
        if not isinstance(item, Text):
            continue
        words = list(re.finditer(r'\b([a-z]{5,9})\b', item.text))
        eligible = [m for m in words if m.group(1) not in _MATH_ALPHA_TOKENS and m.start() > 2]
        if not eligible:
            continue
        m = rng.choice(eligible)
        w = m.group(1)
        wrong = _make_slip_word(w, rng)
        before = item.text[:m.start()]
        after = item.text[m.end():]
        replacement_items = [
            Text(before, bold_factor=item.bold_factor, slant=item.slant, spacing=item.spacing),
            CrossOut(Text(wrong, bold_factor=item.bold_factor, slant=item.slant, spacing=item.spacing)),
            Space(0.36),
            Text(w + after, bold_factor=item.bold_factor, slant=item.slant, spacing=item.spacing),
        ]
        new_items = list(node.items[:idx]) + replacement_items + list(node.items[idx + 1:])
        return Row(new_items, gap=node.gap)
    return None


class RuledNotebook:
    """Rule-grid-aligned A4 notebook PDF builder with selectable paper background and hybrid glyph bank."""

    def __init__(
        self,
        seed: int = 20261204,
        paper_style: str = 'ruled',
        mode: str = 'auto',
        glyph_bank_dir: str = 'glyph_bank',
        metrics_path: str = 'glyph_metrics.json',
        profile_path: str = 'ink_profile.json',
        fallback_font: Optional[str] = None,
        typo_count: int = 0,
        rule_spacing_scale: float = 1.0,
    ):
        if paper_style not in ('ruled', 'plain', 'dotgrid'):
            raise ValueError(f"Unsupported paper_style: {paper_style!r}. Expected 'ruled', 'plain', or 'dotgrid'.")
        if mode not in ('auto', 'hybrid', 'vector'):
            raise ValueError(f"Unsupported mode: {mode!r}. Expected 'auto', 'hybrid', or 'vector'.")

        self.paper_style = paper_style
        self.doc = pymupdf.open()
        self.rng = random.Random(seed)
        self.page: Optional[pymupdf.Page] = None
        self.shape: Optional[pymupdf.Shape] = None
        self.x_left = 34.0
        self.x_right = 562.0
        self.max_width = self.x_right - self.x_left
        scale = max(0.75, min(1.40, float(rule_spacing_scale)))
        self.rule_spacing = RULE_SPACING * scale
        self.num_rules = (
            NUM_RULES
            if abs(scale - 1.0) < 1e-6
            else max(10, int((A4_H - 60.0 - RULE_START_Y) // self.rule_spacing) + 1)
        )
        self.max_bottom_y = RULE_START_Y + (self.num_rules - 1) * self.rule_spacing + 4.0
        self.cur_rule = 0
        self.last_bottom_y = 0.0

        base_dir = os.path.dirname(os.path.abspath(glyph_bank_dir)) if os.path.basename(glyph_bank_dir) == 'glyph_bank' else os.path.abspath('.')
        if os.path.isdir(glyph_bank_dir) and os.path.basename(os.path.abspath(glyph_bank_dir)) != 'glyph_bank':
            base_dir = os.path.abspath(glyph_bank_dir)

        resolved_metrics = metrics_path if os.path.isabs(metrics_path) else os.path.join(base_dir, metrics_path)
        resolved_profile = profile_path if os.path.isabs(profile_path) else os.path.join(base_dir, profile_path)

        if mode == 'auto':
            eff_mode = 'hybrid' if os.path.exists(resolved_metrics) else 'vector'
        else:
            eff_mode = mode

        self.bank: Optional[GlyphBank] = None
        if eff_mode == 'hybrid':
            self.bank = GlyphBank(
                base_dir=base_dir,
                metrics_path=resolved_metrics,
                profile_path=resolved_profile,
                fallback_font=fallback_font,
            )
            self.ctx = RenderContext(
                mode='hybrid',
                bank=self.bank,
                ink_color=self.bank.ink_profile.ink_color_norm,
                stroke_width_ratio=self.bank.ink_profile.stroke_width_ratio,
            )
        else:
            self.ctx = RenderContext(mode='vector')

        self.typo_budget = max(0, int(typo_count))
        self.typos_inserted = 0
        self._prose_lines_seen = 0
        self._new_page()

    def preflight_scan(self, nodes: Sequence[MathNode], fallback_mode: str = 'auto') -> bool:
        """Scan AST nodes for missing personal glyphs before rendering."""
        if self.ctx.mode != 'hybrid' or self.bank is None:
            return True
        missing = self.bank.scan_missing_tokens(nodes)
        return self.bank.report_missing_tokens(missing, fallback_mode=fallback_mode)

    def rule_y(self, idx: int) -> float:
        return RULE_START_Y + idx * self.rule_spacing

    def _new_page(self) -> None:
        if self.shape is not None:
            self.shape.commit()
        self.page = self.doc.new_page(width=A4_W, height=A4_H)
        bg_shape = self.page.new_shape()
        bg_shape.draw_rect(pymupdf.Rect(0, 0, A4_W, A4_H))
        bg_shape.finish(color=None, fill=PAPER_COLOR)

        if self.paper_style == 'ruled':
            for i in range(self.num_rules):
                ry = self.rule_y(i)
                bg_shape.draw_line(pymupdf.Point(0, ry), pymupdf.Point(A4_W, ry))
                bg_shape.finish(color=RULE_COLOR, width=0.50)
        elif self.paper_style == 'dotgrid':
            for i in range(self.num_rules):
                ry = self.rule_y(i)
                dx = 20.0
                while dx <= A4_W - 20.0:
                    bg_shape.draw_circle(pymupdf.Point(dx, ry), 0.55)
                    bg_shape.finish(color=DOT_GRID_COLOR, fill=DOT_GRID_COLOR, width=0)
                    dx += self.rule_spacing

        bg_shape.commit()

        self.shape = self.page.new_shape()
        self.ctx.page = self.page
        self.ctx.shape = self.shape
        self.cur_rule = 0
        self.last_bottom_y = 0.0

    def ensure_space(self, pts_needed: float) -> None:
        if self.rule_y(self.cur_rule) + pts_needed > self.max_bottom_y:
            self._new_page()

    def ensure_lines(self, needed: int) -> None:
        self.ensure_space(needed * self.rule_spacing)

    def skip_lines(self, count: float = 1.0) -> None:
        self.cur_rule += max(1, int(round(count)))
        if self.cur_rule >= self.num_rules - 1:
            self._new_page()

    def write_node(
        self,
        node: MathNode,
        indent: float = 0.0,
        size: float = 9.4,
        centered: bool = False,
        x_override: Optional[float] = None,
        extra_gap_after: float = 0.0,
        margin_wander: float = 2.5,
        align_mode: str = 'auto',
    ) -> None:
        """Place node pinned onto horizontal rules (or centered across integer rule bands)."""
        w, asc, desc = node.measure(size, ctx=self.ctx)
        if x_override is not None:
            wand = self.rng.uniform(-1.5, 1.5)
            start_x = x_override + wand
            avail_w = self.x_right - start_x
        elif centered:
            avail_w = self.max_width - 16.0
            start_x = self.x_left + max(0.0, (self.max_width - w) * 0.5) + self.rng.uniform(-10.0, 10.0)
        else:
            wand = self.rng.uniform(-margin_wander, margin_wander)
            start_x = max(24.0, self.x_left + indent + wand)
            avail_w = self.x_right - start_x

        # Optional organic slip-of-the-pen cross-out on regular prose lines
        if (
            self.typos_inserted < self.typo_budget
            and not centered
            and x_override is None
            and indent < 16.0
            and (avail_w - w) > 48.0
        ):
            self._prose_lines_seen += 1
            if self._prose_lines_seen >= 2 and self.rng.random() < 0.42:
                patched = _try_inject_crossout(node, self.rng)
                if patched is not None:
                    pw, pasc, pdesc = patched.measure(size, ctx=self.ctx)
                    if pw <= avail_w - 6.0:
                        node = patched
                        w, asc, desc = pw, pasc, pdesc
                        self.typos_inserted += 1

        eff_size = size
        if w > avail_w and w > 0:
            eff_size = max(7.0, size * (avail_w / w))
            w, asc, desc = node.measure(eff_size, ctx=self.ctx)

        mode = align_mode
        if mode == 'auto':
            mode = 'block' if (asc + desc > self.rule_spacing * 1.38 and indent >= 16.0) else 'baseline'

        if mode == 'block':
            total_h = asc + desc
            span_rows = max(2, math.ceil((total_h + 12.0) / self.rule_spacing))
            r_top = max(0, self.cur_rule - 1)
            while r_top < self.num_rules and self.rule_y(r_top) + 4.5 < self.last_bottom_y:
                r_top += 1
            if (
                r_top + span_rows >= self.num_rules
                or self.rule_y(r_top) + 0.5 * span_rows * self.rule_spacing + 0.5 * total_h + 2.0 > self.max_bottom_y
            ):
                self._new_page()
                r_top = 0

            band_mid = self.rule_y(r_top) + 0.5 * span_rows * self.rule_spacing
            baseline_y = band_mid + 0.5 * (asc - desc) + self.rng.uniform(-0.5, 0.5)
            next_rule_base = r_top + span_rows
        else:
            r = self.cur_rule
            while r < self.num_rules and (
                self.rule_y(r) - asc < max(26.0, self.last_bottom_y + 2.5)
            ):
                r += 1
            if r >= self.num_rules or self.rule_y(r) + desc + 2.0 > self.max_bottom_y:
                self._new_page()
                r = 0
                while r < self.num_rules and self.rule_y(r) - asc < 28.0:
                    r += 1
            baseline_y = self.rule_y(r) - 0.6 + self.rng.uniform(-0.30, 0.30)
            next_rule_base = r + 1

        phase1 = self.rng.uniform(0.0, 2.0 * math.pi)
        phase2 = self.rng.uniform(0.0, 2.0 * math.pi)
        slope = self.rng.uniform(-0.0018, 0.0018)
        node.render(
            self.shape,
            start_x,
            baseline_y,
            eff_size,
            self.rng,
            line_wave_phase=phase1,
            line_slope=slope,
            line_origin_x=start_x,
            line_wave_phase2=phase2,
            ctx=self.ctx,
        )

        self.last_bottom_y = baseline_y + desc + (2.0 if mode == 'block' else 1.8)
        next_r = next_rule_base + int(round(extra_gap_after))
        while next_r < self.num_rules and self.rule_y(next_r) - 11.0 < self.last_bottom_y + 2.5:
            next_r += 1
        self.cur_rule = next_r
        if self.cur_rule >= self.num_rules:
            self._new_page()

    def write_problem_header(self, label: str, min_pts_after: float = 95.0, size: float = 13.0) -> None:
        self.ensure_space(min_pts_after)
        header = Text(label, bold_factor=1.12, slant=0.03)
        self.write_node(
            header,
            x_override=20.0,
            size=size,
            extra_gap_after=0.0,
            align_mode='baseline',
        )

    def save(self, out_path: str) -> int:
        if self.shape is not None:
            self.shape.commit()
            self.shape = None
        self.doc.save(out_path)
        n_pages = len(self.doc)
        self.doc.close()
        return n_pages
