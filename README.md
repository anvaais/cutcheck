# CutCheck

**Offline video delivery quality checks for creators and editors.**
A small, free, open-source Python command-line tool that catches common export
mistakes before you upload another huge video. It never uploads the video or
changes the original file.

## What it checks

- Video dimensions (including 90-degree rotation), reported frame rate, codec,
  duration, audio stream count/channels and file size.
- Optional expectations, including horizontal and vertical 4K/60 presets.
- Optional full decode of the primary video and first audio stream, spotting
  decode errors instead of assuming a playable first frame means a clean file.
- Optional near-black and quiet audio interval detection with timestamps, including subsecond flashes.
- Optional measured integrated loudness (LUFS), true peak (dBTP), and loudness range (LU), with configurable pass/fail limits.
- A 30-second editorial QC preset and configurable scan threads for modest computers.
- Readable terminal report, structured JSON for automation and clear exit codes.

No Python packages, accounts, API keys, network connection or subscription needed at runtime.

## Setup

Install **Python 3.10 or newer** and **FFmpeg** (which includes `ffprobe`).

- Windows: get the Windows packages linked from
  [ffmpeg.org/download.html](https://ffmpeg.org/download.html), extract FFmpeg and
  add its `bin` directory to PATH. Install Python from [python.org](https://www.python.org/downloads/windows/).
  Open a new PowerShell window. Check `py -3 --version`, `ffmpeg -version` and
  `ffprobe -version`. If Python is installed as `python`, use that command instead.
- Linux (Debian/Ubuntu example): install `python3` and `ffmpeg` using your
  distribution's package manager, then verify both tools' version commands.
- macOS: use your preferred package manager or the official downloads linked
  above. Verify `python3 --version`, `ffmpeg -version` and `ffprobe -version`.

Extract the source ZIP or clone the repository and open PowerShell or a terminal in
its folder. Run the file directly (no pip install). For a command installed into
your Python environment, run `python -m pip install .` from the clone and then
`cutcheck --help`. Runtime dependencies are still only FFmpeg and Python.
The installation step may need setuptools from your Python package source.

## Quick start

In **Windows PowerShell**, check a finished horizontal 4K/60 master with audio:

```powershell
py -3 cutcheck.py "D:\Videos\final export.mp4" --profile uhd60 --require-audio
```

For a vertical 4K/60 Short with an expected duration of 28 seconds:

```powershell
py -3 cutcheck.py "D:\Videos\short.mp4" --profile vertical4k60 --expect-duration 28 --require-audio
```

On Linux or macOS, use `python3` and an appropriate filename:

```sh
python3 cutcheck.py "./final export.mp4" --profile uhd60 --require-audio
```

Run a complete scan to flag suspicious black or silent intervals and verify
that both main streams decode. For a long 4K export, this can take a while:

```sh
python3 cutcheck.py "./final export.mp4" --profile uhd60 --require-audio --decode --black --silence --json qc-report.json
```

Use `py -3` in place of `python3` on Windows. A JSON report is saved alongside
the terminal report when a new output filename is supplied. Use a fresh name,
because CutCheck deliberately refuses to overwrite existing files. Use
`--json -` if you need only JSON on standard output.

## Short-form editor workflow

For a 30-second editorial delivery target, catch flashes of about three frames
at 30 fps or six at 60 fps, require an audio track, and measure loudness:

```sh
python3 cutcheck.py "short.mp4" --profile vertical4k60 --short-check --scan-threads 2 --target-lufs -16 --max-true-peak -1 --json short-qc.json
```

The optional `--short-check` preset defaults to a 30-second ceiling and
0.10-second near-black interval threshold, enables loudness analysis, and
fails on detected near-black footage. This is an **editorial preset**, not a
claim about any platform's current allowed Short duration. Override
`--max-duration` or `--black-min` for a different brief. A deliberate blackout
or fade may also be flagged; use normal `--black` mode for advisory scans.

Loudness thresholds are selectable engineering targets, not platform mandates.
The report measures the original audio first stream without modifying it.
`--target-lufs` and `--max-true-peak` enable the loudness scan automatically;
silence or missing values cannot satisfy a numeric expectation. Lower the
scan thread limit if 4K exports stress the CPU or available memory.

**Why check subsecond flashes?** A brief archival fade can be hard to notice in
a contact sheet and shorter than the usual half-second detection window.
The test suite recreates that failure with a synthetic 0.13-second black
segment: default advisory scanning with a 0.5-second threshold misses it,
while the 30-second preset detects it and fails. The preset was also tested
in a real vertical-export editing workflow before release.

## Options

| Option | Purpose |
|---|---|
| `--profile uhd60` | 3840×2160 at 60 fps |
| `--profile vertical4k60` | 2160×3840 at 60 fps |
| `--profile 1080p30` | 1920×1080 at 30 fps |
| `--profile vertical1080p30` | 1080×1920 at 30 fps |
| `--expect-size 1920x1080` | Custom dimensions |
| `--expect-fps 60000/1001` | Custom reported frame rate; exact fractional rates accepted |
| `--fps-tolerance 0.015` | Allowed fps deviation (default; distinguishes 59.94 from 60) |
| `--expect-duration 28` | Expected video duration in seconds |
| `--duration-tolerance 0.25` | Allowed duration difference in seconds (default) |
| `--max-duration 30` | Independent maximum video duration, no tolerance |
| `--short-check` | Default 30s max, audio required, 0.10s black flash detection, loudness measurement and strict black detection |
| `--loudness` | Measure source integrated LUFS, true peak, loudness range |
| `--target-lufs -16` | Expected input integrated loudness, enables loudness scan |
| `--lufs-tolerance 2` | Target integrated loudness tolerance (default 2 LU) |
| `--max-true-peak -1` | Maximum input true peak dBTP; enables loudness scan |
| `--scan-threads 2` | Limit decoder and filter threads (1–32) for scanning |
| `--require-audio` | Fail if there is no audio stream |
| `--expect-audio-channels 2` | Require first audio stream to be stereo |
| `--decode` | Full decode of first video and audio streams |
| `--black` | Scan intervals 98% near-black, threshold 0.10 |
| `--black-min 0.5` | Minimum flagged black duration in seconds (default) |
| `--silence` | Scan quiet audio on the first audio stream |
| `--silence-min 1.5` | Minimum flagged silence duration in seconds (default) |
| `--silence-db -50` | Quiet audio threshold in dBFS (default) |
| `--fail-on-detection` | Mark report failed if black or silence intervals found |
| `--json qc.json` | Save a new JSON report; `-` means JSON only to stdout |

All optional scans perform a full decode as part of detection, so you do not
need to request them separately. Explicit dimensions and fps override a preset.
Any requested expectation that cannot be measured fails rather than passing.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | All requested expectations passed; any black/silence detections are advisory unless strict mode is requested. |
| 1 | At least one requested expectation failed, or a strict detection was triggered. |
| 2 | Invalid input or arguments, missing tool, probe/decode error or output write failure. |

No output JSON is promised on exit code 2. On exit code 1, a JSON report is
still written when requested, provided the output path is valid.

Example report structure (abridged; see [the full synthetic report](examples/synthetic-report.json)):

```json
{
  "schema_version": 1,
  "file": "final.mp4",
  "criteria": [
    {
      "check": "display_size",
      "expected": [3840, 2160],
      "actual": [3840, 2160],
      "pass": true
    }
  ],
  "status": "pass"
}
```

## Verify it locally

The repository includes tests that generate a tiny 3-second diagnostic video
locally using FFmpeg. It contains synthetic color patterns, intentional black
frames, a test tone and silence, plus a subsecond-black-flash fixture. **No downloaded video, music or private
media are needed.**

```sh
python3 -m unittest discover -s tests -v
```

On Windows: `py -3 -m unittest discover -s tests -v`.

GitHub Actions runs the same synthetic tests on hosted Windows, macOS and Linux runners; see the actual workflow results before relying on platform support.

## Technical limitations

- A passing report is not a creative or content review. Check the film
  yourself for awkward cuts, inaccurate claims, captions, loudness, lip
  sync and quality. Black or silence can be intentional (chapter openings,
  transitions or pauses); detections are notes by default.
- Dimensions use stream width and height adjusted for quarter-turn rotation.
  Non-square pixel aspect ratios, other rotations and cropping metadata are
  not validated. Upscaled 4K cannot be distinguished from real native 4K.
- FPS means the average FFprobe rate, falling back to the indicated nominal
  rate; it does not prove constant-frame-rate cadence, frame interpolation
  quality or original source frame rate.
- Duration uses the primary video stream if available, then the container
  duration. It is not a frame-by-frame running time measurement.
- Uses the first playable video (ignoring cover art) and first audio stream.
  Does not fully decode all alternate tracks, subtitles or attachments.
- Black/silence intervals are heuristic detections from FFmpeg; exact window
  boundaries, including end-of-stream, may be approximate. Silence detection
  does not measure dialogue clarity. Optional loudness analysis measures the
  first audio stream, not separate dialogue and music; it does not verify
  intelligibility, timing, or a platform-specific normalization outcome.
- The complete scan is CPU-intensive for large files. It does not render a
  new video. The fast metadata check is normally enough for obvious export
  mismatch.
- JSON reports contain the basename of the file and metadata, not the
  absolute input path, file bytes, full tags, or account information.
  Review filenames before sharing. Some errors from FFmpeg may print local
  paths to your terminal.
- CutCheck does not establish YouTube eligibility, copyright clearance,
  content originality or platform monetization status.

## License and contributing

MIT. See [LICENSE](LICENSE) and [CONTRIBUTING.md](CONTRIBUTING.md). FFmpeg
is an external prerequisite, not bundled with this source project.
