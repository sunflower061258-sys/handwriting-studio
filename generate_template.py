"""
Module 1: Printable/fillable A4 300-DPI sampling & hot-patch template generator.

Generates:
  - sampling_template.pdf  (2 pages A4: lowercase, uppercase, digits, math/Greek symbols, words/stems)
  - patch_template.pdf     (1 page A4: 40 numbered blank boxes for missing tokens)
  - template_layout.json   (canonical coordinates, guide ratios, and token metadata)
"""

from __future__ import annotations
import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import pymupdf

PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from engine.glyph_naming import STEM_TOKENS, token_to_dirname

DPI = 300
A4_W = 595.28
A4_H = 841.89
PX_PER_PT = DPI / 72.0
PAGE_PX_W = int(round(A4_W * PX_PER_PT))  # 2480
PAGE_PX_H = int(round(A4_H * PX_PER_PT))  # 3508

CYAN_HEX = '#7FD4F0'
PINK_HEX = '#F7B6CF'
CYAN_RGB = (127 / 255.0, 212 / 255.0, 240 / 255.0)
PINK_RGB = (247 / 255.0, 182 / 255.0, 207 / 255.0)
FIDUCIAL_RGB = (0.0, 0.0, 0.0)

FIDUCIAL_SIZE_PT = 14.0
FIDUCIAL_CENTERS_PT: Dict[str, Tuple[float, float]] = {
    'top_left': (24.0, 24.0),
    'top_right': (A4_W - 24.0, 24.0),
    'bottom_left': (24.0, A4_H - 24.0),
    'bottom_right': (A4_W - 24.0, A4_H - 24.0),
}

BOX_H_PT = 36.0
X_HEIGHT_RATIO = 0.36
BASELINE_RATIO = 0.72

MATH_SYMBOLS = [
    'ω', 'θ', 'φ', 'π', 'Δ', '∂', 'ζ', 'ξ', 'λ', 'μ', 'σ', 'τ',
    '≈', '±', '≤', '≥', '∞', '+', '-', '=', ':', ',', '.',
]

CURSIVE_WORDS_SHORT = [
    'the', 'and', 'of', 'to', 'in', 'is', 'are', 'for', 'For', 'From',
    'with', 'With', 'sin', 'cos', 'tan', 'det', 'rad', 'state', 'mode',
    'ing', 'tion',
]

CURSIVE_WORDS_WIDE = [
    'Assuming', 'motion', 'steady', 'matrix',
]


def _resolve_ui_font() -> Tuple[str, Optional[str]]:
    candidates = [
        r'C:\Windows\Fonts\segoeui.ttf',
        r'C:\Windows\Fonts\arial.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
        '/System/Library/Fonts/Supplemental/Arial.ttf',
        '/System/Library/Fonts/Helvetica.ttc',
    ]
    for path in candidates:
        if os.path.exists(path):
            return ('ui', path)
    return ('helv', None)


def _draw_fiducials(page: pymupdf.Page) -> None:
    shape = page.new_shape()
    half = FIDUCIAL_SIZE_PT * 0.5
    for cx, cy in FIDUCIAL_CENTERS_PT.values():
        rect = pymupdf.Rect(cx - half, cy - half, cx + half, cy + half)
        shape.draw_rect(rect)
        shape.finish(color=None, fill=FIDUCIAL_RGB)
    shape.commit()


def _draw_header(
    page: pymupdf.Page,
    fontname: str,
    title: str,
    subtitle: str,
) -> None:
    page.insert_text(
        pymupdf.Point(40.0, 29.0),
        title,
        fontname=fontname,
        fontsize=10.0,
        color=CYAN_RGB,
    )
    page.insert_text(
        pymupdf.Point(40.0, 41.0),
        subtitle,
        fontname=fontname,
        fontsize=7.2,
        color=CYAN_RGB,
    )


def _draw_box_with_guides(
    shape: pymupdf.Shape,
    page: pymupdf.Page,
    fontname: str,
    x0: float,
    y0: float,
    w: float,
    h: float,
    label: str,
    label_h: float,
    label_fontsize: float,
) -> Tuple[float, float]:
    # Cyan label centered slightly above box
    text_y = y0 - 2.2
    tw = pymupdf.get_text_length(label, fontname=fontname, fontsize=label_fontsize) if fontname == 'helv' else len(label) * label_fontsize * 0.48
    try:
        font_obj = _FONT_CACHE.get(fontname)
        if font_obj is not None:
            tw = font_obj.text_length(label, fontsize=label_fontsize)
    except Exception:
        pass
    tx = max(x0, x0 + (w - tw) * 0.5)
    page.insert_text(
        pymupdf.Point(tx, text_y),
        label,
        fontname=fontname,
        fontsize=label_fontsize,
        color=CYAN_RGB,
    )

    # Cyan border
    shape.draw_rect(pymupdf.Rect(x0, y0, x0 + w, y0 + h))
    shape.finish(color=CYAN_RGB, width=0.80)

    # Pink dashed x-height & baseline guides
    xh_y = y0 + h * X_HEIGHT_RATIO
    bl_y = y0 + h * BASELINE_RATIO
    shape.draw_line(pymupdf.Point(x0 + 1.0, xh_y), pymupdf.Point(x0 + w - 1.0, xh_y))
    shape.finish(color=PINK_RGB, width=0.58, dashes='[3 2] 0')
    shape.draw_line(pymupdf.Point(x0 + 1.0, bl_y), pymupdf.Point(x0 + w - 1.0, bl_y))
    shape.finish(color=PINK_RGB, width=0.65, dashes='[3 2] 0')
    return xh_y, bl_y


