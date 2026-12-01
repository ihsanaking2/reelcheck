"""End-to-end tests on a tiny synthetic video. Skipped when ffmpeg is missing."""

import json
import os
import subprocess

import pytest

from reelcheck.cli import main
from reelcheck.ffmpeg import FFmpegNotFound, ffmpeg_path, ffprobe_path


def _have_ffmpeg():
    try:
        ffmpeg_path()
        ffprobe_path()
        return True
    except FFmpegNotFound:
        return False


pytestmark = pytest.mark.skipif(not _have_ffmpeg(), reason="ffmpeg/ffprobe not installed")


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """5 s clip: 1 s black, 2 s moving test pattern, 2 s flat grey; a 440 Hz tone."""
    path = tmp_path_factory.mktemp("media") / "clip.mp4"
    subprocess.run(
        [
            ffmpeg_path(), "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=black:s=160x120:d=1:r=30",
            "-f", "lavfi", "-i", "testsrc2=s=160x120:d=2:r=30",
            "-f", "lavfi", "-i", "color=gray:s=160x120:d=2:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=5",
            "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]",
            "-map", "[v]", "-map", "3",
            "-c:v", "mpeg4", "-q:v", "3", "-c:a", "aac", "-shortest", str(path),
        ],
        check=True,
    )
    return str(path)


def test_report_json(clip, capsys):
    code = main(["report", clip, "--json"])
    assert code == 0
    r = json.loads(capsys.readouterr().out)
    assert r["probe"]["duration"] == pytest.approx(5.0, abs=0.1)
    assert r["black"]["spans"] and r["black"]["spans"][0]["start"] == pytest.approx(0.0, abs=0.05)
    freeze_starts = [s["start"] for s in r["freeze"]["spans"]]
    assert any(abs(t - 3.0) < 0.1 for t in freeze_starts)
    empty = r["empty"]["spans"]
    assert any(abs(s["start"] - 3.0) < 0.1 and s["duration"] > 1.5 for s in empty)
    assert r["loudness"]["integrated_lufs"] is not None


def test_limits_fail_with_exit_code_1(clip, capsys):
    assert main(["report", clip, "--max-freeze", "1.0"]) == 1
    assert "frozen picture" in capsys.readouterr().out


def test_all_writes_report_and_sheets(clip, tmp_path):
    out = tmp_path / "out"
    assert main(["all", clip, "-o", str(out), "--cols", "5", "--rows", "2", "--width", "80"]) == 0
    names = os.listdir(out)
    assert "report.json" in names and "report.md" in names
    assert any("_sheet_30fps_" in n for n in names)
    assert any("_sheet_1fps_" in n for n in names)
    # 5 s at 30 fps = 150 frames, 10 per sheet -> 15 sheets
    assert len([n for n in names if "_sheet_30fps_" in n]) == 15


def test_missing_file_is_an_error(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nope.mp4")]) == 1
    assert "no such file" in capsys.readouterr().err
