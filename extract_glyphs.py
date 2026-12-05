"""
Module 2: Automatic glyph slicer, cyan/pink guide filter, and personal ink profiler.

Reads filled_template.pdf (or page images) plus optional patches/ directory,
aligns each page via 4 corner fiducial markers, strips cyan/pink template guides,
extracts tight transparent-background RGBA PNGs, and computes:
  - glyph_bank/<dirname>/var_k.png
  - glyph_metrics.json
  - ink_profile.json
"""

from __future__ import annotations
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pymupdf
from PIL import Image
from scipy import ndimage

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from engine.glyph_naming import normalize_token, token_to_dirname

SMALL_PUNCT_TOKENS = frozenset({'.', ',', ':', ';', "'", '"', '-', '·'})


def _load_pages_as_rgb(
    inputs: Sequence[str],
    dpi: int,
) -> List[np.ndarray]:
    pages: List[np.ndarray] = []
    scale = dpi / 72.0
    mat = pymupdf.Matrix(scale, scale)
    for path in inputs:
        ext = os.path.splitext(path)[1].lower()
        if ext == '.pdf':
            doc = pymupdf.open(path)
            for page in doc:
                pix = page.get_pixmap(matrix=mat, alpha=False)
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                if pix.n == 4:
                    arr = arr[:, :, :3]
                pages.append(arr.copy())
            doc.close()
        else:
            img = Image.open(path).convert('RGB')
            pages.append(np.asarray(img, dtype=np.uint8))
    return pages


def _detect_corner_fiducial(
    rgb: np.ndarray,
    corner: str,
    expected_xy: Tuple[float, float],
) -> Optional[Tuple[float, float]]:
    h, w = rgb.shape[:2]
    roi_w = int(round(w * 0.15))
    roi_h = int(round(h * 0.12))

    if corner == 'top_left':
        x0, y0, x1, y1 = 0, 0, roi_w, roi_h
    elif corner == 'top_right':
        x0, y0, x1, y1 = w - roi_w, 0, w, roi_h
    elif corner == 'bottom_left':
        x0, y0, x1, y1 = 0, h - roi_h, roi_w, h
    else:
        x0, y0, x1, y1 = w - roi_w, h - roi_h, w, h

    roi = rgb[y0:y1, x0:x1].astype(np.int16)
    cmax = roi.max(axis=2)
    cmin = roi.min(axis=2)
    mask = (cmax < 120) & ((cmax - cmin) < 55)

    labeled, n_comp = ndimage.label(mask)
    if n_comp == 0:
        return None

    min_dim = 0.008 * w
    max_dim = 0.060 * w
    exp_x = expected_xy[0] * (w / 2480.0)
    exp_y = expected_xy[1] * (h / 3508.0)

    best_score = -1.0
    best_centroid: Optional[Tuple[float, float]] = None

    slices = ndimage.find_objects(labeled)
    for comp_id, slc in enumerate(slices, start=1):
        if slc is None:
            continue
        sy, sx = slc
        bh = sy.stop - sy.start
        bw = sx.stop - sx.start
        if bw < min_dim or bh < min_dim or bw > max_dim or bh > max_dim:
            continue
        aspect = min(bw, bh) / max(bw, bh)
        if aspect < 0.65:
            continue
        sub = (labeled[slc] == comp_id)
        area = float(sub.sum())
        solidity = area / float(bw * bh)
        if solidity < 0.70:
            continue

        ys, xs = np.nonzero(sub)
        cx = float(x0 + sx.start + xs.mean())
        cy = float(y0 + sy.start + ys.mean())
        dist = float(np.hypot(cx - exp_x, cy - exp_y))
        score = (aspect * solidity * area) / (1.0 + 0.02 * dist)
        if score > best_score:
            best_score = score
            best_centroid = (cx, cy)

    return best_centroid


def _solve_perspective_coeffs(
    dst_pts: Sequence[Tuple[float, float]],
    src_pts: Sequence[Tuple[float, float]],
) -> Tuple[float, ...]:
    """
    Solve 8-parameter PIL PERSPECTIVE coefficients mapping output (u, v) -> input (x, y).
    """
    matrix_rows = []
    rhs = []
    for (u, v), (x, y) in zip(dst_pts, src_pts):
        matrix_rows.append([u, v, 1.0, 0.0, 0.0, 0.0, -u * x, -v * x])
        rhs.append(x)
        matrix_rows.append([0.0, 0.0, 0.0, u, v, 1.0, -u * y, -v * y])
        rhs.append(y)
    a = np.asarray(matrix_rows, dtype=np.float64)
    b = np.asarray(rhs, dtype=np.float64)
    coeffs = np.linalg.solve(a, b)
    return tuple(float(c) for c in coeffs)


