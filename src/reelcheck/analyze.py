"""Running the ffmpeg analysis passes."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import List, Optional

from . import parse
from .ffmpeg import ffmpeg_path, ffprobe_path, run


@dataclass
class ProbeInfo:
    duration: float
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    frames: Optional[int] = None
    video_codec: Optional[str] = None
    has_audio: bool = False
    audio_codec: Optional[str] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "duration": round(self.duration, 3),
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 3) if self.fps else None,
            "frames": self.frames,
            "video_codec": self.video_codec,
            "has_audio": self.has_audio,
            "audio_codec": self.audio_codec,
            "sample_rate": self.sample_rate,
            "channels": self.channels,
        }


def probe(path: str) -> ProbeInfo:
    proc = run(
        [
            ffprobe_path(),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,nb_frames,"
            "sample_rate,channels:format=duration",
            "-of",
            "json",
            path,
        ]
    )
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ValueError(f"{path}: no video stream found")
    duration = float(data.get("format", {}).get("duration") or 0.0)
    fps = parse.parse_rate(video.get("avg_frame_rate", "")) or parse.parse_rate(
        video.get("r_frame_rate", "")
    )
    frames = video.get("nb_frames")
    return ProbeInfo(
        duration=duration,
        width=video.get("width"),
        height=video.get("height"),
        fps=fps,
        frames=int(frames) if frames and str(frames).isdigit() else None,
        video_codec=video.get("codec_name"),
        has_audio=audio is not None,
        audio_codec=audio.get("codec_name") if audio else None,
        sample_rate=int(audio["sample_rate"]) if audio and audio.get("sample_rate") else None,
        channels=audio.get("channels") if audio else None,
    )


@dataclass
class AnalysisSettings:
    freeze_noise: float = 0.001
    freeze_min: float = 0.5
    black_min: float = 0.1
    black_pixel_threshold: float = 0.10
    black_picture_ratio: float = 0.98
    empty_edge_threshold: float = 1.0
    empty_min: float = 0.5
    analysis_width: int = 320


@dataclass
class Analysis:
    freezes: List[parse.Span] = field(default_factory=list)
    blacks: List[parse.Span] = field(default_factory=list)
    loudness: parse.Loudness = field(default_factory=parse.Loudness)
    empties: List[parse.Span] = field(default_factory=list)
    empty_frames: int = 0
    sampled_frames: int = 0


def analyze_picture_and_sound(path: str, info: ProbeInfo, s: AnalysisSettings) -> Analysis:
    """One decoding pass: freezedetect + blackdetect on video, ebur128 on audio."""
    vf = (
        f"freezedetect=n={s.freeze_noise}:d={s.freeze_min},"
        f"blackdetect=d={s.black_min}:pix_th={s.black_pixel_threshold}"
        f":pic_th={s.black_picture_ratio}"
    )
    args = [ffmpeg_path(), "-hide_banner", "-nostats", "-i", path, "-map", "0:v:0", "-vf", vf]
    if info.has_audio:
        args += ["-map", "0:a:0", "-af", "ebur128=peak=true:framelog=quiet"]
    args += ["-f", "null", "-"]
    log = run(args).stderr
    result = Analysis(
        freezes=parse.parse_freezedetect(log, video_end=info.duration or None),
        blacks=parse.parse_blackdetect(log),
    )
    if info.has_audio:
        result.loudness = parse.parse_ebur128_summary(log)
    return result


def scan_empty_frames(path: str, info: ProbeInfo, s: AnalysisSettings, result: Analysis) -> None:
    """Find stretches of frames with almost no visible detail.

    Each frame is scaled down, run through ``edgedetect`` and its mean edge
    brightness (0-255) is read with ``signalstats``. A frame whose mean is below
    ``empty_edge_threshold`` is flat: black, a solid colour, a smooth gradient
    or a blown-out white. Runs of such frames longer than ``empty_min`` seconds
    are reported.
    """
    vf = (
        f"scale={s.analysis_width}:-2,format=gray,"
        "edgedetect=low=0.08:high=0.2,signalstats,"
        "metadata=print:key=lavfi.signalstats.YAVG:file=-"
    )
    proc = run([ffmpeg_path(), "-hide_banner", "-nostats", "-i", path, "-map", "0:v:0",
                "-vf", vf, "-f", "null", "-"])
    samples = parse.parse_metadata_values(proc.stdout, "lavfi.signalstats.YAVG")
    frame_dur = 1.0 / info.fps if info.fps else 1.0 / 30.0
    threshold = s.empty_edge_threshold
    result.sampled_frames = len(samples)
    result.empty_frames = sum(1 for _, v in samples if v < threshold)
    result.empties = parse.find_runs(samples, lambda v: v < threshold, frame_dur, s.empty_min)
