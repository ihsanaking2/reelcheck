"""Contact sheets: grids of frames with timestamps, made by ffmpeg's tile filter."""

from __future__ import annotations

import glob
import os
from typing import List

from .ffmpeg import ffmpeg_path, run


def _fmt_rate(fps: float) -> str:
    return ("%g" % fps).replace(".", "p")


def contact_sheets(
    path: str,
    out_dir: str,
    fps: float,
    cols: int = 10,
    rows: int = 6,
    width: int = 192,
    labels: bool = True,
    quality: int = 4,
) -> List[str]:
    """Write contact sheets for ``path`` sampled at ``fps`` frames per second.

    Each sheet holds ``cols * rows`` frames. Returns the list of written files.
    If ``labels`` is true every frame gets its timestamp burnt in; if the local
    ffmpeg build cannot draw text the sheets are made without labels.
    """
    if fps <= 0:
        raise ValueError("fps must be positive")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    prefix = os.path.join(out_dir, f"{stem}_sheet_{_fmt_rate(fps)}fps_")
    for old in glob.glob(glob.escape(prefix) + "*.jpg"):
        os.remove(old)
    pattern = prefix + "%03d.jpg"

    base = f"fps={fps},scale={width}:-2"
    font = max(10, width // 12)
    label = (
        f"drawtext=text='%{{pts\\:hms}}':x=3:y=3:fontsize={font}:fontcolor=yellow"
        ":box=1:boxcolor=black@0.6:boxborderw=2"
    )
    tile = f"tile={cols}x{rows}:padding=2:margin=2:color=black"

    def attempt(with_labels: bool):
        chain = ",".join([base, label, tile] if with_labels else [base, tile])
        return run(
            [ffmpeg_path(), "-hide_banner", "-nostats", "-y", "-i", path, "-map", "0:v:0",
             "-vf", chain, "-fps_mode", "passthrough", "-q:v", str(quality), pattern],
            check=False,
        )

    proc = attempt(labels)
    if proc.returncode != 0 and labels:
        proc = attempt(False)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-10:])
        raise RuntimeError(f"contact sheet failed for {path}:\n{tail}")
    return sorted(glob.glob(glob.escape(prefix) + "*.jpg"))
