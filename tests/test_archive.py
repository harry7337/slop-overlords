"""Cloud transfer fixtures never contact a provider or read local footage."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import os
import unittest
from unittest.mock import patch, Mock

from scout.storage import save
from studio import archive, b2, library, migrate, series


class LibraryArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home = base / "b2"
        self.lists = base / "library"
        self.settings = base / "library.json"
        self.original = base / "media" / "Moon" / "Moon.2001.mkv"
        self.original.parent.mkdir(parents=True)
        self.original.write_bytes(b"a test movie")
        self.data = self.original.read_bytes()
        self.media = self.lists / "moon.json"
        self.row = dict(title="Moon", code="S00E01", label="Moon (2001)", path=str(self.original),
                        size=len(self.data), subtitle=None, identity=migrate.identity(self.original))
        self.sha = hashlib.sha256(self.data).hexdigest()
        save(self.settings, dict(folders=[str(base / "media")]))
        for obj, name, value in ((archive, "HOME", self.home), (migrate, "HOME", self.home), (library, "LISTS", self.lists)):
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def cloud(self):
        row = dict(self.row, sha256=self.sha, version="v1", bucket="bucket", verified=True)
        migrate.register(row)
        self.original.unlink()
        titles, notes = library.update(self.settings, self.lists)
        self.assertEqual(notes, [])
        self.assertIn("Moon (2001)", library.contents(titles["Moon"]))
        self.assertNotIn("bucket", self.media.read_text())
        return row

    @patch("studio.archive.Bucket")
    def test_one_download_across_spotter_and_crafter_then_release(self, bucket):
        self.cloud()
        bucket.return_value.fetch.side_effect = lambda r, f: f.write(self.data)
        for keep in [True, True, True, False]:
            with series.sources(self.media, {"S00E01"}, handoff=keep) as files:
                video, checksum = files["S00E01"]
                self.assertEqual(video.read_bytes(), self.data)
                self.assertEqual(checksum, self.sha)
            self.assertEqual(video.exists(), keep)
        bucket.return_value.fetch.assert_called_once()

    @patch("studio.archive.Bucket")
    def test_corrupt_download_and_failed_edit_leave_no_file(self, bucket):
        self.cloud()
        for data in [b"wrong", self.data]:
            bucket.return_value.fetch.side_effect = lambda r, f: f.write(data)
            with self.assertRaisesRegex(ValueError, "Invalid temporary" if data != self.data else "render"):
                with series.sources(self.media, {"S00E01"}):
                    raise ValueError("render")
            self.assertEqual(list((self.home / "cache").iterdir()), [])

    def test_missing_episode_never_downloads_or_removes_an_original(self):
        self.cloud()
        self.original.write_bytes(b"different source")
        with self.assertRaisesRegex(ValueError, "differs"):
            with series.sources(self.media, {"S00E01"}):
                self.fail()
        with self.assertRaisesRegex(ValueError, "found 0"):
            with series.sources(self.media, {"S00E02"}):
                self.fail()
        self.assertEqual(self.original.read_bytes(), b"different source")

    def test_expiry_leaves_other_files_alone(self):
        cache = self.home / "cache"
        cache.mkdir(parents=True)
        old = cache / (self.sha + ".mp4")
        old.write_bytes(b"video")
        os.utime(old, (1, 1))
        other = cache / "movie.mp4"
        other.write_bytes(b"keep")
        archive.prune(self.home)
        self.assertFalse(old.exists())
        self.assertTrue(other.is_file())

    @patch("studio.migrate.inspect_video")
    def test_failed_readback_preserves_source_and_resume_uses_version(self, inspect):
        bucket = Mock(id="bucket")
        def upload(row, checkpoint):
            row["version"] = "v1"
            checkpoint(row)
        bucket.upload.side_effect = upload
        bucket.fetch.side_effect = ValueError("bad readback")
        with self.assertRaisesRegex(ValueError, "bad readback"):
            migrate.move(self.row, bucket, lambda _: None)
        self.assertTrue(self.original.is_file())
        self.assertFalse(archive.catalog(self.home))
        bucket.fetch.side_effect = None
        with patch("studio.migrate.subprocess.run", return_value=Mock(returncode=1, stdout=b"", stderr=b"")):
            migrate.move(self.row, bucket, lambda _: None)
            migrate.move(self.row, bucket, lambda _: None)
        self.assertFalse(self.original.exists())
        self.assertEqual(archive.catalog(self.home)[("Moon", "S00E01")]["readback_sha256"], self.sha)
        self.assertEqual(bucket.upload.call_count, 2)

    @patch("studio.migrate.inspect_video")
    def test_replaced_original_cannot_be_removed(self, inspect):
        bucket = Mock(id="bucket")
        bucket.upload.side_effect = lambda r, save: r.update(version="v1")
        bucket.fetch.side_effect = lambda r: self.original.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "changed"):
            migrate.move(self.row, bucket, lambda _: None)
        self.assertEqual(self.original.read_bytes(), b"replacement")

    def test_pending_part_upload_appears_in_both_b2_listings(self):
        client = b2.Bucket.__new__(b2.Bucket)
        client.id = "bucket"
        row = dict(self.row, name="source", bucket="bucket", **migrate.hashes(self.row))
        start = dict(bucketId="bucket", fileName="source", action="start", fileId="one",
                     fileInfo=dict(sha256=self.sha, large_file_sha1=row["sha1"]))
        client.api = Mock(return_value=dict(files=[start]))
        self.assertEqual(client.current(row), start)
        client.api.side_effect = [dict(files=[start]), dict(files=[dict(start, fileId="two")])]
        with self.assertRaises(ValueError):
            client.current(row)

    def test_reject_wrong_version_and_wrong_part(self):
        client = b2.Bucket.__new__(b2.Bucket)
        client.id = "bucket"
        row = dict(self.row, version="one", name="source", bucket="bucket", **migrate.hashes(self.row))
        with self.assertRaises(ValueError):
            client.check(row, dict(bucketId="bucket", fileName="source", action="upload", fileId="other"))
        client.api = Mock(return_value=dict(parts=[dict(partNumber=1, contentSha1="wrong", fileId="one")]))
        with self.assertRaises(ValueError):
            client.parts(row)

    @patch("studio.migrate.Bucket")
    def test_held_original_rechecked_and_released_without_upload(self, bucket):
        plan, status = self.home / "move.json", self.home / "move-status.json"
        save(plan, dict(rows=[self.row]))
        checksum = migrate.digest(plan)
        save(status, dict(plan=checksum, phase="needs attention", completed=0, completed_bytes=0,
                          failures=[dict(item=1, reason="Source open or usage unknown.")]))
        migrate.register(dict(self.row, version="v1", bucket="bucket", sha256=self.sha,
                              readback_sha256=self.sha, verified=True))
        with patch.object(migrate, "PLAN", plan), patch.object(migrate, "STATUS", status), \
                patch("studio.migrate.subprocess.run") as handles:
            handles.return_value = Mock(returncode=0, stdout=b"open", stderr=b"")
            migrate.release_held(checksum)
            self.assertTrue(self.original.exists())
            handles.return_value = Mock(returncode=1, stdout=b"", stderr=b"")
            migrate.release_held(checksum)
            self.assertFalse(self.original.exists())
            self.assertEqual(archive.read(status)["phase"], "complete")
            bucket.return_value.upload.assert_not_called()

    @patch("studio.archive.shutil.disk_usage")
    @patch("studio.archive.Bucket")
    def test_space_reserve_before_download(self, bucket, usage):
        self.cloud()
        usage.return_value.free = archive.RESERVE
        with self.assertRaisesRegex(ValueError, "free space"):
            with series.sources(self.media, {"S00E01"}):
                self.fail()
        bucket.assert_not_called()
