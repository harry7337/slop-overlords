"""Exercise the demo report against Scout's own receipt reader."""
from dataclasses import fields
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scout.model import Candidate, DiscoveryError
from scout.storage import Library, ffmpeg
from studio.demo import build


class StudioDemoTests(unittest.TestCase):
    @patch("scout.network.request", side_effect=AssertionError("Unexpected network call"))
    def test_offline_report_and_media(self, request):
        try:
            ffmpeg()
        except DiscoveryError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            report = json.loads(build(root).read_text(encoding="utf-8"))
            self.assertTrue(report["offline"])
            self.assertEqual(report["downloaded_bytes"], 0)
            ready, blocked = report["topics"]
            self.assertEqual((ready["status"], ready["covered"], ready["required"]), ("ready", 2, 2))
            self.assertEqual(blocked["status"], "blocked")
            self.assertEqual(blocked["needs"][0]["sources"][0]["status"], "reference")
            self.assertEqual([len(n["sources"]) for n in ready["needs"]], [2, 1])
            library = Library(root, 0)
            hashes = set()
            for need in ready["needs"]:
                for source in need["sources"]:
                    self.assertTrue(source["eligible"])
                    self.assertEqual(source["status"], "imported")
                    candidate = Candidate(**{f.name: source[f.name] for f in fields(Candidate)})
                    receipt = library.existing(candidate)
                    self.assertIsNotNone(receipt)
                    self.assertEqual(receipt["sha256"], source["sha256"])
                    hashes.add(receipt["preview_sha256"])
            self.assertEqual(len(hashes), 3)
            request.assert_not_called()

    def test_preserves_existing_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text("existing")
            with self.assertRaises(FileExistsError):
                build(Path(tmp))
            self.assertEqual(path.read_text(), "existing")
