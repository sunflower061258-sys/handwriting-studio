"""
Recursive-descent LaTeX math expression and display-block parser converting
LaTeX strings into handwriting AST MathNodes.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .ink_engine import (
    Accent,
    Boxed,
    CrossOut,
    Delim,
    Frac,
    MathNode,
    Matrix,
    Row,
    Script,
    Space,
    Sqrt,
    Text,
)


SYMBOL_COMMANDS = {
    # Lowercase Greek
    'alpha': 'α',
    'beta': 'β',
    'gamma': 'γ',
    'delta': 'δ',
    'epsilon': 'ε',
    'varepsilon': 'ε',
    'zeta': 'ζ',
    'eta': 'η',
    'theta': 'θ',
    'vartheta': 'θ',
    'iota': 'ι',
    'kappa': 'κ',
    'lambda': 'λ',
    'mu': 'μ',
    'nu': 'ν',
    'xi': 'ξ',
    'pi': 'π',
    'varpi': 'π',
    'rho': 'ρ',
    'varrho': 'ρ',
    'sigma': 'σ',
    'varsigma': 'σ',
    'tau': 'τ',
    'upsilon': 'υ',
    'phi': 'φ',
    'varphi': 'φ',
    'chi': 'χ',
    'psi': 'ψ',
    'omega': 'ω',
    # Uppercase Greek
    'Gamma': 'Γ',
    'Delta': 'Δ',
    'Theta': 'Θ',
    'Lambda': 'Λ',
    'Xi': 'Ξ',
    'Pi': 'Π',
    'Sigma': 'Σ',
    'Upsilon': 'Υ',
    'Phi': 'Φ',
    'Psi': 'Ψ',
    'Omega': 'Ω',
    # Calculus, relations & operators
    'partial': '∂',
    'nabla': '∇',
    'infty': '∞',
    'pm': '±',
    'mp': '∓',
    'times': '×',
    'cdot': '·',
    'ast': '*',
    'star': '*',
    'div': '÷',
    'approx': '≈',
    'sim': '~',
    'simeq': '≃',
    'cong': '≅',
    'equiv': '≡',
    'neq': '≠',
    'ne': '≠',
    'le': '≤',
    'leq': '≤',
    'leqslant': '≤',
    'ge': '≥',
    'geq': '≥',
    'geqslant': '≥',
    'll': '≪',
    'gg': '≫',
    'propto': '∝',
    'sum': 'Σ',
    'prod': 'Π',
    'int': '∫',
    'iint': '∬',
    'oint': '∮',
    'to': '→',
    'rightarrow': '→',
    'gets': '←',
    'leftarrow': '←',
    'Rightarrow': '⇒',
    'implies': '⇒',
    'Leftarrow': '⇐',
    'iff': '⇔',
    'Leftrightarrow': '⇔',
    'leftrightarrow': '↔',
    'mapsto': '↦',
    'forall': '∀',
    'exists': '∃',
    'in': '∈',
    'notin': '∉',
    'ni': '∋',
    'subset': '⊂',
    'subseteq': '⊆',
    'supset': '⊃',
    'supseteq': '⊇',
    'cup': '∪',
    'cap': '∩',
    'emptyset': '∅',
    'varnothing': '∅',
    'degree': '°',
    'circ': '°',
    'angle': '∠',
    'perp': '⊥',
    'parallel': '∥',
    'therefore': '∴',
    'because': '∵',
    'dots': '...',
    'ldots': '...',
    'cdots': '···',
    'vdots': ':',
    'ddots': '...',
    'prime': "'",
    'ell': 'l',
    'hbar': 'ħ',
    'Re': 'Re',
    'Im': 'Im',
    'mid': '|',
    'backslash': '\\',
}

NAMED_FUNCTIONS = frozenset({
    'sin', 'cos', 'tan', 'cot', 'sec', 'csc',
    'arcsin', 'arccos', 'arctan',
    'sinh', 'cosh', 'tanh', 'coth',
    'ln', 'log', 'exp', 'det', 'lim',
    'max', 'min', 'sup', 'inf',
    'arg', 'deg', 'dim', 'ker', 'rank', 'tr', 'mod', 'bmod', 'pmod',
    'gcd', 'lcm', 'Pr',
})

ACCENT_COMMANDS = {
    'dot': 'dot',
    'ddot': 'ddot',
    'bar': 'bar',
    'overline': 'bar',
    'hat': 'hat',
    'widehat': 'hat',
    'vec': 'vec',
    'overrightarrow': 'vec',
    'tilde': 'tilde',
    'widetilde': 'tilde',
}

TEXT_WRAPPER_COMMANDS = frozenset({'text', 'textrm', 'textsf', 'texttt', 'textit', 'textbf', 'mathrm', 'operatorname', 'mbox'})
BOLD_WRAPPER_COMMANDS = frozenset({'mathbf', 'boldsymbol', 'bm', 'mathbfit'})
STYLE_PASS_COMMANDS = frozenset({'mathit', 'mathcal', 'mathbb', 'mathsf', 'mathnormal', 'mathfrak'})

SPACING_COMMANDS = {
    ',': 0.18,
    ':': 0.26,
    ';': 0.26,
    ' ': 0.32,
    'thinspace': 0.18,
    'medspace': 0.26,
    'thickspace': 0.32,
    'enspace': 0.55,
    'quad': 1.10,
    'qquad': 2.00,
}

IGNORED_COMMANDS = frozenset({
    'displaystyle', 'textstyle', 'scriptstyle', 'scriptscriptstyle',
    'limits', 'nolimits', 'nonumber', 'notag', 'allowbreak',
    'hline', 'cline',
})

IGNORED_ARG_COMMANDS = frozenset({'label', 'color', 'textcolor', 'phantom', 'hphantom', 'vphantom'})

SIZE_MODIFIERS = frozenset({
    'big', 'Big', 'bigg', 'Bigg',
    'bigl', 'Bigl', 'biggl', 'Biggl',
    'bigr', 'Bigr', 'biggr', 'Biggr',
    'bigm', 'Bigm', 'biggm', 'Biggm',
})

BINARY_REL_SYMBOLS = frozenset({'=', '≈', '≃', '≅', '≡', '≠', '≤', '≥', '<', '>', '≪', '≫', '∝', '⇒', '→', '←', '⇐', '⇔', '↔', '↦', '∈', '∉', '⊂', '⊆', '⊃', '⊇'})
BINARY_ARITH_SYMBOLS = frozenset({'+', '-', '±', '∓', '×', '÷', '·', '∪', '∩'})

MATRIX_ENVS = {
    'bmatrix': ('[', ']'),
    'bmatrix*': ('[', ']'),
    'pmatrix': ('(', ')'),
    'pmatrix*': ('(', ')'),
    'Bmatrix': ('{', '}'),
    'Bmatrix*': ('{', '}'),
    'vmatrix': ('|', '|'),
    'vmatrix*': ('|', '|'),
    'Vmatrix': ('|', '|'),
    'Vmatrix*': ('|', '|'),
    'matrix': ('', ''),
    'smallmatrix': ('', ''),
    'cases': ('{', ''),
    'dcases': ('{', ''),
    'array': ('', ''),
}

DISPLAY_LINE_ENVS = frozenset({
    'align', 'align*', 'aligned', 'gather', 'gather*', 'gathered',
    'split', 'equation', 'equation*', 'multline', 'multline*',
    'flalign', 'flalign*', 'eqnarray', 'eqnarray*',
})

TALL_NODE_TYPES = (Frac, Matrix, Sqrt, Delim)


@dataclass
class _Tok:
    kind: str  # 'cmd', 'ident', 'num', 'sym', 'lbrace', 'rbrace', 'lbrack', 'rbrack', 'sub', 'sup', 'amp', 'nl', 'prime'
    val: str


def _tokenize_latex(src: str) -> List[_Tok]:
    tokens: List[_Tok] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '%' and (i == 0 or src[i - 1] != '\\'):
            # Skip LaTeX line comment
            nl_pos = src.find('\n', i)
            if nl_pos == -1:
                break
            i = nl_pos + 1
            continue
        if ch == '\\':
            if i + 1 >= n:
                i += 1
                continue
            nxt = src[i + 1]
            if nxt == '\\':
                tokens.append(_Tok('nl', '\\\\'))
                i += 2
                # Optional [len] line spacing after \\
                j = i
                while j < n and src[j].isspace():
                    j += 1
                if j < n and src[j] == '[':
                    end_b = src.find(']', j + 1)
                    if end_b != -1 and end_b - j <= 16:
                        i = end_b + 1
                continue
            if nxt.isalpha():
                j = i + 1
                while j < n and src[j].isalpha():
                    j += 1
                cmd = src[i + 1:j]
                if j < n and src[j] == '*' and cmd in ('begin', 'end'):
                    pass
                tokens.append(_Tok('cmd', cmd))
                i = j
            else:
                tokens.append(_Tok('cmd', nxt))
                i += 2
            continue
        if ch == '{':
            tokens.append(_Tok('lbrace', '{'))
            i += 1
        elif ch == '}':
            tokens.append(_Tok('rbrace', '}'))
            i += 1
        elif ch == '[':
            tokens.append(_Tok('lbrack', '['))
            i += 1
        elif ch == ']':
            tokens.append(_Tok('rbrack', ']'))
            i += 1
        elif ch == '_':
            tokens.append(_Tok('sub', '_'))
            i += 1
        elif ch == '^':
            tokens.append(_Tok('sup', '^'))
            i += 1
        elif ch == '&':
            tokens.append(_Tok('amp', '&'))
            i += 1
        elif ch == "'":
            tokens.append(_Tok('prime', "'"))
            i += 1
        elif ch.isdigit() or (ch == '.' and i + 1 < n and src[i + 1].isdigit()):
            j = i + 1
            while j < n and (src[j].isdigit() or (src[j] == '.' and j + 1 < n and src[j + 1].isdigit())):
                j += 1
            tokens.append(_Tok('num', src[i:j]))
            i = j
        elif ch.isascii() and ch.isalpha():
            j = i + 1
            while j < n and src[j].isascii() and src[j].isalpha():
                j += 1
            tokens.append(_Tok('ident', src[i:j]))
            i = j
        else:
            tokens.append(_Tok('sym', ch))
            i += 1
    return tokens


def _contains_tall_node(node: MathNode) -> bool:
    if isinstance(node, TALL_NODE_TYPES):
        return True
    if isinstance(node, Row):
        return any(_contains_tall_node(it) for it in node.items)
    if isinstance(node, Script):
        return _contains_tall_node(node.base)
    if isinstance(node, (Accent, Boxed, CrossOut)):
        inner = node.inner if hasattr(node, 'inner') else node.base
        return _contains_tall_node(inner)
    return False


def _coalesce_row_items(items: List[MathNode]) -> List[MathNode]:
    """Merge adjacent plain Text nodes with matching bold_factor for clean greedy word/stem slicing."""
    out: List[MathNode] = []
    for item in items:
        if isinstance(item, Row) and len(item.items) == 1:
            item = item.items[0]
        if isinstance(item, Text) and not item.text:
            continue
        if (
            out
            and isinstance(out[-1], Text)
            and isinstance(item, Text)
            and abs(out[-1].bold_factor - item.bold_factor) < 1e-6
            and abs(out[-1].slant - item.slant) < 1e-6
        ):
            out[-1] = Text(
                out[-1].text + item.text,
                bold_factor=out[-1].bold_factor,
                slant=out[-1].slant,
                spacing=out[-1].spacing,
            )
        else:
            out.append(item)
    return out


def _flatten_to_row(items: List[MathNode]) -> MathNode:
    coalesced = _coalesce_row_items(items)
    if not coalesced:
        return Text('')
    if len(coalesced) == 1:
        return coalesced[0]
    return Row(coalesced)


class _LatexParser:
    def __init__(self, tokens: List[_Tok], raw_src: str = '', bold_factor: float = 1.0):
        self.tokens = tokens
        self.raw_src = raw_src
        self.pos = 0
        self.bold_factor = bold_factor

    def peek(self, offset: int = 0) -> Optional[_Tok]:
        idx = self.pos + offset
        if 0 <= idx < len(self.tokens):
            return self.tokens[idx]
        return None

    def advance(self) -> Optional[_Tok]:
        tok = self.peek()
        if tok is not None:
            self.pos += 1
        return tok

    def _read_braced_raw_string(self) -> str:
        """Consume `{...}` or a single token and return its plain concatenated string."""
        tok = self.peek()
        if tok is None:
            return ''
        if tok.kind == 'lbrace':
            self.advance()
            depth = 1
            parts: List[str] = []
            while self.pos < len(self.tokens) and depth > 0:
                t = self.advance()
                assert t is not None
                if t.kind == 'lbrace':
                    depth += 1
                    parts.append('{')
                elif t.kind == 'rbrace':
                    depth -= 1
                    if depth > 0:
                        parts.append('}')
                elif t.kind == 'cmd':
                    if t.val in SYMBOL_COMMANDS:
                        parts.append(SYMBOL_COMMANDS[t.val])
                    elif t.val in ('{', '}', '%', '&', '$', '_', '#'):
                        parts.append(t.val)
                    elif t.val == ' ':
                        parts.append(' ')
                    else:
                        parts.append(t.val)
                else:
                    parts.append(t.val)
            return ''.join(parts).strip()
        self.advance()
        return tok.val

    def _read_optional_bracket_raw(self) -> Optional[str]:
        if self.peek() and self.peek().kind == 'lbrack':
            self.advance()
            parts: List[str] = []
            depth = 1
            while self.pos < len(self.tokens) and depth > 0:
                t = self.advance()
                assert t is not None
                if t.kind == 'lbrack':
                    depth += 1
                    parts.append('[')
                elif t.kind == 'rbrack':
                    depth -= 1
                    if depth > 0:
                        parts.append(']')
                else:
                    parts.append(t.val)
            return ''.join(parts).strip()
        return None

    def _parse_arg_node(self, bold_factor: Optional[float] = None) -> MathNode:
        bf = self.bold_factor if bold_factor is None else bold_factor
        tok = self.peek()
        if tok is None or tok.kind in ('rbrace', 'amp', 'nl'):
            return Text('')
        if tok.kind == 'lbrace':
            self.advance()
            items = self._parse_sequence(stop_kinds={'rbrace'}, bold_factor=bf)
            if self.peek() and self.peek().kind == 'rbrace':
                self.advance()
            return _flatten_to_row(items)
        # Single unbraced atom (without consuming trailing scripts so e.g. x_\text{a} works)
        return self._parse_primary(bold_factor=bf)

    def _parse_text_wrapper(self, cmd: str, bold_factor: float) -> MathNode:
        is_bold = cmd == 'textbf'
        eff_bf = max(bold_factor, 1.12) if is_bold else bold_factor
        tok = self.peek()
        if tok is None:
            return Text('')
        if tok.kind == 'lbrace':
            self.advance()
            # Reassemble text inside {...} preserving word spaces carefully
            out_items: List[MathNode] = []
            depth = 1
            prev_word_like = False
            while self.pos < len(self.tokens) and depth > 0:
                t = self.advance()
                assert t is not None
                if t.kind == 'lbrace':
                    depth += 1
                elif t.kind == 'rbrace':
                    depth -= 1
                elif t.kind == 'cmd':
                    if t.val in SYMBOL_COMMANDS:
                        sym = SYMBOL_COMMANDS[t.val]
                        if prev_word_like:
                            out_items.append(Text(' ' + sym, bold_factor=eff_bf))
                        else:
                            out_items.append(Text(sym, bold_factor=eff_bf))
                        prev_word_like = False
                    elif t.val in SPACING_COMMANDS:
                        out_items.append(Text(' ', bold_factor=eff_bf))
                        prev_word_like = False
                    elif t.val in ('$', '%', '&', '_', '#', '{', '}'):
                        out_items.append(Text(t.val, bold_factor=eff_bf))
                        prev_word_like = False
                    elif t.val == '\\':
                        out_items.append(Text(' ', bold_factor=eff_bf))
                        prev_word_like = False
                elif t.kind in ('ident', 'num'):
                    prefix = ' ' if prev_word_like else ''
                    out_items.append(Text(prefix + t.val, bold_factor=eff_bf))
                    prev_word_like = True
                else:
                    if t.val in ('-', '+', '='):
                        out_items.append(Text(f' {t.val} ' if t.val == '=' else t.val, bold_factor=eff_bf))
                    elif t.val in (',', ';', ':'):
                        out_items.append(Text(t.val + ' ', bold_factor=eff_bf))
                    else:
                        out_items.append(Text(t.val, bold_factor=eff_bf))
                    prev_word_like = False
            return _flatten_to_row(out_items)
        raw = self._read_braced_raw_string()
        return Text(raw, bold_factor=eff_bf)

    def _read_delim_char(self) -> str:
        tok = self.advance()
        if tok is None:
            return ''
        if tok.kind == 'cmd':
            if tok.val in ('{', '}'):
                return tok.val
            if tok.val in ('|', 'Vert', 'lvert', 'rvert', 'lVert', 'rVert'):
                return '|'
            if tok.val in ('langle', 'rangle', 'lfloor', 'rfloor', 'lceil', 'rceil'):
                return '(' if 'l' in tok.val else ')'
            if tok.val == '.':
                return ''
            return ''
        if tok.val == '.':
            return ''
        if tok.val in ('(', ')', '[', ']', '{', '}', '|'):
            return tok.val
        return ''

    def _parse_environment(self, env_name: str, bold_factor: float) -> MathNode:
        if env_name == 'array':
            # Consume column spec e.g. {ccc}
            if self.peek() and self.peek().kind == 'lbrace':
                self._read_braced_raw_string()

        rows: List[List[MathNode]] = []
        current_row: List[MathNode] = []

        while self.pos < len(self.tokens):
            tok = self.peek()
            assert tok is not None
            if tok.kind == 'cmd' and tok.val == 'end':
                saved = self.pos
                self.advance()
                end_name = self._read_braced_raw_string()
                if end_name == env_name:
                    break
                # Mismatched \end; restore and stop cleanly
                self.pos = saved
                break

            cell_items = self._parse_sequence(
                stop_kinds={'amp', 'nl'},
                stop_on_end=env_name,
                bold_factor=bold_factor,
            )
            current_row.append(_flatten_to_row(cell_items))

            nxt = self.peek()
            if nxt is None:
                break
            if nxt.kind == 'amp':
                self.advance()
                continue
            if nxt.kind == 'nl':
                self.advance()
                rows.append(current_row)
                current_row = []
                continue
            if nxt.kind == 'cmd' and nxt.val == 'end':
                continue
            # Defensive guard against stray tokens
            self.advance()

        if current_row:
            # Avoid trailing empty row after final \\
            if not (
                rows
                and len(current_row) == 1
                and isinstance(current_row[0], Text)
                and current_row[0].text == ''
            ):
                rows.append(current_row)

        if not rows:
            return Text('')

        # Pad rows to uniform column count
        max_cols = max(len(r) for r in rows)
        for r in rows:
            while len(r) < max_cols:
                r.append(Text(''))

        if env_name in MATRIX_ENVS:
            left_d, right_d = MATRIX_ENVS[env_name]
            if env_name in ('cases', 'dcases'):
                return Matrix(rows, left='{', right='', col_gap=0.95, row_gap=0.52)
            return Matrix(rows, left=left_d, right=right_d)

        if env_name in DISPLAY_LINE_ENVS:
            # Multi-line nested display environment inside math block or delimiters
            line_rows = [[Row(r) if len(r) > 1 else r[0]] for r in rows]
            return Matrix(line_rows, left='', right='', col_gap=0.50, row_gap=0.45)

        return Matrix(rows, left='', right='')

    def _parse_primary(self, bold_factor: Optional[float] = None) -> MathNode:
        bf = self.bold_factor if bold_factor is None else bold_factor
        tok = self.peek()
        if tok is None:
            return Text('')

        if tok.kind == 'lbrace':
            self.advance()
            items = self._parse_sequence(stop_kinds={'rbrace'}, bold_factor=bf)
            if self.peek() and self.peek().kind == 'rbrace':
                self.advance()
            return _flatten_to_row(items)

        if tok.kind == 'cmd':
            self.advance()
            cmd = tok.val

            if cmd in IGNORED_COMMANDS or cmd in SIZE_MODIFIERS or cmd == '!':
                return Text('')

            if cmd in IGNORED_ARG_COMMANDS:
                self._read_braced_raw_string()
                return Text('')

            if cmd == 'tag':
                tag_txt = self._read_braced_raw_string()
                return Row([Space(1.6), Text(f'({tag_txt})', bold_factor=bf)])

            if cmd in SPACING_COMMANDS:
                return Space(SPACING_COMMANDS[cmd])

            if cmd in ('frac', 'dfrac', 'tfrac', 'cfrac'):
                num = self._parse_arg_node(bf)
                den = self._parse_arg_node(bf)
                return Frac(num, den)

            if cmd == 'sqrt':
                idx_node: Optional[MathNode] = None
                if self.peek() and self.peek().kind == 'lbrack':
                    self.advance()
                    idx_items = self._parse_sequence(stop_kinds={'rbrack'}, bold_factor=bf)
                    if self.peek() and self.peek().kind == 'rbrack':
                        self.advance()
                    idx_node = _flatten_to_row(idx_items)
                inner = self._parse_arg_node(bf)
                return Sqrt(inner, index=idx_node)

            if cmd in ACCENT_COMMANDS:
                base = self._parse_arg_node(bf)
                return Accent(base, ACCENT_COMMANDS[cmd])

            if cmd == 'boxed':
                return Boxed(self._parse_arg_node(bf))

            if cmd in ('cancel', 'bcancel', 'xcancel'):
                return CrossOut(self._parse_arg_node(bf))

            if cmd in TEXT_WRAPPER_COMMANDS:
                return self._parse_text_wrapper(cmd, bf)

            if cmd in BOLD_WRAPPER_COMMANDS:
                return self._parse_arg_node(bold_factor=max(bf, 1.12))

            if cmd in STYLE_PASS_COMMANDS:
                return self._parse_arg_node(bf)

            if cmd == 'left':
                left_d = self._read_delim_char()
                items = self._parse_sequence(stop_on_right=True, bold_factor=bf)
                right_d = ''
                if self.peek() and self.peek().kind == 'cmd' and self.peek().val == 'right':
                    self.advance()
                    right_d = self._read_delim_char()
                inner = _flatten_to_row(items)
                if not left_d and not right_d:
                    return inner
                return Delim(inner, left=left_d, right=right_d)

            if cmd == 'begin':
                env_name = self._read_braced_raw_string()
                return self._parse_environment(env_name, bf)

            if cmd in NAMED_FUNCTIONS:
                return Text(cmd if cmd != 'Pr' else 'Pr', bold_factor=bf)

            if cmd in SYMBOL_COMMANDS:
                return Text(SYMBOL_COMMANDS[cmd], bold_factor=bf)

            if cmd in ('{', '}', '%', '&', '$', '_', '#'):
                return Text(cmd, bold_factor=bf)

            if cmd == '|':
                return Text('|', bold_factor=bf)

            # Unknown LaTeX command: render command text gracefully without crashing
            return Text(cmd, bold_factor=bf)

        if tok.kind in ('ident', 'num', 'sym', 'lbrack', 'rbrack'):
            self.advance()
            return Text(tok.val, bold_factor=bf)

        self.advance()
        return Text(tok.val, bold_factor=bf)

    def _parse_atom_with_scripts(self, bold_factor: Optional[float] = None) -> MathNode:
        bf = self.bold_factor if bold_factor is None else bold_factor
        tok = self.peek()
        # Handle bare (...) paren group if it turns out to wrap a tall expression (Frac/Matrix/Sqrt)
        if tok is not None and tok.kind == 'sym' and tok.val == '(':
            saved_pos = self.pos
            self.advance()
            items = self._parse_sequence(stop_sym=')', bold_factor=bf)
            if self.peek() and self.peek().kind == 'sym' and self.peek().val == ')':
                self.advance()
                inner = _flatten_to_row(items)
                if _contains_tall_node(inner):
                    base: MathNode = Delim(inner, '(', ')')
                else:
                    base = _flatten_to_row([Text('(', bold_factor=bf), inner, Text(')', bold_factor=bf)])
            else:
                self.pos = saved_pos
                base = self._parse_primary(bf)
        else:
            base = self._parse_primary(bf)

        sub_node: Optional[MathNode] = None
        sup_node: Optional[MathNode] = None
        prime_count = 0

        while self.peek() is not None:
            nxt = self.peek()
            assert nxt is not None
            if nxt.kind == 'prime':
                self.advance()
                prime_count += 1
            elif nxt.kind == 'sub':
                self.advance()
                sub_node = self._parse_arg_node(bf)
            elif nxt.kind == 'sup':
                self.advance()
                sup_node = self._parse_arg_node(bf)
            else:
                break

        if prime_count > 0:
            primes_txt = "'" * prime_count
            if sup_node is None:
                # Attach primes neatly as superscript when combined with sub, else inline text
                if sub_node is not None:
                    sup_node = Text(primes_txt, bold_factor=bf)
                else:
                    return _flatten_to_row([base, Text(primes_txt, bold_factor=bf)])
            else:
                sup_node = _flatten_to_row([Text(primes_txt, bold_factor=bf), sup_node])

        if sub_node is not None or sup_node is not None:
            return Script(base, sub=sub_node, sup=sup_node)
        return base

    def _parse_sequence(
        self,
        stop_kinds: Optional[set[str]] = None,
        stop_sym: Optional[str] = None,
        stop_on_right: bool = False,
        stop_on_end: Optional[str] = None,
        bold_factor: Optional[float] = None,
    ) -> List[MathNode]:
        bf = self.bold_factor if bold_factor is None else bold_factor
        stop_kinds = stop_kinds or set()
        items: List[MathNode] = []

        expect_unary = True
        prev_was_named_fn = False

        while self.pos < len(self.tokens):
            tok = self.peek()
            assert tok is not None

            if tok.kind in stop_kinds:
                break
            if stop_sym is not None and tok.kind == 'sym' and tok.val == stop_sym:
                break
            if stop_on_right and tok.kind == 'cmd' and tok.val == 'right':
                break
            if stop_on_end is not None and tok.kind == 'cmd' and tok.val == 'end':
                break

            is_named_fn = tok.kind == 'cmd' and tok.val in NAMED_FUNCTIONS

            # Peek unary/binary symbol cases BEFORE consuming scripts
            if tok.kind == 'sym' and tok.val in ('-', '+'):
                sym = tok.val
                self.advance()
                if expect_unary:
                    items.append(Text(sym, bold_factor=bf))
                    # Guardrail: space unary minus slightly before Frac so '-' never merges into frac bar
                    nxt = self.peek()
                    if sym == '-' and nxt is not None and nxt.kind == 'cmd' and nxt.val in ('frac', 'dfrac', 'tfrac', 'cfrac'):
                        items.append(Space(0.14))
                else:
                    items.append(Text(f' {sym} ', bold_factor=bf))
                expect_unary = True
                prev_was_named_fn = False
                continue

            if tok.kind == 'sym' and tok.val in ('=', ',', ';', ':'):
                sym = tok.val
                self.advance()
                if sym == '=':
                    items.append(Text(' = ', bold_factor=bf))
                    expect_unary = True
                elif sym in (',', ';'):
                    items.append(Text(sym + ' ', bold_factor=bf))
                    expect_unary = True
                else:
                    items.append(Text(': ', bold_factor=bf))
                    expect_unary = True
                prev_was_named_fn = False
                continue

            if tok.kind == 'cmd' and tok.val in SYMBOL_COMMANDS and SYMBOL_COMMANDS[tok.val] in BINARY_REL_SYMBOLS | BINARY_ARITH_SYMBOLS:
                sym = SYMBOL_COMMANDS[tok.val]
                self.advance()
                if sym in ('±', '∓') and expect_unary:
                    items.append(Text(sym, bold_factor=bf))
                else:
                    items.append(Text(f' {sym} ', bold_factor=bf))
                expect_unary = True
                prev_was_named_fn = False
                continue

            if prev_was_named_fn and (
                tok.kind in ('ident', 'num')
                or (tok.kind == 'cmd' and tok.val in SYMBOL_COMMANDS and SYMBOL_COMMANDS[tok.val] not in BINARY_REL_SYMBOLS)
            ):
                items.append(Space(0.14))

            node = self._parse_atom_with_scripts(bold_factor=bf)
            if isinstance(node, Text) and not node.text:
                prev_was_named_fn = False
                continue

            if isinstance(node, Frac) and items:
                prev = items[-1]
                if not isinstance(prev, Space) and not (
                    isinstance(prev, Text)
                    and (not prev.text or prev.text[-1].isspace() or prev.text[-1] in '([{')
                ):
                    items.append(Space(0.14))

            items.append(node)
            prev_was_named_fn = is_named_fn
            if isinstance(node, Text) and node.text in ('(', '[', '{'):
                expect_unary = True
            else:
                expect_unary = False

        return _coalesce_row_items(items)


def _split_top_level_rows(latex: str) -> List[str]:
    """Split a multi-line display equation at top-level `\\\\` outside nested environments/braces."""
    lines: List[str] = []
    buf: List[str] = []
    brace_depth = 0
    env_depth = 0
    i = 0
    n = len(latex)
    while i < n:
        ch = latex[i]
        if ch == '{':
            brace_depth += 1
            buf.append(ch)
            i += 1
        elif ch == '}':
            brace_depth = max(0, brace_depth - 1)
            buf.append(ch)
            i += 1
        elif latex.startswith('\\begin{', i):
            env_depth += 1
            buf.append('\\begin{')
            i += 7
        elif latex.startswith('\\end{', i):
            env_depth = max(0, env_depth - 1)
            buf.append('\\end{')
            i += 5
        elif ch == '\\' and i + 1 < n and latex[i + 1] == '\\' and brace_depth == 0 and env_depth == 0:
            line = ''.join(buf).strip()
            if line:
                lines.append(line)
            buf = []
            i += 2
            # Skip optional [6pt] after \\
            while i < n and latex[i].isspace():
                i += 1
            if i < n and latex[i] == '[':
                end_b = latex.find(']', i + 1)
                if end_b != -1 and end_b - i <= 16:
                    i = end_b + 1
        else:
            buf.append(ch)
            i += 1

    tail = ''.join(buf).strip()
    if tail:
        lines.append(tail)
    return lines


def _strip_outer_display_env(latex: str) -> Tuple[str, bool]:
    """Strip outer align/equation/gather wrapper if present; return (body, is_multiline_env)."""
    s = latex.strip()
    for env in DISPLAY_LINE_ENVS:
        start_tag = f'\\begin{{{env}}}'
        end_tag = f'\\end{{{env}}}'
        if s.startswith(start_tag) and s.endswith(end_tag):
            inner = s[len(start_tag):-len(end_tag)].strip()
            return inner, True
    return s, False


def _strip_alignment_ampersands(line: str) -> str:
    """Remove & alignment tabs at top level while keeping nested matrix/cases & intact."""
    out: List[str] = []
    env_depth = 0
    brace_depth = 0
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '\\' and i + 1 < n and line[i + 1] == '&':
            out.append('\\&')
            i += 2
            continue
        if latex_starts := line.startswith('\\begin{', i):
            _ = latex_starts
            env_depth += 1
            out.append('\\begin{')
            i += 7
            continue
        if line.startswith('\\end{', i):
            env_depth = max(0, env_depth - 1)
            out.append('\\end{')
            i += 5
            continue
        if ch == '{':
            brace_depth += 1
        elif ch == '}':
            brace_depth = max(0, brace_depth - 1)
        if ch == '&' and env_depth == 0 and brace_depth == 0:
            out.append(' ')
            i += 1
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def parse_latex(latex: str, bold_factor: float = 1.0) -> MathNode:
    """Parse a single LaTeX math expression into a handwriting MathNode."""
    cleaned = latex.strip()
    if not cleaned:
        return Text('')
    tokens = _tokenize_latex(cleaned)
    parser = _LatexParser(tokens, raw_src=cleaned, bold_factor=bold_factor)
    items = parser._parse_sequence(bold_factor=bold_factor)
    return _flatten_to_row(items)


def parse_latex_block(latex: str, bold_factor: float = 1.0) -> List[MathNode]:
    """
    Parse a display math block (supporting multi-line align/gather/split/equation environments)
    into a list of line MathNodes.
    """
    body, is_multiline_env = _strip_outer_display_env(latex)
    if not body:
        return [Text('')]

    raw_rows = _split_top_level_rows(body)
    if not raw_rows:
        return [Text('')]

    if len(raw_rows) == 1 and not is_multiline_env:
        return [parse_latex(_strip_alignment_ampersands(raw_rows[0]), bold_factor=bold_factor)]

    nodes: List[MathNode] = []
    for r in raw_rows:
        stripped = _strip_alignment_ampersands(r).strip()
        if not stripped:
            continue
        nodes.append(parse_latex(stripped, bold_factor=bold_factor))
    return nodes or [Text('')]
