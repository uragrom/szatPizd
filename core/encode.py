from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from core.jobs import EncodeOptions


@dataclass(frozen=True)
class EncodePlan:
    output_path: Path
    ffmpeg_args: List[str]


def _build_vf(
    *,
    resize: Optional[Tuple[Optional[int], Optional[int]]],
    keep_aspect: bool,
    fps: Optional[int],
) -> Optional[str]:
    filters: List[str] = []

    if resize:
        w, h = resize
        if keep_aspect and w and h:
            # Fit inside WxH while keeping aspect ratio.
            filters.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease")
        else:
            sw = str(w) if w else "-1"
            sh = str(h) if h else "-1"
            filters.append(f"scale={sw}:{sh}")

    if fps:
        filters.append(f"fps={fps}")

    if not filters:
        return None
    return ",".join(filters)


def build_ffmpeg_encode_args(
    *,
    input_path: str,
    output_path: str,
    options: EncodeOptions,
    overwrite: bool = True,
) -> List[str]:
    args: List[str] = []
    if overwrite:
        args.append("-y")

    # More stable progress parsing
    args += ["-nostats", "-loglevel", "error", "-hide_banner", "-progress", "pipe:1"]

    args += ["-i", input_path]

    # Video codec + quality
    args += ["-c:v", options.codec]
    if options.speed_preset:
        args += ["-preset", options.speed_preset]

    if options.quality_mode == "crf":
        args += ["-crf", str(int(options.crf))]
    else:
        if not options.video_bitrate_k or options.video_bitrate_k <= 0:
            raise ValueError("Для режима bitrate нужно указать video_bitrate_k > 0")
        args += ["-b:v", f"{int(options.video_bitrate_k)}k"]

    # Compatibility
    args += ["-pix_fmt", "yuv420p"]

    vf = _build_vf(
        resize=(options.resize_width, options.resize_height)
        if (options.resize_width or options.resize_height)
        else None,
        keep_aspect=options.keep_aspect,
        fps=options.fps,
    )
    if vf:
        args += ["-vf", vf]

    # Audio
    if options.audio_mode == "none":
        args += ["-an"]
    elif options.audio_mode == "copy":
        args += ["-c:a", "copy"]
    else:
        args += ["-c:a", "aac", "-b:a", f"{int(options.audio_bitrate_k)}k"]

    # Container tweaks
    ext = Path(output_path).suffix.lower().lstrip(".")
    if ext == "mp4" and options.faststart:
        args += ["-movflags", "+faststart"]

    # Output
    args += [output_path]
    return args


def default_output_path(input_path: str, output_dir: str, container: str) -> str:
    p = Path(input_path)
    out_dir = Path(output_dir) if output_dir else p.parent
    base = p.stem + "_compressed"
    return str(out_dir / f"{base}.{container}")


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)

