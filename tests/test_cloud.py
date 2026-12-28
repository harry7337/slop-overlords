"""Exercise the cloud adapter against an in-memory object store, without a cloud SDK."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cloud_entry as cloud


PREFIX = "daily/pilot/"
MOVIE = "media/" + "a" * 64 + ".original.webm"


class Bucket:
    def __init__(self, objects):
        self.objects = {name: (7, data) for name, data in objects.items()}
        self.writes = []

    def list_blobs(self, *, prefix):
        return [self.blob(name) for name in self.objects if name.startswith(prefix)]

    def blob(self, name):
        return Blob(self, name)


class Blob:
    def __init__(self, bucket, name):
        self.bucket, self.name = bucket, name
        self.generation, data = bucket.objects.get(name, (0, b""))
        self.size = len(data)

    def download_to_filename(self, path, *, if_generation_match):
        if self.generation != if_generation_match:
            raise RuntimeError("stale download")
        Path(path).write_bytes(self.bucket.objects[self.name][1])

    def upload_from_filename(self, path, *, if_generation_match):
        if self.generation != if_generation_match:
            raise RuntimeError("stale upload")
        self.bucket.objects[self.name] = (self.generation + 1, Path(path).read_bytes())
        self.bucket.writes.append(self.name)


class CloudTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bucket = Bucket({
            PREFIX + "cache/abc.json": b"cached",
            PREFIX + MOVIE: b"video",
            PREFIX + "report.html": b"previous",
            PREFIX + "report.json": b"previous",
            PREFIX + ".env": b"ignore",
            PREFIX + "cache/../report.html": b"ignore",
            PREFIX + "media/unexpected.mp4": b"ignore",
            "outside/cache/abc.json": b"ignore",
        })

    def reports(self):
        for name in ("report.json", "report.html"):
            (self.root / name).write_bytes(b"new")

    def test_destination_requires_dedicated_prefix(self):
        self.assertEqual(cloud.destination("gs://bucket/daily/pilot/"), ("bucket", PREFIX))
        for uri in ("", "https://bucket/path", "gs://bucket/", "gs:///path",
                    "gs://bucket/../pilot", "gs://bucket/pilot?x=1", "gs://bucket/pilot#xyz",
                    "gs://user@bucket/path", "gs://bucket/path//child"):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                cloud.destination(uri)

    def test_restore_excludes_other_paths_and_never_reuses_old_reports(self):
        versions = cloud.restore(self.bucket, PREFIX, self.root)
        files = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(files, {"cache/abc.json", MOVIE})
        self.assertEqual((self.root / MOVIE).read_bytes(), b"video")
        self.assertEqual(versions["report.html"], (7, None))
        (self.root / "report.json").write_bytes(b"partial")
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            cloud.persist(self.bucket, PREFIX, self.root, versions)
        self.assertFalse(self.bucket.writes)

    def test_sync_filters_names_skips_unchanged_and_publishes_html_last(self):
        versions = cloud.restore(self.bucket, PREFIX, self.root)
        self.reports()
        (self.root / "cache/abc.json").write_bytes(b"changed")
        (self.root / "receipts").mkdir()
        (self.root / "receipts/new.json").write_bytes(b"new")
        for name in (".env", "cache/key.txt", "media/demo.mp4", "private.json"):
            (self.root / name).write_bytes(b"unrelated")
        cloud.persist(self.bucket, PREFIX, self.root, versions)
        self.assertEqual(self.bucket.writes, [
            PREFIX + "cache/abc.json", PREFIX + "receipts/new.json",
            PREFIX + "report.json", PREFIX + "report.html",
        ])
        self.assertEqual(self.bucket.objects[PREFIX + "cache/abc.json"], (8, b"changed"))
        self.assertEqual(self.bucket.objects[PREFIX + "receipts/new.json"], (1, b"new"))

    def test_concurrent_change_blocks_stale_write_and_report_publication(self):
        versions = cloud.restore(self.bucket, PREFIX, self.root)
        self.reports()
        (self.root / MOVIE).write_bytes(b"changed")
        self.bucket.objects[PREFIX + MOVIE] = (8, b"newer")
        with self.assertRaisesRegex(RuntimeError, "stale upload"):
            cloud.persist(self.bucket, PREFIX, self.root, versions)
        self.assertFalse(self.bucket.writes)
        self.assertEqual(self.bucket.objects[PREFIX + MOVIE], (8, b"newer"))

    def test_size_limit_applies_before_upload(self):
        self.reports()
        with patch.object(cloud, "MAX_LIBRARY", 5):
            with self.assertRaisesRegex(RuntimeError, "exceeds"):
                cloud.persist(self.bucket, PREFIX, self.root, {})
            with self.assertRaisesRegex(RuntimeError, "exceeds"):
                cloud.restore(self.bucket, PREFIX, self.root)
        self.assertFalse(self.bucket.writes)
