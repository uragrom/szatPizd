from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional


class FfmpegNotFoundError(RuntimeError):
    pass


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _app_base_dir() -> Path:
    if _is_frozen():
        # In PyInstaller, sys.executable points to the bundled exe in dist/.
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def find_ffmpeg_bin(name: str) -> Path:
    """
    Find ffmpeg/ffprobe binary.
    Search order:
      1) next to the executable (when frozen)
      2) vendor/ffmpeg/
    """
    base = _app_base_dir()
    candidates = [
        base / f"{name}.exe",
        base / "vendor" / "ffmpeg" / f"{name}.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FfmpegNotFoundError(
        f"Не найден {name}.exe. Положите его рядом с приложением или в vendor/ffmpeg/."
    )


@dataclass(frozen=True)
class Progress:
    ratio: float  # 0..1
    out_time_ms: Optional[int] = None
    speed: Optional[str] = None
    raw: Optional[Dict[str, str]] = None


@dataclass(frozen=True)
class RunResult:
    returncode: int
    stderr_tail: str = ""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def cancelled(self) -> bool:
        return self._event.is_set()


def ffprobe_duration_seconds(path: str | Path) -> float:
    ffprobe = find_ffmpeg_bin("ffprobe")
    p = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe ошибка ({p.returncode}): {p.stderr.strip()}")
    try:
        return float(p.stdout.strip())
    except Exception as e:
        raise RuntimeError(f"Не удалось прочитать длительность из ffprobe: {p.stdout!r}") from e


def _parse_kv_progress_lines(lines: Iterable[str]) -> Iterable[Dict[str, str]]:
    buf: Dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        buf[k] = v
        if k == "progress":
            yield buf
            buf = {}


def run_ffmpeg_with_progress(
    args: List[str],
    *,
    duration_seconds: Optional[float],
    on_progress: Callable[[Progress], None],
    on_log: Optional[Callable[[str], None]] = None,
    cancel: Optional[CancelToken] = None,
) -> RunResult:
    """
    Runs ffmpeg and reports progress via -progress pipe:1.
    Caller must include -progress pipe:1 in args (we enforce it for safety).
    """
    ffmpeg = find_ffmpeg_bin("ffmpeg")

    if "-progress" not in args:
        raise ValueError("args должен содержать '-progress pipe:1' для прогресса.")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        [str(ffmpeg), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        universal_newlines=True,
        creationflags=creationflags,
    )

    stderr_tail: List[str] = []

    def _stderr_reader() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            if on_log:
                on_log(line)
            # keep last ~200 lines
            stderr_tail.append(line)
            if len(stderr_tail) > 200:
                del stderr_tail[:50]

    t = threading.Thread(target=_stderr_reader, daemon=True)
    t.start()

    assert proc.stdout is not None
    last_emit = 0.0

    try:
        for kv in _parse_kv_progress_lines(proc.stdout):
            if cancel and cancel.cancelled():
                proc.kill()
                break

            out_time_ms = None
            if "out_time_ms" in kv:
                try:
                    out_time_ms = int(kv["out_time_ms"])
                except Exception:
                    out_time_ms = None

            ratio = 0.0
            if duration_seconds and out_time_ms is not None and duration_seconds > 0:
                ratio = min(1.0, max(0.0, (out_time_ms / 1000.0) / duration_seconds))

            speed = kv.get("speed")

            now = time.time()
            if now - last_emit >= 0.2 or kv.get("progress") in ("end",):
                on_progress(Progress(ratio=ratio, out_time_ms=out_time_ms, speed=speed, raw=kv))
                last_emit = now

            if kv.get("progress") == "end":
                break
    finally:
        # Wait for process to exit, but don't hang forever.
        try:
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            proc.wait()

    t.join(timeout=1)

    return RunResult(returncode=proc.returncode or 0, stderr_tail="".join(stderr_tail))

