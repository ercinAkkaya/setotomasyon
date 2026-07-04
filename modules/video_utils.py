"""
FFmpeg / FFprobe yardimcilari.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

_HW_ENCODER_CACHE: list[str] | None = None


def require_ffmpeg() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError(
            "Video isleme icin ffmpeg ve ffprobe gerekli. "
            "https://ffmpeg.org/download.html adresinden kurun ve PATH'e ekleyin."
        )


def has_ffmpeg_filter(name: str) -> bool:
    """ffmpeg derlemesinde belirtilen filtre mevcut mu?"""
    require_ffmpeg()
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"],
        capture_output=True,
        text=True,
    )
    return name in (proc.stdout or "")


def probe_duration(path: Path) -> float:
    require_ffmpeg()
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    duration = float(json.loads(result.stdout)["format"]["duration"])
    return max(duration, 0.01)


def _ffmpeg_encoders_text() -> str:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"],
        capture_output=True, text=True,
    )
    return proc.stdout or ""


def _libx264_args(crf: int = 18, preset: str = "fast", level: str = "4.2") -> list[str]:
    """Yuksek kalite H.264 — YouTube uyumlu."""
    return [
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-profile:v", "high",
        "-level", level,
        "-movflags", "+faststart",
        "-threads", "0",
    ]


def _encoder_test_passes(enc_args: list[str]) -> bool:
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.2",
            *enc_args,
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def reset_encoder_cache() -> None:
    global _HW_ENCODER_CACHE
    _HW_ENCODER_CACHE = None


def _videotoolbox_args(crf: int, level: str = "4.2") -> list[str]:
    """macOS donanım H.264 — libx264'e göre çok daha hızlı, aynı görsel kalite."""
    q = str(max(55, min(80, 100 - crf * 2)))
    return [
        "-c:v", "h264_videotoolbox",
        "-q:v", q,
        "-profile:v", "high",
        "-level", level,
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-allow_sw", "1",
    ]


def _detect_hw_encoder(crf: int, h264_level: str = "4.2") -> list[str] | None:
    """Calisan donanim encoder'ini bulur (yuksek kalite ayarlari)."""
    global _HW_ENCODER_CACHE
    if _HW_ENCODER_CACHE is not None:
        return _HW_ENCODER_CACHE

    encoders = _ffmpeg_encoders_text()
    cq = str(max(18, crf))  # NVENC CQ ~ CRF
    candidates: list[list[str]] = []

    if sys.platform == "darwin" and "h264_videotoolbox" in encoders:
        candidates.append(_videotoolbox_args(crf, h264_level))
    if "h264_nvenc" in encoders:
        candidates.append(["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", cq])
    if "h264_qsv" in encoders:
        candidates.append(["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", cq])
    if "h264_amf" in encoders:
        candidates.append(["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", cq])

    for cand in candidates:
        if _encoder_test_passes(cand):
            cache = list(cand)
            if "-pix_fmt" not in cache:
                cache.extend(["-pix_fmt", "yuv420p", "-movflags", "+faststart"])
            _HW_ENCODER_CACHE = cache
            return _HW_ENCODER_CACHE

    _HW_ENCODER_CACHE = []
    return None


def video_encode_args(
    *,
    prefer_hw: bool = True,
    crf: int = 18,
    preset: str = "fast",
    h264_level: str = "4.2",
) -> list[str]:
    """
    Video encode parametreleri — kalite oncelikli.
    Donanim encoder calismazsa libx264 yuksek kaliteye duser.
    """
    if prefer_hw:
        hw = _detect_hw_encoder(crf, h264_level)
        if hw:
            return hw
    return _libx264_args(crf, preset, h264_level)


def encoder_label(enc_args: list[str] | None = None) -> str:
    args = enc_args or video_encode_args()
    return args[1] if len(args) >= 2 else "libx264"


def _is_hw_encoder_error(message: str) -> bool:
    lower = message.lower()
    return any(
        token in lower
        for token in (
            "nvenc", "qsv", "amf", "videotoolbox",
            "driver does not support", "error while opening encoder",
        )
    )


def _replace_video_encoder(args: list[str], new_enc: list[str]) -> list[str]:
    skip_flags = {
        "-preset", "-rc", "-cq", "-qp_i", "-global_quality",
        "-quality", "-crf", "-threads", "-b:v", "-maxrate", "-bufsize",
        "-pix_fmt", "-profile:v", "-level", "-movflags",
    }
    result: list[str] = []
    i = 0
    while i < len(args):
        if args[i] == "-c:v":
            result.extend(new_enc)
            i += 2
            while i < len(args) and args[i] in skip_flags:
                i += 2 if i + 1 < len(args) else 1
        else:
            result.append(args[i])
            i += 1
    return result


def run_ffmpeg(
    args: list[str],
    *,
    allow_fallback: bool = True,
    fallback_crf: int = 18,
    fallback_preset: str = "fast",
) -> None:
    require_ffmpeg()
    proc = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return

    err = (proc.stderr or proc.stdout or "bilinmeyen hata")[-2500:]

    if allow_fallback and _is_hw_encoder_error(err) and any(a == "-c:v" for a in args):
        reset_encoder_cache()
        retry_args = _replace_video_encoder(
            args, _libx264_args(fallback_crf, fallback_preset, "5.1" if fallback_crf >= 20 else "4.2"),
        )
        run_ffmpeg(
            retry_args, allow_fallback=False,
            fallback_crf=fallback_crf, fallback_preset=fallback_preset,
        )
        return

    raise RuntimeError(f"ffmpeg hatasi: {err}")


def run_ffmpeg_with_filter_script(
    input_args: list[str],
    filter_script: str,
    output_path: Path,
    map_label: str,
    extra_args: list[str] | None = None,
) -> None:
    script_path = output_path.parent / f"_filter_{output_path.stem}.txt"
    script_path.write_text(filter_script, encoding="utf-8")
    encode_args = extra_args or video_encode_args()
    try:
        args = [
            *input_args,
            "-filter_complex_script", str(script_path),
            "-map", f"[{map_label}]",
            "-an",
            *encode_args,
            str(output_path),
        ]
        run_ffmpeg(args, fallback_crf=18)
    finally:
        script_path.unlink(missing_ok=True)
