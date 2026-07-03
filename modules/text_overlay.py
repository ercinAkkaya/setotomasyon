"""
Video uzerine ortalanmis metin katmani (drawtext).
Referans: buyuk beyaz bold sans-serif, ekran ortasi.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from config import VideoConfig
from modules.video_utils import run_ffmpeg, video_encode_args


def _escape_drawtext(text: str) -> str:
    """FFmpeg drawtext icin ozel karakterleri kacir."""
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


def _escape_font_path(path: Path) -> str:
    """Windows surucu harfi ffmpeg icin kacirilir (C\\:/Windows/...)."""
    s = str(path.resolve()).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        s = s[0] + "\\:" + s[2:]
    return s


def find_bold_font() -> Path:
    """Platforma gore kalin sans-serif font dosyasi."""
    if sys.platform == "win32":
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates = [
            fonts / "arialbd.ttf",
            fonts / "ARIALBD.TTF",
            fonts / "calibrib.ttf",
            fonts / "CALIBRIB.TTF",
        ]
    elif sys.platform == "darwin":
        candidates = [
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/Library/Fonts/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        ]
    else:
        candidates = [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
        ]

    for font in candidates:
        if font.exists():
            return font

    raise RuntimeError(
        "Metin katmani icin kalin font bulunamadi. "
        "Windows: Arial Bold, macOS/Linux: Arial veya DejaVu Sans Bold gerekli."
    )


def overlay_font_size(config: VideoConfig) -> int:
    """Metin yuksekligi — frame yuksekliginin ~%16.5'i (referans goruntuye yakin)."""
    return max(48, int(config.height * config.overlay_font_height_ratio))


def build_drawtext_filter(config: VideoConfig) -> str:
    """Ortalanmis beyaz bold metin filtresi."""
    font = _escape_font_path(find_bold_font())
    text = _escape_drawtext(config.overlay_text.strip().upper())
    size = overlay_font_size(config)

    return (
        f"drawtext=fontfile='{font}'"
        f":text='{text}'"
        f":fontcolor={config.overlay_color}"
        f":fontsize={size}"
        f":x=(w-text_w)/2"
        f":y=(h-text_h)/2"
        f":borderw=0"
    )


def apply_text_overlay(
    input_video: Path,
    output_video: Path,
    config: VideoConfig,
    log=None,
) -> Path:
    """Videonun ortasina metin yazar."""
    if log:
        log(f"  Metin katmani: \"{config.overlay_text.strip().upper()}\" (ortada)")

    vf = build_drawtext_filter(config)
    enc = video_encode_args(
        crf=config.crf,
        preset=config.encode_preset,
        h264_level=config.h264_level,
    )
    run_ffmpeg([
        "-i", str(input_video),
        "-vf", vf,
        "-an",
        *enc,
        str(output_video),
    ])
    return output_video