def align_page_to_canonical(
    rgb: np.ndarray,
    fiducials_px: Dict[str, List[float]],
    page_px: Tuple[int, int],
) -> Tuple[np.ndarray, Dict[str, object]]:
    target_w, target_h = page_px
    corners = ('top_left', 'top_right', 'bottom_left', 'bottom_right')
    detected: Dict[str, Tuple[float, float]] = {}
    for c in corners:
        pt = _detect_corner_fiducial(rgb, c, tuple(fiducials_px[c]))
        if pt is not None:
            detected[c] = pt

    pil_img = Image.fromarray(rgb, mode='RGB')
    if len(detected) == 4:
        dst_pts = [tuple(fiducials_px[c]) for c in corners]
        src_pts = [detected[c] for c in corners]
        coeffs = _solve_perspective_coeffs(dst_pts, src_pts)
        aligned = pil_img.transform(
            (target_w, target_h),
            Image.Transform.PERSPECTIVE,
            coeffs,
            resample=Image.Resampling.BICUBIC,
            fillcolor=(255, 255, 255),
        )
        info = {
            'aligned': True,
            'fiducials_found': 4,
            'detected': {k: [round(v[0], 2), round(v[1], 2)] for k, v in detected.items()},
        }
        return np.asarray(aligned, dtype=np.uint8), info

    print(
        f'[WARN] Only {len(detected)}/4 fiducials detected ({list(detected.keys())}); '
        'falling back to bicubic resize without perspective correction.',
        file=sys.stderr,
    )
    resized = pil_img.resize((target_w, target_h), resample=Image.Resampling.BICUBIC)
    info = {
        'aligned': False,
        'fiducials_found': len(detected),
        'detected': {k: [round(v[0], 2), round(v[1], 2)] for k, v in detected.items()},
    }
    return np.asarray(resized, dtype=np.uint8), info


