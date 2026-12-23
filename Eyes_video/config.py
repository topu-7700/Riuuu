"""Configuration parameters for the animated neon ASCII art video."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

PROJECT_DIR = Path(__file__).resolve().parent


@dataclass
class RenderConfig:
    # Paths
    input_image: Path = PROJECT_DIR / "Riuuu.jpeg"
    output_video: Path = PROJECT_DIR / "riuu_ascii_animation.mp4"
    audio_source: Optional[Path] = (
        PROJECT_DIR
        / "YTSave.to_Shorts_Media_PS6VVpepeLA_Sombr-back-to-friends-Lyrics-how-can-we-go-back-to-being-friends-when-we-just-sh_002_720p.mp4"
    )
    font_path: str = "/usr/share/fonts/adobe-source-code-pro-fonts/SourceCodePro-Bold.otf"
    hud_font_path: str = "/usr/share/fonts/adobe-source-code-pro-fonts/SourceCodePro-Medium.otf"
    subtitle_font_path: str = "/usr/share/fonts/julietaula-montserrat-fonts/Montserrat-Medium.otf"

    # Video specifications
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration_sec: float = 23.5  # Matches the 4-line vocal stanza (0.0s - 23.5s)
    crf: int = 16
    preset: str = "medium"
    audio_bitrate: str = "192k"
    audio_fade_in_sec: float = 0.25
    audio_fade_out_sec: float = 1.15

    # Ultra-high-detail photographic ASCII grid (source image 1600x664, aspect 2.41:1)
    # 316 cols x 112 rows at 6x7 px cells => 1896x784 (aspect 2.418:1)
    cols: int = 316
    cell_width: int = 6
    cell_height: int = 7
    font_size: int = 8

    # Rich 72-level monochrome tonal ramp (dark -> bright, ordered by visual ink density)
    ascii_ramp: str = "  .,'`^\":;~-_+<>i!lI?/\\|()1{}[]rcvunxzjftLCJUYXZO0Qoahkbdpqwm*WMB8&#%$@"
    decode_chars: str = "01#$%><~^*+=/?:|{}[]&@8"

    # Image preprocessing & crisp high-detail photographic fidelity
    contrast: float = 1.28
    sharpness: float = 1.85
    brightness: float = 1.12
    gamma: float = 0.86
    edge_boost: float = 0.24          # Crisp eyelashes, iris rim & hair strands
    edge_dir_threshold: float = 0.68  # Keep photographic glyphs dominant; sharpest strokes use /\|-
    background_dim: float = 0.22      # Gentle edge feather preserving natural photo tones
    source_color_mix: float = 0.0     # Pure black & white monochrome
    highlight_white_mix: float = 0.30 # Crisp white highlights on sclera & iris catchlights

    # Focal point in normalized image coordinates (main right eye iris)
    focus_x: float = 0.635
    focus_y: float = 0.72

    # Eye blink / open-close choreography (synced to 23.5s vocal stanza)
    # Timeline in fractions of total duration (0.0 .. 1.0)
    eye_open_start: float = 0.02    # ~0.47s: eyes start closed
    eye_open_end: float = 0.11      # ~2.58s: eyes open right as vocals begin
    mid_blinks: Tuple[float, ...] = (0.31, 0.56, 0.75)  # Natural blinks between lyric lines
    mid_blink_half_dur: float = 0.024
    eye_close_start: float = 0.87   # ~20.4s: eyes begin closing softly
    eye_close_end: float = 0.96     # ~22.56s: eyes close as final lyric finishes

    # Subtitles synced to vocal timings (start_sec, end_sec, text)
    subtitle_font_size: int = 36
    subtitle_y: int = 972
    subtitle_fade_sec: float = 0.24
    subtitles: List[Tuple[float, float, str]] = field(default_factory=lambda: [
        (2.50, 6.80, "How can we go back to being friends"),
        (6.80, 12.60, "When we just shared a bed?"),
        (12.60, 16.90, "How can you look at me and pretend"),
        (16.90, 22.60, "I'm someone you've never met?"),
    ])

    # Expansion / subtle breathing zoom choreography (always full portrait)
    scale_open_start: float = 1.00
    scale_hold_start: float = 1.00
    scale_hold_end: float = 1.05
    scale_close_end: float = 1.00
    drift_px_x: float = 3.5
    drift_px_y: float = 2.5

    # Subtle live character animation (very restrained for maximum photographic realism)
    flicker_strength: float = 0.025  # Gentle whisper of shimmer
    morph_fraction: float = 0.0015   # Tiny fraction of non-eye cells shimmering
    decode_band_width: float = 0.14  # Unused; kept for compatibility
    scan_bar_enabled: bool = True

    # Pure monochrome silver/white palette
    palette: List[Tuple[int, int, int]] = field(default_factory=lambda: [
        (235, 238, 242),
        (252, 253, 255),
        (220, 224, 230),
        (245, 247, 250),
    ])
    palette_cycles: int = 1          # Integer cycles per full video for seamless loop
    gradient_spatial_freq: float = 0.45

    # Pure jet-black background & crisp minimal bloom
    bg_color: Tuple[int, int, int] = (0, 0, 0)
    glow_tight_strength: float = 0.24
    glow_wide_strength: float = 0.10
    glow_tight_radius: float = 1.6
    glow_wide_radius: float = 4.8
    scanline_darkness: float = 0.02
    ambient_particles: int = 36
    show_hud: bool = False

    # Determinism
    seed: int = 42

    @property
    def total_frames(self) -> int:
        return int(round(self.fps * self.duration_sec))
