"""Exercise the handoff with Scout-generated reports and tiny, offline byte fixtures."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scout.engine import Scout
from scout.model import Candidate
from scout.storage import now, save
from studio.importer import draft, read_report, verify


def fixture(library: Path) -> dict:
    scout = Scout(library, offline=True)

    def original(candidate, path):
        return path.write_bytes(candidate.title.encode())

    def preview(raw, target, duration):
        target.write_bytes(b"preview " + raw.read_bytes())
        return ".mp4", duration

    def discover(search):
        titles = {"factory": ["factory A", "factory B"], "garden": ["garden"], "orbit": ["orbit"]}
        clips = []
        for name in titles[search["query"]]:
            slug = name.replace(" ", "-")
            clip = Candidate("commons", name, "https://example.org/" + slug,
                             "https://upload.wikimedia.org/" + slug + ".mp4", rights="open",
                             silent=True, license="Fixture", credit="Test author", duration=10.5)
            scout.library.acquire(clip)
            clips.append(clip)
        return clips, now()

    def shot(name):
        return dict(label=name, kind="scene", searches=[
            dict(provider="commons", query=name, title_contains=name)])

    reference = dict(label="docking", kind="scene", links=[
        dict(type="reference", url="https://example.org/reference", title="Reference", note="View only")])
    with patch.object(scout.library, "_download", original), patch.object(scout, "discover", discover), \
            patch("scout.storage.prepare_preview", preview):
        report = scout.run({"topics": [
            dict(id="movement", title="Movement", work="Films", needs=[shot("factory"), shot("garden")]),
            dict(id="orbit", title="Orbit", work="ISS", needs=[shot("orbit"), dict(reference, required=False)]),
            dict(id="docking", title="Docking", work="Film", needs=[reference]),
        ]})
    save(library / "report.json", report)
    return report


class ImportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.library = Path(folder.name) / "private", Path(folder.name) / "library"
        self.report = fixture(self.library)
        self.path = self.library / "report.json"
        self.first, self.second = self.report["topics"][0]["needs"]
        self.source = self.second["sources"][0]
        key = sha256(self.source["media_url"].encode()).hexdigest()
        self.receipt = self.library / "receipts" / (key + ".json")

    def create(self, name="movement"):
        return draft(self.report, name, self.library, self.root)

    def test_old_report_loads_but_new_drafts_use_active_platforms(self):
        self.assertEqual(self.report["destinations"], ["YouTube Shorts", "TikTok"])
        self.report["destinations"] = ["YouTube Shorts", "Instagram Reels", "TikTok"]
        self.assertEqual(self.create()["destinations"], ["youtube", "tiktok"])
        self.assertIn("Instagram Reels", self.report["destinations"])

    def test_rank_and_snapshot_survive_report_and_library_removal(self):
        before = self.path.read_bytes()
        self.assertEqual(read_report(self.path), self.report)
        episode = self.create()
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(episode["destinations"], ["youtube", "tiktok"])
        a, b = episode["scenes"]
        self.assertNotEqual(a["scene_id"], b["scene_id"])
        self.assertEqual([a["need_index"], b["need_index"]], [0, 1])
        self.assertEqual(len(a["alternatives"]), 2)
        self.assertEqual((b["source_in_ms"], b["source_out_ms"]), (0, 10500))
        self.assertEqual(b["visual"]["receipt"], json.loads(self.receipt.read_text()))
        self.assertEqual(episode["topic"], self.report["topics"][0])
        self.source.clear()
        shutil.rmtree(self.library)
        for scene in episode["scenes"]:
            for visual in scene["alternatives"]:
                verify(self.root, visual)

    def test_optional_references_retained_without_creating_a_scene(self):
        episode = self.create("orbit")
        self.assertEqual(len(episode["scenes"]), 1)
        self.assertIsNone(episode["topic"]["needs"][1]["sources"][0]["cost_usd"])
        self.assertIsNone(episode["scenes"][0]["usage_decision_id"])

    def test_missing_or_blocked_topic_and_forged_coverage(self):
        for name in ("missing", "docking"):
            with self.assertRaises(ValueError):
                self.create(name)
        blocked = self.report["topics"][-1]
        blocked.update(status="ready", covered=1)
        blocked["needs"][0]["covered"] = True
        with self.assertRaises(ValueError):
            self.create("docking")
        for bad in (dict(eligible=1), dict(status="review"), dict(rights="request"), dict(silent=False)):
            with patch.dict(self.source, bad), self.assertRaises(ValueError):
                self.create()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_bad_report_or_destinations(self):
        for field, value in (("topics", [self.report["topics"][0]] * 2),
                             ("topics", None), ("destinations", ["Unknown"])):
            save(self.path, dict(self.report, **{field: value}))
            with self.assertRaises(ValueError):
                read_report(self.path)

    def test_milliseconds_and_invalid_trims(self):
        self.source.update(start=0.0105, end=10.1114)
        scene = self.create()["scenes"][1]
        self.assertEqual((scene["source_in_ms"], scene["source_out_ms"]), (11, 10111))
        for start, end in ((-1, 1), (0, 10.5001), (3, 2), (0, 0.0001), (True, 2), (0, float("nan"))):
            self.source.update(start=start, end=end)
            with self.assertRaises(ValueError):
                self.create()

    def test_checksum_of_every_copy_is_checked(self):
        for field, ref in (("original_path", "private_ref"), ("local_path", "preview_ref")):
            visual = self.create()["scenes"][1]["visual"]
            (self.root / visual[ref]).write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "checksum"):
                verify(self.root, visual)
            file = self.library / self.source[field]
            data = file.read_bytes()
            file.write_bytes(bytes(len(data)))
            with self.assertRaisesRegex(ValueError, "checksum"):
                self.create()
            file.write_bytes(data)

    def test_corrupt_alternative_excluded(self):
        (self.library / self.first["sources"][0]["local_path"]).unlink()
        scene = self.create()["scenes"][0]
        self.assertEqual(scene["visual"]["source"], self.first["sources"][1])
        self.assertEqual(scene["alternatives"], [scene["visual"]])

    def test_receipt_mismatch_and_path_escape(self):
        receipt = json.loads(self.receipt.read_text())
        for field in ("credit", "sha256", "url"):
            save(self.receipt, dict(receipt, **{field: "different"}))
            with self.assertRaises(ValueError):
                self.create()
        for field in ("original_path", "local_path"):
            with patch.dict(self.source, {field: "../outside.mp4"}):
                save(self.receipt, dict(receipt, **{field: "../outside.mp4"}))
                with self.assertRaisesRegex(ValueError, "path"):
                    self.create()

    def test_no_symlink_escape_for_receipt_media_or_private_copies(self):
        visual = self.create()["scenes"][1]["visual"]
        outside = self.root.parent / "outside"
        for path in (self.receipt, self.library / self.source["local_path"], self.root / visual["preview_ref"]):
            path.rename(outside)
            path.symlink_to(outside)
            with self.assertRaises(ValueError):
                if self.root in path.parents:
                    verify(self.root, visual)
                else:
                    self.create()
            outside.replace(path)
