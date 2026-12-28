"""Render real miniature MP4s with synthetic speech fixtures, entirely offline."""
from array import array
import json
from pathlib import Path
from random import Random
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from scout.model import DiscoveryError
from scout.storage import ffmpeg
from studio import demo, heart, importer, roughcut


def fake_voice(lines, folder, speed=None):
    for i, line in enumerate(lines):
        with wave.open(str(folder / f"{i}.wav"), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            if line != "Silent":
                wav.writeframes(Random(10).randbytes(36000 if line == "First" else 12000))
            wav.writeframes(bytes(14400))  # 300 ms after each passage


class RoughCutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.binary = ffmpeg()
        except DiscoveryError as exc:
            raise unittest.SkipTest(str(exc))
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        path = demo.build(cls.root / "demo")
        cls.report = importer.read_report(path)

    def setUp(self):
        self.output = self.root / "review.mp4"
        self.episode = importer.draft(self.report, "movement", self.root / "demo", self.root)
        a, b = self.episode["scenes"]
        a.update(narration="First", source_in_ms=0, source_out_ms=250)
        b.update(narration="Second", source_in_ms=0, source_out_ms=500)

    def decode(self, *args):
        return subprocess.run([self.binary, "-nostdin", "-loglevel", "error", "-i", str(self.output),
                               *args, "pipe:1"], capture_output=True, check=True, timeout=10).stdout

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    def test_narrated_trims_hold_last_frame_and_keep_scene_order(self, speak):
        roughcut.build(self.root, self.episode, self.output)
        speak.assert_called_once()
        self.assertEqual(speak.call_args.args[0], ["First", "Second"])
        audio = array("h", self.decode("-vn", "-ar", "24000", "-ac", "1", "-f", "s16le"))
        # The first line lasts 750 ms over a 250 ms shot. Allow its final words,
        # then a short pause and the second line followed by the rest of the clip.
        self.assertGreater(max(audio[14000:16000]), 500)
        self.assertLess(max(audio[20000:24000]), 500)
        self.assertGreater(max(audio[27000:30000]), 500)
        self.assertLess(max(audio[34000:38000]), 500)
        pixels = self.decode("-an", "-vf", "scale=64:36", "-pix_fmt", "gray", "-f", "rawvideo")
        size = 64 * 36
        self.assertEqual(len(pixels), size * (26 + 14))

        def brightest_x(frame):
            image = pixels[frame * size:(frame + 1) * size]
            return image.index(max(image)) % 64

        self.assertLess(brightest_x(25), 16)
        self.assertGreater(brightest_x(26), 48)

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    def test_silent_speech_does_not_replace_previous_file(self, speak):
        self.output.write_bytes(b"previous")
        self.episode["scenes"][1]["narration"] = "Silent"
        with self.assertRaisesRegex(ValueError, "silent"):
            roughcut.build(self.root, self.episode, self.output)
        self.assertEqual(self.output.read_bytes(), b"previous")

    @patch("studio.heart.synthesize")
    def test_bad_trim_missing_line_or_corrupt_media_stops_before_speech(self, speak):
        scene = self.episode["scenes"][1]
        with patch.dict(scene, source_out_ms=0), self.assertRaisesRegex(ValueError, "trim"):
            roughcut.build(self.root, self.episode, self.output)
        with patch.dict(scene, narration="  "), self.assertRaisesRegex(ValueError, "narration"):
            roughcut.build(self.root, self.episode, self.output)
        (self.root / scene["visual"]["preview_ref"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            roughcut.build(self.root, self.episode, self.output)
        speak.assert_not_called()

    @patch("studio.heart.synthesize", side_effect=ValueError("Kokoro Heart unavailable"))
    def test_voice_failure_keeps_previous_review(self, speak):
        self.output.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "Kokoro Heart"):
            roughcut.build(self.root, self.episode, self.output)
        self.assertEqual(self.output.read_bytes(), b"previous")


class HeartTests(unittest.TestCase):
    @patch("studio.heart.subprocess.run")
    def test_private_lines_are_passed_on_stdin_only(self, run):
        lines = ["One private line.", "Another one!"]
        heart.synthesize(lines, Path("scratch"))
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), lines)
        self.assertNotIn(lines[0], str(run.call_args.args))
        self.assertEqual(run.call_args.kwargs["cwd"], Path("scratch"))
        self.assertTrue(run.call_args.kwargs["check"])
        run.side_effect = FileNotFoundError
        with self.assertRaisesRegex(ValueError, "Kokoro Heart"):
            heart.synthesize(lines, Path("scratch"))

    def test_long_lines_split_without_losing_text(self):
        line = "The   knock came early. " * 8 + "wait " * 100 + "for it."
        parts = list(heart.passages(line))
        self.assertTrue(parts[0].endswith("early."))
        self.assertTrue(all(0 < len(part) <= 220 for part in parts))
        self.assertEqual(" ".join(parts), " ".join(line.split()))
        self.assertEqual(list(heart.passages("[[rate 500]] Hello!")), ["rate 500 Hello!"])
        for invalid in ("[[  ]]", "a" * 221):
            with self.assertRaises(ValueError):
                list(heart.passages(invalid))

    @patch("studio.heart.subprocess.run")
    def test_voice_error_does_not_expose_worker_details(self, run):
        for error, message in ((subprocess.TimeoutExpired("worker", 120), "timed out"),
                               (subprocess.CalledProcessError(2, "worker"), "three-minute"),
                               (subprocess.CalledProcessError(3, "worker"), "passage")):
            run.side_effect = error
            with self.assertRaisesRegex(ValueError, message):
                heart.synthesize(["Line"], Path("scratch"))
