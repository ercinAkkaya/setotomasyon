"""
Mix sırası planlayıcı — analiz sonuçlarına göre optimal DJ set sırası oluşturur.

Camelot Wheel harmonik uyumu + BPM uyumu (yarım/çift tempo dahil) ile
her olası başlangıç noktası denenir, en düşük toplam geçiş maliyetli
sıra seçilir ve 2-opt ile iyileştirilir.
"""

from __future__ import annotations

from dataclasses import dataclass

from modules.camelot import CamelotKey, harmonic_distance


# Geçiş türleri (DJ terminolojisi)
TRANSITION_LABELS = {
    0.0: "Aynı ton (perfect match)",
    0.5: "Relative major/minor",
    1.0: "Komşu Camelot (±1)",
    1.5: "Komşu ton, farklı mod",
}


@dataclass
class MixTransition:
    """İki şarkı arasındaki geçiş bilgisi."""

    from_track: str
    to_track: str
    from_camelot: str
    to_camelot: str
    from_bpm: float
    to_bpm: float
    harmonic_cost: float
    bpm_cost: float
    total_cost: float
    reason: str


def normalize_bpm(bpm: float) -> float:
    """
    BPM'i DJ miks aralığına (85–175) normalize eder.
    Librosa bazen yarım tempo (70 vs 140) döndürür; bu fonksiyon eşitler.
    """
    if bpm <= 0:
        return 120.0
    while bpm < 85:
        bpm *= 2
    while bpm > 175:
        bpm /= 2
    return round(bpm, 1)


def bpm_transition_cost(bpm_a: float, bpm_b: float) -> float:
    """
    İki BPM arası geçiş maliyeti (0 = mükemmel, 1+ = zor geçiş).
    Yarım ve çift tempo eşdeğerliği dikkate alınır.
    """
    if bpm_a <= 0 or bpm_b <= 0:
        return 1.0

    best_ratio_diff = float("inf")
    for multiplier in (0.5, 1.0, 2.0):
        adjusted = bpm_b * multiplier
        ratio_diff = abs(bpm_a - adjusted) / bpm_a
        best_ratio_diff = min(best_ratio_diff, ratio_diff)

    # %8'e kadar fark ideal DJ geçişi sayılır
    if best_ratio_diff <= 0.08:
        return best_ratio_diff * 2.0
    if best_ratio_diff <= 0.15:
        return 0.2 + best_ratio_diff
    return min(1.0 + best_ratio_diff, 2.5)


def _harmonic_reason(camelot_a: str, camelot_b: str, cost: float) -> str:
    """Geçiş nedenini insan okunur metne çevirir."""
    if cost <= 0.0:
        return "Aynı Camelot kodu — kusursuz harmonik geçiş"
    if cost <= 0.5:
        return "Relative major/minor — çok uyumlu geçiş"
    if cost <= 1.0:
        a, b = CamelotKey.from_code(camelot_a), CamelotKey.from_code(camelot_b)
        diff = b.number - a.number
        if diff == 11:
            diff = -1
        elif diff == -11:
            diff = 1
        direction = "+1" if diff > 0 else "-1"
        return f"Camelot komşu geçiş ({direction}) — standart DJ miks"
    if cost <= 1.5:
        return "Komşu ton, farklı mod — kabul edilebilir geçiş"
    return "Uzak ton — zor geçiş (set içinde gerekirse kullanılır)"


def transition_cost(
    track_a: dict,
    track_b: dict,
    *,
    harmonic_weight: float = 1.0,
    bpm_weight: float = 0.45,
) -> tuple[float, float, float]:
    """
    İki şarkı arası toplam geçiş maliyeti.

    Returns:
        (harmonic_cost, bpm_cost, total_cost)
    """
    h_cost = harmonic_distance(
        track_a.get("camelot", "8A"),
        track_b.get("camelot", "8A"),
    )
    b_cost = bpm_transition_cost(
        track_a.get("bpm", 120.0),
        track_b.get("bpm", 120.0),
    )
    total = harmonic_weight * h_cost + bpm_weight * b_cost
    return h_cost, b_cost, total


def explain_transition(track_a: dict, track_b: dict) -> MixTransition:
    """İki şarkı arası geçişi açıklar."""
    h_cost, b_cost, total = transition_cost(track_a, track_b)
    camelot_a = track_a.get("camelot", "?")
    camelot_b = track_b.get("camelot", "?")
    bpm_a = track_a.get("bpm", 0)
    bpm_b = track_b.get("bpm", 0)

    h_reason = _harmonic_reason(camelot_a, camelot_b, h_cost)
    if b_cost <= 0.16:
        b_reason = f"BPM uyumlu ({bpm_a:.0f} -> {bpm_b:.0f})"
    elif b_cost <= 0.5:
        b_reason = f"BPM yakin ({bpm_a:.0f} -> {bpm_b:.0f}, hafif tempo farki)"
    else:
        b_reason = f"BPM farki belirgin ({bpm_a:.0f} -> {bpm_b:.0f})"

    return MixTransition(
        from_track=track_a.get("filename", "?"),
        to_track=track_b.get("filename", "?"),
        from_camelot=camelot_a,
        to_camelot=camelot_b,
        from_bpm=bpm_a,
        to_bpm=bpm_b,
        harmonic_cost=h_cost,
        bpm_cost=b_cost,
        total_cost=total,
        reason=f"{h_reason}; {b_reason}",
    )


