"""Animation math, neon gradients, glow/bloom, scanlines, particles, and HUD overlays."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from ascii_art import AsciiData
from config import RenderConfig


def clamp01(v: float) -> float:
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def smootherstep(edge0: float, edge1: float, x: float) -> float:
    """Quintic C2-continuous easing (zero velocity AND zero acceleration at endpoints)."""
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp01(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def ease_in_cubic(t: float) -> float:
    t = clamp01(t)
    return t * t * t


def sample_palette(palette: List[Tuple[int, int, int]], phase: float) -> Tuple[float, float, float]:
    """Smoothly interpolate across a cyclic RGB palette for phase in (-inf, inf)."""
    n = len(palette)
    p = (phase % 1.0) * n
    i0 = int(p) % n
    i1 = (i0 + 1) % n
    f = p - int(p)
    # Cosine smoothing makes transitions velvety across neon stops
    f = 0.5 - 0.5 * math.cos(f * math.pi)
    c0 = palette[i0]
    c1 = palette[i1]
    return (
        c0[0] + (c1[0] - c0[0]) * f,
        c0[1] + (c1[1] - c0[1]) * f,
        c0[2] + (c1[2] - c0[2]) * f,
    )


@dataclass
class AmbientParticle:
    x0: float
    y0: float
    vx_cycles: int
    vy_cycles: int
    phase: float
    radius: float
    color_offset: float
    alpha: float
    glyph: str


class VisualEffects:
    """Precomputed static assets & per-frame compositing helpers."""

    def __init__(self, cfg: RenderConfig, data: AsciiData) -> None:
        self.cfg = cfg
        self.data = data
        self.rng = random.Random(cfg.seed)

        # Deterministic per-cell phases for smooth periodic shimmer & reveal jitter
        count = data.cols * data.rows
        self.cell_jitter = [self.rng.random() for _ in range(count)]
        self.cell_phase = [self.rng.random() * 2.0 * math.pi for _ in range(count)]
        self.cell_freq = [self.rng.choice([2, 3, 4, 5]) for _ in range(count)]
        self.cell_morph_slot = [self.rng.random() for _ in range(count)]
        self.cell_nx = [(i % data.cols) / max(1, data.cols - 1) for i in range(count)]
        self.cell_ny = [(i // data.cols) / max(1, data.rows - 1) for i in range(count)]

        # Build reusable background canvas (deep radial gradient + subtle CRT scanlines)
        self.base_bg = self._build_background()
        self.scanline_mask = self._build_scanline_mask()

        # HUD & subtitle fonts
        self.hud_font = ImageFont.truetype(cfg.hud_font_path, 15)
        self.hud_font_small = ImageFont.truetype(cfg.hud_font_path, 12)
        self.subtitle_font = ImageFont.truetype(cfg.subtitle_font_path, cfg.subtitle_font_size)

        # Ambient background floating particles (seamless periodic trajectories)
        self.particles = self._build_particles()

        # Fast lookup table for palette (1024 entries)
        self.palette_lut = [sample_palette(cfg.palette, i / 1024.0) for i in range(1024)]

    def _build_background(self) -> Image.Image:
        """Pure jet-black backdrop for crisp high-contrast monochrome ASCII."""
        return Image.new("RGB", (self.cfg.width, self.cfg.height), self.cfg.bg_color)

    def _build_scanline_mask(self) -> Image.Image:
        """Subtle horizontal CRT scanline multiplier image."""
        w, h = self.cfg.width, self.cfg.height
        dark_val = int(round(255 * (1.0 - self.cfg.scanline_darkness)))
        row_dark = bytes([dark_val, dark_val, dark_val]) * w
        row_bright = bytes([255, 255, 255]) * w
        rows = []
        for y in range(h):
            if y % 3 == 0:
                rows.append(row_dark)
            else:
                rows.append(row_bright)
        return Image.frombytes("RGB", (w, h), b"".join(rows))

    def _build_particles(self) -> List[AmbientParticle]:
        glyphs = [".", "+", ":", "*", "·", "0", "1", "°"]
        out: List[AmbientParticle] = []
        for _ in range(self.cfg.ambient_particles):
            # Place more particles near top/bottom letterbox margins so eyes remain uncluttered
            y0 = self.rng.random()
            if 0.24 < y0 < 0.76 and self.rng.random() < 0.72:
                y0 = self.rng.choice([self.rng.uniform(0.02, 0.20), self.rng.uniform(0.80, 0.98)])
            out.append(
                AmbientParticle(
                    x0=self.rng.random(),
                    y0=y0,
                    vx_cycles=self.rng.choice([-1, 0, 1]),
                    vy_cycles=self.rng.choice([-1, 1]),
                    phase=self.rng.random() * 2.0 * math.pi,
                    radius=self.rng.uniform(0.8, 1.8),
                    color_offset=self.rng.random(),
                    alpha=self.rng.uniform(0.18, 0.48),
                    glyph=self.rng.choice(glyphs),
                )
            )
        return out

    def compute_timeline(self, u: float) -> Tuple[float, float, float]:
        """Return (scale, eye_close_amt, scan_x) for normalized time u in [0, 1).
        The full portrait remains visible; eye_close_amt in [0, 1] animates both eyes."""
        cfg = self.cfg

        # Smooth symmetric zoom cycle: 1.00 -> 1.06 -> 1.00 across the loop
        scale = cfg.scale_hold_start + (cfg.scale_hold_end - cfg.scale_hold_start) * (
            0.5 - 0.5 * math.cos(2.0 * math.pi * u)
        )

        # Eye close amount: 1.0 = eyes closed, 0.0 = eyes wide open
        # Using quintic smootherstep for ultra-fluid, organic eyelid motion
        if u < cfg.eye_open_start:
            close_amt = 1.0
        elif u < cfg.eye_open_end:
            close_amt = 1.0 - smootherstep(cfg.eye_open_start, cfg.eye_open_end, u)
        elif u < cfg.eye_close_start:
            close_amt = 0.0
            # Gentle natural mid-video blinks
            for center in cfg.mid_blinks:
                d_blink = abs(u - center)
                if d_blink < cfg.mid_blink_half_dur:
                    bp = 1.0 - (d_blink / cfg.mid_blink_half_dur)
                    close_amt = max(close_amt, smootherstep(0.0, 1.0, bp) ** 1.15)
        elif u < cfg.eye_close_end:
            close_amt = smootherstep(cfg.eye_close_start, cfg.eye_close_end, u)
        else:
            close_amt = 1.0

        # Subtle sweeping neon scan-bar across the open showcase section
        scan_x = -1.0
        if cfg.scan_bar_enabled and (cfg.eye_open_end + 0.04) < u < (cfg.eye_close_start - 0.04):
            sp = (u - (cfg.eye_open_end + 0.04)) / max(
                1e-6, (cfg.eye_close_start - 0.04) - (cfg.eye_open_end + 0.04)
            )
            scan_x = -0.18 + sp * 1.36

        return scale, clamp01(close_amt), scan_x

    def _apply_eye_blink(
        self,
        close_amt: float,
        lum_work: List[float],
        raw_lum_work: List[float],
        glyph_mask: Image.Image,
    ) -> None:
        """Anatomically close/open both eyes in Riuuu.jpeg on the ASCII grid."""
        if close_amt <= 0.005:
            return

        data = self.data
        cols, rows = data.cols, data.rows
        cell_w, cell_h = data.cell_w, data.cell_h
        ramp = self.cfg.ascii_ramp
        ramp_max = len(ramp) - 1
        glyph_cache = data.glyph_cache

        # Define both eye regions in normalized (nx, ny) coordinates mapped from Riuuu.jpeg:
        # (nx0, nx1, top_left, top_mid, top_right, bot_left, bot_mid, bot_right, skin_top_ny, skin_bot_ny)
        eye_specs = [
            # Main right eye (viewer's right)
            (0.535, 0.750, 0.665, 0.615, 0.695, 0.790, 0.840, 0.730, 0.585, 0.865),
            # Left eye in 3/4 profile (viewer's left)
            (0.252, 0.372, 0.668, 0.635, 0.720, 0.785, 0.812, 0.742, 0.595, 0.840),
        ]

        for (nx0, nx1, tl, tm, tr, bl, bm, br, skin_top_ny, skin_bot_ny) in eye_specs:
            c0 = max(1, int(math.floor(nx0 * (cols - 1))))
            c1 = min(cols - 2, int(math.ceil(nx1 * (cols - 1))))
            r0 = max(1, int(math.floor((min(tl, tm, tr) - 0.03) * (rows - 1))))
            r1 = min(rows - 2, int(math.ceil((max(bl, bm, br) + 0.03) * (rows - 1))))

            for x in range(c0, c1 + 1):
                nx = x / max(1, cols - 1)
                t = (nx - nx0) / max(1e-6, nx1 - nx0)
                if t < 0.0 or t > 1.0:
                    continue

                # Smooth quadratic interpolation along upper & lower eyelid contours
                # Peak near t=0.45..0.5
                s_curve = math.sin(t * math.pi)
                y_open_top_n = (1.0 - t) * tl + t * tr + (tm - 0.5 * (tl + tr)) * s_curve
                y_open_bot_n = (1.0 - t) * bl + t * br + (bm - 0.5 * (bl + br)) * s_curve

                y_top_open = y_open_top_n * (rows - 1)
                y_bot_open = y_open_bot_n * (rows - 1)
                # Where upper and lower lids meet when fully closed (natural downward curve)
                y_meet = y_top_open + 0.78 * (y_bot_open - y_top_open)

                y_cur_top = y_top_open + close_amt * (y_meet - y_top_open)
                y_cur_bot = y_bot_open - close_amt * (y_bot_open - y_meet)

                # Reference skin brightness sampled smoothly across 3 rows above/below to avoid banding
                r_skin_top = max(1, min(rows - 2, int(round(skin_top_ny * (rows - 1)))))
                r_skin_bot = max(1, min(rows - 2, int(round(skin_bot_ny * (rows - 1)))))
                skin_top_l = (
                    data.lum[(r_skin_top - 1) * cols + x] * 0.25
                    + data.lum[r_skin_top * cols + x] * 0.50
                    + data.lum[(r_skin_top + 1) * cols + x] * 0.25
                )
                skin_bot_l = (
                    data.lum[(r_skin_bot - 1) * cols + x] * 0.25
                    + data.lum[r_skin_bot * cols + x] * 0.50
                    + data.lum[(r_skin_bot + 1) * cols + x] * 0.25
                )
                skin_top_raw = data.raw_lum[r_skin_top * cols + x]
                skin_bot_raw = data.raw_lum[r_skin_bot * cols + x]

                # Tangent lash character along the curved closing lid
                slope = (tr - tl) * (rows - 1) / max(1.0, c1 - c0)
                lash_slope = slope + (0.28 * math.cos(t * math.pi))
                if lash_slope < -0.18:
                    lash_ch = "/"
                elif lash_slope > 0.18:
                    lash_ch = "\\"
                else:
                    lash_ch = "-" if close_amt < 0.75 else "~"

                for y in range(r0, r1 + 1):
                    idx = y * cols + x
                    # Only modify pixels inside the open eye aperture
                    if y < y_top_open - 0.8 or y > y_bot_open + 0.8:
                        continue

                    # Sub-pixel continuous eyelid coverage & lash weights eliminate row-stepping!
                    orig_l = lum_work[idx]
                    orig_raw = raw_lum_work[idx]

                    if y < y_cur_top + 1.0 and y <= y_cur_bot:
                        # Fractional coverage by descending upper eyelid (0 = open eye, 1 = covered by lid)
                        upper_cov = clamp01((y_cur_top - y + 0.6) / 1.4)
                        frac = clamp01((y - y_top_open) / max(1.0, y_cur_top - y_top_open))
                        lid_shade = 0.94 + 0.12 * math.sin(frac * math.pi) - 0.22 * (frac ** 2.2)
                        lid_l = clamp01(max(skin_top_l, 0.44) * lid_shade)
                        lid_raw = clamp01(max(skin_top_raw, 0.36) * lid_shade)

                        # Smooth Gaussian lash band right at y_cur_top
                        lash_w = math.exp(-((y - y_cur_top) / 0.78) ** 2)
                        lash_l = 0.30 - 0.06 * close_amt

                        # Subtle 3D shadow just below the lid
                        below_dist = max(0.0, y - y_cur_top)
                        eye_shadow = 0.55 + 0.45 * clamp01(below_dist / 1.8)
                        eye_l = orig_l * eye_shadow
                        eye_raw = orig_raw * eye_shadow

                        # Smoothly blend eye interior -> upper lid skin -> lash line
                        blended_l = eye_l * (1.0 - upper_cov) + lid_l * upper_cov
                        final_l = blended_l * (1.0 - lash_w * 0.78) + lash_l * (lash_w * 0.78)
                        final_raw = orig_raw * (1.0 - upper_cov) + lid_raw * upper_cov

                        lum_work[idx] = clamp01(final_l)
                        raw_lum_work[idx] = clamp01(final_raw * (1.0 - lash_w * 0.65))

                        if lash_w > 0.58:
                            ch = lash_ch
                        elif upper_cov > 0.35:
                            ci = max(0, min(ramp_max, int(round(lum_work[idx] * ramp_max))))
                            ch = ramp[ci]
                        else:
                            # Keep original photographic glyph while smoothly dimming under shadow
                            continue
                        glyph_mask.paste(glyph_cache[ch], (x * cell_w, y * cell_h))
                    elif y > y_cur_bot - 0.8:
                        # Sub-pixel continuous lower eyelid rise
                        lower_cov = clamp01((y - y_cur_bot + 0.5) / 1.2)
                        if lower_cov > 0.05:
                            bot_l = clamp01(skin_bot_l * 0.86)
                            bot_raw = clamp01(skin_bot_raw * 0.86)
                            lum_work[idx] = orig_l * (1.0 - lower_cov) + bot_l * lower_cov
                            raw_lum_work[idx] = orig_raw * (1.0 - lower_cov) + bot_raw * lower_cov
                            if lower_cov > 0.45:
                                ci = max(0, min(ramp_max, int(round(lum_work[idx] * ramp_max))))
                                ch = ramp[ci]
                                glyph_mask.paste(glyph_cache[ch], (x * cell_w, y * cell_h))

    def render_ascii_layer(
        self,
        frame_idx: int,
        u: float,
        close_amt: float,
        scan_x: float,
    ) -> Image.Image:
        """Build the glowing, animated RGB ASCII art layer at native art dimensions."""
        cfg = self.cfg
        data = self.data
        cols, rows = data.cols, data.rows
        cw, ch = data.cell_w, data.cell_h
        n = cols * rows

        theta = 2.0 * math.pi * u
        lut = self.palette_lut
        palette_shift = u * cfg.palette_cycles
        src_mix = cfg.source_color_mix
        inv_src_mix = 1.0 - src_mix
        white_mix = cfg.highlight_white_mix
        flicker_amp = cfg.flicker_strength
        ramp = cfg.ascii_ramp
        ramp_len = len(ramp)

        # Copy master mask & luminance lists so we can apply anatomical eye blink cleanly
        glyph_mask = data.master_mask.copy()
        glyph_cache = data.glyph_cache
        lum_arr = list(data.lum)
        raw_lum_arr = list(data.raw_lum)
        self._apply_eye_blink(close_amt, lum_arr, raw_lum_arr, glyph_mask)

        dist_arr = data.dist_norm
        src_rgb = data.src_rgb
        phase_arr = self.cell_phase
        freq_arr = self.cell_freq
        morph_slot = self.cell_morph_slot
        nx_arr = self.cell_nx
        ny_arr = self.cell_ny
        base_chars = data.chars

        color_buf = bytearray(n * 3)

        # Slow breathing pulse across entire piece (exact integer loop)
        breath = 1.0 + 0.055 * math.sin(theta * 2.0)

        # Time bucket for subtle periodic idle glyph morphing
        tick = frame_idx // 2

        for i in range(n):
            lum = lum_arr[i]
            if lum < 0.02:
                continue

            d = dist_arr[i]
            nx = nx_arr[i]
            ny = ny_arr[i]

            # --- Subtle flowing neon gradient (seamless periodic loop) ---
            wave = (
                nx * cfg.gradient_spatial_freq
                + ny * 0.36
                - palette_shift
                + 0.09 * math.sin(theta + ny * 3.8 + d * 2.2)
            )
            lut_idx = int((wave % 1.0) * 1024) & 1023
            pr, pg, pb = lut[lut_idx]

            # Blend with original image hue/warmth so Riuuu.jpeg stays organically present
            sr, sg, sb = src_rgb[i]
            r = pr * inv_src_mix + sr * src_mix
            g = pg * inv_src_mix + sg * src_mix
            b = pb * inv_src_mix + sb * src_mix

            # --- Subtle flicker shimmer (periodic sine per cell) ---
            flick = 1.0 + flicker_amp * math.sin(theta * freq_arr[i] + phase_arr[i])

            # --- Gentle luminous scan-bar pass ---
            scan_boost = 0.0
            if scan_x >= -0.15:
                # Slight diagonal slant gives sleek cybernetic feel
                dist_scan = abs((nx - ny * 0.14) - scan_x)
                if dist_scan < 0.09:
                    scan_boost = (1.0 - dist_scan / 0.09) ** 2.2

            # --- Highlight intensity: bright, crisp, high-contrast monochrome ---
            intensity = (0.20 + 0.98 * (lum ** 0.82)) * breath * flick
            if scan_boost > 0.0:
                intensity *= 1.0 + scan_boost * 0.26

            # Push very bright highlights (catchlights, bright sclera) slightly toward white
            peak = max(0.0, (raw_lum_arr[i] - 0.68) / 0.32)
            wm = peak * white_mix + scan_boost * 0.25
            if wm > 0.0:
                wm = min(0.75, wm)
                r = r + (255.0 - r) * wm
                g = g + (255.0 - g) * wm
                b = b + (255.0 - b) * wm

            ri = int(r * intensity)
            gi = int(g * intensity)
            bi = int(b * intensity)
            o = i * 3
            color_buf[o] = 255 if ri > 255 else (0 if ri < 0 else ri)
            color_buf[o + 1] = 255 if gi > 255 else (0 if gi < 0 else gi)
            color_buf[o + 2] = 255 if bi > 255 else (0 if bi < 0 else bi)

            # --- Very restrained idle shimmer on a tiny fraction of non-critical cells ---
            # Keep the eyes sharp & rock-solid (slightly lower morph rate near focal eyes)
            if base_chars[i] != " ":
                rate = cfg.morph_fraction * (0.35 if d < 0.28 else 1.0)
                if morph_slot[i] < rate:
                    phase_val = math.sin(theta * freq_arr[i] + phase_arr[i])
                    if phase_val > 0.92:
                        base_ci = int(round(lum * (ramp_len - 1)))
                        alt_ci = max(1, min(ramp_len - 1, base_ci + ((tick + i) % 3) - 1))
                        alt_ch = ramp[alt_ci]
                        gx = (i % cols) * cw
                        gy = (i // cols) * ch
                        glyph_mask.paste(glyph_cache[alt_ch], (gx, gy))

        # Upscale exact per-cell color map with NEAREST => crisp uniformly colored glyphs
        cell_colors = Image.frombytes("RGB", (cols, rows), bytes(color_buf))
        color_big = cell_colors.resize((data.art_w, data.art_h), Image.Resampling.NEAREST)
        mask_rgb = glyph_mask.convert("RGB")
        sharp = ImageChops.multiply(color_big, mask_rgb)

        # Two-stage neon bloom / glow
        half_w, half_h = max(1, data.art_w // 2), max(1, data.art_h // 2)
        qtr_w, qtr_h = max(1, data.art_w // 4), max(1, data.art_h // 4)

        tight = (
            sharp.resize((half_w, half_h), Image.Resampling.BILINEAR)
            .filter(ImageFilter.GaussianBlur(radius=cfg.glow_tight_radius))
            .resize((data.art_w, data.art_h), Image.Resampling.BILINEAR)
        )
        wide = (
            sharp.resize((qtr_w, qtr_h), Image.Resampling.BILINEAR)
            .filter(ImageFilter.GaussianBlur(radius=cfg.glow_wide_radius))
            .resize((data.art_w, data.art_h), Image.Resampling.BILINEAR)
        )

        # Additive bloom compositing (crisp core + tight neon edge + soft halo)
        glow_tight = tight.point(lambda p: int(p * cfg.glow_tight_strength))
        glow_wide = wide.point(lambda p: int(p * cfg.glow_wide_strength))
        bloomed = ImageChops.add(sharp, glow_tight)
        bloomed = ImageChops.add(bloomed, glow_wide)
        return bloomed

    def _draw_particles(self, canvas: Image.Image, u: float, frame_alpha: float) -> None:
        """Subtle floating digital dust particles in dark outer atmosphere."""
        w, h = self.cfg.width, self.cfg.height
        theta = 2.0 * math.pi * u
        overlay = Image.new("RGB", (w, h), (0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        lut = self.palette_lut
        for pt in self.particles:
            x = ((pt.x0 + pt.vx_cycles * u + 0.015 * math.sin(theta + pt.phase)) % 1.0) * w
            y = ((pt.y0 + pt.vy_cycles * u * 0.25 + 0.02 * math.cos(theta + pt.phase)) % 1.0) * h
            twinkle = 0.45 + 0.55 * math.sin(theta * 2.0 + pt.phase)
            a = pt.alpha * twinkle * (0.35 + 0.65 * frame_alpha)
            if a <= 0.05:
                continue
            lut_idx = int(((pt.color_offset + u * self.cfg.palette_cycles) % 1.0) * 1024) & 1023
            cr, cg, cb = lut[lut_idx]
            col = (int(cr * a), int(cg * a), int(cb * a))
            draw.text((x, y), pt.glyph, fill=col, font=self.hud_font_small)
        return overlay

    def _draw_hud(
        self,
        canvas: Image.Image,
        u: float,
        scale: float,
        global_alpha: float,
        open_prog: float,
        close_prog: float,
    ) -> Image.Image:
        """Minimal, sleek cyberpunk corner brackets & delicate hairline frame."""
        w, h = self.cfg.width, self.cfg.height
        overlay = Image.new("RGB", (w, h), (0, 0, 0))
        if not self.cfg.show_hud:
            return overlay

        draw = ImageDraw.Draw(overlay)
        # Expansion of frame lines tracks the opening/closing energy
        if open_prog < 1.0:
            expand = ease_out_cubic(open_prog)
        elif close_prog > 0.0:
            expand = 1.0 - ease_in_out_cubic(close_prog)
        else:
            expand = 1.0

        hud_alpha = clamp01(0.18 + 0.72 * expand) * clamp01(global_alpha + 0.22 * (1.0 - expand))
        lut_idx = int(((u * self.cfg.palette_cycles + 0.05) % 1.0) * 1024) & 1023
        c1 = self.palette_lut[lut_idx]
        lut_idx2 = int(((u * self.cfg.palette_cycles + 0.45) % 1.0) * 1024) & 1023
        c2 = self.palette_lut[lut_idx2]

        line_col = (int(c1[0] * 0.55 * hud_alpha), int(c1[1] * 0.55 * hud_alpha), int(c1[2] * 0.55 * hud_alpha))
        dim_col = (int(110 * hud_alpha), int(145 * hud_alpha), int(175 * hud_alpha))
        accent_col = (int(c2[0] * 0.8 * hud_alpha), int(c2[1] * 0.8 * hud_alpha), int(c2[2] * 0.8 * hud_alpha))

        # Horizontal top & bottom hairline rules opening smoothly from center
        margin_x = 56
        top_y = 66
        bot_y = h - 66
        half_span = int((w * 0.5 - margin_x) * (0.04 + 0.96 * expand))
        cx = w // 2
        draw.line([(cx - half_span, top_y), (cx + half_span, top_y)], fill=line_col, width=1)
        draw.line([(cx - half_span, bot_y), (cx + half_span, bot_y)], fill=line_col, width=1)

        # Delicate corner brackets
        if expand > 0.15:
            blen = int(26 * expand)
            bx0, bx1 = margin_x, w - margin_x
            by0, by1 = top_y, bot_y
            bcol = accent_col
            # Top-left
            draw.line([(bx0, by0), (bx0 + blen, by0)], fill=bcol, width=2)
            draw.line([(bx0, by0), (bx0, by0 + blen)], fill=bcol, width=2)
            # Top-right
            draw.line([(bx1 - blen, by0), (bx1, by0)], fill=bcol, width=2)
            draw.line([(bx1, by0), (bx1, by0 + blen)], fill=bcol, width=2)
            # Bottom-left
            draw.line([(bx0, by1), (bx0 + blen, by1)], fill=bcol, width=2)
            draw.line([(bx0, by1 - blen), (bx0, by1)], fill=bcol, width=2)
            # Bottom-right
            draw.line([(bx1 - blen, by1), (bx1, by1)], fill=bcol, width=2)
            draw.line([(bx1, by1 - blen), (bx1, by1)], fill=bcol, width=2)

        # Ultra-clean subtle terminal labels (fade in softly once frame opens)
        text_fade = smoothstep(0.25, 0.75, expand)
        if text_fade > 0.02:
            tc = (int(dim_col[0] * text_fade), int(dim_col[1] * text_fade), int(dim_col[2] * text_fade))
            ac = (int(c1[0] * 0.85 * text_fade * hud_alpha), int(c1[1] * 0.85 * text_fade * hud_alpha), int(c1[2] * 0.85 * text_fade * hud_alpha))
            draw.text((margin_x + 12, top_y - 26), "// RIUUU.OPTICAL_ASCII", fill=tc, font=self.hud_font_small)
            # Right-align status & frame labels cleanly to right corner bracket
            status = "DECODING" if open_prog < 0.98 else ("COLLAPSING" if close_prog > 0.02 else "SIGNAL_LOCKED")
            status_w = draw.textbbox((0, 0), status, font=self.hud_font_small)[2]
            draw.text((w - margin_x - 12 - status_w, top_y - 26), status, fill=ac, font=self.hud_font_small)

            # Bottom subtle progress hairline + scale readout
            draw.text((margin_x + 12, bot_y + 11), f"SCALE {scale:.2f}x", fill=tc, font=self.hud_font_small)
            frame_label = f"FRAME {int(u * self.cfg.total_frames):03d}/{self.cfg.total_frames:03d}"
            fl_w = draw.textbbox((0, 0), frame_label, font=self.hud_font_small)[2]
            draw.text((w - margin_x - 12 - fl_w, bot_y + 11), frame_label, fill=tc, font=self.hud_font_small)

        # Sleek bloomed center energy line during the dark start/end gap for seamless loop continuity
        spark_strength = 0.0
        if open_prog < 0.25:
            spark_strength = 1.0 - smoothstep(0.0, 0.25, open_prog)
        elif close_prog > 0.66:
            spark_strength = smoothstep(0.66, 1.0, close_prog)
        if spark_strength > 0.01:
            spark_layer = Image.new("RGB", (w, h), (0, 0, 0))
            sd = ImageDraw.Draw(spark_layer)
            cy = h // 2
            pulse = 0.55 + 0.45 * math.sin(2.0 * math.pi * u * 3.0) ** 2
            sp_w = int(18 + 120 * spark_strength * pulse)
            sc_outer = (
                int(c1[0] * spark_strength * 0.72),
                int(c1[1] * spark_strength * 0.85),
                int(c1[2] * spark_strength),
            )
            sc_core = (
                int(235 * spark_strength),
                int(248 * spark_strength),
                int(255 * spark_strength),
            )
            sd.line([(cx - sp_w, cy), (cx + sp_w, cy)], fill=sc_outer, width=2)
            sd.line([(cx - sp_w // 4, cy), (cx + sp_w // 4, cy)], fill=sc_core, width=3)
            # Soft neon halo around the center beam
            halo = (
                spark_layer.resize((w // 4, h // 4), Image.Resampling.BILINEAR)
                .filter(ImageFilter.GaussianBlur(radius=6.0))
                .resize((w, h), Image.Resampling.BILINEAR)
            )
            overlay = ImageChops.add(overlay, spark_layer)
            overlay = ImageChops.add(overlay, halo)

        return overlay

    def _draw_subtitles(self, t_sec: float) -> Image.Image:
        """Render clean, centered cinematic lyric subtitles with smooth fade-in/out."""
        cfg = self.cfg
        overlay = Image.new("RGB", (cfg.width, cfg.height), (0, 0, 0))
        if not cfg.subtitles:
            return overlay

        fade = max(0.05, cfg.subtitle_fade_sec)
        active_text = None
        alpha = 0.0
        for start_s, end_s, text in cfg.subtitles:
            if start_s <= t_sec <= end_s:
                a_in = smoothstep(start_s, min(end_s, start_s + fade), t_sec)
                a_out = 1.0 - smoothstep(max(start_s, end_s - fade), end_s, t_sec)
                alpha = min(a_in, a_out)
                active_text = text
                break

        if not active_text or alpha <= 0.01:
            return overlay

        draw = ImageDraw.Draw(overlay)
        bbox = draw.textbbox((0, 0), active_text, font=self.subtitle_font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        tx = (cfg.width - tw) * 0.5 - bbox[0]
        ty = cfg.subtitle_y - th * 0.5 - bbox[1]

        # Subtle soft halo behind text so it reads effortlessly
        glow_col = (int(95 * alpha), int(100 * alpha), int(110 * alpha))
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            draw.text((tx + ox, ty + oy), active_text, fill=glow_col, font=self.subtitle_font)

        val = int(242 * alpha)
        draw.text((tx, ty), active_text, fill=(val, val, min(255, int(val * 1.02))), font=self.subtitle_font)
        return overlay

    def compose_frame(self, frame_idx: int) -> Image.Image:
        """Render one complete 1920x1080 RGB video frame with full portrait & blinking eyes."""
        cfg = self.cfg
        u = frame_idx / max(1, cfg.total_frames)
        t_sec = frame_idx / max(1, cfg.fps)
        theta = 2.0 * math.pi * u

        scale, close_amt, scan_x = self.compute_timeline(u)
        frame = self.base_bg.copy()

        # Subtle drifting ambient particles
        particles = self._draw_particles(frame, u, 1.0)
        frame = ImageChops.add(frame, particles)

        # Full animated neon ASCII portrait (always visible; eyes themselves open & close)
        art = self.render_ascii_layer(frame_idx, u, close_amt, scan_x)

        new_w = max(2, int(round(art.width * scale)))
        new_h = max(2, int(round(art.height * scale)))
        art_scaled = art.resize((new_w, new_h), Image.Resampling.BILINEAR)

        dx = cfg.drift_px_x * math.sin(theta)
        dy = cfg.drift_px_y * math.sin(theta * 2.0)

        paste_x = int(round((cfg.width - new_w) * 0.5 + dx))
        paste_y = int(round((cfg.height - new_h) * 0.5 + dy))

        dst_x0 = max(0, paste_x)
        dst_y0 = max(0, paste_y)
        dst_x1 = min(cfg.width, paste_x + new_w)
        dst_y1 = min(cfg.height, paste_y + new_h)

        if dst_x1 > dst_x0 and dst_y1 > dst_y0:
            src_x0 = dst_x0 - paste_x
            src_y0 = dst_y0 - paste_y
            src_crop = art_scaled.crop((src_x0, src_y0, src_x0 + (dst_x1 - dst_x0), src_y0 + (dst_y1 - dst_y0)))
            dst_crop = frame.crop((dst_x0, dst_y0, dst_x1, dst_y1))
            frame.paste(ImageChops.add(dst_crop, src_crop), (dst_x0, dst_y0))

        # Subtle CRT scanlines for crisp texture
        frame = ImageChops.multiply(frame, self.scanline_mask)

        # Crisp centered lyric subtitles below the portrait
        subs = self._draw_subtitles(t_sec)
        frame = ImageChops.add(frame, subs)
        return frame
