#!/usr/bin/env python3
"""
Otomatik Harmonik Miks Script'i
================================
macOS ve Windows üzerinde çalışır.

Kullanım:
    python main.py
    python main.py --input ./sarkilar --output-format wav
    python gui.py

Gereksinimler:
    pip install -r requirements.txt
    MP3 export için ffmpeg PATH'te olmalı (https://ffmpeg.org)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config import AppConfig, MixConfig, OutputConfig
from modules.pipeline import run_pipeline
from modules.utils import ensure_directories


def parse_args() -> argparse.Namespace:
    """Komut satırı argümanlarını ayrıştırır."""
    parser = argparse.ArgumentParser(
        description="Harmonik miks — analiz, sıralama, crossfade ve export.",
    )
    parser.add_argument(
        "--input", "-i",
        type=Path,
        default=Path("input_tracks"),
        help="Ses dosyalarının bulunduğu klasör (varsayılan: input_tracks)",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=Path("output"),
        help="Çıktı klasörü (varsayılan: output)",
    )
    parser.add_argument(
        "--output-format",
        choices=["mp3", "wav"],
        default="mp3",
        help="Çıktı formatı (varsayılan: mp3)",
    )
    parser.add_argument(
        "--output-name",
        default="harmonic_mix_output",
        help="Çıktı dosya adı (uzantısız)",
    )
    parser.add_argument(
        "--crossfade-min",
        type=float,
        default=8.0,
        help="Minimum crossfade süresi (saniye)",
    )
    parser.add_argument(
        "--crossfade-max",
        type=float,
        default=12.0,
        help="Maksimum crossfade süresi (saniye)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Crossfade süresi rastgeleliği için seed",
    )
    return parser.parse_args()


def build_config(args: argparse.Namespace) -> AppConfig:
    """CLI argümanlarından AppConfig oluşturur."""
    return AppConfig(
        input_dir=args.input,
        output_dir=args.output,
        mix=MixConfig(
            crossfade_min_seconds=args.crossfade_min,
            crossfade_max_seconds=args.crossfade_max,
        ),
        output=OutputConfig(
            format=args.output_format,
            output_filename=args.output_name,
        ),
        random_seed=args.seed,
    )


def main() -> int:
    """Ana iş akışı."""
    args = parse_args()
    config = build_config(args)

    print("=" * 72)
    print("  OTOMATİK HARMONİK MİKS")
    print("=" * 72)

    ensure_directories(config.input_dir, config.output_dir)

    result = run_pipeline(config, log=print)

    print(f"\n  Çıktı: {result.output_path.resolve()}")
    print("\nTamamlandı.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nİşlem kullanıcı tarafından iptal edildi.")
        sys.exit(1)
    except Exception as exc:
        print(f"\nHata: {exc}", file=sys.stderr)
        if "desteklenen ses dosyası bulunamadı" in str(exc):
            print(
                "\nGrafik arayüz için: python gui.py  (veya ./HarmonikMiks.sh)",
                file=sys.stderr,
            )
        sys.exit(1)