_FONT_CACHE: Dict[str, pymupdf.Font] = {}


def _register_page_font(page: pymupdf.Page, fontname: str, fontfile: Optional[str]) -> str:
    if fontfile is not None:
        page.insert_font(fontname=fontname, fontfile=fontfile)
        if fontname not in _FONT_CACHE:
            _FONT_CACHE[fontname] = pymupdf.Font(fontfile=fontfile)
        return fontname
    return 'helv'


def _make_box_record(
    box_id: str,
    page_num: int,
    token: Optional[str],
    variant_index: Optional[int],
    kind: str,
    rect_pt: Tuple[float, float, float, float],
    xh_y_pt: float,
    bl_y_pt: float,
    slot: Optional[int] = None,
) -> dict:
    x0, y0, x1, y1 = rect_pt
    rec = {
        'id': box_id,
        'page': page_num,
        'kind': kind,
        'rect_pt': [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)],
        'rect_px': [
            int(round(x0 * PX_PER_PT)),
            int(round(y0 * PX_PER_PT)),
            int(round(x1 * PX_PER_PT)),
            int(round(y1 * PX_PER_PT)),
        ],
        'x_height_y_pt': round(xh_y_pt, 3),
        'baseline_y_pt': round(bl_y_pt, 3),
        'x_height_y_px': round(xh_y_pt * PX_PER_PT, 2),
        'baseline_y_px': round(bl_y_pt * PX_PER_PT, 2),
        'box_x_height_px': round((bl_y_pt - xh_y_pt) * PX_PER_PT, 2),
    }
    if token is not None:
        rec['token'] = token
        rec['dirname'] = token_to_dirname(token)
    if variant_index is not None:
        rec['variant_index'] = variant_index
    if slot is not None:
        rec['slot'] = slot
    return rec


def _layout_grid_section(
    page: pymupdf.Page,
    shape: pymupdf.Shape,
    fontname: str,
    page_num: int,
    start_y: float,
    section_title: str,
    items: List[Tuple[str, int, str]],
    cols: int,
    margin_x: float = 30.0,
    gap_x: float = 3.5,
    box_h: float = BOX_H_PT,
    label_h: float = 8.5,
    gap_y: float = 4.5,
    label_fontsize: float = 6.8,
) -> Tuple[float, List[dict]]:
    page.insert_text(
        pymupdf.Point(margin_x, start_y + 9.0),
        section_title,
        fontname=fontname,
        fontsize=8.2,
        color=CYAN_RGB,
    )
    y_cursor = start_y + 14.0
    usable_w = A4_W - 2.0 * margin_x
    cell_w = (usable_w - (cols - 1) * gap_x) / cols

    expanded: List[Tuple[str, int, str]] = []
    for tok, reps, kind in items:
        for v_idx in range(1, reps + 1):
            expanded.append((tok, v_idx, kind))

    records: List[dict] = []
    for idx, (tok, v_idx, kind) in enumerate(expanded):
        r = idx // cols
        c = idx % cols
        x0 = margin_x + c * (cell_w + gap_x)
        box_y0 = y_cursor + r * (label_h + box_h + gap_y) + label_h
        lbl = f'{tok} ({v_idx})' if len(tok) > 1 else f'{tok}'
        xh_y, bl_y = _draw_box_with_guides(
            shape,
            page,
            fontname,
            x0,
            box_y0,
            cell_w,
            box_h,
            lbl,
            label_h,
            label_fontsize,
        )
        box_id = f'p{page_num}_{token_to_dirname(tok)}_v{v_idx}'
        records.append(
            _make_box_record(
                box_id=box_id,
                page_num=page_num,
                token=tok,
                variant_index=v_idx,
                kind=kind,
                rect_pt=(x0, box_y0, x0 + cell_w, box_y0 + box_h),
                xh_y_pt=xh_y,
                bl_y_pt=bl_y,
            )
        )

    total_rows = (len(expanded) + cols - 1) // cols
    end_y = y_cursor + total_rows * (label_h + box_h + gap_y)
    return end_y, records


