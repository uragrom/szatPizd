from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Optional

from core.presets import AudioMode, QualityMode, VideoCodec

SplitMode = Literal["off", "time", "size"]
JobMode = Literal["encode", "split_only"]


@dataclass(frozen=True)
class EncodeOptions:
    codec: VideoCodec = "libx264"
    quality_mode: QualityMode = "crf"
    preset_label: str = "Среднее"
    crf: int = 23
    speed_preset: str = "medium"
    video_bitrate_k: Optional[int] = None  # when quality_mode=bitrate

    resize_width: Optional[int] = None
    resize_height: Optional[int] = None
    keep_aspect: bool = True

    fps: Optional[int] = None

    audio_mode: AudioMode = "aac"
    audio_bitrate_k: int = 128  # when audio_mode=aac

    faststart: bool = True
    container: str = "mp4"  # mp4 by default


@dataclass(frozen=True)
class SplitOptions:
    mode: SplitMode = "off"
    segment_time_s: int = 600  # 10 minutes
    target_size_mb: int = 100


@dataclass(frozen=True)
class Job:
    input_path: str
    output_dir: str
    output_basename: str  # without extension
    encode: EncodeOptions
    split: SplitOptions
    mode: JobMode = "encode"

    def to_dict(self) -> dict:
        return asdict(self)

