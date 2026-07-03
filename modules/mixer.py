"""
Akıllı miks ve crossfade modülü — Pydub ile Spotify tarzı çapraz geçiş.

Sıralanmış şarkıları ardışık eklerken outro/intro noktalarında
yapılandırılabilir süreli crossfade uygular.
"""

from __future__ import annotations

import random
from pathlib import Path

from pydub import AudioSegment

from config import MixConfig


def _load_audio(path: Path, sample_rate: int, channels: int) -> AudioSegment:
    """Ses dosyasını pydub AudioSegment olarak yükler."""
    segment = AudioSegment.from_file(str(path))
    segment = segment.set_frame_rate(sample_rate).set_channels(channels)
    return segment


def _crossfade_duration_ms(config: MixConfig, rng: random.Random) -> int:
    """8–12 saniye aralığında rastgele crossfade süresi (ms)."""
    seconds = rng.uniform(config.crossfade_min_seconds, config.crossfade_max_seconds)
    return int(seconds * 1000)


def mix_tracks_with_crossfade(
    track_paths: list[Path],
    config: MixConfig,
    rng: random.Random | None = None,
) -> AudioSegment:
    """
    Şarkı listesini crossfade ile birleştirir.

    İlk şarkının sonunda fade-out, sonraki şarkının başında fade-in
    pydub append(crossfade=...) ile otomatik uygulanır.

    Args:
        track_paths: İşlenmiş WAV dosya yolları (sıralı)
        config: Mix yapılandırması
        rng: Rastgele crossfade süresi için RNG

    Returns:
        Birleştirilmiş AudioSegment
    """
    if not track_paths:
        raise ValueError("Miks için en az bir şarkı gerekli.")

    rng = rng or random.Random()

    mixed = _load_audio(
        track_paths[0],
        config.output_sample_rate,
        config.output_channels,
    )

    for path in track_paths[1:]:
        next_track = _load_audio(
            path,
            config.output_sample_rate,
            config.output_channels,
        )
        fade_ms = _crossfade_duration_ms(config, rng)

        # Crossfade, mevcut miksin sonu ile yeni parçanın başını örtüşür
        # İlk parça fade-out, ikinci parça fade-in otomatik yapılır
        max_fade = min(fade_ms, len(mixed) // 2, len(next_track) // 2)
        if max_fade < 1000:
            max_fade = min(1000, len(mixed), len(next_track))

        mixed = mixed.append(next_track, crossfade=max_fade)
        print(f"    Crossfade: {max_fade / 1000:.1f}s — {path.name}")

    return mixed