def generate_sampling_template(
    out_pdf: str,
    fontname_pref: str,
    fontfile: Optional[str],
) -> List[dict]:
    doc = pymupdf.open()

    # ---------------- Page 1 ----------------
    p1 = doc.new_page(width=A4_W, height=A4_H)
    fn1 = _register_page_font(p1, fontname_pref, fontfile)
    _draw_fiducials(p1)
    _draw_header(
        p1,
        fn1,
        'HANDWRITING SAMPLING TEMPLATE  —  PAGE 1 / 2',
        'Write with dark black ink inside cyan boxes. Dashed pink lines = x-height (top) & baseline (bottom). Keep 4 black corner squares clean.',
    )

    s1 = p1.new_shape()
    y = 52.0
    lc_items = [(chr(c), 4, 'lower') for c in range(ord('a'), ord('z') + 1)]
    y, r1 = _layout_grid_section(
        p1, s1, fn1, 1, y, '1. Lowercase a–z (4 variants each)',
        lc_items, cols=16, gap_x=3.5, label_h=8.5, gap_y=4.2, label_fontsize=6.8,
    )
    uc_items = [(chr(c), 2, 'upper') for c in range(ord('A'), ord('Z') + 1)]
    y, r2 = _layout_grid_section(
        p1, s1, fn1, 1, y + 2.0, '2. Uppercase A–Z (2 variants each)',
        uc_items, cols=16, gap_x=3.5, label_h=8.5, gap_y=4.2, label_fontsize=6.8,
    )
    dig_items = [(chr(c), 4, 'digit') for c in range(ord('0'), ord('9') + 1)]
    y, r3 = _layout_grid_section(
        p1, s1, fn1, 1, y + 2.0, '3. Digits 0–9 (4 variants each)',
        dig_items, cols=16, gap_x=3.5, label_h=8.5, gap_y=4.2, label_fontsize=6.8,
    )
    s1.commit()
    assert y < A4_H - 36.0, f'Page 1 overflowed bottom margin: y={y}'

    # ---------------- Page 2 ----------------
    p2 = doc.new_page(width=A4_W, height=A4_H)
    fn2 = _register_page_font(p2, fontname_pref, fontfile)
    _draw_fiducials(p2)
    _draw_header(
        p2,
        fn2,
        'HANDWRITING SAMPLING TEMPLATE  —  PAGE 2 / 2',
        'Math / Greek symbols (3 variants each) and high-frequency cursive words & stems (2 variants each).',
    )

    s2 = p2.new_shape()
    y2 = 52.0
    sym_items = [(sym, 3, 'symbol') for sym in MATH_SYMBOLS]
    y2, r4 = _layout_grid_section(
        p2, s2, fn2, 2, y2, '4. Math & Greek Symbols (3 variants each)',
        sym_items, cols=12, gap_x=4.0, label_h=8.0, gap_y=3.2, label_fontsize=7.2,
    )
    word_short_items = [
        (w, 2, 'stem' if w in STEM_TOKENS else 'word')
        for w in CURSIVE_WORDS_SHORT
    ]
    y2, r5 = _layout_grid_section(
        p2, s2, fn2, 2, y2 + 2.0, '5. High-Frequency Cursive Words & Stems (2 variants each)',
        word_short_items, cols=6, gap_x=5.0, label_h=8.0, gap_y=3.2, label_fontsize=6.8,
    )
    word_wide_items = [(w, 2, 'word') for w in CURSIVE_WORDS_WIDE]
    y2, r6 = _layout_grid_section(
        p2, s2, fn2, 2, y2 + 1.0, '6. Long Cursive Words (2 wide variants each)',
        word_wide_items, cols=4, gap_x=6.0, label_h=8.0, gap_y=3.2, label_fontsize=6.8,
    )
    s2.commit()
    assert y2 < A4_H - 36.0, f'Page 2 overflowed bottom margin: y={y2}'

    doc.save(out_pdf)
    doc.close()
    return [
        {'page': 1, 'boxes': r1 + r2 + r3},
        {'page': 2, 'boxes': r4 + r5 + r6},
    ]


