"""
Module 3.1 & 3.4: Personal glyph bank loader, greedy word/stem tokenizer,
anti-repetition variant sampler, and pre-render missing-token scanner.
"""

from __future__ import annotations
from collections import Counter
import json
import os
import random
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image

from .fallback_renderer import FallbackGlyphRenderer, GlyphSlice, InkProfile
from .glyph_naming import STEM_TOKENS, normalize_token


class GlyphBank:
    """Loads extracted user glyph slices and provides greedy matching + fallback synthesis."""

    def __init__(
        self,
        base_dir: str = '.',
        metrics_path: str = 'glyph_metrics.json',
        profile_path: str = 'ink_profile.json',
        fallback_font: Optional[str] = None,
    ):
        self.base_dir = os.path.abspath(base_dir)
        self.metrics_path = (
            metrics_path if os.path.isabs(metrics_path) else os.path.join(self.base_dir, metrics_path)
        )
        self.profile_path = (
            profile_path if os.path.isabs(profile_path) else os.path.join(self.base_dir, profile_path)
        )

        self.variants_meta: Dict[str, List[dict]] = {}
        self.available_tokens: set[str] = set()
        self.ink_profile = InkProfile()
        self._image_cache: Dict[str, Image.Image] = {}
        self._last_used_idx: Dict[str, int] = {}

        if os.path.exists(self.profile_path):
            with open(self.profile_path, 'r', encoding='utf-8') as f:
                self.ink_profile = InkProfile.from_dict(json.load(f))

        if os.path.exists(self.metrics_path):
            with open(self.metrics_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for tok, info in data.get('tokens', {}).items():
                vars_list = info.get('variants', [])
                if vars_list:
                    norm_tok = normalize_token(tok)
                    self.variants_meta[norm_tok] = vars_list
                    self.available_tokens.add(norm_tok)

        # Stem/suffix tokens eligible inside English words
        self.active_stems: List[str] = sorted(
            [t for t in self.available_tokens if len(t) >= 2 and t in STEM_TOKENS],
            key=len,
            reverse=True,
        )
        self.fallback = FallbackGlyphRenderer(self.ink_profile, font_path=fallback_font)

    def has_user_glyph(self, token: str) -> bool:
        return normalize_token(token) in self.variants_meta

    def tokenize_greedy(self, text: str) -> List[str]:
        """
        Split text into tokens using greedy whole-word -> stem -> single-character matching.
        Preserves single spaces ' ' as tokens.
        """
        norm = normalize_token(text)
        tokens: List[str] = []
        i = 0
        n = len(norm)
        while i < n:
            ch = norm[i]
            if ch == ' ':
                tokens.append(' ')
                i += 1
                continue

            if ch.isascii() and ch.isalpha():
                j = i
                while j < n and norm[j].isascii() and norm[j].isalpha():
                    j += 1
                word = norm[i:j]
                if word in self.available_tokens:
                    tokens.append(word)
                else:
                    pos = 0
                    wlen = len(word)
                    while pos < wlen:
                        matched_stem = None
                        for stem in self.active_stems:
                            if word.startswith(stem, pos):
                                matched_stem = stem
                                break
                        if matched_stem is not None:
                            tokens.append(matched_stem)
                            pos += len(matched_stem)
                        else:
                            tokens.append(word[pos])
                            pos += 1
                i = j
            else:
                tokens.append(ch)
                i += 1
        return tokens

    def _load_user_slice(self, token: str, meta: dict) -> GlyphSlice:
        rel_path = meta['file']
        abs_path = rel_path if os.path.isabs(rel_path) else os.path.join(self.base_dir, rel_path)
        if abs_path not in self._image_cache:
            self._image_cache[abs_path] = Image.open(abs_path).convert('RGBA')
        img = self._image_cache[abs_path]
        return GlyphSlice(
            token=token,
            width=int(meta['width']),
            height=int(meta['height']),
            baseline_from_top_px=float(meta['baseline_from_top_px']),
            baseline_offset=float(meta['baseline_offset']),
            x_height_px=float(meta.get('x_height_px', self.ink_profile.x_height_px)),
            image=img,
            is_fallback=False,
            variant_id=f"var_{meta['variant_index']}",
        )

    def sample_slice(self, token: str, rng: random.Random) -> GlyphSlice:
        """
        Pick a glyph slice with anti-repetition (never repeating the immediately
        preceding variant when >= 2 variants exist).
        """
        tok = normalize_token(token)
        user_vars = self.variants_meta.get(tok)
        if user_vars:
            idx = self._choose_non_repeating_index(tok, len(user_vars), rng)
            return self._load_user_slice(tok, user_vars[idx])

        fb_vars = self.fallback.synthesize_variants(tok, n_variants=3)
        idx = self._choose_non_repeating_index(f'__fb__{tok}', len(fb_vars), rng)
        return fb_vars[idx]

    def _choose_non_repeating_index(self, key: str, count: int, rng: random.Random) -> int:
        if count <= 1:
            self._last_used_idx[key] = 0
            return 0
        last = self._last_used_idx.get(key)
        candidates = [k for k in range(count) if k != last]
        chosen = rng.choice(candidates) if candidates else 0
        self._last_used_idx[key] = chosen
        return chosen

    def scan_token_stats(self, nodes: Sequence[Any]) -> Tuple[int, int, List[Tuple[str, int]]]:
        """
        Walk an AST node list before rendering and return
        (total_non_space_tokens, user_hit_tokens, missing_tokens_sorted).
        """
        counts: Counter[str] = Counter()
        total_tokens = 0
        user_hits = 0

        def walk(node: Any) -> None:
            nonlocal total_tokens, user_hits
            if node is None:
                return
            cls_name = type(node).__name__
            if cls_name == 'Text':
                for tok in self.tokenize_greedy(node.text):
                    if tok == ' ':
                        continue
                    total_tokens += 1
                    if self.has_user_glyph(tok):
                        user_hits += 1
                    else:
                        counts[tok] += 1
            elif cls_name == 'Row':
                for item in node.items:
                    walk(item)
            elif cls_name == 'Frac':
                walk(node.num)
                walk(node.den)
            elif cls_name == 'Sqrt':
                walk(node.inner)
                if getattr(node, 'index', None) is not None:
                    walk(node.index)
            elif cls_name in ('Delim', 'Accent', 'CrossOut', 'Boxed'):
                walk(node.inner if hasattr(node, 'inner') else node.base)
            elif cls_name == 'Script':
                walk(node.base)
                walk(node.sub)
                walk(node.sup)
            elif cls_name == 'Matrix':
                walk(node.grid)
            elif cls_name == '_MatrixGrid':
                for row in node.rows:
                    for cell in row:
                        walk(cell)

        for n in nodes:
            walk(n)

        missing = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        return total_tokens, user_hits, missing

    def scan_missing_tokens(self, nodes: Sequence[Any]) -> List[Tuple[str, int]]:
        """
        Walk an AST node list before rendering and return missing tokens sorted
        by descending occurrence count.
        """
        return self.scan_token_stats(nodes)[2]

    def report_missing_tokens(
        self,
        missing: List[Tuple[str, int]],
        fallback_mode: str = 'auto',
    ) -> bool:
        """
        Print missing-token frequencies to stdout and handle strict/interactive prompts.
        Returns True to proceed with rendering, False if the user/caller aborts.
        """
        if not missing:
            print('[GlyphBank] 缺字扫描完成: 全部字符均已命中个人笔迹切片库 (0 缺字)!')
            return True

        total_occ = sum(cnt for _, cnt in missing)
        top_preview = ', '.join(f'{tok} ({cnt}次)' for tok, cnt in missing[:10])
        print(f'[GlyphBank] 缺字扫描完成: 共缺少 {len(missing)} 种字符/符号 (总计 {total_occ} 次)')
        print(f'缺失高频符号: {top_preview}')
        if len(missing) > 10:
            rest = ', '.join(f'{tok}({cnt})' for tok, cnt in missing[10:])
            print(f'其余缺失符号: {rest}')

        if fallback_mode == 'strict':
            print(
                '[GlyphBank] --fallback strict 已启用: 已中止渲染。'
                '请将缺失字符填入 patch_template.pdf 并更新 patches/patch_labels.txt 后运行 extract_glyphs.py。'
            )
            return False

        if fallback_mode == 'ask' and sys.stdin is not None and sys.stdin.isatty():
            ans = input(
                '是否使用“风格化开源手写字体 + 个人笔触拟合”直接兜底渲染？'
                ' [Enter=直接兜底 / q=退出去 patch_template.pdf 补采]: '
            ).strip().lower()
            if ans == 'q':
                print('已取消渲染，请补采后重新运行。')
                return False

        return True
