"""Building, checking and rendering the QC report."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List, Optional

from . import __version__
from .analyze import Analysis, AnalysisSettings, ProbeInfo
from .parse import total_duration


@dataclass
class Limits:
    """Optional pass/fail limits. ``None`` means "report only"."""

    max_freeze: Optional[float] = None
    max_black: Optional[float] = None
    max_empty: Optional[float] = None
    target_lufs: Optional[float] = None
    lufs_tolerance: float = 1.0
    max_true_peak: Optional[float] = None


def check(info: ProbeInfo, a: Analysis, limits: Limits) -> List[str]:
    """Return a list of human readable failures (empty list = pass)."""
    failures = []
    if limits.max_freeze is not None:
        for sp in a.freezes:
            if sp.duration > limits.max_freeze:
                failures.append(
                    f"frozen picture {sp.duration:.2f}s at {sp.start:.2f}s "
                    f"(limit {limits.max_freeze:g}s)"
                )
    if limits.max_black is not None:
        for sp in a.blacks:
            if sp.duration > limits.max_black:
                failures.append(
                    f"black {sp.duration:.2f}s at {sp.start:.2f}s (limit {limits.max_black:g}s)"
                )
    if limits.max_empty is not None:
        for sp in a.empties:
            if sp.duration > limits.max_empty:
                failures.append(
                    f"empty/flat picture {sp.duration:.2f}s at {sp.start:.2f}s "
                    f"(limit {limits.max_empty:g}s)"
                )
    lufs = a.loudness.integrated_lufs
    if limits.target_lufs is not None:
        if not info.has_audio:
            failures.append("no audio stream, cannot check loudness")
        elif lufs is None:
            failures.append("integrated loudness could not be measured")
        elif abs(lufs - limits.target_lufs) > limits.lufs_tolerance:
            failures.append(
                f"integrated loudness {lufs:.1f} LUFS, target {limits.target_lufs:g} "
                f"+/- {limits.lufs_tolerance:g}"
            )
    peak = a.loudness.true_peak_dbfs
    if limits.max_true_peak is not None and peak is not None and peak > limits.max_true_peak:
        failures.append(f"true peak {peak:.1f} dBTP above {limits.max_true_peak:g}")
    return failures


def build(
    path: str,
    info: ProbeInfo,
    a: Analysis,
    settings: AnalysisSettings,
    failures: List[str],
    sheets: Optional[List[str]] = None,
) -> dict:
    return {
        "tool": "reelcheck",
        "version": __version__,
        "file": os.path.basename(path),
        "probe": info.to_dict(),
        "freeze": {
            "settings": {"noise": settings.freeze_noise, "min_duration": settings.freeze_min},
            "spans": [s.to_dict() for s in a.freezes],
            "total_seconds": round(total_duration(a.freezes), 3),
        },
        "black": {
            "settings": {
                "min_duration": settings.black_min,
                "pixel_threshold": settings.black_pixel_threshold,
            },
            "spans": [s.to_dict() for s in a.blacks],
            "total_seconds": round(total_duration(a.blacks), 3),
        },
        "empty": {
            "settings": {
                "edge_threshold": settings.empty_edge_threshold,
                "min_duration": settings.empty_min,
            },
            "spans": [s.to_dict() for s in a.empties],
            "empty_frames": a.empty_frames,
            "sampled_frames": a.sampled_frames,
        },
        "loudness": a.loudness.to_dict() if info.has_audio else None,
        "sheets": [os.path.basename(p) for p in (sheets or [])],
        "passed": not failures,
        "failures": failures,
    }


def _spans_md(spans: List[dict]) -> str:
    if not spans:
        return "none\n"
    lines = ["| start (s) | end (s) | duration (s) |", "|---:|---:|---:|"]
    for s in spans:
        lines.append(f"| {s['start']:.2f} | {s['end']:.2f} | {s['duration']:.2f} |")
    return "\n".join(lines) + "\n"


def to_markdown(r: dict) -> str:
    p = r["probe"]
    audio = (f"{p['audio_codec']}, {p['sample_rate']} Hz, {p['channels']} ch"
             if p["has_audio"] else "none")
    out = [f"# QC report: {r['file']}", ""]
    out.append(f"**Result: {'PASS' if r['passed'] else 'FAIL'}**")
    out.append("")
    for f in r["failures"]:
        out.append(f"- {f}")
    if r["failures"]:
        out.append("")
    out += [
        "## File",
        "",
        f"- Duration: {p['duration']} s",
        f"- Video: {p['width']}x{p['height']} {p['video_codec']} at {p['fps']} fps",
        f"- Audio: {audio}",
        "",
        "## Loudness (EBU R128)",
        "",
    ]
    loud = r["loudness"]
    if loud:
        out += [
            f"- Integrated: {loud['integrated_lufs']} LUFS",
            f"- Loudness range: {loud['lra_lu']} LU",
            f"- True peak: {loud['true_peak_dbfs']} dBTP",
        ]
    else:
        out.append("No audio stream.")
    out += [
        "",
        f"## Frozen picture ({r['freeze']['total_seconds']} s total)",
        "",
        _spans_md(r["freeze"]["spans"]),
        f"## Black picture ({r['black']['total_seconds']} s total)",
        "",
        _spans_md(r["black"]["spans"]),
        f"## Empty / flat picture ({r['empty']['empty_frames']} of "
        f"{r['empty']['sampled_frames']} frames)",
        "",
        _spans_md(r["empty"]["spans"]),
    ]
    if r["sheets"]:
        out += ["## Contact sheets", ""]
        out += [f"![{name}]({name})" for name in r["sheets"]]
        out.append("")
    out.append(f"_Made with reelcheck {r['version']}._")
    return "\n".join(out) + "\n"


def summary_line(r: dict) -> str:
    loud = r["loudness"] or {}
    lufs = loud.get("integrated_lufs")
    peak = loud.get("true_peak_dbfs")
    parts = [
        "PASS" if r["passed"] else "FAIL",
        r["file"],
        f"{r['probe']['duration']}s",
        f"freeze {len(r['freeze']['spans'])} ({r['freeze']['total_seconds']}s)",
        f"black {len(r['black']['spans'])} ({r['black']['total_seconds']}s)",
        f"empty {len(r['empty']['spans'])}",
        f"{lufs} LUFS" if lufs is not None else "no loudness",
        f"peak {peak} dBTP" if peak is not None else "",
    ]
    return "  ".join(p for p in parts if p)