def generate_patch_template(
    out_pdf: str,
    fontname_pref: str,
    fontfile: Optional[str],
) -> List[dict]:
    doc = pymupdf.open()
    page = doc.new_page(width=A4_W, height=A4_H)
    fn = _register_page_font(page, fontname_pref, fontfile)
    _draw_fiducials(page)
    _draw_header(
        page,
        fn,
        'HOT-PATCH SAMPLING TEMPLATE  (Slots #1 – #40)',
        'Fill missing glyphs/words in order (#1..#40) and record their tokens in patches/patch_labels.txt (one token per line).',
    )

    shape = page.new_shape()
    margin_x = 30.0
    cols = 5
    rows = 8
    gap_x = 8.0
    usable_w = A4_W - 2.0 * margin_x
    cell_w = (usable_w - (cols - 1) * gap_x) / cols
    label_h = 9.0
    gap_y = 38.0
    start_y = 62.0

    boxes: List[dict] = []
    for slot in range(1, cols * rows + 1):
        idx = slot - 1
        r = idx // cols
        c = idx % cols
        x0 = margin_x + c * (cell_w + gap_x)
        box_y0 = start_y + r * (label_h + BOX_H_PT + gap_y) + label_h
        xh_y, bl_y = _draw_box_with_guides(
            shape,
            page,
            fn,
            x0,
            box_y0,
            cell_w,
            BOX_H_PT,
            f'#{slot}',
            label_h,
            7.4,
        )
        boxes.append(
            _make_box_record(
                box_id=f'patch_{slot:02d}',
                page_num=1,
                token=None,
                variant_index=None,
                kind='patch',
                rect_pt=(x0, box_y0, x0 + cell_w, box_y0 + BOX_H_PT),
                xh_y_pt=xh_y,
                bl_y_pt=bl_y,
                slot=slot,
            )
        )

    shape.commit()
    doc.save(out_pdf)
    doc.close()
    return boxes


def render_preview_pngs(pdf_paths: List[Tuple[str, str]], out_dir: str, dpi: int = 150) -> None:
    os.makedirs(out_dir, exist_ok=True)
    for pdf_path, prefix in pdf_paths:
        doc = pymupdf.open(pdf_path)
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=dpi)
            pix.save(os.path.join(out_dir, f'{prefix}_p{i}.png'))
        doc.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Generate sampling_template.pdf, patch_template.pdf, and template_layout.json.'
    )
    parser.add_argument('--out-dir', default=PROJECT_ROOT, help='Directory for generated PDFs and JSON (default: project root).')
    parser.add_argument('--preview', action='store_true', help='Also render 150 DPI PNG previews under output/template_preview/.')
    args = parser.parse_args()

    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    fontname, fontfile = _resolve_ui_font()
    sampling_pdf = os.path.join(out_dir, 'sampling_template.pdf')
    patch_pdf = os.path.join(out_dir, 'patch_template.pdf')
    layout_json = os.path.join(out_dir, 'template_layout.json')

    sampling_pages = generate_sampling_template(sampling_pdf, fontname, fontfile)
    patch_boxes = generate_patch_template(patch_pdf, fontname, fontfile)

    fiducials_px = {
        k: [round(cx * PX_PER_PT, 2), round(cy * PX_PER_PT, 2)]
        for k, (cx, cy) in FIDUCIAL_CENTERS_PT.items()
    }
    fiducials_pt = {
        k: [round(cx, 3), round(cy, 3)]
        for k, (cx, cy) in FIDUCIAL_CENTERS_PT.items()
    }

    layout = {
        'dpi': DPI,
        'page_pt': [A4_W, A4_H],
        'page_px': [PAGE_PX_W, PAGE_PX_H],
        'px_per_pt': PX_PER_PT,
        'colors': {
            'cyan_hex': CYAN_HEX,
            'pink_hex': PINK_HEX,
        },
        'fiducials_pt': fiducials_pt,
        'fiducials_px': fiducials_px,
        'fiducial_size_pt': FIDUCIAL_SIZE_PT,
        'box_guide_ratios': {
            'x_height': X_HEIGHT_RATIO,
            'baseline': BASELINE_RATIO,
        },
        'sampling_template': {
            'pages': sampling_pages,
        },
        'patch_template': {
            'page': 1,
            'boxes': patch_boxes,
        },
    }

    with open(layout_json, 'w', encoding='utf-8') as f:
        json.dump(layout, f, ensure_ascii=False, indent=2)

    p1_n = len(sampling_pages[0]['boxes'])
    p2_n = len(sampling_pages[1]['boxes'])
    print(f'Generated {sampling_pdf} (2 pages: {p1_n} + {p2_n} = {p1_n + p2_n} boxes)')
    print(f'Generated {patch_pdf} (1 page: {len(patch_boxes)} boxes)')
    print(f'Generated {layout_json}')

    if args.preview:
        prev_dir = os.path.join(PROJECT_ROOT, 'output', 'template_preview')
        render_preview_pngs(
            [(sampling_pdf, 'sampling'), (patch_pdf, 'patch')],
            prev_dir,
            dpi=150,
        )
        print(f'Rendered previews in {prev_dir}')


if __name__ == '__main__':
    main()
