from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

from core.ffmpeg_runner import find_ffmpeg_bin, ffprobe_duration_seconds


def _creationflags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def split_by_time(
    *,
    input_path: str,
    output_dir: str,
    base_name: str,
    segment_time_s: int,
    ext: Optional[str] = None,
) -> list[str]:
    """
    Split input into parts of fixed duration using stream copy.
    Returns list of output paths.
    """
    if segment_time_s <= 0:
        raise ValueError("segment_time_s должен быть > 0")

    ffmpeg = find_ffmpeg_bin("ffmpeg")
    in_p = Path(input_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not ext:
        ext = in_p.suffix.lstrip(".") or "mp4"
    pattern = str(out_dir / f"{base_name}_part%03d.{ext}")

    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(in_p),
        "-map",
        "0",
        "-c",
        "copy",
        "-f",
        "segment",
        "-segment_time",
        str(int(segment_time_s)),
        "-reset_timestamps",
        "1",
        pattern,
    ]
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_creationflags(),
    )
    if p.returncode != 0:
        raise RuntimeError(f"Ошибка split_by_time ({p.returncode}): {p.stderr.strip()}")

    return [str(x) for x in sorted(out_dir.glob(f"{base_name}_part*.{ext}"))]


def split_by_size_mb(
    *,
    input_path: str,
    output_dir: str,
    base_name: str,
    target_size_mb: int,
    ext: Optional[str] = None,
) -> list[str]:
    """
    Split approximately by size by converting target size -> segment_time
    based on average bytes/sec of the input file.
    """
    if target_size_mb <= 0:
        raise ValueError("target_size_mb должен быть > 0")

    in_p = Path(input_path)
    size_bytes = in_p.stat().st_size
    dur = ffprobe_duration_seconds(in_p)
    if dur <= 0:
        raise RuntimeError("Не удалось определить длительность для split по размеру.")

    bytes_per_sec = size_bytes / dur
    target_bytes = target_size_mb * 1024 * 1024
    seg_time = max(1, int(target_bytes / bytes_per_sec))

    return split_by_time(
        input_path=str(in_p),
        output_dir=output_dir,
        base_name=base_name,
        segment_time_s=seg_time,
        ext=ext,
    )

