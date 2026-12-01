import pytest

from reelcheck import parse

FREEZE_LOG = """\
[Parsed_freezedetect_0 @ 0x1] lavfi.freezedetect.freeze_start: 0
[Parsed_freezedetect_0 @ 0x1] lavfi.freezedetect.freeze_duration: 1
[Parsed_freezedetect_0 @ 0x1] lavfi.freezedetect.freeze_end: 1
[Parsed_blackdetect_1 @ 0x2] black_start:0 black_end:1 black_duration:1
[Parsed_freezedetect_0 @ 0x1] lavfi.freezedetect.freeze_start: 3.5
"""

EBUR128_LOG = """\
[Parsed_ebur128_0 @ 0x3] t: 4.9  TARGET:-23 LUFS    M: -21.8 S: -21.8     I: -21.8 LUFS       LRA:   0.0 LU
[Parsed_ebur128_0 @ 0x3] Summary:

  Integrated loudness:
    I:         -14.2 LUFS
    Threshold: -24.4 LUFS

  Loudness range:
    LRA:         6.3 LU
    Threshold: -34.5 LUFS
    LRA low:   -19.0 LUFS
    LRA high:  -12.7 LUFS

  True peak:
    Peak:       -1.1 dBFS
"""

METADATA = """\
frame:0    pts:0       pts_time:0
lavfi.signalstats.YAVG=0
frame:1    pts:512     pts_time:0.5
lavfi.signalstats.YAVG=0.2
frame:2    pts:1024    pts_time:1
lavfi.signalstats.YAVG=7.5
frame:3    pts:1536    pts_time:1.5
lavfi.signalstats.YAVG=0.1
"""


def test_freezedetect_closes_open_freeze_at_video_end():
    spans = parse.parse_freezedetect(FREEZE_LOG, video_end=5.0)
    assert [(s.start, s.end) for s in spans] == [(0.0, 1.0), (3.5, 5.0)]
    assert spans[1].duration == pytest.approx(1.5)


def test_freezedetect_drops_open_freeze_without_end():
    spans = parse.parse_freezedetect(FREEZE_LOG)
    assert len(spans) == 1


def test_blackdetect():
    spans = parse.parse_blackdetect(FREEZE_LOG)
    assert [(s.start, s.end) for s in spans] == [(0.0, 1.0)]


def test_blackdetect_decimal_values():
    log = "[blackdetect @ 0x] black_start:12.345 black_end:13.01 black_duration:0.665"
    (span,) = parse.parse_blackdetect(log)
    assert span.start == pytest.approx(12.345)
    assert span.duration == pytest.approx(0.665)


def test_ebur128_reads_summary_not_running_values():
    loud = parse.parse_ebur128_summary(EBUR128_LOG)
    assert loud.integrated_lufs == pytest.approx(-14.2)
    assert loud.lra_lu == pytest.approx(6.3)
    assert loud.true_peak_dbfs == pytest.approx(-1.1)


def test_ebur128_silence_gives_none():
    log = (
        "Summary:\n  Integrated loudness:\n    I:         -inf LUFS\n"
        "  True peak:\n    Peak:      -inf dBFS\n"
    )
    loud = parse.parse_ebur128_summary(log)
    assert loud.integrated_lufs is None
    assert loud.true_peak_dbfs is None


def test_ebur128_missing_summary():
    assert parse.parse_ebur128_summary("nothing here").integrated_lufs is None


def test_metadata_values():
    values = parse.parse_metadata_values(METADATA, "lavfi.signalstats.YAVG")
    assert values == [(0.0, 0.0), (0.5, 0.2), (1.0, 7.5), (1.5, 0.1)]


def test_find_runs_groups_and_filters():
    values = parse.parse_metadata_values(METADATA, "lavfi.signalstats.YAVG")
    runs = parse.find_runs(values, lambda v: v < 1.0, frame_duration=0.5)
    assert [(r.start, r.end) for r in runs] == [(0.0, 1.0), (1.5, 2.0)]
    long_runs = parse.find_runs(values, lambda v: v < 1.0, frame_duration=0.5, min_duration=0.75)
    assert [(r.start, r.end) for r in long_runs] == [(0.0, 1.0)]


def test_find_runs_splits_on_time_gap():
    samples = [(0.0, 0), (0.1, 0), (2.0, 0), (2.1, 0)]
    runs = parse.find_runs(samples, lambda v: v == 0, frame_duration=0.1)
    assert len(runs) == 2


def test_find_runs_empty_input():
    assert parse.find_runs([], lambda v: True, 0.1) == []


@pytest.mark.parametrize(
    "rate,expected",
    [("30/1", 30.0), ("30000/1001", 30000 / 1001), ("25", 25.0), ("0/0", None), ("", None), ("x/y", None)],
)
def test_parse_rate(rate, expected):
    result = parse.parse_rate(rate)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)
