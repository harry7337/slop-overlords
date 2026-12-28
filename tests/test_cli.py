import contextlib
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scout.__main__ import main
from scout.engine import PROVIDERS
from scout.model import Candidate, DiscoveryError
from scout.storage import ffmpeg


class CliTests(unittest.TestCase):
    def test_blank_library_to_offline_replay(self):
        try:
            binary = ffmpeg()
        except DiscoveryError:
            self.skipTest("FFmpeg required for integration test")
        with TemporaryDirectory() as folder:
            output = Path(folder) / "library"
            raw = Path(folder) / "input.mp4"
            subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=160x90:duration=1:rate=24", "-c:v", "libx264",
                            "-an", str(raw)], check=True)
            item = Candidate("commons", "Demo", "https://commons.wikimedia.org/wiki/File:Demo",
                             "https://upload.wikimedia.org/Demo.mp4", "open", "Public domain",
                             silent=True, size_bytes=raw.stat().st_size, duration=1,
                             description="</script><script>bad()</script>")
            response = io.BytesIO(raw.read_bytes())
            response.headers = Mock()
            response.headers.get.return_value = str(item.size_bytes)
            response.headers.get_content_type.return_value = "video/mp4"
            args = ["search", "File:Demo", "--output", folder + "/library"]
            with patch.dict(PROVIDERS, commons=Mock(return_value=[item])) as providers, \
                    patch("scout.network.request", return_value=response) as request, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, main(args + ["--download"]))
                first = json.loads((output / "report.json").read_text())
                self.assertEqual("ready", first["topics"][0]["status"])
                self.assertEqual(first["downloaded_bytes"], item.size_bytes)
                self.assertNotIn(item.description, (output / "report.html").read_text())
                self.assertEqual(main(args + ["--offline"]), 0)
                second = json.loads((output / "report.json").read_text())
                self.assertEqual(first["topics"], second["topics"])
                self.assertEqual(second["downloaded_bytes"], 0)
                # Losing the preview must also remove the topic's ready status.
                preview = first["topics"][0]["needs"][0]["sources"][0]["local_path"]
                (output / preview).unlink()
                self.assertEqual(main(args + ["--offline"]), 0)
                self.assertEqual(json.loads((output / "report.json").read_text())["topics"][0]["status"],
                                 "blocked")
                providers["commons"].assert_called_once()
                request.assert_called_once()

    def test_provider_outage_still_produces_a_report(self):
        with TemporaryDirectory() as folder, \
                patch.dict(PROVIDERS, nasa=Mock(side_effect=DiscoveryError("busy"))), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["search", "ISS", "--provider", "nasa", "--output", folder]), 1)
            self.assertIn("busy", (Path(folder) / "report.html").read_text())
            self.assertEqual(json.loads((Path(folder) / "report.json").read_text())["topics"][0]["status"],
                             "blocked")
