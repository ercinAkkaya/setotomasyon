"""
Harmonik miks pipeline — CLI ve GUI tarafından ortak kullanılır.

Akış: analiz → miks sirasi → ses crossfade → (opsiyonel) video set → export
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from config import AppConfig
from modules.analyzer import analyze_files
from modules.exporter import export_mix
from modules.mix_planner import build_mix_order, format_mix_plan
from modules.mixer import mix_tracks_with_crossfade
from modules.utils import clean_temp_dir, ensure_directories, format_duration_ms
from modules.video_composer import build_full_video_set

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, str], None]


@dataclass
class PipelineResult:
    """Pipeline tamamlandığında dönen sonuç."""

    output_path: Path
    sorted_tracks: list[dict]
    duration_str: str
    video_output_path: Optional[Path] = None
    audio_output_path: Optional[Path] = None


def _noop_log(msg: str) -> None:
    print(msg)


def _noop_progress(pct: int, msg: str) -> None:
    pass


def run_pipeline(
    config: AppConfig,
    file_paths: Optional[list[Path]] = None,
    video_paths: Optional[list[Path]] = None,
    *,
    log: LogFn = _noop_log,
    on_progress: ProgressFn = _noop_progress,
) -> PipelineResult:
    """
    Tam harmonik miks is akisini calistirir.

    Args:
        config: Uygulama yapilandirmasi
        file_paths: GUI'den secilen sarkilar; None ise input_dir taranir
        video_paths: Opsiyonel video dosyalari — verilirse tam set (MP4) uretilir
        log: Log mesajlari callback
        on_progress: Ilerleme callback (yuzde, mesaj)
    """
    rng = random.Random(config.random_seed)
    ensure_directories(config.output_dir, config.temp_dir)
    has_videos = bool(video_paths)

    total_steps = 4 if has_videos else 3

    # ── 1. ANALIZ ────────────────────────────────────────────────────────
    on_progress(8, "Ses analizi basliyor...")
    log(f"[1/{total_steps}] Ses analizi")

    if file_paths:
        analyses = analyze_files(
            file_paths,
            config.analysis,
            config.supported_extensions,
            on_progress=lambda name: log(f"  Analiz: {name}"),
        )
    else:
        ensure_directories(config.input_dir)
        from modules.analyzer import analyze_directory

        analyses = analyze_directory(
            config.input_dir,
            config.analysis,
            config.supported_extensions,
        )

    track_dicts = [a.to_dict() for a in analyses]
    for t in track_dicts:
        log(
            f"  {t['filename']}: {t['bpm']:.1f} BPM, "
            f"{t['key']} [{t['camelot']}]"
        )

    # ── 2. MIKS SIRASI ───────────────────────────────────────────────────
    on_progress(25, "Miks sirasi planlaniyor...")
    log(f"[2/{total_steps}] Harmonik + BPM analizine gore miks sirasi")
    sorted_tracks = build_mix_order(track_dicts)
    log("")
    log("  Onerilen miks sirasi:")
    for line in format_mix_plan(sorted_tracks):
        log(line)
    log("")

    # ── 3. SES MIKSI ─────────────────────────────────────────────────────
    on_progress(45, "Crossfade ses miks...")
    log(f"[3/{total_steps}] Crossfade ses miks")

    source_paths = [t["path"] for t in sorted_tracks]
    mixed = mix_tracks_with_crossfade(source_paths, config.mix, rng)
    duration_ms = len(mixed)
    duration_sec = duration_ms / 1000.0
    duration_str = format_duration_ms(duration_ms)
    log(f"  Toplam sure: {duration_str}")

    audio_output_path: Optional[Path] = None
    if config.output.export_audio or not has_videos:
        on_progress(60, "Ses dosyasi kaydediliyor...")
        audio_output_path = export_mix(mixed, config.output_dir, config.output)
        log(f"  Ses kaydedildi: {audio_output_path.resolve()}")

    video_output_path: Optional[Path] = None

    if has_videos and video_paths:
        temp_audio = config.temp_dir / "_mix_audio.wav"
        config.temp_dir.mkdir(parents=True, exist_ok=True)
        mixed.export(str(temp_audio), format="wav")

        on_progress(70, "Video seti olusturuluyor...")
        log(f"[4/{total_steps}] Video seti (fade gecisleri + ses birlestirme)")

        video_out = config.output_dir / f"{config.output.output_filename}.mp4"
        video_output_path, _ = build_full_video_set(
            video_paths,
            temp_audio,
            duration_sec,
            config.video,
            config.temp_dir / "video_work",
            video_out,
            rng,
            log=log,
        )
        log(f"  Tam set: {video_output_path.resolve()}")

    clean_temp_dir(config.temp_dir)

    on_progress(100, "Tamamlandi!")
    log("Tamamlandi.")

    primary = video_output_path or audio_output_path
    if primary is None:
        raise RuntimeError("Cikti dosyasi olusturulamadi.")

    return PipelineResult(
        output_path=primary,
        sorted_tracks=sorted_tracks,
        duration_str=duration_str,
        video_output_path=video_output_path,
        audio_output_path=audio_output_path,
    )
