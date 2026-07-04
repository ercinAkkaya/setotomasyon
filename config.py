"""
Yapılandırma modülü — dışarıdan değiştirilebilir parametreler.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

# Video cikti — YouTube 16:9
VIDEO_ASPECT_W = 16
VIDEO_ASPECT_H = 9

RESOLUTION_1080P = (1920, 1080)
RESOLUTION_4K = (3840, 2160)

# Dusuk bellek modu (16:9 korunur)
FALLBACK_FROM_4K = (1920, 1080)
FALLBACK_FROM_1080P = (1280, 720)


def video_size_for(resolution: Literal["1080p", "4k"]) -> tuple[int, int]:
    """Cozunurluk etiketinden piksel boyutu."""
    if resolution == "4k":
        return RESOLUTION_4K
    return RESOLUTION_1080P


def fallback_size_for(resolution: Literal["1080p", "4k"]) -> tuple[int, int]:
    """Bellek yetmezse dusecegi cozunurluk."""
    if resolution == "4k":
        return FALLBACK_FROM_4K
    return FALLBACK_FROM_1080P


def h264_level_for(resolution: Literal["1080p", "4k"]) -> str:
    return "5.1" if resolution == "4k" else "4.2"


def crf_for(resolution: Literal["1080p", "4k"]) -> int:
    """4K biraz daha yuksek CRF (dosya boyutu) — gorsel kalite korunur."""
    return 20 if resolution == "4k" else 18


@dataclass
class AnalysisConfig:
    """Ses analizi ayarları."""

    sample_rate: int = 22050
    hop_length: int = 512
    # BPM/tonalite için yüklenen süre (0 = tüm dosya). 90 sn DJ analizi için yeterli.
    max_analysis_seconds: float = 90.0
    # Paralel analiz işçi sayısı (0 = otomatik, CPU sayısına göre)
    parallel_workers: int = 0


@dataclass
class MixConfig:
    """Crossfade ve miks ayarları."""

    crossfade_min_seconds: float = 8.0
    crossfade_max_seconds: float = 12.0
    output_sample_rate: int = 44100
    output_channels: int = 2


@dataclass
class OutputConfig:
    """Çıktı dosyası ayarları."""

    format: Literal["mp3", "wav"] = "mp3"
    mp3_bitrate: str = "320k"
    output_filename: str = "harmonic_mix_output"
    export_audio: bool = True


@dataclass
class VideoConfig:
    """Video set ayarlari — YouTube 16:9, 1080p veya 4K."""

    resolution: Literal["1080p", "4k"] = "1080p"
    crossfade_seconds: float = 2.0
    loop_mode: Literal["loop", "shuffle"] = "shuffle"
    width: int = 1920
    height: int = 1080
    fps: int = 30
    crf: int = 18
    h264_level: str = "4.2"
    encode_preset: str = "fast"
    aac_bitrate: str = "256k"
    supported_extensions: tuple = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
    # Orta metin katmani (ornek: AFRO HOUSE.)
    overlay_enabled: bool = True
    overlay_text: str = "AFRO HOUSE."
    overlay_font_height_ratio: float = 0.165
    overlay_color: str = "white"

    @property
    def aspect_ratio(self) -> str:
        return f"{VIDEO_ASPECT_W}:{VIDEO_ASPECT_H}"

    @classmethod
    def for_resolution(cls, resolution: Literal["1080p", "4k"], **kwargs) -> "VideoConfig":
        """Secilen cozunurluge gore hazir VideoConfig."""
        w, h = video_size_for(resolution)
        return cls(
            resolution=resolution,
            width=w,
            height=h,
            crf=crf_for(resolution),
            h264_level=h264_level_for(resolution),
            **kwargs,
        )


@dataclass
class AppConfig:
    """Ana uygulama yapılandırması."""

    input_dir: Path = Path("input_tracks")
    output_dir: Path = Path("output")
    temp_dir: Path = Path("temp")
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    mix: MixConfig = field(default_factory=MixConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    video: VideoConfig = field(default_factory=VideoConfig)
    supported_extensions: tuple = (".mp3", ".wav", ".flac", ".ogg", ".m4a")
    random_seed: Optional[int] = None
