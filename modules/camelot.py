"""
Camelot Wheel (Harmonic Mixing) yardımcı modülü.

DJ'lerin harmonik geçişler için kullandığı Camelot sistemi:
- A = minor, B = major
- Aynı numara (ör. 8A ↔ 8B): relative major/minor
- ±1 numara: komşu tonlar (en uyumlu geçişler)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Müzikal ton adı → Camelot kodu eşlemesi
KEY_TO_CAMELOT: dict[str, str] = {
    "Ab major": "4B",
    "Eb major": "2B",
    "Bb major": "3B",
    "F major": "5B",
    "C major": "8B",
    "G major": "9B",
    "D major": "10B",
    "A major": "11B",
    "E major": "12B",
    "B major": "1B",
    "F# major": "2B",
    "Gb major": "2B",
    "Db major": "3B",
    "C# major": "3B",
    "Ab minor": "1A",
    "Eb minor": "2A",
    "Bb minor": "3A",
    "F minor": "4A",
    "C minor": "5A",
    "G minor": "6A",
    "D minor": "7A",
    "A minor": "8A",
    "E minor": "9A",
    "B minor": "10A",
    "F# minor": "11A",
    "Gb minor": "11A",
    "C# minor": "12A",
    "Db minor": "12A",
}

# Kromatik nota indeksleri (C=0 … B=11)
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
ENHARMONIC = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}


@dataclass
class CamelotKey:
    """Camelot kodunu sayısal bileşenlere ayırır."""

    number: int  # 1–12
    mode: str  # "A" (minor) veya "B" (major)
    code: str  # örn. "8A"

    @classmethod
    def from_code(cls, code: str) -> "CamelotKey":
        match = re.match(r"^(\d{1,2})([AB])$", code.upper())
        if not match:
            raise ValueError(f"Geçersiz Camelot kodu: {code}")
        return cls(number=int(match.group(1)), mode=match.group(2), code=code.upper())

    @classmethod
    def from_key_name(cls, key_name: str) -> Optional["CamelotKey"]:
        code = KEY_TO_CAMELOT.get(key_name)
        if code is None:
            return None
        return cls.from_code(code)


def normalize_note(note: str) -> str:
    """Nota adını standart forma getirir (ör. Db → C#)."""
    note = note.strip()
    if note in ENHARMONIC:
        return ENHARMONIC[note]
    return note


def key_index(note: str, quality: str) -> Optional[str]:
    """Nota + kalite (major/minor) → 'C major' formatında anahtar adı."""
    note = normalize_note(note)
    if note not in NOTE_NAMES and note not in ENHARMONIC.values():
        return None
    return f"{note} {quality}"


def harmonic_distance(camelot_a: str, camelot_b: str) -> float:
    """
    İki Camelot kodu arasındaki harmonik mesafe (düşük = daha uyumlu).
    0 = aynı kod, 0.5 = relative major/minor, 1 = komşu, 2+ = daha uzak.
    """
    a = CamelotKey.from_code(camelot_a)
    b = CamelotKey.from_code(camelot_b)

    if a.code == b.code:
        return 0.0

    # Aynı numara, farklı mod → relative major/minor (çok uyumlu)
    if a.number == b.number and a.mode != b.mode:
        return 0.5

    # Komşu numara, aynı mod → en yaygın DJ geçişi
    diff = min(abs(a.number - b.number), 12 - abs(a.number - b.number))
    if diff == 1 and a.mode == b.mode:
        return 1.0

    # Komşu numara, farklı mod
    if diff == 1:
        return 1.5

    return float(diff) + (0.5 if a.mode != b.mode else 0.0)


def sort_tracks_harmonically(
    tracks: list[dict],
    bpm_weight: float = 0.3,
) -> list[dict]:
    """
    Şarkı listesini greedy algoritma ile harmonik + BPM uyumuna göre sıralar.

    Her adımda, mevcut şarkıya en uyumlu (düşük harmonik mesafe + benzer BPM)
    bir sonraki şarkı seçilir.
    """
    if len(tracks) <= 1:
        return tracks

    remaining = tracks.copy()
    ordered = [remaining.pop(0)]  # İlk şarkı sabit başlangıç noktası

    while remaining:
        current = ordered[-1]
        current_camelot = current.get("camelot", "8A")
        current_bpm = current.get("bpm", 120.0)

        def score(track: dict) -> float:
            h_dist = harmonic_distance(current_camelot, track.get("camelot", "8A"))
            bpm_diff = abs(current_bpm - track.get("bpm", 120.0)) / max(current_bpm, 1.0)
            return h_dist + bpm_weight * bpm_diff

        best_idx = min(range(len(remaining)), key=lambda i: score(remaining[i]))
        ordered.append(remaining.pop(best_idx))

    return ordered
