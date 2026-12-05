"""
Module 3.4: Stylized handwriting fallback renderer.

When a token is absent from the user's personal glyph_bank, renders it using
a cursive/handwriting TTF font and transforms it to match ink_profile.json:
  1. Calibrated x-height scaling
  2. Morphological stroke-width matching (EDT dilation / conservative erosion)
  3. Slant angle matching
  4. Per-variant low-frequency Gaussian elastic distortion
  5. Ink color unification and tight alpha cropping with baseline metrics
"""

from __future__ import annotations
from dataclasses import dataclass
import io
import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage


@dataclass
class InkProfile:
    median_stroke_width_px: float = 5.2
    slant_angle_deg: float = 4.0
    ink_color_rgb: Tuple[int, int, int] = (26, 28, 32)
    ink_color_norm: Tuple[float, float, float] = (26 / 255.0, 28 / 255.0, 32 / 255.0)
    x_height_px: float = 54.0
    stroke_width_ratio: float = 0.096

    @classmethod
    def from_dict(cls, data: dict) -> 'InkProfile':
        rgb = tuple(int(c) for c in data.get('ink_color_rgb', [26, 28, 32])[:3])
        norm = tuple(float(c) for c in data.get('ink_color_norm', [c / 255.0 for c in rgb])[:3])
        xh = float(data.get('x_height_px', 54.0))
        sw = float(data.get('median_stroke_width_px', 5.2))
        ratio = float(data.get('stroke_width_ratio', sw / max(1.0, xh)))
        return cls(
            median_stroke_width_px=sw,
            slant_angle_deg=float(data.get('slant_angle_deg', 4.0)),
            ink_color_rgb=rgb,  # type: ignore[arg-type]
            ink_color_norm=norm,  # type: ignore[arg-type]
            x_height_px=xh,
            stroke_width_ratio=ratio,
        )


@dataclass
class GlyphSlice:
    token: str
    width: int
    height: int
    baseline_from_top_px: float
    baseline_offset: float
    x_height_px: float
    image: Image.Image
    is_fallback: bool = False
    variant_id: str = 'var_1'
    _png_bytes_cache: Optional[bytes] = None

    def to_png_bytes(self) -> bytes:
        if self._png_bytes_cache is None:
            buf = io.BytesIO()
            self.image.save(buf, format='PNG')
            self._png_bytes_cache = buf.getvalue()
        return self._png_bytes_cache


