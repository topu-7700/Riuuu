# Riuuu Animated Black & White ASCII Art Video

Transforms `Riuuu.jpeg` (`1600×664`) into a high-detail, photorealistic **black-and-white ASCII art animation** (`1920×1080`, 16:9, 30 FPS, 23.5s, H.264 MP4) with **synced music audio** and **centered lyric subtitles**.

The full portrait remains visible throughout the video while **both eyes themselves smoothly open, blink naturally, and close** in a seamless loop—paired with subtle breathing zoom, soft shimmer, and crisp silver-on-black monochrome shading.

---

## What We Are Doing

1. **Photographic Monochrome ASCII Conversion:** Converting `Riuuu.jpeg` into a dense `316 × 112` character grid (`35,392` cells at `6 × 7 px` each) using a 72-level ink-density ramp (`SourceCodePro-Semibold.otf`, `8 pt`) and calibrated tonal curves so eyelashes, iris catchlights, eyebrow hairs, skin shading, and fine hair strands remain sharp and recognizable.
2. **Anatomical Eye Open / Blink / Close Animation:** Deforming only the left and right eye regions on the ASCII grid with sub-pixel continuous blending and quintic `smootherstep` easing—keeping the surrounding face, brows, and hair steady.
3. **Seamless 1080p MP4 Rendering:** Piping raw RGB24 frames directly to `ffmpeg` (`libx264`, High profile, `yuv420p`, CRF `16`) for crisp, universally playable video output.

## What Is Done

- [x] Inspected and mapped exact left & right eye landmarks in `Riuuu.jpeg`
- [x] Built modular Python pipeline (`config.py`, `ascii_art.py`, `effects.py`, `render_video.py`)
- [x] Implemented `316 × 112` high-detail black-and-white ASCII conversion with unsharp masking and calibrated mid-tone legibility
- [x] Implemented sub-pixel smooth anatomical eyelid opening (`0.4s – 2.4s`), natural mid-video blink (`~5.0s`), and closing (`7.4s – 9.4s`)
- [x] Added subtle breathing zoom (`1.00× → 1.05× → 1.00×`), restrained shimmer, minimal bloom, and fine scanline texture
- [x] Added extracted AAC soundtrack (`YTSave.to_Shorts_Media_...mp4`) with smooth fade-in/fade-out and synced 4-line lyric subtitles (`Montserrat-Medium`)
- [x] Rendered and verified final `riuu_ascii_animation.mp4` (`1920×1080`, `30 FPS`, `705` frames, `23.50s`, H.264 + AAC)

---

## Project Structure

```text
Eyes_video/
│
├── Riuuu.jpeg
│
├── config.py
├── ascii_art.py
├── effects.py
├── render_video.py
│
├── requirements.txt
├── README.md
│
├── riuu_ascii_animation.mp4
│
├── site/
│   ├── index.html
│   ├── style.css
│   ├── script.js
│   │
│   └── assets/
│       └── riuu_ascii_animation.mp4
│
└── .gitignore
```

## Requirements

- Python 3.10+
- `Pillow` (`pip install -r requirements.txt`)
- `ffmpeg` with `libx264` support on `PATH`

## Usage

Render the full 1080p MP4 video:

```bash
python3 render_video.py
```

Preview the web player locally:

```bash
python3 -m http.server -d site 8000
```

Then open `http://localhost:8000` in your browser.

## Deploying on Render (Static Site)

Configure your Render Static Site with the following settings:

- **Service Type:** `Static Site`
- **Root Directory:** `Eyes_video`
- **Build Command:** *(leave empty)*
- **Publish Directory:** `site`

Make sure `Eyes_video/site/index.html` and `Eyes_video/site/assets/riuu_ascii_animation.mp4` are committed and pushed to `main`.

Render preview PNG keyframes without encoding video:

```bash
python3 render_video.py --preview-dir ./previews
```

Useful CLI overrides:

```bash
python3 render_video.py --input Riuuu.jpeg --output riuu_ascii_animation.mp4 --duration 10 --fps 30 --cols 316
```

## Customizing (`config.py`)

Edit `RenderConfig` in `config.py` to adjust:
- `cols`, `cell_width`, `cell_height`, `font_size`: ASCII grid density and glyph sizing (`316`, `6`, `7`, `8` by default).
- `eye_open_start`, `eye_open_end`, `mid_blink_center`, `eye_close_start`, `eye_close_end`: Eye opening, mid-blink, and closing timings.
- `scale_hold_start`, `scale_hold_end`, `drift_px_x`, `drift_px_y`: Subtle breathing zoom and drift.
- `contrast`, `sharpness`, `brightness`, `gamma`: Source image tonal tuning.
- `palette`, `bg_color`, `glow_tight_strength`, `glow_wide_strength`: Monochrome tones and subtle bloom.
- `flicker_strength`, `morph_fraction`: Subtle character motion.
