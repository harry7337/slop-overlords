"""Cleanup tests use disposable render folders and local delivery records."""
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from distribution import cleanup, deliver
from scout.storage import digest


class CleanupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / ".studio" / "publisher"
        (self.home / "deliveries").mkdir(parents=True)
        self.cuts = self.home.parent / "crafter-runs" / "20261229T123456Z-12345678" / "cuts"
        self.cache = self.cuts / "cache"
        self.voice = self.file(self.cache / ("a" * 64 + ".pcm"))

    def file(self, path, content=b"disposable cache"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def deliver_cut(self, platform, cuts=None, story="A small surprise", **overrides):
        video = self.file((cuts or self.cuts) / (platform + ".mp4"), platform.encode())
        render = dict(render_id="render-" + platform, render_sha256=digest(video))
        deliver.save(video.with_suffix(".json"), render)
        manifest = dict(destination=platform, story=story + " · " + deliver.NAMES[platform],
                        private_ref=str(video), **render)
        where = deliver.path_for(manifest, self.home)
        record = dict(delivery_id=where.stem, destination=platform, story=manifest["story"],
                      provider_post_id="id", published_at=deliver.now(), state="published", note=None,
                      subject_sha256=deliver.sealed(manifest), manifest=manifest, size_bytes=video.stat().st_size,
                      **render)
        deliver.save(where, dict(record, **overrides))
        return where

    def pair(self):
        return self.deliver_cut("youtube"), self.deliver_cut("tiktok")

    def protected(self):
        self.assertEqual(cleanup.sweep(self.home, apply=True)["files"], 0)
        self.assertTrue(self.voice.exists())

    def test_preview_then_apply_preserves_work_and_repeat_is_empty(self):
        disposable = [self.voice, self.file(self.cache / ("b" * 64 + ".mp4")),
                      self.file(self.cache / ("c" * 64 + ".png"))]
        keep = [self.file(self.cuts / rel) for rel in (
            "script.json", "youtube.srt", "tiktok.srt", "studio.sqlite3", "assets/" + self.voice.name,
            "cache/notes.pcm", "cache/creator.mp4", "cache/" + "d" * 64 + ".json",
            "cache/in-progress/" + self.voice.name)]
        keep.extend(self.pair())
        keep.extend(self.cuts.glob("*.mp4"))
        keep.extend(self.cuts.glob("*.json"))
        before = {path: path.read_bytes() for path in keep}
        size = sum(path.stat().st_size for path in disposable)
        preview = cleanup.sweep(self.home)
        self.assertEqual((preview["files"], preview["bytes"]), (len(disposable), size))
        self.assertTrue(all(path.exists() for path in disposable))
        self.assertFalse((self.home / "cleanup").exists())
        applied = cleanup.sweep(self.home, apply=True)
        self.assertEqual((applied["files"], applied["bytes"]), (len(disposable), size))
        self.assertFalse(any(path.exists() for path in disposable))
        self.assertEqual(cleanup.sweep(self.home, apply=True)["files"], 0)
        receipt, = (self.home / "cleanup").glob("*.json")
        self.assertEqual({row["file"] for row in deliver.read(receipt)["removed"]},
                         {str(path.relative_to(self.cuts)) for path in disposable})
        self.assertEqual({path: path.read_bytes() for path in keep}, before)

    def test_missing_final_skips_pair_without_cleanup_errors(self):
        self.pair()
        (self.cuts / "youtube.mp4").unlink()
        for apply in (False, True):
            result = cleanup.sweep(self.home, apply=apply)
            self.assertEqual((result["files"], result["errors"]), (0, 0))
        self.assertTrue(self.voice.exists())
        self.assertTrue((self.cuts / "tiktok.mp4").exists())
        self.assertFalse((self.home / "cleanup").exists())

    def test_preview_video_must_match_a_retained_export(self):
        vertical = self.cuts / "reviews" / "vertical"
        audio = self.file(vertical / ("c" * 64 + ".pcm"))
        duplicate = self.file(vertical / ("a" * 64 + ".mp4"), b"youtube")
        edit = self.file(vertical / ("b" * 64 + ".mp4"), b"new edit")
        self.pair()
        cleanup.sweep(self.home, apply=True)
        self.assertFalse(duplicate.exists())
        self.assertFalse(audio.exists())
        self.assertEqual(edit.read_bytes(), b"new edit")

    def test_both_destinations_must_be_published(self):
        self.deliver_cut("tiktok")
        self.protected()
        for state in ("held", "draft", "queued", "sending", "failed", "uncertain", "cancelled", "manual_required"):
            with self.subTest(state=state):
                self.deliver_cut("youtube", state=state)
                self.protected()

    def test_next_run_only_refreshes_pending_buffer_post_before_cleanup(self):
        self.deliver_cut("youtube")
        self.deliver_cut("tiktok", state="sending", published_at=None,
                         attempts=[dict(started_at=deliver.now())])
        with patch.object(deliver.youtube, "look") as google, patch.object(deliver.tiktok, "look") as buffer:
            buffer.side_effect = [OSError("offline"), dict(state="published", published_at=deliver.now())]
            cleanup.automatic(self.home, refresh=True)
            self.assertTrue(self.voice.exists())
            cleanup.automatic(self.home, refresh=True)
            self.assertFalse(self.voice.exists())
            cleanup.automatic(self.home, refresh=True)
            self.assertEqual(buffer.call_count, 2)
            google.assert_not_called()

    def test_mismatched_story_or_different_run_does_not_release_files(self):
        self.deliver_cut("youtube")
        self.deliver_cut("tiktok", story="Another title")
        self.protected()
        other = self.cuts.parents[1] / "20261229T123456Z-87654321" / "cuts"
        self.deliver_cut("tiktok", cuts=other)
        self.protected()

    def test_modified_manifest_or_changed_export_holds_the_pair(self):
        _, where = self.pair()
        data = deliver.read(where)
        data["manifest"]["post"] = {"caption": "changed"}
        deliver.save(where, data)
        self.protected()
        self.deliver_cut("tiktok")
        (self.cuts / "youtube.mp4").write_bytes(b"changed")
        self.protected()

    def test_publication_needs_provider_evidence_and_the_original_render_record(self):
        self.deliver_cut("youtube")
        for changes in (dict(provider_post_id=None), dict(published_at=None), dict(note="Check this upload")):
            with self.subTest(changes=changes):
                self.deliver_cut("tiktok", **changes)
                self.protected()
        self.deliver_cut("tiktok")
        sidecar = self.cuts / "tiktok.json"
        deliver.save(sidecar, dict(deliver.read(sidecar), render_id="later"))
        self.protected()
        sidecar.unlink()
        self.protected()

    def test_shared_or_replaced_files_are_protected(self):
        other = self.root / "original.pcm"
        os.link(self.voice, other)
        self.pair()
        self.protected()
        self.assertEqual(other.read_bytes(), self.voice.read_bytes())
        self.voice.unlink()
        self.voice.write_bytes(b"cached")
        before = self.voice.stat()
        self.file(self.root / "new.pcm", b"new work").replace(self.voice)
        with self.assertRaises(ValueError):
            cleanup.remove(self.voice, before)
        self.assertEqual(self.voice.read_bytes(), b"new work")

    def test_no_cleanup_via_directory_or_file_symlink(self):
        elsewhere = self.root / "other"
        target = self.file(elsewhere / self.voice.name)
        link = self.cache / ("b" * 64 + ".pcm")
        link.symlink_to(target)
        (self.cuts / "reviews").mkdir()
        (self.cuts / "reviews" / "vertical").symlink_to(elsewhere, target_is_directory=True)
        self.pair()
        cleanup.sweep(self.home, apply=True)
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_bytes(), b"disposable cache")

    def test_valid_receipts_outside_the_managed_tree_are_ignored(self):
        other = self.root / "unrelated"
        cache = self.file(other / "cache" / self.voice.name)
        for platform in deliver.ROUTES:
            self.deliver_cut(platform, cuts=other)
        with redirect_stderr(io.StringIO()):
            self.protected()
        self.assertTrue(cache.exists())

    def test_cache_newer_than_the_exports_belongs_to_later_work(self):
        self.pair()
        later = (self.cuts / "tiktok.mp4").stat().st_mtime + 60
        os.utime(self.voice, (later, later))
        self.protected()