def _path_total_cost(order: list[dict]) -> float:
    """Sıranın toplam geçiş maliyeti."""
    if len(order) <= 1:
        return 0.0
    total = 0.0
    for i in range(len(order) - 1):
        _, _, cost = transition_cost(order[i], order[i + 1])
        total += cost
    return total


def _path_score(order: list[dict]) -> float:
    """
    Sıra kalite skoru (düşük = daha iyi).
    Toplam geçiş maliyetine ek olarak:
    - Setin başında outlier BPM/ton cezalandırılır (kötü açılış)
    - Setin sonunda outlier bırakmak daha az ceza alır
    """
    base = _path_total_cost(order)
    if len(order) <= 1:
        return base

    bpms = [t.get("bpm", 120.0) for t in order]
    median_bpm = sorted(bpms)[len(bpms) // 2]

    # Açılış şarkısı setin temposuna yakın olmalı
    first = order[0]
    start_penalty = abs(first.get("bpm", 120.0) - median_bpm) / max(median_bpm, 1.0) * 0.6

    # Açılış şarkısının diğerleriyle ortalama uyumu
    others = order[1:]
    if others:
        avg_compat = sum(transition_cost(first, o)[2] for o in others) / len(others)
        start_penalty += max(0.0, avg_compat - 1.2) * 0.4

    return base + start_penalty


def _pick_best_starts(tracks: list[dict], limit: int = 5) -> list[int]:
    """
    En iyi başlangıç adaylarını seçer (hub + median BPM yakınlığı).
    Tüm permütasyonlar yerine en umut verici birkaç başlangıç denenir.
    """
    if len(tracks) <= 3:
        return list(range(len(tracks)))

    bpms = [t.get("bpm", 120.0) for t in tracks]
    median_bpm = sorted(bpms)[len(bpms) // 2]

    scores: list[tuple[float, int]] = []
    for i, track in enumerate(tracks):
        others = [tracks[j] for j in range(len(tracks)) if j != i]
        avg_cost = sum(transition_cost(track, o)[2] for o in others) / max(len(others), 1)
        bpm_pen = abs(track.get("bpm", 120.0) - median_bpm) / max(median_bpm, 1.0)
        scores.append((avg_cost + bpm_pen * 0.5, i))

    scores.sort()
    return [idx for _, idx in scores[:limit]]


def _greedy_path(tracks: list[dict], start_idx: int) -> list[dict]:
    """Belirli bir başlangıç şarkısından greedy yol oluşturur."""
    remaining = tracks.copy()
    start = remaining.pop(start_idx)
    order = [start]

    while remaining:
        current = order[-1]

        def score(idx: int) -> float:
            _, _, total = transition_cost(current, remaining[idx])
            return total

        best_idx = min(range(len(remaining)), key=score)
        order.append(remaining.pop(best_idx))

    return order


def _two_opt_improve(order: list[dict], max_passes: int = 50) -> list[dict]:
    """
    2-opt ile sırayı iyileştirir — segmentleri ters çevirerek
    toplam geçiş maliyetini düşürür.
    """
    if len(order) <= 3:
        return order

    best = order[:]
    best_cost = _path_score(best)

    for _ in range(max_passes):
        improved = False
        for i in range(1, len(best) - 1):
            for j in range(i + 1, len(best)):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                cost = _path_score(candidate)
                if cost < best_cost - 1e-9:
                    best = candidate
                    best_cost = cost
                    improved = True
        if not improved:
            break

    return best


def build_mix_order(tracks: list[dict]) -> list[dict]:
    """
    Analiz edilmiş şarkılardan optimal miks sırası oluşturur.

    1. Her şarkı olası başlangıç olarak denenir (multi-start greedy)
    2. En düşük maliyetli yol seçilir
    3. 2-opt ile iyileştirilir

    Args:
        tracks: analyze_track() çıktıları (dict listesi)

    Returns:
        Miks sırasına göre dizilmiş şarkı listesi
    """
    if len(tracks) <= 1:
        return tracks

    # BPM normalize et (analiz sonrası)
    normalized = []
    for t in tracks:
        copy = dict(t)
        copy["bpm"] = normalize_bpm(t.get("bpm", 120.0))
        copy["bpm_raw"] = t.get("bpm", 120.0)
        normalized.append(copy)

    best_order: list[dict] | None = None
    best_score = float("inf")

    start_candidates = _pick_best_starts(normalized)

    for start_idx in start_candidates:
        candidate = _greedy_path(normalized, start_idx)
        candidate = _two_opt_improve(candidate)
        score = _path_score(candidate)
        if score < best_score:
            best_score = score
            best_order = candidate

    return best_order or normalized


def format_mix_plan(order: list[dict]) -> list[str]:
    """Miks planını log için satır listesine çevirir."""
    lines: list[str] = []
    for i, track in enumerate(order, 1):
        lines.append(
            f"  {i:2d}. {track['filename']}"
            f"  |  {track.get('key', '?')}"
            f"  |  Camelot {track.get('camelot', '?')}"
            f"  |  {track.get('bpm', 0):.0f} BPM"
        )
        if i < len(order):
            trans = explain_transition(track, order[i])
            lines.append(f"       -> gecis: {trans.reason}")
    return lines
