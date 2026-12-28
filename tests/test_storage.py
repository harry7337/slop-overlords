"""Offline acquisition tests. Generate the tiny video fixture locally."""
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from dataclasses import replace
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from scout import network
from scout.model import Candidate, DiscoveryError
from scout.storage import Library, ffmpeg


SOURCE = Candidate(
    provider="commons", title="Silent test fixture",
    page_url="https://commons.wikimedia.org/wiki/File:Fixture.mp4",
    media_url="https://upload.wikimedia.org/fixture.mp4",
    silent=True, rights="open", credit="Fixture author", license="Public domain",
)


def response(data, length=None, mime="video/mp4"):
    obj = io.BytesIO(data)
    obj.headers = Message()
    obj.headers["Content-Type"] = mime
    if length is not None:
        obj.headers["Content-Length"] = str(length)
    return obj


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.library = Library(self.root, 65536)

    def assert_rejected(self, candidate, stream, message):
        with patch.object(network, "request", return_value=stream):
            with self.assertRaisesRegex(DiscoveryError, message):
                self.library.acquire(candidate)
        self.assertEqual(list(self.library.files.iterdir()), [])
        self.assertFalse(self.library.receipt(candidate).exists())

    @patch.object(network, "request")
    def test_rejects_before_request(self, request):
        for fields in ({"rights": "review"}, {"rights": "reference"}, {"rights": "request"},
                       {"silent": False}, {"silent": None}, {"duration": 601},
                       {"size_bytes": self.library.remaining + 1}):
            with self.subTest(**fields), self.assertRaises(DiscoveryError):
                self.library.acquire(replace(SOURCE, **fields))
        request.assert_not_called()

    @patch("urllib.request.build_opener")
    def test_untrusted_source_and_redirect_do_not_reach_network(self, opener):
        for url in ("http://upload.wikimedia.org/movie", "https://commons.wikimedia.org/file",
                    "https://images-assets.nasa.gov/movie", "https://upload.wikimedia.org:444/movie",
                    "https://upload.wikimedia.org.example.invalid/movie"):
            with self.subTest(url=url), self.assertRaises(DiscoveryError):
                self.library.acquire(replace(SOURCE, media_url=url))
        redirects = network.CheckedRedirect(network.MEDIA_HOSTS["commons"])
        with self.assertRaises(DiscoveryError):
            redirects.redirect_request(None, None, 301, "", {}, "https://example.org/movie")
        opener.assert_not_called()

    def test_length_header_checks_and_incomplete_transfers(self):
        self.assert_rejected(SOURCE, response(b"foo", "NaN"), "Invalid media length")
        self.assert_rejected(SOURCE, response(b"foo", 90000), "allowance")
        self.assert_rejected(replace(SOURCE, size_bytes=4), response(b"foo", 3), "size changed")
        self.assertEqual(self.library.downloaded, 0)
        self.assert_rejected(SOURCE, response(b"foo", 4), "incomplete")
        self.assert_rejected(replace(SOURCE, size_bytes=4), response(b"foo"), "incomplete")
        self.assert_rejected(SOURCE, response(b""), "empty")

    def test_no_length_header_cannot_bypass_byte_budget(self):
        self.library = Library(self.root, 9)
        self.assert_rejected(SOURCE, response(b"x" * 100), "allowance")
        self.assertLessEqual(self.library.downloaded, 10)
        self.assertLessEqual(self.library.remaining, 0)

    def test_text_and_disguised_non_video_do_not_reach_decoder(self):
        with patch("scout.storage.ffmpeg") as decoder:
            self.assert_rejected(SOURCE, response(b"<html>", mime="text/html"), "text page")
            self.assert_rejected(SOURCE, response(b"<html>"), "container")
            decoder.assert_not_called()

    def make_video(self, audio=False):
        try:
            binary = ffmpeg()
        except DiscoveryError as exc:
            self.skipTest(str(exc))
        source = self.root / "fixture.mp4"
        args = [binary, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                "color=c=blue:s=64x64:r=10:d=1"]
        if audio:
            args += ["-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono:d=1", "-c:a", "aac"]
        subprocess.run(args + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)],
                       check=True, timeout=20)
        return source.read_bytes()

    def test_ffmpeg_detects_undeclared_audio_track(self):
        self.assert_rejected(SOURCE, response(self.make_video(audio=True)), "Audio track")

    def test_ffmpeg_detects_duration_disagreement_and_damaged_video(self):
        data = self.make_video()
        self.assert_rejected(replace(SOURCE, duration=22), response(data), "duration")
        self.assert_rejected(SOURCE, response(data[:32]), "decode")

    def test_verified_cache_reuse_fresh_rights_and_tampering(self):
        data = self.make_video()
        item = replace(SOURCE, size_bytes=len(data), duration=1)
        with patch.object(network, "request", return_value=response(data, len(data))) as request:
            receipt = self.library.acquire(item)
            self.assertEqual(receipt["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(receipt["credit"], item.credit)
            self.assertAlmostEqual(receipt["duration"], 1, delta=0.15)
            self.assertEqual(self.library.downloaded, len(data))
            cached = Library(self.root, 0)
            self.assertEqual(cached.existing(item), receipt)
            self.assertEqual(cached.downloaded, 0)
            for change in ({"size_bytes": 7}, {"rights": "review"}, {"silent": False}):
                with self.subTest(**change):
                    self.assertIsNone(cached.existing(replace(item, **change)))
            request.assert_called_once()
        for attr in ("original_path", "local_path"):
            file = self.root / receipt[attr]
            old = file.read_bytes()
            file.write_bytes(old[:-1] + bytes([old[-1] ^ 1]))
            self.assertIsNone(cached.existing(item))
            file.write_bytes(old)
        path = cached.receipt(item)
        path.write_text(json.dumps(dict(receipt, original_path="../elsewhere")))
        self.assertIsNone(cached.existing(item))
        path.write_text("{")
        self.assertIsNone(cached.existing(item))
