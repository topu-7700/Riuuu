"""Source image preprocessing, ASCII grid conversion, and glyph mask rendering."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from config import RenderConfig


@dataclass
class AsciiData:
    cols: int
    rows: int
    art_w: int
    art_h: int
    cell_w: int
    cell_h: int
    chars: List[str]            # len = cols * rows
    lum: List[float]            # Normalized 0..1 brightness per cell (with edge boost)
    raw_lum: List[float]        # Normalized 0..1 raw source luminance
    edge: List[float]           # Normalized 0..1 edge magnitude per cell
    dist_norm: List[float]      # Normalized 0..1 distance from focal eye per cell
    angle_norm: List[float]     # Normalized 0..1 polar angle around focal eye
    src_rgb: List[Tuple[int, int, int]]
    master_mask: Image.Image    # Mode 'L', size (art_w, art_h)
    glyph_cache: Dict[str, Image.Image]  # char -> 'L' tile (cell_w, cell_h)
    font: ImageFont.FreeTypeFont


def _clamp01(v: float) -> float:
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def _build_glyph_cache(
    chars: str,
    font: ImageFont.FreeTypeFont,
    cell_w: int,
    cell_h: int,
) -> Dict[str, Image.Image]:
    """Pre-render crisp centered monospace glyphs at exact cell dimensions."""
    cache: Dict[str, Image.Image] = {}
    unique_chars = set(chars) | set(" /\\|-_~^'`.,")
    for ch in unique_chars:
        tile = Image.new("L", (cell_w, cell_h), 0)
        if ch != " ":
            draw = ImageDraw.Draw(tile)
            bbox = draw.textbbox((0, 0), ch, font=font)
            gw = bbox[2] - bbox[0]
            gh = bbox[3] - bbox[1]
            # Center glyph visually inside cell
            x = (cell_w - gw) / 2.0 - bbox[0]
            y = (cell_h - gh) / 2.0 - bbox[1]
            draw.text((x, y), ch, fill=255, font=font)
        cache[ch] = tile
    return cache


def _compute_sobel(gray: List[float], cols: int, rows: int) -> Tuple[List[float], List[float]]:
    """Compute Sobel edge magnitude (0..1) and gradient angle (radians)."""
    mags = [0.0] * (cols * rows)
    angles = [0.0] * (cols * rows)
    max_mag = 1e-6

    for y in range(1, rows - 1):
        row_off = y * cols
        for x in range(1, cols - 1):
            tl = gray[(y - 1) * cols + (x - 1)]
            tc = gray[(y - 1) * cols + x]
            tr = gray[(y - 1) * cols + (x + 1)]
            ml = gray[row_off + (x - 1)]
            mr = gray[row_off + (x + 1)]
            bl = gray[(y + 1) * cols + (x - 1)]
            bc = gray[(y + 1) * cols + x]
            br = gray[(y + 1) * cols + (x + 1)]

            gx = -tl - 2.0 * ml - bl + tr + 2.0 * mr + br
            gy = -tl - 2.0 * tc - tr + bl + 2.0 * bc + br
            mag = math.hypot(gx, gy)
            idx = row_off + x
            mags[idx] = mag
            angles[idx] = math.atan2(gy, gx)
            if mag > max_mag:
                max_mag = mag

    # Normalize gently using robust high percentile approximation
    sorted_m = sorted(mags)
    norm = sorted_m[int(len(sorted_m) * 0.985)] if sorted_m else max_mag
    norm = max(norm, 0.15)
    for i in range(len(mags)):
        mags[i] = _clamp01(mags[i] / norm)

    return mags, angles


def _directional_char(angle_rad: float) -> str:
    """Map edge gradient angle to a tangent ASCII stroke character."""
    # Tangent direction is perpendicular to gradient
    tangent = (angle_rad + math.pi * 0.5) % math.pi
    deg = math.degrees(tangent)
    if deg < 22.5 or deg >= 157.5:
        return "-"
    if deg < 67.5:
        return "\\"
    if deg < 112.5:
        return "|"
    return "/"


def _focus_weight(nx: float, ny: float, cfg: RenderConfig) -> float:
    """Soft subject mask that keeps both eyes, brows, and hair strands crisp
    while gently dimming the noisy far-left bokeh and far-right scarf border."""
    # Elliptical zone covering both eyes, brows, forehead, and silky hair on the right
    ex = (nx - 0.56) / 0.44
    ey = (ny - 0.60) / 0.56
    d_face = math.hypot(ex, ey)
    # Also boost the far-left eye profile explicitly
    lx = (nx - 0.30) / 0.18
    ly = (ny - 0.68) / 0.28
    d_left_eye = math.hypot(lx, ly)
    # Also boost main right eye iris & lashes
    rx = (nx - cfg.focus_x) / 0.18
    ry = (ny - cfg.focus_y) / 0.26
    d_right_eye = math.hypot(rx, ry)

    base = 1.0 - _clamp01((d_face - 0.55) / 0.95) * cfg.background_dim
    # Extra subtle lift around both eyes
    eye_lift = max(
        _clamp01(1.0 - d_left_eye) * 0.24,
        _clamp01(1.0 - d_right_eye) * 0.32,
    )
    # Soft feather near outer image frame edges so it merges cleanly into darkness
    edge_x = min(nx / 0.045, (1.0 - nx) / 0.040, 1.0)
    edge_y = min(ny / 0.055, (1.0 - ny) / 0.045, 1.0)
    frame_feather = _clamp01(edge_x) ** 0.75 * _clamp01(edge_y) ** 0.70

    return _clamp01((base + eye_lift) * (0.35 + 0.65 * frame_feather))


def build_ascii_data(cfg: RenderConfig) -> AsciiData:
    """Load the source image and generate ASCII characters, metrics, and master glyph mask."""
    if not cfg.input_image.exists():
        raise FileNotFoundError(f"Source image not found: {cfg.input_image}")

    src = Image.open(cfg.input_image).convert("RGB")
    src_w, src_h = src.size

    # Preserve aspect ratio given column count and character cell aspect ratio
    cols = cfg.cols
    cell_w = cfg.cell_width
    cell_h = cfg.cell_height
    raw_rows = (src_h / src_w) * cols * (cell_w / cell_h)
    rows = max(16, int(round(raw_rows)))
    art_w = cols * cell_w
    art_h = rows * cell_h

    # Preprocess image with crisp unsharp mask to bring out eyelashes, iris texture & hair strands
    work = src.filter(ImageFilter.UnsharpMask(radius=1.2, percent=175, threshold=2))
    work = ImageEnhance.Brightness(work).enhance(cfg.brightness)
    work = ImageEnhance.Contrast(work).enhance(cfg.contrast)
    work = ImageEnhance.Sharpness(work).enhance(cfg.sharpness)

    # Downsample with Lanczos to exact ASCII grid resolution
    small_rgb = work.resize((cols, rows), Image.Resampling.LANCZOS)
    small_gray = small_rgb.convert("L")

    rgb_pixels = list(small_rgb.getdata())
    gray_vals = [p / 255.0 for p in small_gray.getdata()]

    # Boost saturation slightly for the source-color whisper
    color_ref = ImageEnhance.Color(small_rgb).enhance(1.55)
    src_rgb = list(color_ref.getdata())

    # Sobel edge map for crisp lashes, eyebrows, eyelids, and hair strands
    edges, angles = _compute_sobel(gray_vals, cols, rows)

    ramp = cfg.ascii_ramp
    ramp_max = len(ramp) - 1

    # Focal point in grid pixel coordinates
    fx = cfg.focus_x * (cols - 1)
    fy = cfg.focus_y * (rows - 1)
    max_dist = max(
        math.hypot(0 - fx, 0 - fy),
        math.hypot(cols - 1 - fx, 0 - fy),
        math.hypot(0 - fx, rows - 1 - fy),
        math.hypot(cols - 1 - fx, rows - 1 - fy),
    )

    chars: List[str] = []
    lum_list: List[float] = []
    raw_lum_list: List[float] = []
    dist_norm: List[float] = []
    angle_norm: List[float] = []

    for y in range(rows):
        ny = y / max(1, rows - 1)
        for x in range(cols):
            nx = x / max(1, cols - 1)
            idx = y * cols + x

            g = gray_vals[idx]
            e = edges[idx]
            w = _focus_weight(nx, ny, cfg)

            # Gamma + subtle S-curve to keep skin silky and highlights sparkling
            toned = _clamp01(g) ** cfg.gamma
            # Apply gentle focus mask so eyes/face shine out of dark terminal space
            raw_l = _clamp01(toned * w)

            # Combine luminance with edge energy so dark eyelashes, iris ring,
            # eyebrow hairs, and silky strands remain unmistakably crisp in neon!
            edge_contrib = e * cfg.edge_boost * (0.45 + 0.55 * w)
            combined = _clamp01(raw_l + edge_contrib)

            # Give the iris catchlight & delicate iris interior inside the main right eye
            # a crisp lift so the eye looks luminous and soulful instead of hollow.
            rx_eye = (nx - cfg.focus_x) / 0.095
            ry_eye = (ny - cfg.focus_y) / 0.145
            d_iris = math.hypot(rx_eye, ry_eye)
            if d_iris < 1.0 and g > 0.12:
                combined = _clamp01(combined + (1.0 - d_iris) * 0.14)

            # Keep ultra-deep shadow areas (inside pupils/dark crevices) clean
            if g < 0.085 and e < 0.24:
                combined *= 0.22

            # Choose character
            if e >= cfg.edge_dir_threshold and combined > 0.24:
                if combined > 0.84:
                    ch = "#"
                else:
                    ch = _directional_char(angles[idx])
            else:
                # Subtle deterministic micro-dither breaks flat contour banding on skin
                dither = (((x * 13 + y * 29) & 7) / 7.0 - 0.5) * 0.042
                ci = int(round(_clamp01(combined + dither) * ramp_max))
                ci = max(0, min(ramp_max, ci))
                ch = ramp[ci]

            # Calculate radial coords relative to focal eye (scaled for visual circularity)
            dx = (x - fx) * (cell_w / max(cell_h, 1))
            dy = y - fy
            d = math.hypot(dx, dy) / (max_dist * (cell_w / max(cell_h, 1)))
            ang = (math.atan2(dy, dx) + math.pi) / (2.0 * math.pi)

            chars.append(ch)
            lum_list.append(combined)
            raw_lum_list.append(raw_l)
            dist_norm.append(_clamp01(d))
            angle_norm.append(ang)

    # Load crisp monospace font and build glyph sprite cache
    font = ImageFont.truetype(cfg.font_path, cfg.font_size)
    glyph_cache = _build_glyph_cache(ramp + cfg.decode_chars, font, cell_w, cell_h)

    # Render master ASCII character mask once (huge speed boost during video render)
    master_mask = Image.new("L", (art_w, art_h), 0)
    for y in range(rows):
        py = y * cell_h
        row_off = y * cols
        for x in range(cols):
            ch = chars[row_off + x]
            if ch != " ":
                master_mask.paste(glyph_cache[ch], (x * cell_w, py))

    return AsciiData(
        cols=cols,
        rows=rows,
        art_w=art_w,
        art_h=art_h,
        cell_w=cell_w,
        cell_h=cell_h,
        chars=chars,
        lum=lum_list,
        raw_lum=raw_lum_list,
        edge=edges,
        dist_norm=dist_norm,
        angle_norm=angle_norm,
        src_rgb=src_rgb,
        master_mask=master_mask,
        glyph_cache=glyph_cache,
        font=font,
    )
