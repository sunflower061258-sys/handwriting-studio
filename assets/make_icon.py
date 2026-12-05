"""
Generates the Apple macOS-inspired Liquid Glass squircle app icon
(`assets/app_icon.png` and `assets/app_icon.ico`) for Handwriting Studio.
"""

from __future__ import annotations
import math
import os

from PIL import Image, ImageDraw, ImageFilter


def _make_squircle_mask(size: int, margin: int, power: float = 4.6) -> Image.Image:
    """Superellipse squircle alpha mask (supersampled 2x for silky edges)."""
    scale = 2
    s = size * scale
    half = (s - 2 * margin * scale) * 0.5
    cx = cy = s * 0.5
    mask = Image.new('L', (s, s), 0)
    px = mask.load()
    for y in range(s):
        dy = abs((y + 0.5 - cy) / half)
        if dy > 1.04:
            continue
        dy_p = dy ** power
        for x in range(s):
            dx = abs((x + 0.5 - cx) / half)
            if dx > 1.04:
                continue
            r = (dx ** power + dy_p) ** (1.0 / power)
            if r <= 0.992:
                px[x, y] = 255
            elif r < 1.008:
                alpha = int(255 * (1.008 - r) / 0.016)
                px[x, y] = max(0, min(255, alpha))
    return mask.resize((size, size), Image.Resampling.LANCZOS)


