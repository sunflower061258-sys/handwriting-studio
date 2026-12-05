"""
Zero-config custom glyph patch generator and drag-and-drop slice importer.
Reuses Module 1 (`generate_template.py`) and Module 2 (`extract_glyphs.py`)
primitives without requiring manual `patch_labels.txt` editing.
"""

from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field
import json
import os
import re
from typing import Dict, List, Sequence

import extract_glyphs
import generate_template as gt

from .glyph_naming import normalize_token, token_to_dirname


@dataclass
class CustomPatchBundle:
    pdf_path: str
    layout_json_path: str
    tokens: List[str]
    total_slots: int
    page_count: int


@dataclass
class PatchImportResult:
    pages_processed: int
    aligned_pages: int
    tokens_updated: List[str]
    variants_added: int
    replaced_tokens: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _dedupe_tokens(tokens: Sequence[str]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in tokens:
        t = normalize_token(raw.strip() if len(raw) > 1 else raw)
        if not t or t.isspace() or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def generate_custom_patch_template(
    tokens: Sequence[str],
    out_pdf: str,
    out_layout_json: str,
    variants_per_token: int = 3,
) -> CustomPatchBundle:
    """
    Generate a pre-labeled A4 300-DPI PDF (`out_pdf`) and coordinate map
    (`out_layout_json`) containing only the requested tokens so users can write
    and drag-drop back without maintaining `patch_labels.txt`.
    """
    clean_tokens = _dedupe_tokens(tokens)
    if not clean_tokens:
        raise ValueError('At least one non-empty token is required to generate a patch template.')

    import pymupdf

    out_pdf_abs = os.path.abspath(out_pdf)
    out_layout_abs = os.path.abspath(out_layout_json)
    os.makedirs(os.path.dirname(out_pdf_abs) or '.', exist_ok=True)
    os.makedirs(os.path.dirname(out_layout_abs) or '.', exist_ok=True)

    fontname_pref, fontfile = gt._resolve_ui_font()
    doc = pymupdf.open()

    short_tokens = [t for t in clean_tokens if len(t) == 1]
    word_tokens = [t for t in clean_tokens if len(t) >= 2]

    slot_items: List[tuple[str, int, int, bool]] = []
    slot_num = 1
    for tok in short_tokens:
        count = max(1, variants_per_token)
        for _ in range(count):
            slot_items.append((tok, slot_num, count, False))
            slot_num += 1
    for tok in word_tokens:
        count = max(1, min(2, variants_per_token))
        for _ in range(count):
            slot_items.append((tok, slot_num, count, True))
            slot_num += 1

    pages_layout: List[dict] = []
    margin_x = 30.0
    usable_w = gt.A4_W - 2.0 * margin_x
    label_h = 10.5
    gap_y = 26.0
    bottom_limit = gt.A4_H - 42.0

    page_num = 0
    page = None
    shape = None
    fn = 'helv'
    cur_page_boxes: List[dict] = []
    cur_y = 64.0

    def start_new_page() -> None:
        nonlocal page_num, page, shape, fn, cur_page_boxes, cur_y
        if shape is not None:
            shape.commit()
            pages_layout.append({'page': page_num, 'boxes': cur_page_boxes})
        page_num += 1
        page = doc.new_page(width=gt.A4_W, height=gt.A4_H)
        fn = gt._register_page_font(page, fontname_pref, fontfile)
        gt._draw_fiducials(page)
        gt._draw_header(
            page,
            fn,
            f'CUSTOM GLYPH PATCH SHEET  (Page {page_num})',
            'Write each cyan-labeled character/word cleanly inside its box (rest on lower pink line; keep corner squares clear).',
        )
        shape = page.new_shape()
        cur_page_boxes = []
        cur_y = 66.0

    start_new_page()

    # Render groups: short tokens (5 cols) then word tokens (3 cols)
    groups = [
        ([it for it in slot_items if not it[3]], 5, 8.0, 8.2),
        ([it for it in slot_items if it[3]], 3, 10.0, 7.6),
    ]

    for grp_items, cols, gap_x, label_fs in groups:
        if not grp_items:
            continue
        cell_w = (usable_w - (cols - 1) * gap_x) / cols
        idx = 0
        while idx < len(grp_items):
            if cur_y + label_h + gt.BOX_H_PT > bottom_limit:
                start_new_page()
            row_slice = grp_items[idx:idx + cols]
            box_y0 = cur_y + label_h
            for col_i, (tok, s_num, _, is_wide) in enumerate(row_slice):
                x0 = margin_x + col_i * (cell_w + gap_x)
                disp_label = f'{tok}  #{s_num}'
                xh_y, bl_y = gt._draw_box_with_guides(
                    shape,
                    page,
                    fn,
                    x0,
                    box_y0,
                    cell_w,
                    gt.BOX_H_PT,
                    disp_label,
                    label_h,
                    label_fs,
                )
                cur_page_boxes.append(
                    gt._make_box_record(
                        box_id=f'cpatch_{s_num:03d}',
                        page_num=page_num,
                        token=tok,
                        variant_index=None,
                        kind='custom_word' if is_wide else 'custom_glyph',
                        rect_pt=(x0, box_y0, x0 + cell_w, box_y0 + gt.BOX_H_PT),
                        xh_y_pt=xh_y,
                        bl_y_pt=bl_y,
                        slot=s_num,
                    )
                )
            cur_y = box_y0 + gt.BOX_H_PT + gap_y
            idx += cols
        # Small breathing space between char grid and word grid
        if grp_items and word_tokens and not grp_items[0][3]:
            cur_y += 6.0

    if shape is not None:
        shape.commit()
        pages_layout.append({'page': page_num, 'boxes': cur_page_boxes})

    doc.save(out_pdf_abs)
    total_pages = len(doc)
    doc.close()

    layout_payload = {
        'version': '2.1-custom-patch',
        'dpi': gt.DPI,
        'page_px': [gt.PAGE_PX_W, gt.PAGE_PX_H],
        'fiducials_px': {
            k: [round(v[0] * gt.PX_PER_PT, 2), round(v[1] * gt.PX_PER_PT, 2)]
            for k, v in gt.FIDUCIAL_CENTERS_PT.items()
        },
        'tokens': clean_tokens,
        'pages': pages_layout,
    }
    with open(out_layout_abs, 'w', encoding='utf-8') as f:
        json.dump(layout_payload, f, ensure_ascii=False, indent=2)

    return CustomPatchBundle(
        pdf_path=out_pdf_abs,
        layout_json_path=out_layout_abs,
        tokens=clean_tokens,
        total_slots=len(slot_items),
        page_count=total_pages,
    )


def import_filled_patch(
    input_paths: Sequence[str],
    layout_json_path: str,
    glyph_bank_dir: str = 'glyph_bank',
    metrics_path: str = 'glyph_metrics.json',
    profile_path: str = 'ink_profile.json',
    replace_existing: bool = False,
    template_kind: str = 'auto',
) -> PatchImportResult:
    """
    Align uploaded PDF/image pages against `layout_json_path`, slice written
    glyphs into `glyph_bank_dir`, merge or replace variants in `metrics_path`,
    and recompute `profile_path`.
    """
    valid_inputs = [os.path.abspath(p) for p in input_paths if os.path.exists(p)]
    if not valid_inputs:
        raise FileNotFoundError('No existing input files provided for patch import.')
    if not os.path.exists(layout_json_path):
        raise FileNotFoundError(f'Layout JSON not found: {layout_json_path}')

    with open(layout_json_path, 'r', encoding='utf-8') as f:
        layout = json.load(f)

    dpi = int(layout.get('dpi', 300))
    page_px = (int(layout['page_px'][0]), int(layout['page_px'][1]))
    fiducials_px = layout['fiducials_px']

    # Support custom patch (`pages: [...]`) and canonical template_layout.json (`sampling_template` / `patch_template`)
    if template_kind == 'sampling':
        if 'sampling_template' not in layout:
            raise ValueError('Missing sampling_template in layout JSON.')
        page_specs = layout['sampling_template']['pages']
    elif template_kind == 'patch':
        if 'patch_template' not in layout:
            raise ValueError('Missing patch_template in layout JSON.')
        page_specs = [{'page': 1, 'boxes': layout['patch_template']['boxes']}]
    elif template_kind == 'custom':
        if 'pages' not in layout:
            raise ValueError('Missing pages in custom patch layout JSON.')
        page_specs = layout['pages']
    elif 'pages' in layout:
        page_specs = layout['pages']
    elif 'sampling_template' in layout:
        page_specs = layout['sampling_template']['pages']
    elif 'patch_template' in layout:
        page_specs = [{'page': 1, 'boxes': layout['patch_template']['boxes']}]
    else:
        raise ValueError('Unsupported patch layout format.')

    out_dir_abs = os.path.abspath(glyph_bank_dir)
    metrics_abs = os.path.abspath(metrics_path)
    profile_abs = os.path.abspath(profile_path)
    base_dir = os.path.dirname(metrics_abs)
    os.makedirs(out_dir_abs, exist_ok=True)

    raw_pages = extract_glyphs._load_pages_as_rgb(valid_inputs, dpi=dpi)
    warnings: List[str] = []
    if len(raw_pages) < len(page_specs):
        warnings.append(f'Uploaded pages ({len(raw_pages)}) fewer than template pages ({len(page_specs)}); processed uploaded pages only.')

    # Stage newly extracted RGBA slices per token before modifying existing metrics
    staged_by_token: Dict[str, List[tuple[dict, object, tuple[int, int, int, int]]]] = defaultdict(list)
    pages_processed = 0
    aligned_pages = 0

    for idx, spec in enumerate(page_specs):
        if idx >= len(raw_pages):
            break
        pages_processed += 1
        aligned_rgb, info = extract_glyphs.align_page_to_canonical(raw_pages[idx], fiducials_px, page_px)
        if info.get('aligned'):
            aligned_pages += 1
        else:
            warnings.append(f"Page {idx + 1}: detected only {info.get('fiducials_found', 0)}/4 corner fiducials; sliced without perspective alignment.")

        h_img, w_img = aligned_rgb.shape[:2]
        for box in spec.get('boxes', []):
            tok = box.get('token')
            if not tok:
                continue
            tok_norm = normalize_token(tok)
            x0, y0, x1, y1 = [int(v) for v in box['rect_px']]
            x0 = max(0, min(w_img - 1, x0))
            y0 = max(0, min(h_img - 1, y0))
            x1 = max(x0 + 1, min(w_img, x1))
            y1 = max(y0 + 1, min(h_img, y1))

            patch_rgb = aligned_rgb[y0:y1, x0:x1]
            extracted = extract_glyphs.extract_ink_rgba(patch_rgb, tok_norm)
            if extracted is None:
                continue
            glyph_img, crop_rect = extracted
            staged_by_token[tok_norm].append((box, glyph_img, crop_rect))

    # Load existing metrics
    existing_records: List[dict] = []
    if os.path.exists(metrics_abs):
        with open(metrics_abs, 'r', encoding='utf-8') as f:
            prev = json.load(f)
        for tok, info in prev.get('tokens', {}).items():
            tok_norm = normalize_token(tok)
            for var in info.get('variants', []):
                existing_records.append({'token': tok_norm, 'dirname': info['dirname'], **var})

    replaced_tokens: List[str] = []
    if replace_existing and staged_by_token:
        tokens_to_replace = set(staged_by_token.keys())
        kept_records: List[dict] = []
        for rec in existing_records:
            if rec['token'] in tokens_to_replace:
                old_file = rec['file']
                old_abs = old_file if os.path.isabs(old_file) else os.path.join(base_dir, old_file)
                if os.path.exists(old_abs):
                    try:
                        os.remove(old_abs)
                    except OSError:
                        pass
            else:
                kept_records.append(rec)
        existing_records = kept_records
        replaced_tokens = sorted(tokens_to_replace)

        # Clean any stray var_*.png inside replaced token directories before writing var_1...
        for tok_norm in tokens_to_replace:
            t_dir = os.path.join(out_dir_abs, token_to_dirname(tok_norm))
            if os.path.isdir(t_dir):
                for fn in os.listdir(t_dir):
                    if re.match(r'^var_\d+\.png$', fn):
                        try:
                            os.remove(os.path.join(t_dir, fn))
                        except OSError:
                            pass

    new_records: List[dict] = []
    for tok_norm, items in staged_by_token.items():
        dirname = token_to_dirname(tok_norm)
        token_dir = os.path.join(out_dir_abs, dirname)
        os.makedirs(token_dir, exist_ok=True)
        for box, glyph_img, (cx0, cy0, _, _) in items:
            v_idx = extract_glyphs._next_variant_index(token_dir)
            out_png = os.path.join(token_dir, f'var_{v_idx}.png')
            glyph_img.save(out_png)

            y0 = int(box['rect_px'][1])
            crop_top_abs = y0 + cy0
            bl_y_px = float(box['baseline_y_px'])
            baseline_from_top_px = bl_y_px - float(crop_top_abs)
            baseline_offset = float(glyph_img.height) - baseline_from_top_px
            rel_file = os.path.relpath(out_png, base_dir).replace('\\', '/')
            new_records.append(
                {
                    'token': tok_norm,
                    'dirname': dirname,
                    'variant_index': v_idx,
                    'file': rel_file,
                    'width': glyph_img.width,
                    'height': glyph_img.height,
                    'baseline_from_top_px': round(baseline_from_top_px, 2),
                    'baseline_offset': round(baseline_offset, 2),
                    'x_height_px': float(box.get('box_x_height_px', 54.0)),
                }
            )

    all_records = existing_records + new_records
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
    if page_specs and page_specs[0].get('boxes'):
        default_xh = float(page_specs[0]['boxes'][0].get('box_x_height_px', 54.0))

    metrics_payload = {
        'dpi': dpi,
        'total_tokens': len(tokens_json),
        'total_variants': len(all_records),
        'tokens': tokens_json,
    }
    with open(metrics_abs, 'w', encoding='utf-8') as f:
        json.dump(metrics_payload, f, ensure_ascii=False, indent=2)

    profile = extract_glyphs.compute_ink_profile(all_records, base_dir=base_dir, default_x_height_px=default_xh)
    with open(profile_abs, 'w', encoding='utf-8') as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)

    return PatchImportResult(
        pages_processed=pages_processed,
        aligned_pages=aligned_pages,
        tokens_updated=sorted(staged_by_token.keys()),
        variants_added=len(new_records),
        replaced_tokens=replaced_tokens,
        warnings=warnings,
    )


def list_glyph_bank_summary(metrics_path: str = 'glyph_metrics.json', base_dir: str = '.') -> List[dict]:
    """Return sorted token summaries `[{token, variant_count, sample_file}]` for GUI gallery browsing."""
    abs_metrics = os.path.abspath(metrics_path)
    if not os.path.exists(abs_metrics):
        return []
    abs_base = os.path.abspath(base_dir)
    with open(abs_metrics, 'r', encoding='utf-8') as f:
        data = json.load(f)

    out: List[dict] = []
    for tok, info in sorted(data.get('tokens', {}).items(), key=lambda kv: (len(kv[0]), kv[0])):
        vars_list = info.get('variants', [])
        if not vars_list:
            continue
        rel = vars_list[0]['file']
        abs_file = rel if os.path.isabs(rel) else os.path.join(abs_base, rel)
        out.append(
            {
                'token': tok,
                'variant_count': len(vars_list),
                'sample_file': abs_file,
            }
        )
    return out
