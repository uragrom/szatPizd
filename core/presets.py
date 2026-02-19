from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal, Optional

VideoCodec = Literal["libx264", "libx265"]
QualityMode = Literal["crf", "bitrate"]
AudioMode = Literal["copy", "aac", "none"]


@dataclass(frozen=True)
class VideoPreset:
    label: str
    codec: VideoCodec
    crf: int
    preset: str  # ultrafast..veryslow


QUALITY_PRESETS: Dict[str, Dict[VideoCodec, VideoPreset]] = {
    "Очень высокое": {
        "libx264": VideoPreset("Очень высокое", "libx264", crf=18, preset="slow"),
        "libx265": VideoPreset("Очень высокое", "libx265", crf=20, preset="slow"),
    },
    "Высокое": {
        "libx264": VideoPreset("Высокое", "libx264", crf=20, preset="medium"),
        "libx265": VideoPreset("Высокое", "libx265", crf=22, preset="medium"),
    },
    "Среднее": {
        "libx264": VideoPreset("Среднее", "libx264", crf=23, preset="medium"),
        "libx265": VideoPreset("Среднее", "libx265", crf=26, preset="medium"),
    },
    "Низкое": {
        "libx264": VideoPreset("Низкое", "libx264", crf=28, preset="fast"),
        "libx265": VideoPreset("Низкое", "libx265", crf=30, preset="fast"),
    },
    "Очень низкое": {
        "libx264": VideoPreset("Очень низкое", "libx264", crf=32, preset="veryfast"),
        "libx265": VideoPreset("Очень низкое", "libx265", crf=34, preset="veryfast"),
    },
}


X26X_SPEED_PRESETS = [
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
]


RESOLUTION_PRESETS = {
    "Не менять": None,
    "2160p (3840x2160)": (3840, 2160),
    "1440p (2560x1440)": (2560, 1440),
    "1080p (1920x1080)": (1920, 1080),
    "720p (1280x720)": (1280, 720),
    "480p (854x480)": (854, 480),
}


FPS_PRESETS = ["Не менять", "60", "30", "24", "15", "10"]


AAC_BITRATES_K = {
    "64 kbps": 64,
    "96 kbps": 96,
    "128 kbps": 128,
}


def pick_preset(label: str, codec: VideoCodec) -> VideoPreset:
    if label not in QUALITY_PRESETS:
        raise KeyError(f"Неизвестный пресет качества: {label}")
    return QUALITY_PRESETS[label][codec]


def clamp_int(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def normalize_optional_int(s: str) -> Optional[int]:
    s = (s or "").strip()
    if not s:
        return None
    return int(s)

