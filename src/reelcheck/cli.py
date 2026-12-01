"""Command line interface: ``reelcheck <command> VIDEO [VIDEO ...]``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from . import __version__, report
from .analyze import AnalysisSettings, analyze_picture_and_sound, probe, scan_empty_frames
from .ffmpeg import FFmpegNotFound
from .sheets import contact_sheets


def _add_analysis_options(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("detection settings")
    g.add_argument("--freeze-noise", type=float, default=0.001,
                   help="freezedetect noise tolerance (default 0.001)")
    g.add_argument("--freeze-min", type=float, default=0.5,
                   help="shortest frozen stretch to report, seconds (default 0.5)")
    g.add_argument("--black-min", type=float, default=0.1,
                   help="shortest black stretch to report, seconds (default 0.1)")
    g.add_argument("--black-pixel", type=float, default=0.10,
                   help="blackdetect pixel threshold 0-1 (default 0.10)")
    g.add_argument("--empty-threshold", type=float, default=1.0,
                   help="mean edge level (0-255) below which a frame counts as empty (default 1.0)")
    g.add_argument("--empty-min", type=float, default=0.5,
                   help="shortest empty stretch to report, seconds (default 0.5)")

    lim = p.add_argument_group("pass/fail limits (exit code 1 when broken)")
    lim.add_argument("--max-freeze", type=float, help="fail on a frozen stretch longer than this")
    lim.add_argument("--max-black", type=float, help="fail on a black stretch longer than this")
    lim.add_argument("--max-empty", type=float, help="fail on an empty stretch longer than this")
    lim.add_argument("--lufs", type=float, dest="target_lufs",
                     help="target integrated loudness, e.g. -14")
    lim.add_argument("--lufs-tolerance", type=float, default=1.0,
                     help="allowed distance from --lufs in LU (default 1.0)")
    lim.add_argument("--max-true-peak", type=float, help="fail above this true peak, e.g. -1")


def _add_sheet_options(p: argparse.ArgumentParser, default_fps: List[float]) -> None:
    g = p.add_argument_group("contact sheets")
    g.add_argument("--fps", type=float, action="append", dest="sheet_fps",
                   help=f"sample rate of a sheet set; repeat for several "
                        f"(default {' and '.join('%g' % f for f in default_fps)})")
    g.add_argument("--cols", type=int, default=10, help="frames per row (default 10)")
    g.add_argument("--rows", type=int, default=6, help="rows per sheet (default 6)")
    g.add_argument("--width", type=int, default=192, help="width of one frame in px (default 192)")
    g.add_argument("--no-labels", action="store_true", help="do not burn timestamps into frames")
    p.set_defaults(default_sheet_fps=default_fps)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reelcheck",
        description="Quality checks for finished videos: frozen, black and empty picture, "
                    "EBU R128 loudness, and timestamped contact sheets. Needs ffmpeg.",
    )
    parser.add_argument("--version", action="version", version=f"reelcheck {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_all = sub.add_parser("all", help="report + contact sheets (the usual command)")
    p_all.add_argument("videos", nargs="+")
    p_all.add_argument("-o", "--out", default="reelcheck_out", help="output folder")
    _add_analysis_options(p_all)
    _add_sheet_options(p_all, [30.0, 1.0])

    p_rep = sub.add_parser("report", help="freeze, black, empty and loudness report")
    p_rep.add_argument("videos", nargs="+")
    p_rep.add_argument("-o", "--out", help="also write report.json and report.md here")
    p_rep.add_argument("--json", action="store_true", help="print the JSON report to stdout")
    _add_analysis_options(p_rep)

    p_sh = sub.add_parser("sheets", help="contact sheets only")
    p_sh.add_argument("videos", nargs="+")
    p_sh.add_argument("-o", "--out", default="reelcheck_out", help="output folder")
    _add_sheet_options(p_sh, [1.0])
    return parser


def _settings(args) -> AnalysisSettings:
    return AnalysisSettings(
        freeze_noise=args.freeze_noise,
        freeze_min=args.freeze_min,
        black_min=args.black_min,
        black_pixel_threshold=args.black_pixel,
        empty_edge_threshold=args.empty_threshold,
        empty_min=args.empty_min,
    )


def _limits(args) -> report.Limits:
    return report.Limits(
        max_freeze=args.max_freeze,
        max_black=args.max_black,
        max_empty=args.max_empty,
        target_lufs=args.target_lufs,
        lufs_tolerance=args.lufs_tolerance,
        max_true_peak=args.max_true_peak,
    )


def _out_dir(base: str, video: str, many: bool) -> str:
    if not many:
        return base
    return os.path.join(base, os.path.splitext(os.path.basename(video))[0])


def _make_sheets(args, video: str, out: str) -> List[str]:
    files: List[str] = []
    for fps in args.sheet_fps or args.default_sheet_fps:
        files += contact_sheets(video, out, fps, cols=args.cols, rows=args.rows,
                                width=args.width, labels=not args.no_labels)
    return files


def _run_report(args, video: str, out: Optional[str], with_sheets: bool) -> dict:
    settings = _settings(args)
    info = probe(video)
    analysis = analyze_picture_and_sound(video, info, settings)
    scan_empty_frames(video, info, settings, analysis)
    failures = report.check(info, analysis, _limits(args))
    sheets = _make_sheets(args, video, out) if (with_sheets and out) else []
    r = report.build(video, info, analysis, settings, failures, sheets)
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "report.json"), "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=2)
        with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
            fh.write(report.to_markdown(r))
    return r


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    many = len(args.videos) > 1
    failed = False
    try:
        for video in args.videos:
            if not os.path.isfile(video):
                print(f"error: {video}: no such file", file=sys.stderr)
                failed = True
                continue
            out = _out_dir(args.out, video, many) if getattr(args, "out", None) else None
            if args.command == "sheets":
                files = _make_sheets(args, video, out)
                print(f"{os.path.basename(video)}: {len(files)} sheet(s) in {out}")
                continue
            r = _run_report(args, video, out, with_sheets=args.command == "all")
            if getattr(args, "json", False):
                print(json.dumps(r, indent=2))
            else:
                print(report.summary_line(r))
                for f in r["failures"]:
                    print(f"  - {f}")
                if out:
                    print(f"  report: {os.path.join(out, 'report.md')}")
            failed = failed or not r["passed"]
    except FFmpegNotFound as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
