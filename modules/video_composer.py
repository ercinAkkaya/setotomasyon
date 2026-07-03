"""
Video kompozisyon — dusuk bellek modu, YouTube 16:9, yuksek kalite.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Literal

from config import VideoConfig, fallback_size_for
from modules.text_overlay import apply_text_overlay
from modules.video_utils import (
    encoder_label,
    probe_duration,
    run_ffmpeg,
    run_ffmpeg_with_filter_script,
    video_encode_args,
)

LogFn = Callable[[str], None]

CHUNK_SIZE = 3


@dataclass
class VideoClipUse:
    path: Path
    duration: float


def timeline_duration(clips: list[VideoClipUse], crossfade: float) -> float:
    if not clips:
        return 0.0
    total = clips[0].duration
    for clip in clips[1:]:
        total += clip.duration - crossfade
    return total


def plan_video_sequence(
    videos: list[Path],
    target_duration: float,
    crossfade: float,
    loop_mode: Literal["loop", "shuffle"],
    rng: random.Random,
) -> list[VideoClipUse]:
    if not videos:
        return []

    if crossfade >= target_duration:
        crossfade = max(0.5, target_duration / 4)

    duration_map = {p: probe_duration(p) for p in videos}
    pool = list(videos)
    rng.shuffle(pool)

    sequence: list[VideoClipUse] = []
    pool_idx = 0

    for _ in range(3000):
        if timeline_duration(sequence, crossfade) >= target_duration - 0.05:
            break
        if pool_idx > 0 and pool_idx % len(pool) == 0 and loop_mode == "shuffle":
            rng.shuffle(pool)

        path = pool[pool_idx % len(pool)]
        pool_idx += 1
        full_dur = duration_map[path]
        remaining = target_duration - timeline_duration(sequence, crossfade)

        if not sequence:
            sequence.append(VideoClipUse(path, min(full_dur, remaining)))
            continue

        needed = remaining + crossfade
        use = min(full_dur, needed)
        sequence.append(VideoClipUse(path, max(use, crossfade + 0.25)))

    total = timeline_duration(sequence, crossfade)
    if sequence and total > target_duration + 0.05:
        last = sequence[-1]
        sequence[-1] = VideoClipUse(last.path, max(0.5, last.duration - (total - target_duration)))

    return sequence


def _encode_args(config: VideoConfig) -> list[str]:
    return video_encode_args(
        crf=config.crf,
        preset=config.encode_preset,
        h264_level=config.h264_level,
    )


def _scale_filter(width: int, height: int, fps: int) -> str:
    """Lanczos olcekleme — daha keskin, kalite koruyucu."""
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height},fps={fps},format=yuv420p"
    )


def _build_chunk_filter_graph(
    clips: list[VideoClipUse],
    crossfade: float,
    width: int,
    height: int,
    fps: int,
) -> tuple[list[str], str, str, float]:
    path_to_input: dict[Path, int] = {}
    input_args: list[str] = []

    for clip in clips:
        if clip.path not in path_to_input:
            path_to_input[clip.path] = len(path_to_input)
            input_args.extend(["-i", str(clip.path)])

    parts: list[str] = []
    labels: list[str] = []
    sf = _scale_filter(width, height, fps)

    for i, clip in enumerate(clips):
        inp = path_to_input[clip.path]
        label = f"c{i}"
        parts.append(
            f"[{inp}:v]trim=duration={clip.duration:.3f},setpts=PTS-STARTPTS,{sf}[{label}]"
        )
        labels.append(label)

    prev = labels[0]
    prev_dur = clips[0].duration

    for i in range(1, len(clips)):
        out = f"x{i}"
        offset = max(0.0, prev_dur - crossfade)
        parts.append(
            f"[{prev}][{labels[i]}]xfade=transition=fade:duration={crossfade:.3f}:"
            f"offset={offset:.3f},format=yuv420p[{out}]"
        )
        prev = out
        prev_dur = prev_dur + clips[i].duration - crossfade

    return input_args, ";\n".join(parts), prev, prev_dur


def _render_single_clip(clip: VideoClipUse, config: VideoConfig, output: Path) -> float:
    vf = (
        f"trim=duration={clip.duration:.3f},setpts=PTS-STARTPTS,"
        f"{_scale_filter(config.width, config.height, config.fps)}"
    )
    enc = _encode_args(config)
    run_ffmpeg(["-i", str(clip.path), "-vf", vf, "-an", *enc, str(output)])
    return clip.duration


def _render_chunk(clips: list[VideoClipUse], config: VideoConfig, output: Path) -> float:
    if len(clips) == 1:
        return _render_single_clip(clips[0], config, output)

    input_args, graph, out_label, total = _build_chunk_filter_graph(
        clips, config.crossfade_seconds, config.width, config.height, config.fps,
    )
    run_ffmpeg_with_filter_script(input_args, graph, output, out_label, _encode_args(config))
    return total


def _merge_two_videos(
    path_a: Path,
    dur_a: float,
    path_b: Path,
    dur_b: float,
    crossfade: float,
    output: Path,
    encode_args: list[str],
) -> float:
    offset = max(0.0, dur_a - crossfade)
    fc = (
        f"[0:v][1:v]xfade=transition=fade:duration={crossfade:.3f}:"
        f"offset={offset:.3f},format=yuv420p[vout]"
    )
    run_ffmpeg([
        "-i", str(path_a), "-i", str(path_b),
        "-filter_complex", fc,
        "-map", "[vout]", "-an",
        *encode_args,
        str(output),
    ])
    return dur_a + dur_b - crossfade


def _merge_queue_pairwise(
    parts: list[tuple[Path, float]],
    crossfade: float,
    temp_dir: Path,
    encode_args: list[str],
    log: LogFn,
) -> tuple[Path, float]:
    queue = list(parts)
    merge_idx = 0
    total_merges = len(queue) - 1
    done = 0

    while len(queue) > 1:
        path_a, dur_a = queue.pop(0)
        path_b, dur_b = queue.pop(0)
        out = temp_dir / f"merge_{merge_idx:04d}.mp4"
        merge_idx += 1
        done += 1
        log(f"  Gecis birlestirme {done}/{total_merges}...")
        new_dur = _merge_two_videos(path_a, dur_a, path_b, dur_b, crossfade, out, encode_args)
        queue.append((out, new_dur))

    return queue[0]


def _compose_low_memory(
    clips: list[VideoClipUse],
    config: VideoConfig,
    temp_dir: Path,
    output_path: Path,
    log: LogFn,
) -> None:
    temp_dir.mkdir(parents=True, exist_ok=True)
    enc = _encode_args(config)
    chunks = [clips[i : i + CHUNK_SIZE] for i in range(0, len(clips), CHUNK_SIZE)]
    log(
        f"  {len(clips)} parca -> {len(chunks)} grup | "
        f"{config.width}x{config.height} {config.aspect_ratio} | CRF {config.crf}"
    )

    parts: list[tuple[Path, float]] = []
    for i, chunk in enumerate(chunks):
        part = temp_dir / f"chunk_{i:03d}.mp4"
        log(f"  Grup {i + 1}/{len(chunks)} ({len(chunk)} klip)...")
        dur = _render_chunk(chunk, config, part)
        parts.append((part, dur))

    if len(parts) == 1:
        run_ffmpeg(["-i", str(parts[0][0]), "-c", "copy", str(output_path)])
        return

    log("  Gruplar birlestiriliyor...")
    final_path, _ = _merge_queue_pairwise(
        parts, config.crossfade_seconds, temp_dir, enc, log,
    )
    run_ffmpeg(["-i", str(final_path), "-c", "copy", str(output_path)])


def compose_video_timeline(
    clips: list[VideoClipUse],
    config: VideoConfig,
    temp_dir: Path,
    output_path: Path,
    log: LogFn = print,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        _compose_low_memory(clips, config, temp_dir, output_path, log)
    except RuntimeError as exc:
        msg = str(exc).lower()
        if "allocate memory" not in msg and "cannot allocate" not in msg:
            raise
        fb_w, fb_h = fallback_size_for(config.resolution)
        log(f"  Bellek yetersiz — {fb_w}x{fb_h} (16:9) ile tekrar...")
        low = replace(
            config,
            width=fb_w,
            height=fb_h,
            resolution="1080p" if config.resolution == "4k" else config.resolution,
            crf=18,
            h264_level="4.2",
        )
        _compose_low_memory(clips, low, temp_dir / "lowmem", output_path, log)

    return output_path


def mux_audio_video(
    video_path: Path,
    audio_path: Path,
    output_path: Path,
    duration_sec: float,
    aac_bitrate: str = "256k",
) -> Path:
    run_ffmpeg([
        "-i", str(video_path),
        "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{duration_sec:.3f}",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", aac_bitrate,
        "-movflags", "+faststart",
        str(output_path),
    ])
    return output_path


def build_full_video_set(
    videos: list[Path],
    audio_path: Path,
    target_duration_sec: float,
    config: VideoConfig,
    temp_dir: Path,
    output_path: Path,
    rng: random.Random,
    log: LogFn = print,
) -> tuple[Path, list[VideoClipUse]]:
    enc = _encode_args(config)
    log(
        f"  Hedef: {target_duration_sec:.1f}s | YouTube {config.aspect_ratio} "
        f"({config.width}x{config.height}) | {encoder_label(enc)} CRF {config.crf}"
    )

    plan = plan_video_sequence(
        videos, target_duration_sec, config.crossfade_seconds, config.loop_mode, rng,
    )
    log(f"  Video plani: {len(plan)} parca (~{timeline_duration(plan, config.crossfade_seconds):.0f}s)")

    for i, clip in enumerate(plan[:6], 1):
        log(f"    {i}. {clip.path.name} ({clip.duration:.1f}s)")
    if len(plan) > 6:
        log(f"    ... +{len(plan) - 6} parca daha")

    silent = temp_dir / "video_silent.mp4"
    compose_video_timeline(plan, config, temp_dir, silent, log=log)

    final_video = silent
    if config.overlay_enabled and config.overlay_text.strip():
        log("  Metin katmani ekleniyor...")
        with_text = temp_dir / "video_with_text.mp4"
        apply_text_overlay(silent, with_text, config, log=log)
        final_video = with_text

    mux_audio_video(final_video, audio_path, output_path, target_duration_sec, config.aac_bitrate)
    return output_path, plan
