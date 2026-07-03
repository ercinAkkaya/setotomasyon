"""
Yardımcı fonksiyonlar — platform bağımsız yol işlemleri ve temizlik.
"""

from __future__ import annotations

import shutil
from pathlib import Path


def ensure_directories(*paths: Path) -> None:
    """Gerekli klasörleri oluşturur (cross-platform)."""
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def clean_temp_dir(temp_dir: Path) -> None:
    """Geçici dosyaları temizler."""
    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)


def format_duration_ms(ms: int) -> str:
    """Milisaniyeyi MM:SS formatına çevirir."""
    total_seconds = ms // 1000
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"
