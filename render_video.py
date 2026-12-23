"""Main renderer: builds animated neon ASCII frames and encodes 1080p MP4 via ffmpeg."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ascii_art import build_ascii_data
from config import PROJECT_DIR, RenderConfig
from effects import VisualEffects


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render animated neon ASCII art MP4 from an image.")
    parser.add_argument("--input", type=Path, default=None, help="Path to source image (default: Riuuu.jpeg)")
    parser.add_argument("--output", type=Path, default=None, help="Path to output MP4 (default: riuu_ascii_animation.mp4)")
    parser.add_argument("--audio", type=Path, default=None, help="Optional audio/video file to extract soundtrack from")
    parser.add_argument("--no-audio", action="store_true", help="Render silent video without audio track")
    parser.add_argument("--duration", type=float, default=None, help="Duration in seconds (default: 23.5)")
    parser.add_argument("--fps", type=int, default=None, help="Frames per second (default: 30)")
    parser.add_argument("--cols", type=int, default=None, help="ASCII column width (default: 184)")
    parser.add_argument("--preview-dir", type=Path, default=None, help="Save key PNG frames to this directory instead of encoding video")
    parser.add_argument("--save-previews", type=Path, default=None, help="Also save key PNG frames to this directory while encoding video")
    parser.add_argument("--no-hud", action="store_true", help="Disable minimal corner HUD overlay")
    return parser.parse_args()


def _preview_indices(total: int) -> list[int]:
    fractions = [0.0, 0.06, 0.13, 0.22, 0.42, 0.54, 0.72, 0.84, 0.92, 0.98]
    return [min(total - 1, max(0, int(round(f * (total - 1))))) for f in fractions]


def render(cfg: RenderConfig, preview_dir: Path | None = None, save_previews: Path | None = None) -> None:
    t0 = time.perf_counter()
    print(f"Loading & converting image: {cfg.input_image}")
    data = build_ascii_data(cfg)
    print(
        f"ASCII grid: {data.cols}x{data.rows} cells "
        f"({data.art_w}x{data.art_h}px art area on {cfg.width}x{cfg.height}px canvas)"
    )

    fx = VisualEffects(cfg, data)
    total = cfg.total_frames

    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        for idx in _preview_indices(total):
            frame = fx.compose_frame(idx)
            out_path = preview_dir / f"frame_{idx:03d}.png"
            frame.save(out_path)
            print(f"Saved preview: {out_path}")
        print(f"Preview render finished in {time.perf_counter() - t0:.2f}s")
        return

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg is required on PATH to encode H.264 MP4 output.")

    if save_previews is not None:
        save_previews.mkdir(parents=True, exist_ok=True)
    preview_set = set(_preview_indices(total)) if save_previews is not None else set()

    cfg.output_video.parent.mkdir(parents=True, exist_ok=True)

    has_audio = cfg.audio_source is not None and cfg.audio_source.exists()
    cmd = [
        ffmpeg,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{cfg.width}x{cfg.height}",
        "-r", str(cfg.fps),
        "-i", "-",
    ]
    if has_audio:
        fade_out_start = max(0.0, cfg.duration_sec - cfg.audio_fade_out_sec)
        af = (
            f"atrim=0:{cfg.duration_sec:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={cfg.audio_fade_in_sec:.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={cfg.audio_fade_out_sec:.3f}"
        )
        cmd += [
            "-i", str(cfg.audio_source),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-af", af,
            "-c:a", "aac",
            "-b:a", cfg.audio_bitrate,
            "-shortest",
        ]
    else:
        cmd.append("-an")

    cmd += [
        "-c:v", "libx264",
        "-preset", cfg.preset,
        "-crf", str(cfg.crf),
        "-pix_fmt", "yuv420p",
        "-profile:v", "high",
        "-movflags", "+faststart",
        str(cfg.output_video),
    ]

    print(f"Encoding {total} frames ({cfg.duration_sec:.1f}s @ {cfg.fps} FPS) -> {cfg.output_video}")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    try:
        for idx in range(total):
            frame = fx.compose_frame(idx)
            if idx in preview_set and save_previews is not None:
                frame.save(save_previews / f"frame_{idx:03d}.png")
            proc.stdin.write(frame.tobytes())
            if (idx + 1) % 30 == 0 or idx == total - 1:
                elapsed = time.perf_counter() - t0
                fps_eff = (idx + 1) / max(elapsed, 1e-6)
                eta = (total - (idx + 1)) / max(fps_eff, 1e-6)
                print(
                    f"  Frame {idx + 1:3d}/{total} ({100.0 * (idx + 1) / total:5.1f}%) "
                    f"| {fps_eff:5.1f} render fps | ETA {eta:4.1f}s",
                    flush=True,
                )
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg failed (exit {ret}):\n{stderr}")
    except BrokenPipeError as exc:
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        raise RuntimeError(f"ffmpeg pipe broken:\n{stderr}") from exc

    size_mb = cfg.output_video.stat().st_size / (1024 * 1024)
    print(f"Done! Saved {cfg.output_video} ({size_mb:.2f} MB) in {time.perf_counter() - t0:.2f}s")


def main() -> int:
    args = parse_args()
    cfg = RenderConfig()
    if args.input is not None:
        cfg.input_image = args.input.resolve()
    if args.output is not None:
        cfg.output_video = args.output.resolve()
    if args.no_audio:
        cfg.audio_source = None
    elif args.audio is not None:
        cfg.audio_source = args.audio.resolve()
    if args.duration is not None:
        cfg.duration_sec = args.duration
    if args.fps is not None:
        cfg.fps = args.fps
    if args.cols is not None:
        cfg.cols = args.cols
    if args.no_hud:
        cfg.show_hud = False

    render(cfg, preview_dir=args.preview_dir, save_previews=args.save_previews)
    return 0


if __name__ == "__main__":
    sys.exit(main())
