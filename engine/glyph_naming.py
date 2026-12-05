"""Windows-safe token-to-directory naming and token normalization helpers."""

from __future__ import annotations
import hashlib

SYMBOL_SLUGS = {
    'ω': 'omega',
    'θ': 'theta',
    'φ': 'phi',
    'π': 'pi',
    'Δ': 'Delta_cap',
    'δ': 'delta',
    '∂': 'partial',
    'ζ': 'zeta',
    'ξ': 'xi',
    'λ': 'lambda',
    'μ': 'mu',
    'σ': 'sigma',
    'τ': 'tau',
    'α': 'alpha',
    'β': 'beta',
    'γ': 'gamma',
    'ε': 'epsilon',
    'η': 'eta',
    'ρ': 'rho',
    'ψ': 'psi',
    'Ω': 'Omega_cap',
    'Σ': 'Sigma_cap',
    'Π': 'Pi_cap',
    '≈': 'approx',
    '±': 'plusminus',
    '≤': 'le',
    '≥': 'ge',
    '≠': 'ne',
    '∞': 'infty',
    '+': 'plus',
    '-': 'minus',
    '=': 'eq',
    ':': 'colon',
    ',': 'comma',
    '.': 'dot',
    ';': 'semicolon',
    '(': 'lparen',
    ')': 'rparen',
    '[': 'lbracket',
    ']': 'rbracket',
    '{': 'lbrace',
    '}': 'rbrace',
    '/': 'slash',
    '*': 'asterisk',
    '?': 'question',
    '!': 'exclam',
    "'": 'apos',
    '"': 'quote',
    '<': 'lt',
    '>': 'gt',
    '^': 'caret',
    '_': 'underscore',
    '|': 'pipe',
    '~': 'tilde',
    '×': 'times',
    '÷': 'div',
    '√': 'sqrt',
    '∫': 'int',
    '·': 'cdot',
    '°': 'deg',
}

STEM_TOKENS = frozenset({'ing', 'tion'})

TOKEN_ALIASES = {
    '−': '-',
    '–': '-',
    '—': '-',
    '∗': '*',
    '’': "'",
    '‘': "'",
    '“': '"',
    '”': '"',
}


def normalize_token(token: str) -> str:
    """Normalize typographic variants to canonical ASCII/Unicode tokens."""
    if len(token) == 1:
        return TOKEN_ALIASES.get(token, token)
    return ''.join(TOKEN_ALIASES.get(ch, ch) for ch in token)


def token_to_dirname(token: str) -> str:
    """Map any token to a unique, Windows NTFS case-insensitive-safe directory name."""
    token = normalize_token(token)
    if len(token) == 1:
        if token.isascii() and 'a' <= token <= 'z':
            return f'lc_{token}'
        if token.isascii() and 'A' <= token <= 'Z':
            return f'uc_{token}'
        if token.isascii() and '0' <= token <= '9':
            return f'dig_{token}'
        if token in SYMBOL_SLUGS:
            return f'sym_{SYMBOL_SLUGS[token]}'
        return f'u_{ord(token):04x}'

    safe_parts = []
    upper_indices = []
    has_non_ascii_or_sym = False
    for idx, ch in enumerate(token):
        if ch.isascii() and ch.isalnum():
            safe_parts.append(ch)
            if ch.isupper():
                upper_indices.append(str(idx))
        elif ch in SYMBOL_SLUGS:
            safe_parts.append(f'_{SYMBOL_SLUGS[ch]}_')
            has_non_ascii_or_sym = True
        else:
            safe_parts.append(f'_u{ord(ch):04x}_')
            has_non_ascii_or_sym = True

    slug = ''.join(safe_parts).strip('_') or 'tok'
    if upper_indices:
        case_tag = '_U' + ''.join(upper_indices)
        if len(case_tag) > 12:
            digest = hashlib.sha1(token.encode('utf-8')).hexdigest()[:6]
            case_tag = f'_U{digest}'
        return f'word_{slug}{case_tag}'
    if has_non_ascii_or_sym:
        digest = hashlib.sha1(token.encode('utf-8')).hexdigest()[:4]
        return f'word_{slug}_{digest}'
    return f'word_{slug}'
