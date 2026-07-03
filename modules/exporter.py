"""
Çıktı modülü — nihai miks dosyasını MP3 veya WAV olarak dışa aktarır.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from pydub import AudioSegment

from config import OutputConfig


def check_ffmpeg() -> bool:
    """ffmpeg kurulu mu kontrol eder (MP3 export için gerekli)."""
    return shutil.which("ffmpeg") is not None


def export_mix(
    audio: AudioSegment,
    output_dir: Path,
    config: OutputConfig,
) -> Path:
    """
    Birleştirilmiş sesi dosyaya yazar.

    Args:
        audio: pydub AudioSegment
        output_dir: Çıktı klasörü
        config: Çıktı yapılandırması

    Returns:
        Oluşturulan dosyanın yolu
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = config.format.lower()
    output_path = output_dir / f"{config.output_filename}.{ext}"

    if ext == "mp3":
        if not check_ffmpeg():
            raise RuntimeError(
                "MP3 export için ffmpeg gerekli. "
                "https://ffmpeg.org/download.html adresinden kurun ve PATH'e ekleyin."
            )
        audio.export(
            str(output_path),
            format="mp3",
            bitrate=config.mp3_bitrate,
        )
    elif ext == "wav":
        audio.export(str(output_path), format="wav")
    else:
        raise ValueError(f"Desteklenmeyen format: {ext}")

    return output_path
