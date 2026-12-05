"""
Markdown & AI-answer parser converting copied LLM responses (ChatGPT / Gemini /
DeepSeek / Claude) into structured document blocks of handwriting AST MathNodes.
"""

from __future__ import annotations
from dataclasses import dataclass
import re
from typing import List, Optional, Tuple, Union

from .glyph_naming import normalize_token
from .ink_engine import MathNode, Row, Space, Text, preprocess_homework_text
from .latex_parser import DISPLAY_LINE_ENVS, parse_latex, parse_latex_block


@dataclass
class ProblemHeaderBlock:
    label: str
    subtitle: str = ''


@dataclass
class SubHeaderBlock:
    text: str
    nodes: List[MathNode]


@dataclass
class ProseBlock:
    nodes: List[MathNode]
    indent: float = 0.0
    is_bullet: bool = False
    table_cells: Optional[List[List[MathNode]]] = None


@dataclass
class DisplayMathBlock:
    lines: List[MathNode]


@dataclass
class BlankSpaceBlock:
    lines: int


@dataclass
class DividerBlock:
    pass


DocBlock = Union[
    ProblemHeaderBlock,
    SubHeaderBlock,
    ProseBlock,
    DisplayMathBlock,
    BlankSpaceBlock,
    DividerBlock,
]

_BLANK_DIRECTIVE_RE = re.compile(
    r'^\s*(?:\[\s*(?:留白\s*(\d+)\s*行?|(?:blank|space)\s*(\d+)\s*(?:lines?)?)\s*\]|'
    r'【\s*留白\s*(\d+)\s*行?\s*】)\s*$',
    re.IGNORECASE,
)

_PROBLEM_LABEL_RE = re.compile(
    r'^(?:(?P<q>Q(?:uestion)?\s*\d+)|'
    r'(?P<prob>(?:Problem|Exercise|Part)\s*\d+)|'
    r'(?P<zh>第\s*\d+\s*题|题\s*\d+))'
    r'(?:\s*[:：.\-—–]\s*(?P<sub>.*))?$',
    re.IGNORECASE,
)

_AI_PREAMBLE_PATTERNS = [
    re.compile(r'^(?:sure|certainly|of course|here(?:\'s| is| are)|below is|let\'s solve|let us solve|below you(?:\'ll| will) find)\b', re.IGNORECASE),
    re.compile(r'^(?:好的|没问题|当然|下面(?:为您|为你|是)|以下是).{0,50}(?:解答|过程|步骤|答案|推导|如下|这道题|题解).{0,15}[:：]?\s*$'),
    re.compile(r'^(?:解[:：]|解答如下[:：])\s*$'),
]

_AI_CLOSING_PATTERNS = [
    re.compile(r'^(?:hope this helps|let me know if|feel free to ask|if you have any (?:other )?questions|please let me know)\b', re.IGNORECASE),
    re.compile(r'^(?:希望.{0,15}帮助|如果还有.{0,15}(?:问题|疑问)|欢迎随时(?:提问|问我)|如有需要).{0,40}$'),
]


