"""
High-level Markdown + LaTeX document layout & rendering pipeline:
wraps prose and wide equations cleanly across ruled/plain/dotgrid A4 pages,
preflight-scans personal glyph coverage, and exports PDF + preview PNGs.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import os
import random
import re
from typing import List, Optional, Sequence, Tuple

import pymupdf

from .glyph_bank import GlyphBank
from .ink_engine import (
    MathNode,
    RenderContext,
    Row,
    RuledNotebook,
    Space,
    Text,
)
from .markdown_parser import (
    BlankSpaceBlock,
    DisplayMathBlock,
    DividerBlock,
    DocBlock,
    ProblemHeaderBlock,
    ProseBlock,
    SubHeaderBlock,
    parse_markdown_document,
)

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


@dataclass
class RenderOptions:
    paper_style: str = 'ruled'
    mode: str = 'auto'
    font_scale: float = 1.0
    line_spacing_scale: float = 1.0
    typo_count: int = 0
    clean_ai: bool = True
    seed: int = 20261204
    glyph_bank_dir: str = 'glyph_bank'
    fallback_mode: str = 'auto'
    fallback_font: Optional[str] = None


@dataclass
class RenderStats:
    page_count: int = 0
    total_tokens: int = 0
    user_hit_tokens: int = 0
    hit_rate: float = 1.0
    missing_tokens: List[Tuple[str, int]] = field(default_factory=list)
    blocks_parsed: int = 0
    lines_rendered: int = 0
    aborted: bool = False


def _coalesce_atoms(atoms: Sequence[MathNode]) -> List[MathNode]:
    out: List[MathNode] = []
    for node in atoms:
        if isinstance(node, Text) and not node.text:
            continue
        if (
            out
            and isinstance(out[-1], Text)
            and isinstance(node, Text)
            and abs(out[-1].bold_factor - node.bold_factor) < 1e-6
            and abs(out[-1].slant - node.slant) < 1e-6
        ):
            out[-1] = Text(
                out[-1].text + node.text,
                bold_factor=out[-1].bold_factor,
                slant=out[-1].slant,
                spacing=out[-1].spacing,
            )
        else:
            out.append(node)
    return out


def _is_whitespace_atom(node: MathNode) -> bool:
    if isinstance(node, Space):
        return True
    if isinstance(node, Text) and not node.text.strip():
        return True
    return False


def _strip_edge_whitespace(atoms: List[MathNode]) -> List[MathNode]:
    start = 0
    end = len(atoms)
    while start < end and _is_whitespace_atom(atoms[start]):
        start += 1
    while end > start and _is_whitespace_atom(atoms[end - 1]):
        end -= 1
    return atoms[start:end]


def _expand_prose_atoms(
    nodes: Sequence[MathNode],
    max_width: float,
    size: float,
    ctx: Optional[RenderContext],
) -> List[MathNode]:
    atoms: List[MathNode] = []
    for node in nodes:
        if isinstance(node, Row):
            w, _, _ = node.measure(size, ctx=ctx)
            if w > max_width * 0.85:
                atoms.extend(_expand_prose_atoms(node.items, max_width, size, ctx))
            else:
                atoms.append(node)
        elif isinstance(node, Text):
            for part in re.findall(r'\S+|\s+', node.text):
                if part.isspace():
                    atoms.append(Text(' ', bold_factor=node.bold_factor, slant=node.slant, spacing=node.spacing))
                else:
                    atoms.append(Text(part, bold_factor=node.bold_factor, slant=node.slant, spacing=node.spacing))
        else:
            atoms.append(node)
    return atoms


def wrap_prose_nodes(
    nodes: Sequence[MathNode],
    max_width: float,
    size: float,
    ctx: Optional[RenderContext] = None,
    rng: Optional[random.Random] = None,
) -> List[Row]:
    """
    Wrap inline prose + inline math nodes onto ruled lines with a natural
    slightly ragged right margin (`93%-100%` of available width).
    """
    atoms = _expand_prose_atoms(nodes, max_width, size, ctx)
    if not atoms:
        return []

    local_rng = rng or random.Random(0)
    widths = [a.measure(size, ctx=ctx)[0] for a in atoms]

    lines: List[Row] = []
    cur: List[MathNode] = []
    cur_w = 0.0
    line_limit = max_width * local_rng.uniform(0.93, 1.00)

    for atom, aw in zip(atoms, widths):
        if not cur and _is_whitespace_atom(atom):
            continue

        if cur and cur_w + aw > line_limit and not _is_whitespace_atom(atom):
            # Avoid leaving a dangling trailing relation/binary operator at the end of a prose line
            carry: List[MathNode] = []
            carry_w = 0.0
            trimmed = list(cur)
            while trimmed and _is_whitespace_atom(trimmed[-1]):
                sp_node = trimmed.pop()
                carry.insert(0, sp_node)
                carry_w += sp_node.measure(size, ctx=ctx)[0]
            if (
                len(trimmed) >= 2
                and isinstance(trimmed[-1], Text)
                and trimmed[-1].text.strip() in ('=', '+', '-', '≈', '≤', '≥', '≠', '→', '⇒')
            ):
                op_node = trimmed.pop()
                carry.insert(0, op_node)
                carry_w += op_node.measure(size, ctx=ctx)[0]
                cur = trimmed
            else:
                carry = []
                carry_w = 0.0

            clean_cur = _strip_edge_whitespace(cur)
            if clean_cur:
                lines.append(Row(_coalesce_atoms(clean_cur)))
            cur = carry + [atom]
            cur_w = carry_w + aw
            line_limit = max_width * local_rng.uniform(0.93, 1.00)
        else:
            cur.append(atom)
            cur_w += aw

    trimmed = _strip_edge_whitespace(cur)
    if trimmed:
        lines.append(Row(_coalesce_atoms(trimmed)))
    return lines


def _flatten_equation_atoms(node: MathNode) -> List[MathNode]:
    """Flatten top-level Row into atoms split around math operators for equation line-wrapping."""
    raw = list(node.items) if isinstance(node, Row) else [node]
    atoms: List[MathNode] = []
    op_split_re = re.compile(r'(\s*(?:=|≈|≃|≅|≤|≥|≠|⇒|→|←|↔|\+|-|±)\s+|,\s+|;\s+)')

    for item in raw:
        if isinstance(item, Row):
            atoms.extend(_flatten_equation_atoms(item))
        elif isinstance(item, Text):
            parts = op_split_re.split(item.text)
            for p in parts:
                if not p:
                    continue
                atoms.append(Text(p, bold_factor=item.bold_factor, slant=item.slant, spacing=item.spacing))
        else:
            atoms.append(item)
    return [a for a in atoms if not (isinstance(a, Text) and not a.text)]


def _is_rel_op_atom(node: MathNode) -> bool:
    if isinstance(node, Text):
        return node.text.strip() in ('=', '≈', '≃', '≅', '≤', '≥', '≠', '⇒', '→', '←', '↔')
    return False


def _is_arith_op_atom(node: MathNode) -> bool:
    if isinstance(node, Text):
        return node.text.strip() in ('+', '-', '±', '∓') and (
            node.text.startswith(' ') or len(node.text.strip()) == 1
        )
    return False


def _is_after_break_atom(node: MathNode) -> bool:
    if isinstance(node, Space) and node.em >= 0.8:
        return True
    if isinstance(node, Text) and node.text.strip() in (',', ';'):
        return True
    return False


def wrap_equation_node(
    node: MathNode,
    max_width: float,
    size: float,
    ctx: Optional[RenderContext] = None,
) -> List[Row]:
    """
    Keep normal equations intact, and cleanly split over-wide display equations
    at natural relational/arithmetic breakpoints (`=`, `+`, `-`, `,`).
    """
    w, _, _ = node.measure(size, ctx=ctx)
    if w <= max_width * 1.06:
        return [node if isinstance(node, Row) else Row([node])]

    atoms = _flatten_equation_atoms(node)
    if len(atoms) <= 1:
        return [node if isinstance(node, Row) else Row([node])]

    widths = [a.measure(size, ctx=ctx)[0] for a in atoms]
    out_rows: List[Row] = []
    start = 0
    n = len(atoms)

    while start < n:
        # Skip leading spaces on continuation lines
        while start < n and _is_whitespace_atom(atoms[start]):
            start += 1
        if start >= n:
            break

        # Fit as many atoms as possible up to max_width
        acc = 0.0
        fit_end = start
        while fit_end < n:
            if fit_end > start and acc + widths[fit_end] > max_width:
                break
            acc += widths[fit_end]
            fit_end += 1

        if fit_end >= n:
            chunk = _strip_edge_whitespace(atoms[start:n])
            if chunk:
                out_rows.append(Row(_coalesce_atoms(chunk)))
            break

        # Pick best natural breakpoint in (start, fit_end]
        split_at = None
        for idx in range(fit_end, start, -1):
            if idx < n and _is_rel_op_atom(atoms[idx]):
                split_at = idx
                break
        if split_at is None:
            for idx in range(fit_end, start, -1):
                if idx < n and _is_arith_op_atom(atoms[idx]):
                    split_at = idx
                    break
        if split_at is None:
            for idx in range(fit_end, start, -1):
                if _is_after_break_atom(atoms[idx - 1]):
                    split_at = idx
                    break
        if split_at is None or split_at <= start:
            split_at = max(start + 1, fit_end)

        chunk = _strip_edge_whitespace(atoms[start:split_at])
        if chunk:
            out_rows.append(Row(_coalesce_atoms(chunk)))
        start = split_at

    return out_rows or [node if isinstance(node, Row) else Row([node])]


def _resolve_bank_paths(glyph_bank_dir: str) -> Tuple[str, str, str]:
    """Resolve `glyph_bank` base dir, `glyph_metrics.json`, and `ink_profile.json`."""
    cand = glyph_bank_dir
    if not os.path.isabs(cand) and not os.path.exists(cand):
        alt = os.path.join(_PROJECT_ROOT, cand)
        if os.path.exists(alt):
            cand = alt
    abs_bank = os.path.abspath(cand)
    if os.path.basename(abs_bank) == 'glyph_bank':
        base_dir = os.path.dirname(abs_bank)
    elif os.path.isdir(abs_bank) and os.path.exists(os.path.join(abs_bank, 'glyph_metrics.json')):
        base_dir = abs_bank
    else:
        base_dir = _PROJECT_ROOT if os.path.exists(os.path.join(_PROJECT_ROOT, 'glyph_metrics.json')) else os.path.abspath('.')
    metrics_path = os.path.join(base_dir, 'glyph_metrics.json')
    profile_path = os.path.join(base_dir, 'ink_profile.json')
    return abs_bank, metrics_path, profile_path


def _collect_ast_nodes(blocks: Sequence[DocBlock]) -> List[MathNode]:
    nodes: List[MathNode] = []
    for blk in blocks:
        if isinstance(blk, ProblemHeaderBlock):
            nodes.append(Text(blk.label, bold_factor=1.12, slant=0.03))
            if blk.subtitle:
                nodes.append(Text(blk.subtitle, bold_factor=1.06))
        elif isinstance(blk, SubHeaderBlock):
            nodes.extend(blk.nodes)
        elif isinstance(blk, ProseBlock):
            nodes.extend(blk.nodes)
        elif isinstance(blk, DisplayMathBlock):
            nodes.extend(blk.lines)
    return nodes


def analyze_markdown(
    text: str,
    options: Optional[RenderOptions] = None,
) -> Tuple[List[DocBlock], RenderStats]:
    """Parse Markdown/LaTeX and analyze glyph coverage without writing a PDF."""
    opts = options or RenderOptions()
    blocks = parse_markdown_document(text, clean_ai=opts.clean_ai)
    nodes = _collect_ast_nodes(blocks)

    stats = RenderStats(blocks_parsed=len(blocks))
    _, metrics_path, profile_path = _resolve_bank_paths(opts.glyph_bank_dir)

    use_hybrid = opts.mode == 'hybrid' or (opts.mode == 'auto' and os.path.exists(metrics_path))
    if use_hybrid and os.path.exists(metrics_path):
        base_dir = os.path.dirname(metrics_path)
        bank = GlyphBank(
            base_dir=base_dir,
            metrics_path=metrics_path,
            profile_path=profile_path,
            fallback_font=opts.fallback_font,
        )
        total, hits, missing = bank.scan_token_stats(nodes)
        stats.total_tokens = total
        stats.user_hit_tokens = hits
        stats.missing_tokens = missing
        stats.hit_rate = (hits / total) if total > 0 else 1.0

    return blocks, stats


def render_markdown_to_pdf(
    text: str,
    out_pdf: str,
    options: Optional[RenderOptions] = None,
    preview_dir: Optional[str] = None,
    preview_dpi: int = 150,
) -> RenderStats:
    """
    Parse AI-copied Markdown + LaTeX into a handwritten A4 notebook PDF and
    optionally export page PNG previews.
    """
    opts = options or RenderOptions()
    blocks = parse_markdown_document(text, clean_ai=opts.clean_ai)
    all_nodes = _collect_ast_nodes(blocks)

    abs_bank, metrics_path, profile_path = _resolve_bank_paths(opts.glyph_bank_dir)
    nb = RuledNotebook(
        seed=opts.seed,
        paper_style=opts.paper_style,
        mode=opts.mode,
        glyph_bank_dir=abs_bank,
        metrics_path=metrics_path,
        profile_path=profile_path,
        fallback_font=opts.fallback_font,
        typo_count=opts.typo_count,
        rule_spacing_scale=opts.line_spacing_scale,
    )

    stats = RenderStats(blocks_parsed=len(blocks))
    if nb.ctx.mode == 'hybrid' and nb.bank is not None:
        total, hits, missing = nb.bank.scan_token_stats(all_nodes)
        stats.total_tokens = total
        stats.user_hit_tokens = hits
        stats.missing_tokens = missing
        stats.hit_rate = (hits / total) if total > 0 else 1.0
        proceed = nb.bank.report_missing_tokens(missing, fallback_mode=opts.fallback_mode)
        if not proceed:
            nb.doc.close()
            stats.aborted = True
            return stats

    fscale = max(0.75, min(1.35, float(opts.font_scale)))
    prose_sz = 10.6 * fscale
    eq_sz = 10.8 * fscale
    hdr_sz = 13.0 * fscale

    lines_rendered = 0
    b_idx = 0
    n_blocks = len(blocks)

    while b_idx < n_blocks:
        blk = blocks[b_idx]

        # Align consecutive Markdown table rows into clean column tab stops
        if isinstance(blk, ProseBlock) and blk.table_cells is not None:
            table_group: List[ProseBlock] = []
            while (
                b_idx < n_blocks
                and isinstance(blocks[b_idx], ProseBlock)
                and blocks[b_idx].table_cells is not None
            ):
                table_group.append(blocks[b_idx])  # type: ignore[arg-type]
                b_idx += 1

            ncols = max(len(tb.table_cells or []) for tb in table_group)
            col_w = [0.0] * ncols
            cell_rows: List[List[Tuple[MathNode, float]]] = []
            for tb in table_group:
                c_list: List[Tuple[MathNode, float]] = []
                for c_idx in range(ncols):
                    c_nodes = (tb.table_cells or [])[c_idx] if c_idx < len(tb.table_cells or []) else [Text('')]
                    c_node = Row(c_nodes) if len(c_nodes) > 1 else (c_nodes[0] if c_nodes else Text(''))
                    cw, _, _ = c_node.measure(prose_sz, ctx=nb.ctx)
                    col_w[c_idx] = max(col_w[c_idx], cw)
                    c_list.append((c_node, cw))
                cell_rows.append(c_list)

            col_gap = 18.0
            avail_tbl = nb.max_width - 16.0
            if ncols > 1 and sum(col_w) + col_gap * (ncols - 1) > avail_tbl:
                col_gap = max(8.0, (avail_tbl - sum(col_w)) / (ncols - 1))

            if len(table_group) <= 6:
                nb.ensure_space(min(130.0, len(table_group) * nb.rule_spacing))

            for r_i, c_list in enumerate(cell_rows):
                row_items: List[MathNode] = []
                for c_idx, (c_node, cw) in enumerate(c_list):
                    row_items.append(c_node)
                    if c_idx < ncols - 1:
                        pad_pt = max(6.0, (col_w[c_idx] - cw) + col_gap)
                        row_items.append(Space(pad_pt / max(1.0, prose_sz)))
                nb.write_node(
                    Row(row_items),
                    indent=8.0,
                    size=prose_sz,
                    margin_wander=1.8,
                    align_mode='auto',
                )
                lines_rendered += 1
            continue

        if isinstance(blk, ProblemHeaderBlock):
            nb.write_problem_header(blk.label, min_pts_after=95.0, size=hdr_sz)
            lines_rendered += 1
            if blk.subtitle:
                sub_row = Row([Text(blk.subtitle, bold_factor=1.06)])
                nb.write_node(sub_row, indent=0.0, size=prose_sz, align_mode='baseline')
                lines_rendered += 1

        elif isinstance(blk, SubHeaderBlock):
            nb.ensure_space(55.0)
            wrapped = wrap_prose_nodes(blk.nodes, nb.max_width, prose_sz, ctx=nb.ctx, rng=nb.rng)
            for row in wrapped:
                nb.write_node(row, indent=0.0, size=prose_sz, align_mode='baseline')
                lines_rendered += 1

        elif isinstance(blk, ProseBlock):
            avail = max(140.0, nb.max_width - blk.indent - 6.0)
            wrapped = wrap_prose_nodes(blk.nodes, avail, prose_sz, ctx=nb.ctx, rng=nb.rng)
            for idx_r, row in enumerate(wrapped):
                row_indent = blk.indent if idx_r == 0 else blk.indent + (6.0 if blk.is_bullet else 0.0)
                nb.write_node(row, indent=row_indent, size=prose_sz, align_mode='baseline')
                lines_rendered += 1

        elif isinstance(blk, DisplayMathBlock):
            for eq_node in blk.lines:
                first_indent = 46.0
                avail_first = max(160.0, nb.max_width - first_indent - 8.0)
                eq_rows = wrap_equation_node(eq_node, avail_first, eq_sz, ctx=nb.ctx)
                for idx_eq, row in enumerate(eq_rows):
                    cur_indent = first_indent if idx_eq == 0 else 66.0
                    nb.write_node(
                        row,
                        indent=cur_indent,
                        size=eq_sz,
                        margin_wander=7.0,
                        align_mode='auto',
                    )
                    lines_rendered += 1

        elif isinstance(blk, BlankSpaceBlock):
            n_lines = max(1, blk.lines)
            remaining = (nb.num_rules - 1) - nb.cur_rule
            if n_lines < nb.num_rules - 2 and remaining < n_lines:
                nb._new_page()
            nb.skip_lines(n_lines)

        elif isinstance(blk, DividerBlock):
            nb.skip_lines(1)

        b_idx += 1

    out_abs = os.path.abspath(out_pdf)
    os.makedirs(os.path.dirname(out_abs) or '.', exist_ok=True)
    n_pages = nb.save(out_abs)

    if preview_dir:
        prev_abs = os.path.abspath(preview_dir)
        os.makedirs(prev_abs, exist_ok=True)
        # Clean old page_*.png files if page count shrank
        for existing in os.listdir(prev_abs):
            if existing.startswith('page_') and existing.endswith('.png'):
                try:
                    os.remove(os.path.join(prev_abs, existing))
                except OSError:
                    pass
        doc_prev = pymupdf.open(out_abs)
        zoom = preview_dpi / 72.0
        mat = pymupdf.Matrix(zoom, zoom)
        for p_idx in range(len(doc_prev)):
            pix = doc_prev[p_idx].get_pixmap(matrix=mat, alpha=False)
            pix.save(os.path.join(prev_abs, f'page_{p_idx + 1}.png'))
        doc_prev.close()

    stats.page_count = n_pages
    stats.lines_rendered = lines_rendered
    return stats
