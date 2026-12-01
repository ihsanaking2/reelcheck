# reelcheck

Quick quality checks for a finished video, before you upload it or hand it to a client.

`reelcheck` wraps [ffmpeg](https://ffmpeg.org) and tells you, for any video file:

- **Frozen picture**: stretches where nothing on screen changes (`freezedetect`).
- **Black picture**: black gaps, for example between badly joined clips (`blackdetect`).
- **Empty picture**: frames with almost no visible detail, such as a solid colour, a blank sky or a white flash (edge-density scan).
- **Loudness**: integrated loudness, loudness range and true peak to EBU R128 (`ebur128`).
- **Contact sheets**: grids of frames with timestamps burnt in, at 30 fps (every frame of a 30 fps video) and 1 fps (a whole-video overview), or any rate you choose.

It writes a `report.md` you can read and a `report.json` you can feed to other tools, and it can fail with exit code 1 when a video breaks your limits, so it fits into scripts and CI.

No Python dependencies beyond the standard library. You only need `ffmpeg` and `ffprobe`.

![1 fps contact sheet of the demo clip](docs/img/sheet-1fps.jpg)

<!-- TODO: replace with a short GIF of a terminal run, see docs/img/README.md -->

## Install

You need Python 3.10 or newer and ffmpeg (with ffprobe) on your `PATH`.

```bash
git clone https://github.com/ihsanaking2/reelcheck
cd reelcheck
pip install .
```

If ffmpeg is not on your `PATH`, point to it:

```bash
export REELCHECK_FFMPEG=/path/to/ffmpeg        # ffprobe next to it is found too
export REELCHECK_FFPROBE=/path/to/ffprobe      # optional, if it lives elsewhere
```

## Use

```bash
# Everything: report + 30 fps and 1 fps contact sheets
reelcheck all my_video.mp4 -o qc/

# Report only, printed as JSON
reelcheck report my_video.mp4 --json

# Contact sheets only, at 6 fps, 8 frames per row
reelcheck sheets my_video.mp4 --fps 6 --cols 8 -o qc/

# Several files at once (each gets its own sub-folder)
reelcheck all renders/*.mp4 -o qc/
```

A one-line summary is printed for each file:

```text
FAIL  demo.mp4  10.0s  freeze 1 (2.0s)  black 0 (0s)  empty 1  -21.8 LUFS  peak -17.9 dBTP
  - frozen picture 2.00s at 6.00s (limit 1.5s)
  report: qc/report.md
```

See [docs/example-report.md](docs/example-report.md) for a full report.

### Pass/fail limits

Without limits `reelcheck` only reports. Add limits to make it fail (exit code 1):

```bash
reelcheck report short.mp4 --max-freeze 1.5 --max-black 0.2 --max-empty 1.0 \
  --lufs -14 --lufs-tolerance 1 --max-true-peak -1
```

| Limit | Fails when |
|---|---|
| `--max-freeze 1.5` | the picture is still for more than 1.5 s |
| `--max-black 0.2` | a black gap is longer than 0.2 s |
| `--max-empty 1.0` | an empty picture lasts more than 1 s |
| `--lufs -14 --lufs-tolerance 1` | integrated loudness is outside -14 +/- 1 LUFS |
| `--max-true-peak -1` | true peak is above -1 dBTP |

Exit codes: `0` pass, `1` a limit was broken or a file is missing, `2` ffmpeg is missing or failed.

### Detection settings

| Option | Default | Meaning |
|---|---|---|
| `--freeze-noise` | `0.001` | How different two frames must be to count as "changed" (freezedetect `n`). Raise it for noisy or grainy footage. |
| `--freeze-min` | `0.5` | Shortest frozen stretch to report, in seconds. |
| `--black-min` | `0.1` | Shortest black stretch to report, in seconds. |
| `--black-pixel` | `0.10` | How dark a pixel must be to count as black (0 to 1). |
| `--empty-threshold` | `1.0` | Mean edge level (0 to 255) below which a frame counts as empty. Normal footage is usually above 4. |
| `--empty-min` | `0.5` | Shortest empty stretch to report, in seconds. |

### How the empty-picture scan works

Each frame is scaled to 320 px wide, turned to greyscale and run through ffmpeg's `edgedetect`. The mean brightness of the edge image says how much visible detail the frame has. Black frames, solid colours, smooth gradients and blown-out white all score close to 0. Frames below `--empty-threshold` are grouped into stretches, and stretches longer than `--empty-min` are reported.

This is a heuristic. A deliberately minimal shot (a slow fade, a plain title card) will show up too. That is on purpose: the report shows you where to look, and you decide.

## Output files

```text
qc/
  report.md                    # human-readable report
  report.json                  # same data for scripts
  my_video_sheet_30fps_001.jpg # contact sheets, 60 frames each by default
  my_video_sheet_30fps_002.jpg
  my_video_sheet_1fps_001.jpg
```

Reports only contain the file name, never the full path, so they are safe to share.

## Contributing

Contributions are welcome, from first-timers too. Read [CONTRIBUTING.md](CONTRIBUTING.md), then pick an issue labelled `good first issue`.

## License

[MIT](LICENSE)
