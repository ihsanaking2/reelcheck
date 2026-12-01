from reelcheck import report
from reelcheck.analyze import Analysis, AnalysisSettings, ProbeInfo
from reelcheck.parse import Loudness, Span


def _sample():
    info = ProbeInfo(duration=10.0, width=1080, height=1920, fps=30.0, has_audio=True,
                     audio_codec="aac", sample_rate=48000, channels=2, video_codec="h264")
    a = Analysis(
        freezes=[Span(2.0, 4.0)],
        blacks=[Span(0.0, 0.2)],
        loudness=Loudness(integrated_lufs=-16.5, lra_lu=5.0, true_peak_dbfs=-0.4),
        empties=[Span(0.0, 0.6)],
        empty_frames=18,
        sampled_frames=300,
    )
    return info, a


def test_no_limits_means_pass():
    info, a = _sample()
    assert report.check(info, a, report.Limits()) == []


def test_limits_report_each_problem():
    info, a = _sample()
    limits = report.Limits(max_freeze=1.5, max_black=0.5, max_empty=0.5,
                           target_lufs=-14, lufs_tolerance=1.0, max_true_peak=-1.0)
    failures = report.check(info, a, limits)
    assert len(failures) == 4
    assert any("frozen" in f for f in failures)
    assert any("empty" in f for f in failures)
    assert any("LUFS" in f for f in failures)
    assert any("true peak" in f for f in failures)


def test_loudness_limit_without_audio():
    info, a = _sample()
    info.has_audio = False
    failures = report.check(info, a, report.Limits(target_lufs=-14))
    assert failures == ["no audio stream, cannot check loudness"]


def test_build_and_markdown_round_trip():
    info, a = _sample()
    r = report.build("/some/where/clip.mp4", info, a, AnalysisSettings(), [], ["clip_sheet_1fps_001.jpg"])
    assert r["file"] == "clip.mp4"  # never leak the full path into reports
    assert r["passed"] is True
    md = report.to_markdown(r)
    assert "PASS" in md
    assert "| 2.00 | 4.00 | 2.00 |" in md
    assert "clip_sheet_1fps_001.jpg" in md
    assert "PASS" in report.summary_line(r)
