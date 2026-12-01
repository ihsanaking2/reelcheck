"""Finding and running the ffmpeg / ffprobe binaries."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Sequence


class FFmpegNotFound(RuntimeError):
    """Raised when ffmpeg or ffprobe cannot be found."""


def _find(name: str, env_var: str) -> str:
    override = os.environ.get(env_var)
    if override:
        if os.path.isfile(override):
            return override
        raise FFmpegNotFound(f"{env_var} points to {override!r}, which does not exist")
    # ffprobe usually sits next to ffmpeg, so honour REELCHECK_FFMPEG for both.
    if name == "ffprobe" and os.environ.get("REELCHECK_FFMPEG"):
        base = os.path.dirname(os.environ["REELCHECK_FFMPEG"])
        for candidate in ("ffprobe", "ffprobe.exe"):
            path = os.path.join(base, candidate)
            if os.path.isfile(path):
                return path
    found = shutil.which(name)
    if not found:
        raise FFmpegNotFound(
            f"{name} was not found on PATH. Install ffmpeg (https://ffmpeg.org/download.html) "
            f"or set {env_var} to the full path of the binary."
        )
    return found


def ffmpeg_path() -> str:
    return _find("ffmpeg", "REELCHECK_FFMPEG")


def ffprobe_path() -> str:
    return _find("ffprobe", "REELCHECK_FFPROBE")


def run(args: Sequence[str], *, check: bool = True) -> subprocess.CompletedProcess:
    """Run a command and capture text output (UTF-8, errors replaced)."""
    proc = subprocess.run(
        list(args),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise RuntimeError(f"command failed ({proc.returncode}): {args[0]}\n{tail}")
    return proc