def build_app_icon(out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    size = 512
    margin = 34
    mask = _make_squircle_mask(size, margin)

    # 1. Sapphire-to-sky luminous Liquid Glass gradient backdrop
    grad = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    gpx = grad.load()
    for y in range(size):
        ty = max(0.0, min(1.0, (y - margin) / (size - 2 * margin)))
        for x in range(size):
            tx = max(0.0, min(1.0, (x - margin) / (size - 2 * margin)))
            t = 0.72 * ty + 0.28 * (1.0 - tx)
            # Top-right bright sky (#5AC8FA) -> deep luminous sapphire (#0A6CFF -> #1648D8)
            r = int(86 * (1 - t) + 18 * t)
            g = int(198 * (1 - t) + 108 * t)
            b = int(252 * (1 - t) + 245 * t)
            gpx[x, y] = (r, g, b, 255)

    # 2. Inner specular radial light orb + top liquid glass sheen
    sheen = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    sd.ellipse([60, -70, 440, 260], fill=(255, 255, 255, 118))
    sd.ellipse([190, 240, 520, 520], fill=(130, 230, 255, 70))
    sheen = sheen.filter(ImageFilter.GaussianBlur(42))
    grad = Image.alpha_composite(grad, sheen)

    # 3. Crisp bright glass inner rim stroke
    rim_outer = _make_squircle_mask(size, margin)
    rim_inner = _make_squircle_mask(size, margin + 5)
    rim_img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    rim_px = rim_img.load()
    ro = rim_outer.load()
    ri = rim_inner.load()
    for y in range(size):
        vertical_fade = max(0.28, 1.0 - 0.65 * (y / size))
        for x in range(size):
            ring = max(0, ro[x, y] - ri[x, y])
            if ring > 0:
                rim_px[x, y] = (255, 255, 255, int(ring * 0.72 * vertical_fade))
    grad = Image.alpha_composite(grad, rim_img)

    # Apply squircle silhouette mask
    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    canvas.paste(grad, (0, 0), mask)

    # 4. Minimalist crisp Apple Pencil / fountain pen & fluid calligraphic stroke
    art_scale = 2
    s2 = size * art_scale

    # Flowing S-curve ink ribbon ending right under the pencil nib
    curve_pts = []
    n_pts = 220
    for i in range(n_pts):
        t = i / (n_pts - 1)
        px_c = 116.0 + (262.0 - 116.0) * t
        py_c = 376.0 - 22.0 * math.sin(t * math.pi * 1.65) - 38.0 * (t ** 1.35)
        r_c = 4.5 + 5.2 * math.sin(t * math.pi * 0.92)
        curve_pts.append((px_c, py_c, r_c))

    art_shadow = Image.new('RGBA', (s2, s2), (0, 0, 0, 0))
    ash = ImageDraw.Draw(art_shadow)
    for px_c, py_c, r_c in curve_pts:
        sx, sy, sr = px_c * art_scale + 6, py_c * art_scale + 16, r_c * art_scale * 1.05
        ash.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(10, 40, 120, 72))
    pen_poly = [(310, 318), (275, 286), (368, 130), (404, 152)]
    ash.polygon([((x + 4) * art_scale, (y + 10) * art_scale) for x, y in pen_poly], fill=(10, 40, 120, 82))
    art_shadow = art_shadow.filter(ImageFilter.GaussianBlur(18)).resize((size, size), Image.Resampling.LANCZOS)
    canvas = Image.alpha_composite(canvas, art_shadow)

    art = Image.new('RGBA', (s2, s2), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art)
    # Silky smooth supersampled variable-width calligraphic ink stroke
    for px_c, py_c, r_c in curve_pts:
        sx, sy, sr = px_c * art_scale, py_c * art_scale, r_c * art_scale
        ad.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 255, 255, 242))

    # Crisp white Apple Pencil body + tapered nib
    # Centerline from (262, 336) tip -> (394, 132) cap
    ux, uy = 0.543, -0.840  # unit vector along shaft
    nx, ny = 0.840, 0.543   # perpendicular normal
    nib_tip = (262 * art_scale, 336 * art_scale)
    collar_center = (292 * art_scale, 290 * art_scale)
    top_center = (394 * art_scale, 132 * art_scale)
    half_w = 21.0 * art_scale

    p_cl = (collar_center[0] - nx * half_w, collar_center[1] - ny * half_w)
    p_cr = (collar_center[0] + nx * half_w, collar_center[1] + ny * half_w)
    p_tl = (top_center[0] - nx * half_w, top_center[1] - ny * half_w)
    p_tr = (top_center[0] + nx * half_w, top_center[1] + ny * half_w)

    # Nib cone (frosted luminous tip)
    ad.polygon([nib_tip, p_cl, p_cr], fill=(235, 248, 255, 250))
    # Pencil shaft (pure bright white)
    ad.polygon([p_cl, p_cr, p_tr, p_tl], fill=(255, 255, 255, 252))
    # Rounded end cap
    ad.ellipse(
        [top_center[0] - half_w, top_center[1] - half_w, top_center[0] + half_w, top_center[1] + half_w],
        fill=(255, 255, 255, 252),
    )
    # Subtle glass collar band separating nib and body
    band_a = (collar_center[0] + ux * 8 * art_scale, collar_center[1] + uy * 8 * art_scale)
    ad.line(
        [
            (band_a[0] - nx * half_w, band_a[1] - ny * half_w),
            (band_a[0] + nx * half_w, band_a[1] + ny * half_w),
        ],
        fill=(140, 210, 255, 210),
        width=6 * art_scale,
    )
    # Fine sapphire tip dot
    tip_r = 5 * art_scale
    ad.ellipse(
        [nib_tip[0] - tip_r, nib_tip[1] - tip_r, nib_tip[0] + tip_r, nib_tip[1] + tip_r],
        fill=(16, 118, 255, 255),
    )

    art = art.resize((size, size), Image.Resampling.LANCZOS)
    canvas = Image.alpha_composite(canvas, art)

    png_path = os.path.join(out_dir, 'app_icon.png')
    ico_path = os.path.join(out_dir, 'app_icon.ico')
    canvas.save(png_path)
    canvas.save(
        ico_path,
        format='ICO',
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f'Generated {png_path} and {ico_path}')


if __name__ == '__main__':
    assets_dir = os.path.abspath(os.path.dirname(__file__))
    build_app_icon(assets_dir)
