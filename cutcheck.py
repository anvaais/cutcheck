#!/usr/bin/env python3
"""CutCheck: private, local video delivery checks using FFmpeg and ffprobe."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from fractions import Fraction

VERSION = "0.1.0"
PROFILES = {"uhd60": (3840, 2160, 60.0), "vertical4k60": (2160, 3840, 60.0),
            "1080p30": (1920, 1080, 30.0), "vertical1080p30": (1080, 1920, 30.0)}
NUMERIC = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?"


class MediaError(Exception):
    """An input could not be inspected reliably."""


def finite(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def rate(value):
    try:
        result = float(Fraction(str(value)))
        return result if math.isfinite(result) and result > 0 else None
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return None


def positive(value):
    result = finite(value)
    if result is None or result <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return result


def nonnegative(value):
    result = finite(value)
    if result is None or result < 0:
        raise argparse.ArgumentTypeError("must be zero or positive")
    return result


def size_arg(value):
    matched = re.fullmatch(r"(\d+)[xX](\d+)", value)
    if not matched or any(int(x) < 1 for x in matched.groups()):
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, e.g. 3840x2160")
    return tuple(map(int, matched.groups()))


def fps_arg(value):
    result = rate(value)
    if result is None:
        raise argparse.ArgumentTypeError("use a positive number or fraction, e.g. 60000/1001")
    return result


def tool(name):
    executable = shutil.which(name)
    if not executable:
        raise MediaError(f"{name} not found on PATH; install FFmpeg first")
    return executable


def run(args):
    """Do not invoke a shell. Input filenames are absolute local paths."""
    try:
        proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", check=False)
    except OSError as exc:
        raise MediaError(f"could not launch {Path(args[0]).name}: {exc}") from exc
    if proc.returncode:
        last = "\n".join(proc.stderr.strip().splitlines()[-5:])
        raise MediaError(f"{Path(args[0]).name} returned {proc.returncode}: {last}")
    return proc


def probe(path):
    result = run([tool("ffprobe"), "-v", "error", "-show_format", "-show_streams",
                  "-print_format", "json", str(path)])
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError("ffprobe did not return valid JSON") from exc
    if not isinstance(data, dict):
        raise MediaError("ffprobe did not return a metadata object")
    return data


def rotation(stream):
    for side in stream.get("side_data_list", []):
        amount = finite(side.get("rotation"))
        if amount is not None:
            return amount
    return finite(stream.get("tags", {}).get("rotate")) or 0.0


def summarize(data, size_bytes):
    streams = data.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if not videos:
        raise MediaError("no playable video stream found")
    v = videos[0]
    width, height = v.get("width"), v.get("height")
    rot = rotation(v)
    display_width, display_height = (height, width) if abs(rot % 180 - 90) < 0.01 else (width, height)
    fmt = data.get("format", {})
    duration = finite(v.get("duration"))
    duration_source = "video stream"
    if duration is None:
        duration = finite(fmt.get("duration"))
        duration_source = "container fallback" if duration is not None else "unavailable"
    avg_rate = rate(v.get("avg_frame_rate"))
    nominal_rate = rate(v.get("r_frame_rate"))
    audio = [
        {"index": a.get("index"), "codec": a.get("codec_name"),
         "channels": a.get("channels"), "sample_rate_hz": finite(a.get("sample_rate")),
         "duration_seconds": finite(a.get("duration"))}
        for a in audios
    ]
    return {
        "size_bytes": size_bytes, "container": fmt.get("format_name"),
        "container_duration_seconds": finite(fmt.get("duration")),
        "video": {"index": v.get("index"), "codec": v.get("codec_name"),
                  "width": width, "height": height, "rotation_degrees": rot,
                  "display_width": display_width, "display_height": display_height,
                  "pixel_format": v.get("pix_fmt"),
                  "fps": avg_rate if avg_rate is not None else nominal_rate,
                  "fps_source": "avg_frame_rate" if avg_rate is not None else
                  ("r_frame_rate fallback" if nominal_rate is not None else "unavailable"),
                  "avg_frame_rate": v.get("avg_frame_rate"),
                  "r_frame_rate": v.get("r_frame_rate"),
                  "duration_seconds": duration, "duration_source": duration_source},
        "audio": audio, "video_stream_count": len(videos)
    }


def compare(meta, args):
    video = meta["video"]
    checks = []
    def add(label, wanted, actual, ok):
        checks.append({"check": label, "expected": wanted, "actual": actual, "pass": bool(ok)})
    if args.expect_size:
        actual = [video["display_width"], video["display_height"]]
        expected = list(args.expect_size)
        add("display_size", expected, actual, actual == expected)
    if args.expect_fps is not None:
        actual = video["fps"]
        add("reported_fps", args.expect_fps, actual,
            actual is not None and abs(actual - args.expect_fps) <= args.fps_tolerance)
    if args.expect_duration is not None:
        actual = video["duration_seconds"]
        add("video_duration_seconds", args.expect_duration, actual,
            actual is not None and abs(actual - args.expect_duration) <= args.duration_tolerance)
    if args.require_audio:
        add("audio_present", True, bool(meta["audio"]), bool(meta["audio"]))
    if args.expect_audio_channels is not None:
        actual = meta["audio"][0]["channels"] if meta["audio"] else None
        add("first_audio_channels", args.expect_audio_channels, actual,
            actual == args.expect_audio_channels)
    return checks


def parse_black(log):
    pattern = (r"\bblack_start:(" + NUMERIC + r")\s+black_end:(" + NUMERIC +
               r")\s+black_duration:(" + NUMERIC + r")")
    return [dict(zip(("start_seconds", "end_seconds", "duration_seconds"), map(float, match.groups())))
            for match in re.finditer(pattern, log)]


def parse_silence(log):
    pattern = (r"\bsilence_start:\s*(" + NUMERIC + r")|\bsilence_end:\s*(" + NUMERIC +
               r")\s*\|\s*silence_duration:\s*(" + NUMERIC + r")")
    results, start = [], None
    for match in re.finditer(pattern, log):
        if match.group(1) is not None:
            start = float(match.group(1))
        else:
            end, length = float(match.group(2)), float(match.group(3))
            results.append({"start_seconds": start if start is not None else end - length,
                            "end_seconds": end, "duration_seconds": length})
            start = None
    return results


def scan(path, meta, args):
    if not (args.decode or args.black or args.silence):
        return {"status": "not_requested", "decode": None, "black": None, "silence": None}
    # A single full pass over the primary video and first audio. Metadata-only
    # analysis remains fast; scanning may take several minutes on a long 4K file.
    ffmpeg_args = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-nostats",
                   "-loglevel", "info", "-xerror", "-i", str(path),
                   "-map", f"0:{meta['video']['index']}"]
    has_audio = bool(meta["audio"])
    if has_audio:
        ffmpeg_args += ["-map", f"0:{meta['audio'][0]['index']}"]
    else:
        ffmpeg_args += ["-an"]
    if args.black:
        ffmpeg_args += ["-vf", f"blackdetect=d={args.black_min}:pix_th=0.10:pic_th=0.98"]
    if args.silence and has_audio:
        ffmpeg_args += ["-af", f"silencedetect=n={args.silence_db}dB:d={args.silence_min}"]
    ffmpeg_args += ["-f", "null", "-"]
    log = run(ffmpeg_args).stderr
    return {
        "status": "completed",
        "decode": "primary video and first audio decoded" if has_audio else "primary video decoded",
        "black": {"threshold_seconds": args.black_min, "segments": parse_black(log)}
                 if args.black else None,
        "silence": {"threshold_seconds": args.silence_min, "threshold_db": args.silence_db,
                    "segments": parse_silence(log)} if args.silence and has_audio else None,
        "silence_note": "No audio stream to scan" if args.silence and not has_audio else None,
    }


def parser():
    p = argparse.ArgumentParser(description=__doc__, epilog="Exit 0: passed; 1: criteria or strict detections failed; 2: input or tool error.")
    p.add_argument("input", type=Path, help="one existing local video file")
    p.add_argument("--version", action="version", version=VERSION)
    p.add_argument("--profile", choices=PROFILES, help="set resolution and fps; explicit expectations override")
    p.add_argument("--expect-size", type=size_arg, help="expected displayed dimensions after 90-degree rotation")
    p.add_argument("--expect-fps", type=fps_arg, help="expected reported average fps (fraction accepted)")
    p.add_argument("--fps-tolerance", type=nonnegative, default=0.015, help="fps tolerance (default 0.015; 59.94 differs from 60)")
    p.add_argument("--expect-duration", type=nonnegative, help="expected video seconds")
    p.add_argument("--duration-tolerance", type=nonnegative, default=0.25, help="seconds (default 0.25)")
    p.add_argument("--require-audio", action="store_true")
    p.add_argument("--expect-audio-channels", type=int, choices=range(1, 9), metavar="1-8")
    p.add_argument("--decode", action="store_true", help="decode primary video and first audio fully")
    p.add_argument("--black", action="store_true", help="scan near-black intervals")
    p.add_argument("--black-min", type=positive, default=0.5, help="minimum black interval seconds")
    p.add_argument("--silence", action="store_true", help="scan first audio stream for quiet intervals")
    p.add_argument("--silence-min", type=positive, default=1.5, help="minimum silence interval seconds")
    p.add_argument("--silence-db", type=finite, default=-50.0, help="silence threshold dBFS")
    p.add_argument("--fail-on-detection", action="store_true", help="treat detected black/silence intervals as failures")
    p.add_argument("--json", metavar="PATH", help="also write JSON to a new path; use - for JSON-only stdout")
    return p


def build_report(args):
    path = args.input.resolve()
    if not path.is_file():
        raise MediaError("input is not an existing regular file")
    if args.profile:
        w, h, fps = PROFILES[args.profile]
        args.expect_size = args.expect_size or (w, h)
        args.expect_fps = args.expect_fps if args.expect_fps is not None else fps
    meta = summarize(probe(path), path.stat().st_size)
    checks = compare(meta, args)
    scanning = scan(path, meta, args)
    notes = []
    for name in ("black", "silence"):
        item = scanning[name]
        if item is not None and item["segments"]:
            count = len(item["segments"])
            notes.append(f"{count} {name} interval(s): review in context")
    if scanning.get("silence_note"):
        notes.append(scanning["silence_note"])
    if not meta["audio"] and not args.require_audio:
        notes.append("No audio stream (may be intentional)")
    passed = all(item["pass"] for item in checks)
    if args.fail_on_detection:
        passed &= not any(scanning[name] and scanning[name]["segments"] for name in ("black", "silence"))
    return {"schema_version": 1, "cutcheck_version": VERSION, "file": path.name,
            "metadata": meta, "criteria": checks, "scan": scanning,
            "notes": notes, "status": "pass" if passed else "fail"}


def format_human(report):
    m, v = report["metadata"], report["metadata"]["video"]
    lines = [f"CutCheck {VERSION} — {report['file']}",
             f"Video: {v['display_width']}x{v['display_height']} | {v['fps']} fps | {v['codec']} | {v['duration_seconds']} s",
             f"Audio: {len(m['audio'])} stream(s) | Size: {m['size_bytes'] / 1_000_000:.2f} MB"]
    for c in report["criteria"]:
        lines.append(f"  {'PASS' if c['pass'] else 'FAIL'} {c['check']}: expected {c['expected']}, actual {c['actual']}")
    s = report["scan"]
    lines.append(f"Scan: {s['status'].replace('_', ' ')}")
    if s["decode"]:
        lines.append(f"  {s['decode']}")
    for label in ("black", "silence"):
        if s[label] is not None:
            lines.append(f"  {label.title()}: {len(s[label]['segments'])} interval(s)")
            for x in s[label]["segments"][:20]:
                lines.append(f"    {x['start_seconds']:.3f}–{x['end_seconds']:.3f} s ({x['duration_seconds']:.3f} s)")
            if len(s[label]["segments"]) > 20:
                lines.append("    (Use --json for all intervals.)")
    lines += [f"NOTE: {note}" for note in report["notes"]]
    lines.append("RESULT: " + report["status"].upper())
    return "\n".join(lines)


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.silence_db is None or args.silence_db > 0 or args.silence_db < -120:
        p.error("--silence-db must be between -120 and 0")
    if args.fail_on_detection and not (args.black or args.silence):
        p.error("--fail-on-detection requires --black or --silence")
    try:
        report = build_report(args)
        serialized = json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
        if args.json == "-":
            print(serialized, end="")
        else:
            if args.json:
                # Exclusive creation prevents accidentally overwriting a video
                # or a previous report. User selects the output path.
                with Path(args.json).open("x", encoding="utf-8") as out:
                    out.write(serialized)
            print(format_human(report))
            if args.json:
                print("JSON report saved.")
    except (MediaError, OSError) as exc:
        print(f"CutCheck error: {exc}", file=sys.stderr)
        return 2
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
