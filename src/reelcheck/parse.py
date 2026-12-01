"""Pure parsers for ffmpeg log output.

Everything here takes plain text and returns plain data, so it can be unit
tested without ffmpeg installed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

_NUM = r"(-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?|-?inf|nan)"


@dataclass
class Span:
    """A time range in seconds."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration"] = round(self.duration, 3)
        d["start"] = round(self.start, 3)
        d["end"] = round(self.end, 3)
        return d


def _f(text: str) -> float:
    return float(text)


def parse_freezedetect(log: str, video_end: Optional[float] = None) -> List[Span]:
    """Parse ``freezedetect`` lines from an ffmpeg stderr log.

    A freeze that is still open when the video ends has no ``freeze_end`` line;
    it is closed at ``video_end`` when given, otherwise dropped.
    """
    spans: List[Span] = []
    start: Optional[float] = None
    for line in log.splitlines():
        m = re.search(r"lavfi\.freezedetect\.freeze_start:\s*" + _NUM, line)
        if m:
            start = _f(m.group(1))
            continue
        m = re.search(r"lavfi\.freezedetect\.freeze_end:\s*" + _NUM, line)
        if m and start is not None:
            spans.append(Span(start, _f(m.group(1))))
            start = None
    if start is not None and video_end is not None and video_end > start:
        spans.append(Span(start, video_end))
    return spans


def parse_blackdetect(log: str) -> List[Span]:
    """Parse ``blackdetect`` lines (``black_start:.. black_end:..``)."""
    spans = []
    pattern = re.compile(r"black_start:\s*" + _NUM + r"\s+black_end:\s*" + _NUM)
    for m in pattern.finditer(log):
        spans.append(Span(_f(m.group(1)), _f(m.group(2))))
    return spans


@dataclass
class Loudness:
    integrated_lufs: Optional[float] = None
    lra_lu: Optional[float] = None
    true_peak_dbfs: Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)


def parse_ebur128_summary(log: str) -> Loudness:
    """Parse the ``Summary:`` block that the ``ebur128`` filter prints at the end."""
    idx = log.rfind("Summary:")
    if idx < 0:
        return Loudness()
    block = log[idx:]

    def grab(pattern: str) -> Optional[float]:
        m = re.search(pattern + r"\s*" + _NUM, block)
        if not m:
            return None
        value = _f(m.group(1))
        return None if value != value or value in (float("inf"), float("-inf")) else value

    return Loudness(
        integrated_lufs=grab(r"I:"),
        lra_lu=grab(r"LRA:"),
        true_peak_dbfs=grab(r"Peak:"),
    )


def parse_metadata_values(text: str, key: str) -> List[Tuple[float, float]]:
    """Parse ``metadata=print`` output into ``(pts_time, value)`` pairs for ``key``."""
    out: List[Tuple[float, float]] = []
    t: Optional[float] = None
    key_re = re.compile(re.escape(key) + r"=" + _NUM)
    for line in text.splitlines():
        m = re.search(r"pts_time:\s*" + _NUM, line)
        if m:
            t = _f(m.group(1))
            continue
        m = key_re.search(line)
        if m and t is not None:
            out.append((t, _f(m.group(1))))
    return out


def find_runs(
    samples: Sequence[Tuple[float, float]],
    predicate,
    frame_duration: float,
    min_duration: float = 0.0,
) -> List[Span]:
    """Group consecutive samples where ``predicate(value)`` is true into spans.

    ``samples`` is a list of ``(time, value)`` pairs in time order. Each sample
    is assumed to last ``frame_duration`` seconds. Spans shorter than
    ``min_duration`` are dropped.
    """
    spans: List[Span] = []
    run_start: Optional[float] = None
    last_t: Optional[float] = None
    gap_limit = frame_duration * 1.5
    for t, value in samples:
        hit = bool(predicate(value))
        contiguous = last_t is not None and (t - last_t) <= gap_limit
        if hit and run_start is not None and not contiguous:
            spans.append(Span(run_start, last_t + frame_duration))
            run_start = t
        elif hit and run_start is None:
            run_start = t
        elif not hit and run_start is not None:
            spans.append(Span(run_start, last_t + frame_duration))
            run_start = None
        last_t = t
    if run_start is not None and last_t is not None:
        spans.append(Span(run_start, last_t + frame_duration))
    return [s for s in spans if s.duration + 1e-9 >= min_duration]


def total_duration(spans: Iterable[Span]) -> float:
    return sum(s.duration for s in spans)


def parse_rate(rate: str) -> Optional[float]:
    """Turn an ffprobe rate like ``30000/1001`` into a float."""
    if not rate or rate in ("0/0", "N/A"):
        return None
    if "/" in rate:
        num, den = rate.split("/", 1)
        try:
            n, d = float(num), float(den)
        except ValueError:
            return None
        return n / d if d else None
    try:
        return float(rate)
    except ValueError:
        return None
