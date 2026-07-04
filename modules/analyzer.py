"""
Ses analiz modülü — Librosa ile BPM ve tonalite (key) tespiti.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import librosa
import numpy as np
import soundfile as sf

from config import AnalysisConfig
from modules.camelot import KEY_TO_CAMELOT


# Krumhansl-Schmuckler major/minor profilleri (12 pitch class)
MAJOR_PROFILE = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
)
MINOR_PROFILE = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
)


@dataclass
class TrackAnalysis:
    """Tek bir şarkının analiz sonuçları."""

    path: Path
    filename: str
    bpm: float
    key: str  # örn. "A minor"
    camelot: str  # örn. "8A"
    duration_seconds: float

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "filename": self.filename,
            "bpm": self.bpm,
            "key": self.key,
            "camelot": self.camelot,
            "duration_seconds": self.duration_seconds,
        }


def _estimate_key(y: np.ndarray, sr: int) -> tuple[str, str]:
    """
    Chroma ve Krumhansl-Schmuckler korelasyonu ile tonalite tahmini.

    Returns:
        (key_name, camelot_code) — örn. ("A minor", "8A")
    """
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    chroma_mean = np.mean(chroma, axis=1)

    best_corr = -np.inf
    best_key = "C major"
    best_camelot = "8B"

    for shift in range(12):
        rotated = np.roll(chroma_mean, -shift)
        for profile, quality in [(MAJOR_PROFILE, "major"), (MINOR_PROFILE, "minor")]:
            corr = np.corrcoef(rotated, profile)[0, 1]
            if np.isnan(corr):
                continue
            if corr > best_corr:
                best_corr = corr
                note = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"][shift]
                best_key = f"{note} {quality}"
                best_camelot = KEY_TO_CAMELOT.get(best_key, "8B")

    return best_key, best_camelot


def _normalize_detected_bpm(bpm: float) -> float:
    """Algılanan BPM'i DJ miks aralığına getirir."""
    if bpm <= 0:
        return 120.0
    while bpm < 85:
        bpm *= 2
    while bpm > 175:
        bpm /= 2
    return round(bpm, 1)


def _estimate_bpm(y: np.ndarray, sr: int, hop_length: int) -> float:
    """Tempo (BPM) tahmini."""
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr, hop_length=hop_length)
    # librosa bazen tempo'yu dizi olarak döndürür
    if isinstance(tempo, np.ndarray):
        tempo = float(tempo[0]) if tempo.size else 120.0
    return float(tempo)


def analyze_track(path: Path, config: AnalysisConfig) -> TrackAnalysis:
    """
    Tek bir ses dosyasını analiz eder.

    BPM/tonalite için yalnızca dosyanın başı yüklenir (max_analysis_seconds);
    toplam süre metadata'dan okunur — miks planlaması doğru kalır.
    """
    load_kwargs: dict = {"sr": config.sample_rate, "mono": True}
    if config.max_analysis_seconds > 0:
        load_kwargs["duration"] = config.max_analysis_seconds

    y, sr = librosa.load(str(path), **load_kwargs)

    bpm = _estimate_bpm(y, sr, config.hop_length)
    bpm = _normalize_detected_bpm(bpm)
    key_name, camelot = _estimate_key(y, sr)

    try:
        duration = float(sf.info(str(path)).duration)
    except Exception:
        duration = librosa.get_duration(path=str(path))

    return TrackAnalysis(
        path=path,
        filename=path.name,
        bpm=round(bpm, 1),
        key=key_name,
        camelot=camelot,
        duration_seconds=round(duration, 2),
    )


def _worker_count(config: AnalysisConfig, file_count: int) -> int:
    if file_count <= 1:
        return 1
    if config.parallel_workers > 0:
        return min(config.parallel_workers, file_count)
    cpus = os.cpu_count() or 4
    return min(cpus, file_count, 6)


def analyze_files(
    file_paths: list[Path],
    config: AnalysisConfig,
    extensions: tuple[str, ...],
    on_progress: Optional[Callable[[str], None]] = None,
) -> list[TrackAnalysis]:
    """
    Verilen dosya listesini analiz eder (GUI'den seçilen şarkılar için).

    Args:
        file_paths: Ses dosyası yolları
        config: Analiz yapılandırması
        extensions: Desteklenen uzantılar
        on_progress: Her dosya için çağrılan opsiyonel callback (dosya_adı)
    """
    valid = [p for p in file_paths if p.suffix.lower() in extensions and p.is_file()]

    if not valid:
        raise FileNotFoundError(
            f"Analiz edilecek geçerli ses dosyası yok. "
            f"Desteklenen uzantılar: {extensions}"
        )

    results: list[TrackAnalysis] = []
    workers = _worker_count(config, len(valid))

    def _run_one(filepath: Path) -> TrackAnalysis:
        if on_progress:
            on_progress(filepath.name)
        return analyze_track(filepath, config)

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_run_one, p): p for p in valid}
            by_path = {futures[f]: f.result() for f in as_completed(futures)}
        results = [by_path[p] for p in valid]
    else:
        for filepath in valid:
            results.append(_run_one(filepath))

    return results


def analyze_directory(
    input_dir: Path,
    config: AnalysisConfig,
    extensions: tuple[str, ...],
) -> list[TrackAnalysis]:
    """
    Klasördeki tüm desteklenen ses dosyalarını analiz eder.

    Args:
        input_dir: Girdi klasörü
        config: Analiz yapılandırması
        extensions: Desteklenen dosya uzantıları (ör. .mp3, .wav)

    Returns:
        Analiz sonuçları listesi
    """
    files = sorted(
        f for f in input_dir.iterdir()
        if f.is_file() and f.suffix.lower() in extensions
    )

    if not files:
        raise FileNotFoundError(
            f"'{input_dir}' klasöründe desteklenen ses dosyası bulunamadı. "
            f"Desteklenen uzantılar: {extensions}"
        )

    results: list[TrackAnalysis] = []
    workers = _worker_count(config, len(files))

    def _run_one(filepath: Path) -> TrackAnalysis:
        print(f"  Analiz ediliyor: {filepath.name}")
        return analyze_track(filepath, config)

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_run_one, p): p for p in files}
            by_path = {futures[f]: f.result() for f in as_completed(futures)}
        results = [by_path[p] for p in files]
    else:
        for filepath in files:
            results.append(_run_one(filepath))

    return results