def _has_math_or_header(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if any(tok in s for tok in ('$$', '\\[', '\\(', '\\begin{', '=')):
        return True
    if _PROBLEM_LABEL_RE.match(s.lstrip('#* ').rstrip('* ')):
        return True
    # Paired inline math check
    if s.count('$') >= 2 and not re.search(r'\$\d', s):
        return True
    return False


def clean_ai_response(text: str) -> str:
    """
    Strip typical conversational LLM intro/outro fluff from copied responses
    without touching any math, problem headers, or solution prose.
    """
    norm = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = norm.split('\n')

    # Trim leading empty lines + up to 2 short conversational preamble lines
    while lines and not lines[0].strip():
        lines.pop(0)
    removed_head = 0
    while lines and removed_head < 2:
        first = lines[0].strip()
        if not first:
            lines.pop(0)
            continue
        if len(first) <= 95 and not _has_math_or_header(first) and any(p.search(first) for p in _AI_PREAMBLE_PATTERNS):
            lines.pop(0)
            removed_head += 1
        else:
            break

    # Trim trailing empty lines + up to 2 short conversational closing lines
    while lines and not lines[-1].strip():
        lines.pop()
    removed_tail = 0
    while lines and removed_tail < 2:
        last = lines[-1].strip()
        if not last:
            lines.pop()
            continue
        # Strip trailing divider just before AI closing chatter
        if removed_tail > 0 and re.match(r'^[-*_]{3,}$', last):
            lines.pop()
            continue
        if len(last) <= 110 and not _has_math_or_header(last) and any(p.search(last) for p in _AI_CLOSING_PATTERNS):
            lines.pop()
            removed_tail += 1
        else:
            break

    while lines and lines[-1].strip() in ('---', '***', '___'):
        lines.pop()

    return '\n'.join(lines).strip()


def _strip_markdown_prose_formatting(seg: str) -> str:
    """Clean Markdown inline emphasis/code/links from plain prose outside math spans."""
    out = seg
    # Markdown links [label](url) -> label
    out = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', out)
    # Inline code `code` -> code
    out = re.sub(r'`([^`]+)`', r'\1', out)
    # Bold / italic wrappers (**...**, __...__, *...*)
    out = re.sub(r'\*\*([^*]+?)\*\*', r'\1', out)
    out = re.sub(r'__([^_]+?)__', r'\1', out)
    out = re.sub(r'(?<![\w*])\*([^*\n]+?)\*(?![\w*])', r'\1', out)
    # Escaped punctuation outside math
    out = out.replace('\\$', '$').replace('\\%', '%').replace('\\_', '_').replace('\\*', '*')
    out = normalize_token(out)
    out = preprocess_homework_text(out)
    return out


def _looks_like_currency_dollar(text: str, dollar_idx: int) -> bool:
    """Return True if `$` at `dollar_idx` begins a currency literal like `$50`, `$100**`, `$19.99.`."""
    m = re.match(r'\d+(?:[.,]\d+)?', text[dollar_idx + 1:])
    if not m:
        return False
    after_pos = dollar_idx + 1 + m.end()
    if after_pos >= len(text):
        return True
    rest = text[after_pos:]
    # Currency closed immediately by formatting/punctuation/space without math operators right after digits
    if rest.startswith(('**', '__', ',', ';', ')', ']', '!')):
        return True
    if rest[0] == '$':
        # e.g. $5$ -> math
        return False
    if rest[0].isspace():
        # Look past spaces: if next non-space token is a math operator/backslash, allow `$5 + x$`
        trimmed = rest.lstrip()
        if not trimmed or trimmed[0] in ('=', '+', '-', '*', '/', '^', '_', '\\', '<', '>', '(', '['):
            return False
        # Otherwise `$50 and ...`, `$120 in total`, etc. -> currency
        return True
    return False


def _find_closing_single_dollar(text: str, start_idx: int) -> int:
    """
    Find matching unescaped single `$` closing index on the same line, rejecting
    currency literals and unbalanced multi-marker prose spans.
    """
    n = len(text)
    if start_idx + 1 >= n:
        return -1

    if _looks_like_currency_dollar(text, start_idx):
        return -1

    # Find next single unescaped '$'
    i = start_idx + 1
    close_idx = -1
    while i < n:
        if text[i] == '\\':
            # Never swallow \( or \) inline delimiters inside a $...$ span
            if i + 1 < n and text[i + 1] in ('(', ')'):
                return -1
            i += 2
            continue
        if text[i] == '\n':
            return -1
        if text[i] == '$':
            if i + 1 < n and text[i + 1] == '$':
                return -1
            close_idx = i
            break
        i += 1

    if close_idx == -1:
        return -1

    inner = text[start_idx + 1:close_idx]
    if not inner.strip() or '**' in inner or '__' in inner:
        return -1

    has_math_marker = any(ch in inner for ch in ('\\', '=', '^', '_', '+', '{', '}', '/', '*', '<', '>'))
    if inner[0].isspace() and not has_math_marker:
        return -1

    return close_idx


def _coalesce_nodes(nodes: List[MathNode]) -> List[MathNode]:
    out: List[MathNode] = []
    for node in nodes:
        if isinstance(node, Row):
            for sub in node.items:
                out.extend(_coalesce_nodes([sub]))
            continue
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


def parse_inline_markdown_math(line: str, bold_factor: float = 1.0) -> List[MathNode]:
    """
    Parse a single line of mixed Markdown prose and inline LaTeX (`$...$` / `\\(...\\)`)
    into a flat list of MathNodes.
    """
    nodes: List[MathNode] = []
    buf: List[str] = []
    i = 0
    n = len(line)

    def flush_prose() -> None:
        if not buf:
            return
        raw = ''.join(buf)
        buf.clear()
        cleaned = _strip_markdown_prose_formatting(raw)
        if cleaned:
            nodes.append(Text(cleaned, bold_factor=bold_factor))

    while i < n:
        # Escaped dollar
        if line[i] == '\\' and i + 1 < n and line[i + 1] == '$':
            buf.append('$')
            i += 2
            continue

        # \( ... \)
        if line.startswith('\\(', i):
            end_idx = line.find('\\)', i + 2)
            if end_idx != -1:
                flush_prose()
                math_src = line[i + 2:end_idx]
                nodes.append(parse_latex(math_src, bold_factor=bold_factor))
                i = end_idx + 2
                continue

        # $ ... $
        if line[i] == '$' and not (i + 1 < n and line[i + 1] == '$'):
            if i == 0 or line[i - 1] != '\\':
                close_idx = _find_closing_single_dollar(line, i)
                if close_idx != -1:
                    flush_prose()
                    math_src = line[i + 1:close_idx]
                    nodes.append(parse_latex(math_src, bold_factor=bold_factor))
                    i = close_idx + 1
                    continue

        buf.append(line[i])
        i += 1

    flush_prose()
    return _coalesce_nodes(nodes)


def _extract_problem_header(raw_heading: str) -> Tuple[str, str] | None:
    """Return `(label, subtitle)` if heading represents a homework problem number, else None."""
    cleaned = raw_heading.strip().lstrip('#').strip()
    cleaned = re.sub(r'^\*\*(.+)\*\*$', r'\1', cleaned).strip()
    cleaned = re.sub(r'^__(.+)__$', r'\1', cleaned).strip()
    m = _PROBLEM_LABEL_RE.match(cleaned)
    if not m:
        return None
    if m.group('q'):
        num = re.search(r'\d+', m.group('q')).group(0)
        label = f'Q{num}'
    elif m.group('prob'):
        label = re.sub(r'\s+', ' ', m.group('prob').strip()).title()
    else:
        label = m.group('zh').strip()
    subtitle = (m.group('sub') or '').strip()
    return (label, subtitle)


def _split_embedded_display_math(text_block: str) -> List[Tuple[str, str]]:
    """
    Split a paragraph possibly containing embedded `$$...$$` or `\\[...\\]`
    into `[('prose'|'display', content), ...]`.
    """
    parts: List[Tuple[str, str]] = []
    pattern = re.compile(r'(\$\$.*?\$\$|\\\[.*?\\\])', re.DOTALL)
    pos = 0
    for m in pattern.finditer(text_block):
        if m.start() > pos:
            before = text_block[pos:m.start()].strip()
            if before:
                parts.append(('prose', before))
        tok = m.group(1)
        inner = tok[2:-2].strip()
        if inner:
            parts.append(('display', inner))
        pos = m.end()
    if pos < len(text_block):
        after = text_block[pos:].strip()
        if after:
            parts.append(('prose', after))
    return parts


def parse_markdown_document(text: str, clean_ai: bool = True) -> List[DocBlock]:
    """
    Parse full copied AI response or Markdown homework solution into typed DocBlocks.
    """
    src = clean_ai_response(text) if clean_ai else text.replace('\r\n', '\n').replace('\r', '\n').strip()
    if not src:
        return []

    lines = src.split('\n')
    blocks: List[DocBlock] = []
    i = 0
    n = len(lines)

    display_env_start_re = re.compile(
        r'^\s*\\begin\{(' + '|'.join(re.escape(e) for e in sorted(DISPLAY_LINE_ENVS, key=len, reverse=True)) + r')\}\s*'
    )
    bullet_re = re.compile(r'^(\s*)(?:[-*•]|\d+[.)])\s+(.*)$')

    while i < n:
        raw_line = lines[i]
        stripped = raw_line.strip()

        if not stripped:
            i += 1
            continue

        # 1. Blank space directive: [留白 N 行] / [blank N lines]
        bm = _BLANK_DIRECTIVE_RE.match(stripped)
        if bm:
            num_str = bm.group(1) or bm.group(2) or bm.group(3)
            cnt = max(1, min(30, int(num_str)))
            blocks.append(BlankSpaceBlock(lines=cnt))
            i += 1
            continue

        # 2. Horizontal rule
        if re.match(r'^[-*_]{3,}\s*$', stripped):
            blocks.append(DividerBlock())
            i += 1
            continue

        # 3. Fenced code block ```
        if stripped.startswith('```'):
            i += 1
            while i < n and not lines[i].strip().startswith('```'):
                code_line = lines[i].rstrip()
                if code_line.strip():
                    blocks.append(ProseBlock(nodes=[Text(code_line)], indent=14.0))
                i += 1
            if i < n:
                i += 1
            continue

        # 4. Multi-line or single-line $$ ... $$
        if stripped.startswith('$$'):
            rest = stripped[2:]
            if '$$' in rest:
                end_pos = rest.find('$$')
                math_content = rest[:end_pos].strip()
                tail = rest[end_pos + 2:].strip()
                if math_content:
                    blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
                if tail:
                    tail_nodes = parse_inline_markdown_math(tail)
                    if tail_nodes:
                        blocks.append(ProseBlock(nodes=tail_nodes))
                i += 1
                continue
            buf = [rest]
            i += 1
            while i < n:
                cur = lines[i]
                if '$$' in cur:
                    before, _, after = cur.partition('$$')
                    buf.append(before)
                    i += 1
                    math_content = '\n'.join(buf).strip()
                    if math_content:
                        blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
                    if after.strip():
                        after_nodes = parse_inline_markdown_math(after.strip())
                        if after_nodes:
                            blocks.append(ProseBlock(nodes=after_nodes))
                    break
                buf.append(cur)
                i += 1
            else:
                math_content = '\n'.join(buf).strip()
                if math_content:
                    blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
            continue

        # 5. Multi-line or single-line \[ ... \]
        if stripped.startswith('\\['):
            rest = stripped[2:]
            if '\\]' in rest:
                end_pos = rest.find('\\]')
                math_content = rest[:end_pos].strip()
                tail = rest[end_pos + 2:].strip()
                if math_content:
                    blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
                if tail:
                    tail_nodes = parse_inline_markdown_math(tail)
                    if tail_nodes:
                        blocks.append(ProseBlock(nodes=tail_nodes))
                i += 1
                continue
            buf = [rest]
            i += 1
            while i < n:
                cur = lines[i]
                if '\\]' in cur:
                    before, _, after = cur.partition('\\]')
                    buf.append(before)
                    i += 1
                    math_content = '\n'.join(buf).strip()
                    if math_content:
                        blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
                    if after.strip():
                        after_nodes = parse_inline_markdown_math(after.strip())
                        if after_nodes:
                            blocks.append(ProseBlock(nodes=after_nodes))
                    break
                buf.append(cur)
                i += 1
            else:
                math_content = '\n'.join(buf).strip()
                if math_content:
                    blocks.append(DisplayMathBlock(lines=parse_latex_block(math_content)))
            continue

        # 6. Standalone \begin{align*}...\end{align*} display math environment
        env_m = display_env_start_re.match(stripped)
        if env_m:
            env_name = env_m.group(1)
            end_tag = f'\\end{{{env_name}}}'
            if end_tag in stripped:
                blocks.append(DisplayMathBlock(lines=parse_latex_block(stripped)))
                i += 1
                continue
            buf = [raw_line]
            i += 1
            while i < n:
                buf.append(lines[i])
                if end_tag in lines[i]:
                    i += 1
                    break
                i += 1
            blocks.append(DisplayMathBlock(lines=parse_latex_block('\n'.join(buf))))
            continue

        # 7. Markdown Heading (# .. ####) or standalone bold title line
        if re.match(r'^#{1,6}\s+', stripped):
            prob = _extract_problem_header(stripped)
            if prob is not None:
                blocks.append(ProblemHeaderBlock(label=prob[0], subtitle=prob[1]))
            else:
                heading_txt = re.sub(r'^#{1,6}\s+', '', stripped).strip()
                heading_nodes = parse_inline_markdown_math(heading_txt, bold_factor=1.08)
                blocks.append(SubHeaderBlock(text=_strip_markdown_prose_formatting(heading_txt), nodes=heading_nodes))
            i += 1
            continue

        # Standalone bold-only line or raw "Q1:" / "Problem 2:" line
        if re.match(r'^(?:\*\*|__)[^*_]+(?:\*\*|__)\s*:?\s*$', stripped) or _PROBLEM_LABEL_RE.match(stripped):
            prob = _extract_problem_header(stripped)
            if prob is not None:
                blocks.append(ProblemHeaderBlock(label=prob[0], subtitle=prob[1]))
                i += 1
                continue
            if re.match(r'^(?:\*\*|__)[^*_]+(?:\*\*|__)\s*:?\s*$', stripped):
                inner_bold = re.sub(r'^(?:\*\*|__)(.+?)(?:\*\*|__)(\s*:?)\s*$', r'\1\2', stripped).strip()
                blocks.append(
                    SubHeaderBlock(
                        text=_strip_markdown_prose_formatting(inner_bold),
                        nodes=parse_inline_markdown_math(inner_bold, bold_factor=1.08),
                    )
                )
                i += 1
                continue

        # 8. Markdown table row (`| col1 | col2 |`)
        if stripped.startswith('|') and stripped.endswith('|') and stripped.count('|') >= 2:
            if re.match(r'^\|[\s:|-]+\|\s*$', stripped):
                i += 1
                continue
            cells = [c.strip() for c in stripped.strip('|').split('|')]
            parsed_cells: List[List[MathNode]] = []
            row_nodes: List[MathNode] = []
            for cell in cells:
                c_nodes = parse_inline_markdown_math(cell) if cell else [Text('')]
                parsed_cells.append(c_nodes)
                if not cell:
                    continue
                if row_nodes:
                    row_nodes.append(Space(1.1))
                row_nodes.extend(c_nodes)
            if row_nodes:
                blocks.append(
                    ProseBlock(
                        nodes=_coalesce_nodes(row_nodes),
                        indent=8.0,
                        table_cells=parsed_cells,
                    )
                )
            i += 1
            continue

        # 9. Blockquote prefix stripping
        if stripped.startswith('>'):
            stripped = re.sub(r'^>+\s*', '', stripped)
            if not stripped:
                i += 1
                continue

        # 10. Bullet / numbered list item
        bm_list = bullet_re.match(raw_line)
        if bm_list:
            lead_spaces = len(bm_list.group(1).replace('\t', '    '))
            content = bm_list.group(2).strip()
            indent = 12.0 if lead_spaces >= 2 else 0.0
            for kind, part in _split_embedded_display_math(content):
                if kind == 'display':
                    blocks.append(DisplayMathBlock(lines=parse_latex_block(part)))
                else:
                    p_nodes = parse_inline_markdown_math(part)
                    if p_nodes:
                        blocks.append(ProseBlock(nodes=p_nodes, indent=indent, is_bullet=True))
            i += 1
            continue

        # 11. Regular prose line (accumulate soft-wrapped prose lines if plain prose without embedded math fences)
        for kind, part in _split_embedded_display_math(stripped):
            if kind == 'display':
                blocks.append(DisplayMathBlock(lines=parse_latex_block(part)))
            else:
                p_nodes = parse_inline_markdown_math(part)
                if p_nodes:
                    blocks.append(ProseBlock(nodes=p_nodes, indent=0.0))
        i += 1

    return blocks