def _discover_font_cascade(explicit_font: Optional[str] = None) -> List[str]:
    paths: List[str] = []
    if explicit_font and os.path.exists(explicit_font):
        paths.append(explicit_font)

    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    assets_fonts = os.path.join(project_root, 'assets', 'fonts')
    if os.path.isdir(assets_fonts):
        for fn in sorted(os.listdir(assets_fonts)):
            if os.path.splitext(fn)[1].lower() in ('.ttf', '.otf'):
                paths.append(os.path.join(assets_fonts, fn))

    sys_candidates = [
        r'C:\Windows\Fonts\segoesc.ttf',
        r'C:\Windows\Fonts\segoepr.ttf',
        r'C:\Windows\Fonts\Inkfree.ttf',
        r'C:\Windows\Fonts\MISTRAL.TTF',
        r'C:\Windows\Fonts\segoeui.ttf',
        r'C:\Windows\Fonts\arial.ttf',
        '/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf',
        '/Library/Fonts/Bradley Hand Bold.ttf',
        '/System/Library/Fonts/Supplemental/Arial.ttf',
        '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
        '/System/Library/Fonts/Supplemental/ChalkboardSE.ttc',
        '/System/Library/Fonts/Noteworthy.ttc',
        '/System/Library/Fonts/Helvetica.ttc',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    for cand in sys_candidates:
        if os.path.exists(cand) and cand not in paths:
            paths.append(cand)
    return paths


def _measure_mask_stroke_width(fg_mask: np.ndarray) -> Optional[float]:
    if int(fg_mask.sum()) < 12:
        return None
    edt = ndimage.distance_transform_edt(fg_mask)
    local_max = ndimage.maximum_filter(edt, size=3)
    ridge = edt[(edt == local_max) & (edt >= 0.75)]
    if ridge.size < 4:
        ridge = edt[fg_mask & (edt >= 0.75)]
    if ridge.size == 0:
        return None
    return float(2.0 * np.median(ridge))


def _measure_mask_slant_deg(fg_mask: np.ndarray) -> float:
    h, w = fg_mask.shape
    if h < 18 or w < 6 or int(fg_mask.sum()) < 35:
        return 0.0
    ys, xs = np.nonzero(fg_mask)
    cy_pts = ys.astype(np.float32) - (h * 0.5)
    cx_pts = xs.astype(np.float32)
    pad = int(math.ceil(h * 0.6))
    w_pad = w + 2 * pad
    best_ang = 0.0
    best_score = -1.0
    for ang in np.arange(-24.0, 28.5, 1.0):
        shear = math.tan(math.radians(float(ang)))
        sx = np.round(cx_pts + shear * cy_pts + pad).astype(np.int32)
        valid = (sx >= 0) & (sx < w_pad)
        hist = np.bincount(sx[valid], minlength=w_pad).astype(np.float32)
        score = float((hist ** 2).sum())
        if score > best_score:
            best_score = score
            best_ang = float(ang)
    return best_ang


class FallbackGlyphRenderer:
    """Synthesize handwriting-matched fallback slices for missing tokens."""

    def __init__(self, ink_profile: InkProfile, font_path: Optional[str] = None):
        self.profile = ink_profile
        self.font_cascade = _discover_font_cascade(font_path)
        self._fitz_fonts: Dict[str, pymupdf.Font] = {}
        self._pil_fonts: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}
        self._x_height_px_size_cache: Dict[str, int] = {}
        self._variant_cache: Dict[str, List[GlyphSlice]] = {}

        for fp in self.font_cascade:
            try:
                self._fitz_fonts[fp] = pymupdf.Font(fontfile=fp)
            except Exception:
                pass

    def _pick_font_for_token(self, token: str) -> Optional[str]:
        for fp in self.font_cascade:
            ff = self._fitz_fonts.get(fp)
            if ff is None:
                continue
            if all(ff.has_glyph(ord(ch)) for ch in token):
                return fp
        return self.font_cascade[0] if self.font_cascade else None

    def _get_calibrated_pil_font(self, font_path: str) -> ImageFont.FreeTypeFont:
        if font_path not in self._x_height_px_size_cache:
            probe = ImageFont.truetype(font_path, 100)
            tmp = Image.new('L', (160, 160), 0)
            draw = ImageDraw.Draw(tmp)
            bbox = draw.textbbox((40, 120), 'x', font=probe, anchor='ls')
            measured_xh = max(14.0, float(bbox[3] - bbox[1]))
            cal_size = max(18, int(round(100.0 * (self.profile.x_height_px / measured_xh))))
            self._x_height_px_size_cache[font_path] = cal_size

        sz = self._x_height_px_size_cache[font_path]
        key = (font_path, sz)
        if key not in self._pil_fonts:
            self._pil_fonts[key] = ImageFont.truetype(font_path, sz)
        return self._pil_fonts[key]

    def _render_base_alpha_and_baseline(self, token: str) -> Tuple[np.ndarray, float]:
        fp = self._pick_font_for_token(token)
        if fp is None:
            # Ultimate geometric placeholder if no system font exists
            arr = np.zeros((32, 32), dtype=np.float32)
            arr[4:28, 4:8] = 255.0
            arr[4:28, 24:28] = 255.0
            arr[4:8, 4:28] = 255.0
            arr[24:28, 4:28] = 255.0
            return arr, 28.0

        pil_font = self._get_calibrated_pil_font(fp)
        probe_img = Image.new('L', (16, 16), 0)
        probe_draw = ImageDraw.Draw(probe_img)
        bx0, by0, bx1, by1 = probe_draw.textbbox((0, 0), token, font=pil_font, anchor='ls')

        pad = 28
        cw = max(32, int(math.ceil(bx1 - bx0)) + 2 * pad)
        ch = max(32, int(math.ceil(by1 - by0)) + 2 * pad)
        origin_x = pad - bx0
        baseline_y = pad - by0

        canvas = Image.new('L', (cw, ch), 0)
        draw = ImageDraw.Draw(canvas)
        draw.text((origin_x, baseline_y), token, fill=255, font=pil_font, anchor='ls')
        return np.asarray(canvas, dtype=np.float32), float(baseline_y)

    def _match_stroke_width(self, alpha: np.ndarray) -> np.ndarray:
        fg = alpha > 110.0
        cur_sw = _measure_mask_stroke_width(fg)
        if cur_sw is None or cur_sw < 0.8:
            return alpha

        target_sw = self.profile.median_stroke_width_px
        delta = (target_sw - cur_sw) * 0.5
        if delta > 0.35:
            edt_bg = ndimage.distance_transform_edt(~fg)
            soft_dil = np.clip(1.0 - (edt_bg - delta) / 1.15, 0.0, 1.0) * 255.0
            out = np.maximum(alpha, soft_dil)
            return ndimage.gaussian_filter(out, sigma=0.40)
        if delta < -0.35:
            edt_fg = ndimage.distance_transform_edt(fg)
            erode_amt = min(abs(delta), cur_sw * 0.32)
            eroded = np.clip((edt_fg - erode_amt) / 1.05, 0.0, 1.0) * 255.0
            return np.minimum(alpha, eroded)
        return alpha

    def _match_slant(self, alpha: np.ndarray, baseline_y: float) -> np.ndarray:
        fg = alpha > 110.0
        cur_slant = _measure_mask_slant_deg(fg)
        delta_deg = max(-18.0, min(18.0, self.profile.slant_angle_deg - cur_slant))
        if abs(delta_deg) < 1.2:
            return alpha

        shear = math.tan(math.radians(delta_deg))
        h, w = alpha.shape
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        src_x = xx - shear * (baseline_y - yy)
        return ndimage.map_coordinates(alpha, [yy, src_x], order=1, mode='constant', cval=0.0)

    def _elastic_distort(self, alpha: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        h, w = alpha.shape
        noise_x = rng.normal(0.0, 1.0, size=(h, w)).astype(np.float32)
        noise_y = rng.normal(0.0, 1.0, size=(h, w)).astype(np.float32)
        dx = ndimage.gaussian_filter(noise_x, sigma=7.5)
        dy = ndimage.gaussian_filter(noise_y, sigma=7.5)

        dx_std = float(dx.std()) or 1.0
        dy_std = float(dy.std()) or 1.0
        amp = max(1.1, min(2.2, self.profile.x_height_px * 0.032))
        dx = (dx / dx_std) * amp
        dy = (dy / dy_std) * (amp * 0.85)

        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        warped = ndimage.map_coordinates(
            alpha,
            [yy + dy, xx + dx],
            order=1,
            mode='constant',
            cval=0.0,
        )
        return np.clip(warped, 0.0, 255.0)

    def synthesize_variants(
        self,
        token: str,
        n_variants: int = 3,
        seed: int = 20261204,
    ) -> List[GlyphSlice]:
        if token in self._variant_cache:
            return self._variant_cache[token]

        base_alpha, base_y = self._render_base_alpha_and_baseline(token)
        matched_sw = self._match_stroke_width(base_alpha)
        matched_slant = self._match_slant(matched_sw, base_y)

        token_seed = seed ^ (sum((i + 1) * ord(ch) for i, ch in enumerate(token)) * 2654435761)
        rng = np.random.default_rng(token_seed & 0xFFFFFFFF)

        r_col, g_col, b_col = self.profile.ink_color_rgb
        variants: List[GlyphSlice] = []
        for idx in range(1, n_variants + 1):
            distorted = self._elastic_distort(matched_slant, rng)
            ys, xs = np.nonzero(distorted > 18.0)
            if ys.size == 0:
                ys, xs = np.nonzero(base_alpha > 18.0)
                distorted = base_alpha
            if ys.size == 0:
                rgba = np.zeros((16, 12, 4), dtype=np.uint8)
                img = Image.fromarray(rgba, mode='RGBA')
                variants.append(
                    GlyphSlice(
                        token=token,
                        width=12,
                        height=16,
                        baseline_from_top_px=12.0,
                        baseline_offset=4.0,
                        x_height_px=self.profile.x_height_px,
                        image=img,
                        is_fallback=True,
                        variant_id=f'fb_{idx}',
                    )
                )
                continue

            h, w = distorted.shape
            pad = 2
            cy0 = max(0, int(ys.min()) - pad)
            cy1 = min(h, int(ys.max()) + 1 + pad)
            cx0 = max(0, int(xs.min()) - pad)
            cx1 = min(w, int(xs.max()) + 1 + pad)

            rgba = np.zeros((cy1 - cy0, cx1 - cx0, 4), dtype=np.uint8)
            rgba[:, :, 0] = r_col
            rgba[:, :, 1] = g_col
            rgba[:, :, 2] = b_col
            rgba[:, :, 3] = np.clip(np.round(distorted[cy0:cy1, cx0:cx1]), 0, 255).astype(np.uint8)
            img = Image.fromarray(rgba, mode='RGBA')

            bl_from_top = base_y - float(cy0)
            bl_offset = float(img.height) - bl_from_top
            variants.append(
                GlyphSlice(
                    token=token,
                    width=img.width,
                    height=img.height,
                    baseline_from_top_px=round(bl_from_top, 2),
                    baseline_offset=round(bl_offset, 2),
                    x_height_px=self.profile.x_height_px,
                    image=img,
                    is_fallback=True,
                    variant_id=f'fb_{idx}',
                )
            )

        self._variant_cache[token] = variants
        return variants
