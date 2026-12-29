"""Private local shot lists, dual exports, and post-import review boundaries."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from scout.storage import digest, ffmpeg
from studio import editor, excerpts, importer, series, vertical
from studio.store import Store
from tests.test_studio_vertical import fake_voice, ring


class SeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.media = self.root / "Season one"
        self.media.mkdir()
        self.output = self.root / "private"
        self.file = self.media / "Episode - S01E01.mkv"
        self.rows = [dict(episode="S01E01", start=0.25, pan=0.3, line="First.", mark=ring()),
                     dict(episode="S01E01", start=1.5, pan=None, line="Bonus.", extra=True, position="top")]
        self.spec = dict(work="Test show", title="Tiny cuts", tone="genz", scenes=self.rows)

    def test_reject_paths_unsafe_values_and_empty_variants(self):
        for change in (dict(episode="../file"), dict(start=-1), dict(start=float("nan")),
                       dict(start=True), dict(pan=1.25), dict(line=" "), dict(extra=True)):
            with patch.dict(self.rows[0], change), self.assertRaises(ValueError):
                series.validate(self.spec)
        with self.assertRaises(ValueError):
            series.settings(dict(self.rows[0], mark=dict(ring(), end_ms=1001)), 24)

    def test_unique_episode_in_show_folder_only(self):
        outside = self.root / "Show S01E01.mkv"
        outside.write_bytes(b"not the requested file")
        self.file.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "found 0"):
            series.locate(self.media, ["S01E01"])
        (self.media/"S01E01.mp4").write_bytes(b"first")
        (self.media/"another.s01e01.mkv").write_bytes(b"second")
        with self.assertRaisesRegex(ValueError, "found 2"):
            series.locate(self.media, ["S01E01"])

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    def test_length_checks_and_no_overwrite(self, speak):
        with self.assertRaisesRegex(ValueError, "youtube"):
            series.build(self.spec, self.media, self.output)
        self.assertFalse(self.output.exists())
        with patch.object(series, "TARGETS", {"youtube": (800, 1500), "tiktok": (65000, 90000)}):
            with self.assertRaisesRegex(ValueError, "tiktok"):
                series.build(self.spec, self.media, self.output)
        self.output.mkdir()
        with self.assertRaisesRegex(ValueError, "fresh directory"):
            series.build(self.spec, self.media, self.output)
        self.assertEqual(speak.call_count, 2)

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (800, 1500), "tiktok": (1750, 2500)})
    def test_real_video_only_extraction_two_editable_cuts_no_approval(self, speak):
        try:
            binary = ffmpeg()
        except DiscoveryError as exc:
            self.skipTest(str(exc))
        subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:r=24:d=3",
                        "-f", "lavfi", "-i", "sine=frequency=500:d=3", "-c:v", "libx264", "-c:a", "aac",
                        str(self.file)], check=True, timeout=20)
        original = digest(self.file)
        times = series.build(self.spec, self.media, self.output)
        self.assertEqual(times, {"youtube": 1000, "tiktok": 2000})
        self.assertEqual(digest(self.file), original)
        self.file.unlink()
        store = Store(self.output, self.output/"report.json", "test")
        self.assertEqual(len(store.shortlist()["episodes"]), 2)
        for summary in store.shortlist()["episodes"]:
            episode = store.get(summary["episode_id"])
            platform, = episode["destinations"]
            timeline = store.portrait(episode["episode_id"], 1, "timeline")
            self.assertEqual(timeline["srt"], (self.output/f"{platform}.srt").read_text())
            self.assertEqual("Bonus." in timeline["srt"], platform == "tiktok")
            self.assertEqual(digest(store.portrait(episode["episode_id"], 1, "video")),
                             digest(self.output/f"{platform}.mp4"))
            self.assertIsNone(episode["approval"])
            self.assertEqual(len(episode["pending_rights"]), len(episode["scenes"]))
            self.assertFalse(episode["problems"])
            with self.assertRaises(ValueError):
                store.change(episode["episode_id"], 1, None, "approve")
            first = episode["scenes"][0]
            receipt = first["visual"]["receipt"]
            self.assertFalse(receipt["confirmed"])
            self.assertEqual(receipt["episode_sha256"], original)
            self.assertEqual(receipt["in_ms"], 250)
            self.assertFalse(receipt["destinations"])
            with self.assertRaises(ValueError):
                excerpts.visual(dict(receipt, confirmed=True))
            edited = store.change(episode["episode_id"], 1, None, "compose", first["scene_id"],
                                  dict(vertical.DEFAULT, position="top"))
            self.assertEqual(edited["revision"], 2)
            self.assertNotEqual(editor.subject(episode), editor.subject(edited))
        speak.assert_called_once()
        (self.output/first["visual"]["private_ref"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            importer.verify(self.output, first["visual"])
