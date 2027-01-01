"""Tests use only synthetic local media, never downloaded clips."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import cutcheck

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "cutcheck.py"


class UnitTests(unittest.TestCase):
    def test_fps(self):
        self.assertAlmostEqual(cutcheck.rate("60000/1001"), 59.94005994)
        self.assertIsNone(cutcheck.rate("0/0"))
        self.assertIsNone(cutcheck.rate("invalid"))

    def test_metadata_with_rotated_video_and_cover(self):
        result = cutcheck.summarize({"format": {"duration": "3.1"}, "streams": [
            {"codec_type": "video", "index": 0, "disposition": {"attached_pic": 1}},
            {"codec_type": "video", "index": 1, "width": 1920, "height": 1080,
             "side_data_list": [{"rotation": -90}], "avg_frame_rate": "0/0",
             "r_frame_rate": "60/1"},
            {"codec_type": "audio", "index": 2, "channels": 2, "sample_rate": "48000"}
        ]}, 123)
        self.assertEqual(result["video"]["index"], 1)
        self.assertEqual(result["video"]["display_width"], 1080)
        self.assertEqual(result["video"]["display_height"], 1920)
        self.assertEqual(result["video"]["duration_source"], "container fallback")
        self.assertEqual(result["video"]["fps_source"], "r_frame_rate fallback")

    def test_loudness_parser_prefers_input_and_handles_silence(self):
        log = ('{"irrelevant": 12}\n{"input_i":"-15.83","input_tp":"-1.51",'
               '"input_lra":"2.4","input_thresh":"-25.6","output_i":"-16"}')
        self.assertEqual(cutcheck.parse_loudness(log)["integrated_lufs"], -15.83)
        self.assertEqual(cutcheck.parse_loudness(log)["true_peak_dbtp"], -1.51)
        result = cutcheck.parse_loudness('{"input_i":"-inf","input_tp":"-inf",'
                                         '"input_lra":"0","input_thresh":"-70"}')
        self.assertIsNone(result["integrated_lufs"])
        self.assertIn("input_i", result["non_finite"])
        self.assertIsNone(cutcheck.parse_loudness("no summary"))

    def test_parser_detection(self):
        self.assertEqual(cutcheck.parse_black("black_start:1.2 black_end:2.4 black_duration:1.2"),
                         [{"start_seconds": 1.2, "end_seconds": 2.4, "duration_seconds": 1.2}])
        self.assertEqual(cutcheck.parse_silence("silence_start: 0.1\nsilence_end: 2 | silence_duration: 1.9"),
                         [{"start_seconds": 0.1, "end_seconds": 2.0, "duration_seconds": 1.9}])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not installed")
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.tmp.name)
        cls.fixture = cls.directory / "test video ü.mkv"
        # Original diagnostic video: 1 sec test pattern, 1 sec black,
        # 1 sec test pattern. Audio is a constant test tone 1+1 sec
        # separated by one silent second. PCM, no music.
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=1",
            "-f", "lavfi", "-i", "color=c=black:s=160x90:r=30:d=1",
            "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=48000:duration=1",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=1",
            "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=48000:duration=1",
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v];[3:a][4:a][5:a]concat=n=3:v=0:a=1[a]",
            "-map", "[v]", "-map", "[a]", "-c:v", "ffv1", "-c:a", "pcm_s16le",
            str(cls.fixture)], check=True, capture_output=True)
        # Reproduce a brief archive fade that escapes a 0.5 s black scan.
        cls.flash = cls.directory / "subsecond flash.mkv"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                        "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=0.5",
                        "-f", "lavfi", "-i", "color=c=black:s=160x90:r=30:d=0.134",
                        "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=0.5",
                        "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=48000:duration=1.2",
                        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                        "-map", "[v]", "-map", "3:a", "-shortest", "-c:v", "ffv1",
                        "-c:a", "pcm_s16le", str(cls.flash)], check=True, capture_output=True)
        cls.silent = cls.directory / "noaudio.mkv"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(cls.fixture),
                        "-map", "0:v:0", "-c:v", "copy", str(cls.silent)],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def invoke(self, *args, input=None):
        return subprocess.run([sys.executable, "-B", str(CLI), str(input or self.fixture), *args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def test_metadata_and_json(self):
        p = self.invoke("--expect-size", "160x90", "--expect-fps", "30",
                        "--expect-duration", "3", "--require-audio", "--json", "-")
        self.assertEqual(p.returncode, 0, p.stderr)
        result = json.loads(p.stdout)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["scan"]["status"], "not_requested")
        self.assertEqual(result["file"], self.fixture.name)
        self.assertNotIn(str(self.directory), p.stdout)

    def test_profile_mismatch(self):
        p = self.invoke("--profile", "uhd60", "--json", "-")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(len([c for c in json.loads(p.stdout)["criteria"] if not c["pass"]]), 2)

    def test_black_silence_and_full_decode(self):
        p = self.invoke("--decode", "--black", "--silence", "--silence-min", "0.5", "--json", "-")
        self.assertEqual(p.returncode, 0, p.stderr)
        scan = json.loads(p.stdout)["scan"]
        self.assertEqual(scan["status"], "completed")
        self.assertIn("decoded", scan["decode"])
        for name in ["black", "silence"]:
            segments = scan[name]["segments"]
            self.assertEqual(len(segments), 1)
            self.assertAlmostEqual(segments[0]["start_seconds"], 1.0, places=1)
            self.assertAlmostEqual(segments[0]["end_seconds"], 2.0, places=1)

    def test_strict_detections(self):
        p = self.invoke("--black", "--fail-on-detection", "--json", "-")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(json.loads(p.stdout)["status"], "fail")

    def test_missing_audio(self):
        p = self.invoke("--silence", "--require-audio", "--json", "-", input=self.silent)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("No audio", json.loads(p.stdout)["scan"]["silence_note"])

    def test_short_check_detects_a_subsecond_black_flash(self):
        normal = self.invoke("--black", "--fail-on-detection", "--json", "-", input=self.flash)
        self.assertEqual(normal.returncode, 0, normal.stderr)
        strict = self.invoke("--short-check", "--scan-threads", "2", "--json", "-", input=self.flash)
        self.assertEqual(strict.returncode, 1, strict.stderr)
        scan = json.loads(strict.stdout)["scan"]
        self.assertAlmostEqual(scan["black"]["threshold_seconds"], 0.1)
        self.assertEqual(len(scan["black"]["segments"]), 1)
        self.assertGreater(scan["black"]["segments"][0]["duration_seconds"], 0.1)
        self.assertIsNotNone(scan["loudness"]["integrated_lufs"])

    def test_maximum_duration_is_a_ceiling(self):
        self.assertEqual(self.invoke("--max-duration", "2.9").returncode, 1)
        self.assertEqual(self.invoke("--max-duration", "3").returncode, 0)

    def test_loudness_criteria_and_missing_audio(self):
        measured = self.invoke("--loudness", "--silence", "--scan-threads", "2", "--json", "-")
        self.assertEqual(measured.returncode, 0, measured.stderr)
        stats = json.loads(measured.stdout)["scan"]["loudness"]
        self.assertIsNotNone(stats["integrated_lufs"])
        self.assertIsNotNone(stats["true_peak_dbtp"])
        target = str(round(stats["integrated_lufs"], 2))
        self.assertEqual(self.invoke("--target-lufs", target, "--max-true-peak", "0").returncode, 0)
        self.assertEqual(self.invoke("--target-lufs", "-2", "--lufs-tolerance", "0.1").returncode, 1)
        missing = self.invoke("--target-lufs", "-16", "--json", "-", input=self.silent)
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn("No audio", json.loads(missing.stdout)["scan"]["loudness_note"])

    def test_invalid_loudness_and_thread_flags(self):
        self.assertEqual(self.invoke("--target-lufs", "nan").returncode, 2)
        self.assertEqual(self.invoke("--scan-threads", "0").returncode, 2)

    def test_invalid_and_existing_report(self):
        p = self.invoke("--json", "-", input=self.directory / "missing.mkv")
        self.assertEqual(p.returncode, 2)
        corrupt = self.directory / "corrupt.mp4"
        corrupt.write_bytes(b"not a video")
        self.assertEqual(self.invoke("--json", "-", input=corrupt).returncode, 2)
        report = self.directory / "report.json"
        report.write_text("keep me")
        self.assertEqual(self.invoke("--json", str(report)).returncode, 2)
        self.assertEqual(report.read_text(), "keep me")


if __name__ == "__main__":
    unittest.main()