def _rgb_to_hsv_arrays(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    arr = rgb.astype(np.float32) / 255.0
    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    h = np.zeros_like(cmax)
    nz = delta > 1e-6
    mask_r = nz & (cmax == r)
    mask_g = nz & (cmax == g)
    mask_b = nz & (cmax == b)

    h[mask_r] = (60.0 * (((g[mask_r] - b[mask_r]) / delta[mask_r]) % 6.0))
    h[mask_g] = (60.0 * (((b[mask_g] - r[mask_g]) / delta[mask_g]) + 2.0))
    h[mask_b] = (60.0 * (((r[mask_b] - g[mask_b]) / delta[mask_b]) + 4.0))
    h = np.mod(h, 360.0)

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    v = cmax
    return h, s, v


def extract_ink_rgba(
    patch_rgb: np.ndarray,
    token: str,
) -> Optional[Tuple[Image.Image, Tuple[int, int, int, int]]]:
    """
    Strip cyan box borders & pink guide lines, isolate dark ink with soft anti-aliased alpha,
    remove tiny noise specks, and crop tightly with 2 px padding.
    Returns (PIL RGBA Image, (crop_x0, crop_y0, crop_x1, crop_y1) in patch coordinates) or None if empty.
    """
    h, s, v = _rgb_to_hsv_arrays(patch_rgb)
    rgb_i = patch_rgb.astype(np.int16)
    r_i, g_i, b_i = rgb_i[:, :, 0], rgb_i[:, :, 1], rgb_i[:, :, 2]

    cyan_mask = (
        ((h >= 165.0) & (h <= 232.0) & (s >= 0.12) & (v >= 0.44))
        | (((b_i - r_i) > 18) & ((g_i - r_i) > 8) & (v >= 0.46))
    )
    pink_mask = (
        (((h >= 292.0) | (h <= 24.0)) & (s >= 0.07) & (v >= 0.52) & ((r_i - g_i) > 10))
    )
    template_mask = cyan_mask | pink_mask

    luma = (0.299 * r_i + 0.587 * g_i + 0.114 * b_i).astype(np.float32)
    bg_candidates = luma[~template_mask]
    bg_luma = float(np.percentile(bg_candidates, 95)) if bg_candidates.size > 20 else 255.0
    bg_luma = max(215.0, min(255.0, bg_luma))

    denom = max(35.0, bg_luma - 90.0)
    raw_alpha = np.clip((bg_luma - 20.0 - luma) / denom, 0.0, 1.0) ** 0.85 * 255.0
    raw_alpha[template_mask] = 0.0
    raw_alpha[luma > (bg_luma - 24.0)] = 0.0

    #Suppress slight template border fringes right on outer 2 px edge if light/chromatic
    edge_band = np.zeros(raw_alpha.shape, dtype=bool)
    edge_band[:2, :] = True
    edge_band[-2:, :] = True
    edge_band[:, :2] = True
    edge_band[:, -2:] = True
    raw_alpha[edge_band & (luma > 135.0)] = 0.0

    # Connected-component speck removal
    min_cc_area = 5 if token in SMALL_PUNCT_TOKENS else 10
    fg_bin = raw_alpha > 45.0
    labeled, n_comp = ndimage.label(fg_bin)
    if n_comp > 0:
        counts = np.bincount(labeled.ravel())
        keep_ids = counts >= min_cc_area
        keep_ids[0] = False
        keep_mask = keep_ids[labeled]
        raw_alpha = np.where(keep_mask | (raw_alpha >= 95.0), raw_alpha, 0.0)
        # Re-check solid components
        labeled2, n_comp2 = ndimage.label(raw_alpha > 45.0)
        if n_comp2 > 0:
            counts2 = np.bincount(labeled2.ravel())
            keep_ids2 = counts2 >= min_cc_area
            keep_ids2[0] = False
            raw_alpha = np.where(keep_ids2[labeled2], raw_alpha, 0.0)

    solid_count = int((raw_alpha > 80.0).sum())
    min_solid = 6 if token in SMALL_PUNCT_TOKENS else 12
    if solid_count < min_solid:
        return None

    ys, xs = np.nonzero(raw_alpha > 20.0)
    if ys.size == 0:
        return None

    ph, pw = raw_alpha.shape
    pad = 2
    cy0 = max(0, int(ys.min()) - pad)
    cy1 = min(ph, int(ys.max()) + 1 + pad)
    cx0 = max(0, int(xs.min()) - pad)
    cx1 = min(pw, int(xs.max()) + 1 + pad)

    rgba = np.zeros((cy1 - cy0, cx1 - cx0, 4), dtype=np.uint8)
    rgba[:, :, :3] = patch_rgb[cy0:cy1, cx0:cx1]
    rgba[:, :, 3] = np.clip(np.round(raw_alpha[cy0:cy1, cx0:cx1]), 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, mode='RGBA'), (cx0, cy0, cx1, cy1)


def parse_patch_labels(labels_path: str) -> Dict[int, str]:
    """
    Parse patches/patch_labels.txt supporting either:
      - numbered lines: '1: ξ', '2 = ∂', '3 assuming'
      - sequential lines: one token per non-empty non-comment line (1..40)
    """
    mapping: Dict[int, str] = {}
    seq_slot = 1
    with open(labels_path, 'r', encoding='utf-8') as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith('#'):
                continue
            m = re.match(r'^(\d{1,2})\s*[:=,\t ]\s*(.+)$', line)
            if m:
                slot = int(m.group(1))
                tok = normalize_token(m.group(2).strip())
                if 1 <= slot <= 40 and tok:
                    mapping[slot] = tok
                    seq_slot = max(seq_slot, slot + 1)
            else:
                tok = normalize_token(line)
                if 1 <= seq_slot <= 40 and tok:
                    mapping[seq_slot] = tok
                    seq_slot += 1
    return mapping


def _estimate_stroke_width_px(alpha: np.ndarray) -> Optional[float]:
    fg = alpha > 110
    if int(fg.sum()) < 15:
        return None
    edt = ndimage.distance_transform_edt(fg)
    local_max = ndimage.maximum_filter(edt, size=3)
    ridge = edt[(edt == local_max) & (edt >= 0.75)]
    if ridge.size < 5:
        ridge = edt[fg & (edt >= 0.75)]
    if ridge.size == 0:
        return None
    return float(2.0 * np.median(ridge))


def _estimate_slant_deg(alpha: np.ndarray) -> Optional[float]:
    h, w = alpha.shape
    if h < 18 or w < 6:
        return None
    fg = (alpha > 110).astype(np.float32)
    if float(fg.sum()) < 40.0:
        return None
    cy_grid = np.arange(h, dtype=np.float32)[:, None] - (h * 0.5)
    angles = np.arange(-24.0, 30.5, 0.5)
    best_angle = 0.0
    best_score = -1.0
    ys, xs = np.nonzero(fg > 0.5)
    cy_pts = ys.astype(np.float32) - (h * 0.5)
    cx_pts = xs.astype(np.float32)
    w_pad = w + int(math_ceil := int(np.ceil(h * 0.6))) * 2
    for ang in angles:
        shear = np.tan(np.radians(ang))
        shifted_x = np.round(cx_pts + shear * cy_pts + math_ceil).astype(np.int32)
        valid = (shifted_x >= 0) & (shifted_x < w_pad)
        hist = np.bincount(shifted_x[valid], minlength=w_pad).astype(np.float32)
        score = float((hist ** 2).sum())
        if score > best_score:
            best_score = score
            best_angle = float(ang)
    return best_angle


def compute_ink_profile(
    glyph_records: List[dict],
    base_dir: str,
    default_x_height_px: float = 54.0,
) -> dict:
    stroke_widths: List[float] = []
    slants: List[float] = []
    rgb_samples: List[np.ndarray] = []
    lc_x_heights: List[float] = []

    lc_x_tokens = set('acemnorsuvwxz')

    for rec in glyph_records:
        img_path = os.path.join(base_dir, rec['file'])
        if not os.path.exists(img_path):
            continue
        arr = np.asarray(Image.open(img_path).convert('RGBA'))
        alpha = arr[:, :, 3]
        sw = _estimate_stroke_width_px(alpha)
        if sw is not None:
            stroke_widths.append(sw)

        tok = rec['token']
        if len(tok) == 1 and (tok.isalnum() or tok in 'θφλ∂ζξ'):
            sl = _estimate_slant_deg(alpha)
            if sl is not None:
                slants.append(sl)

        if tok in lc_x_tokens and rec['baseline_from_top_px'] > 10.0:
            lc_x_heights.append(float(rec['baseline_from_top_px']))

        core = alpha > 180
        if int(core.sum()) >= 10:
            pts = arr[:, :, :3][core]
            if len(pts) > 300:
                step = max(1, len(pts) // 300)
                pts = pts[::step]
            rgb_samples.append(pts)

    med_sw = float(np.median(stroke_widths)) if stroke_widths else 5.2
    med_slant = float(np.median(slants)) if slants else 4.0
    if rgb_samples:
        all_rgb = np.vstack(rgb_samples)
        med_rgb = [int(round(float(np.median(all_rgb[:, c])))) for c in range(3)]
    else:
        med_rgb = [26, 28, 32]

    med_xh = float(np.median(lc_x_heights)) if len(lc_x_heights) >= 5 else float(default_x_height_px)
    med_xh = max(24.0, min(90.0, med_xh))

    return {
        'median_stroke_width_px': round(med_sw, 2),
        'slant_angle_deg': round(med_slant, 2),
        'ink_color_rgb': med_rgb,
        'ink_color_norm': [round(c / 255.0, 4) for c in med_rgb],
        'ink_color_hex': '#{:02X}{:02X}{:02X}'.format(*med_rgb),
        'x_height_px': round(med_xh, 2),
        'stroke_width_ratio': round(med_sw / med_xh, 4),
        'sample_count': len(glyph_records),
    }


def _next_variant_index(token_dir: str) -> int:
    if not os.path.isdir(token_dir):
        return 1
    max_idx = 0
    for fn in os.listdir(token_dir):
        m = re.match(r'^var_(\d+)\.png$', fn)
        if m:
            max_idx = max(max_idx, int(m.group(1)))
    return max_idx + 1


def _process_boxes_on_page(
    aligned_rgb: np.ndarray,
    boxes: List[dict],
    token_override: Optional[Dict[int, str]],
    out_dir: str,
    base_dir: str,
    append_variants: bool,
    debug_img: Optional[Image.Image] = None,
) -> List[dict]:
    records: List[dict] = []
    h_img, w_img = aligned_rgb.shape[:2]

    for box in boxes:
        if token_override is not None:
            slot = box.get('slot')
            tok = token_override.get(slot)
            if not tok:
                continue
        else:
            tok = box.get('token')
            if not tok:
                continue

        tok = normalize_token(tok)
        dirname = token_to_dirname(tok)
        x0, y0, x1, y1 = [int(v) for v in box['rect_px']]
        x0 = max(0, min(w_img - 1, x0))
        y0 = max(0, min(h_img - 1, y0))
        x1 = max(x0 + 1, min(w_img, x1))
        y1 = max(y0 + 1, min(h_img, y1))

        patch_rgb = aligned_rgb[y0:y1, x0:x1]
        extracted = extract_ink_rgba(patch_rgb, tok)
        if extracted is None:
            continue

        glyph_img, (cx0, cy0, cx1, cy1) = extracted
        token_dir = os.path.join(out_dir, dirname)
        os.makedirs(token_dir, exist_ok=True)

        if append_variants:
            v_idx = _next_variant_index(token_dir)
        else:
            v_idx = box.get('variant_index') or _next_variant_index(token_dir)

        out_png = os.path.join(token_dir, f'var_{v_idx}.png')
        glyph_img.save(out_png)

        crop_top_abs = y0 + cy0
        bl_y_px = float(box['baseline_y_px'])
        baseline_from_top_px = bl_y_px - float(crop_top_abs)
        baseline_offset = float(glyph_img.height) - baseline_from_top_px

        rel_file = os.path.relpath(out_png, base_dir).replace('\\', '/')
        records.append(
            {
                'token': tok,
                'dirname': dirname,
                'variant_index': v_idx,
                'file': rel_file,
                'width': glyph_img.width,
                'height': glyph_img.height,
                'baseline_from_top_px': round(baseline_from_top_px, 2),
                'baseline_offset': round(baseline_offset, 2),
                'x_height_px': float(box['box_x_height_px']),
            }
        )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Extract personal handwriting slices and ink profile from filled template PDF/images.'
    )
    parser.add_argument(
        '--input',
        nargs='*',
        default=['filled_template.pdf'],
        help='Filled sampling template PDF or ordered page image paths (default: filled_template.pdf).',
    )
    parser.add_argument('--layout', default='template_layout.json', help='Path to template_layout.json.')
    parser.add_argument('--out-dir', default='glyph_bank', help='Output directory for RGBA glyph slices.')
    parser.add_argument('--metrics-out', default='glyph_metrics.json', help='Output path for glyph_metrics.json.')
    parser.add_argument('--profile-out', default='ink_profile.json', help='Output path for ink_profile.json.')
    parser.add_argument('--patches-dir', default='patches', help='Optional hot-patch directory containing patch PDF/images + patch_labels.txt.')
    parser.add_argument('--patches-only', action='store_true', help='Only process patches/ and merge into existing glyph_metrics.json.')
    parser.add_argument('--save-debug', default=None, help='Optional directory to save aligned debug page PNGs.')
    args = parser.parse_args()

    with open(args.layout, 'r', encoding='utf-8') as f:
        layout = json.load(f)

    dpi = int(layout['dpi'])
    page_px = (int(layout['page_px'][0]), int(layout['page_px'][1]))
    fiducials_px = layout['fiducials_px']
    base_dir = os.path.dirname(os.path.abspath(args.metrics_out))

    os.makedirs(args.out_dir, exist_ok=True)
    if args.save_debug:
        os.makedirs(args.save_debug, exist_ok=True)

    all_records: List[dict] = []
    if args.patches_only and os.path.exists(args.metrics_out):
        with open(args.metrics_out, 'r', encoding='utf-8') as f:
            prev = json.load(f)
        for tok, info in prev.get('tokens', {}).items():
            for var in info.get('variants', []):
                all_records.append({'token': tok, 'dirname': info['dirname'], **var})

    # 1. Process main filled template
    if not args.patches_only:
        missing_inputs = [p for p in args.input if not os.path.exists(p)]
        if missing_inputs:
            print(
                f'[ERROR] Input file(s) not found: {missing_inputs}\n'
                'Please fill sampling_template.pdf and save it as filled_template.pdf (or pass --input <path>).',
                file=sys.stderr,
            )
            sys.exit(1)

        raw_pages = _load_pages_as_rgb(args.input, dpi=dpi)
        tpl_pages = layout['sampling_template']['pages']
        if len(raw_pages) < len(tpl_pages):
            print(
                f'[ERROR] Expected {len(tpl_pages)} pages in {args.input}, got {len(raw_pages)}.',
                file=sys.stderr,
            )
            sys.exit(1)

        for idx, page_spec in enumerate(tpl_pages):
            aligned_rgb, info = align_page_to_canonical(raw_pages[idx], fiducials_px, page_px)
            print(
                f"Page {page_spec['page']}: aligned={info['aligned']} "
                f"(fiducials={info['fiducials_found']}/4)"
            )
            if args.save_debug:
                Image.fromarray(aligned_rgb).save(
                    os.path.join(args.save_debug, f"aligned_sampling_p{page_spec['page']}.png")
                )
            recs = _process_boxes_on_page(
                aligned_rgb,
                page_spec['boxes'],
                token_override=None,
                out_dir=args.out_dir,
                base_dir=base_dir,
                append_variants=False,
            )
            all_records.extend(recs)
            print(f"  -> Extracted {len(recs)} non-empty glyphs from page {page_spec['page']}")

    # 2. Process optional patches/ directory
    if args.patches_dir and os.path.isdir(args.patches_dir):
        labels_path = os.path.join(args.patches_dir, 'patch_labels.txt')
        patch_files = sorted(
            os.path.join(args.patches_dir, fn)
            for fn in os.listdir(args.patches_dir)
            if os.path.splitext(fn)[1].lower() in ('.pdf', '.png', '.jpg', '.jpeg')
        )
        if patch_files and os.path.exists(labels_path):
            slot_map = parse_patch_labels(labels_path)
            patch_pages = _load_pages_as_rgb(patch_files, dpi=dpi)
            patch_boxes = layout['patch_template']['boxes']
            for p_idx, prgb in enumerate(patch_pages, start=1):
                aligned_rgb, info = align_page_to_canonical(prgb, fiducials_px, page_px)
                print(
                    f"Patch page {p_idx}: aligned={info['aligned']} "
                    f"(fiducials={info['fiducials_found']}/4)"
                )
                if args.save_debug:
                    Image.fromarray(aligned_rgb).save(
                        os.path.join(args.save_debug, f'aligned_patch_p{p_idx}.png')
                    )
                recs = _process_boxes_on_page(
                    aligned_rgb,
                    patch_boxes,
                    token_override=slot_map,
                    out_dir=args.out_dir,
                    base_dir=base_dir,
                    append_variants=True,
                )
                all_records.extend(recs)
                print(f'  -> Extracted {len(recs)} patch glyphs')

    if not all_records:
        print('[WARN] No non-empty glyphs were extracted. Check input ink darkness or box alignment.', file=sys.stderr)

    # Group metrics by token
    grouped: Dict[str, List[dict]] = defaultdict(list)
    for rec in all_records:
        grouped[rec['token']].append(rec)

    tokens_json: Dict[str, dict] = {}
    for tok, items in sorted(grouped.items(), key=lambda kv: kv[0]):
        items_sorted = sorted(items, key=lambda r: r['variant_index'])
        tokens_json[tok] = {
            'dirname': items_sorted[0]['dirname'],
            'variants': [
                {
                    'variant_index': it['variant_index'],
                    'file': it['file'],
                    'width': it['width'],
                    'height': it['height'],
                    'baseline_from_top_px': it['baseline_from_top_px'],
                    'baseline_offset': it['baseline_offset'],
                    'x_height_px': it['x_height_px'],
                }
                for it in items_sorted
            ],
        }

    default_xh = 54.0
    if layout['sampling_template']['pages'][0]['boxes']:
        default_xh = float(layout['sampling_template']['pages'][0]['boxes'][0]['box_x_height_px'])

    metrics_payload = {
        'dpi': dpi,
        'total_tokens': len(tokens_json),
        'total_variants': len(all_records),
        'tokens': tokens_json,
    }
    with open(args.metrics_out, 'w', encoding='utf-8') as f:
        json.dump(metrics_payload, f, ensure_ascii=False, indent=2)

    profile = compute_ink_profile(all_records, base_dir=base_dir, default_x_height_px=default_xh)
    with open(args.profile_out, 'w', encoding='utf-8') as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)

    print(f'Saved {args.metrics_out} ({len(tokens_json)} tokens, {len(all_records)} variants)')
    print(f'Saved {args.profile_out}: {json.dumps(profile, ensure_ascii=False)}')


if __name__ == '__main__':
    main()
