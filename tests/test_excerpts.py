"""Private footage joins the shortlist without modifying a Scout snapshot."""
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scout.storage import digest, ffmpeg, save
from studio import excerpts, importer
from studio.store import Conflict, Store
from tests import test_studio
from tests.test_studio_importer import fixture


class ExcerptTests(unittest.TestCase):
    request = test_studio.EditorTests.request

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.videos = []
        for name in ("silent", "audio"):
            output = Path(tmp.name) / (name + ".mp4")
            audio = ["-f", "lavfi", "-i", "sine=d=1"] if name == "audio" else ["-an"]
            subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=1280x720:r=24:d=1", *audio, "-c:v", "libx264",
                            "-preset", "ultrafast", str(output)], check=True, timeout=20)
            cls.videos.append(base64.b64encode(output.read_bytes()).decode())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "studio"
        self.path = Path(tmp.name) / "library" / "report.json"
        self.report = fixture(self.path.parent)
        self.before = self.path.read_bytes()
        self.store = Store(self.root, self.path, "test")
        self.target = dict(topic_id="docking", need_index=0, shot_key=self.need()["shot_key"])
        self.data = dict(**self.target, title="Synthetic docking", page_url="https://example.org/shot",
                         basis="Test footage", credit="Creator", constraints="Private archive",
                         cost_usd="", confirmed=True, file=self.videos[0])

    def need(self):
        return self.store.shortlist()["report"]["topics"][2]["needs"][0]

    def test_private_http_import_replay_and_both_rights_checks(self):
        self.assertGreater(len(self.data["file"]), 256000)
        self.assertEqual(self.request("/api/excerpt", self.data, auth="wrong")[0], 401)
        self.assertEqual(self.request("/api/create", self.data)[0], 400)
        with patch("scout.network.request", side_effect=AssertionError("network")):
            self.assertEqual(self.request("/api/excerpt", self.data)[0], 201)
            self.store = Store(self.root, self.path, "test")
            self.assertTrue(self.need()["covered"])
            status, ep = self.request("/api/create", {"topic_id": "docking"})
        self.assertEqual(status, 201)
        scene = ep["scenes"][0]
        clip = scene["visual"]
        self.assertEqual(clip["receipt"]["reviewer"], "test")
        self.assertIsNone(clip["source"]["cost_usd"])
        self.assertEqual(scene["usage"]["constraints"], "Private archive")
        self.assertEqual(scene["source_out_ms"], 1000)
        self.assertEqual(ep["pending_rights"], [scene["scene_id"]])
        self.assertIsNone(ep["approval"])
        self.assertEqual(ep["state"], "draft")
        with self.assertRaises(ValueError):
            self.store.change(ep["episode_id"], 1, None, "approve")
        approved = self.store.change(ep["episode_id"], 1, None, "approve_with_rights",
                                     confirmed_scenes=ep["pending_rights"])
        self.assertEqual(approved["approval"]["stage"], "editorial")
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_validate_before_decoding(self):
        with patch.object(excerpts, "prepare_preview", side_effect=AssertionError("decoded")):
            for changes in (dict(confirmed=False), dict(confirmed=1), dict(page_url="http://example.org/"),
                            dict(page_url="https://user@example.org/"), dict(credit=" "),
                            dict(basis=""), dict(cost_usd="NaN"), dict(cost_usd="-10"),
                            dict(title="NSFW material"), dict(expires_at="2020-01-01"),
                            dict(need_index=True), dict(need_index=-1), dict(shot_key="stale"),
                            dict(topic_id="movement"), dict(file="bad!"), dict(file=""),
                            dict(eligible=True), dict(approval_id="forged")):
                with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                    self.store.attach(dict(self.data, **changes))
            with patch.object(excerpts, "MAX_BYTES", 50), self.assertRaises(ValueError):
                self.store.attach(self.data)
        self.assertFalse(self.need()["covered"])

    def test_broken_or_audible_video_cannot_qualify(self):
        for video in ("aW52YWxpZA==", self.videos[1]):
            with self.assertRaises(ValueError):
                self.store.attach(dict(self.data, file=video))
        self.assertFalse(self.need()["covered"])
        self.assertEqual(list((self.root / "assets").iterdir()), [])

    def test_wrong_shot_and_forged_report_do_not_qualify(self):
        self.store.attach(self.data)
        forged = self.store.shortlist()["report"]
        with self.assertRaises(ValueError):
            importer.draft(forged, "docking", self.path.parent, self.root)
        for field in ("title", "work", "label", "kind"):
            changed = deepcopy(self.report)
            topic = changed["topics"][2]
            if field in topic:
                topic[field] = "New"
            else:
                topic["needs"][0][field] = "context"
            save(self.path, changed)
            self.store = Store(self.root, self.path, "test")
            self.assertFalse(self.need()["covered"])
            with self.assertRaises(ValueError):
                self.store.create("docking")

    def test_only_last_required_shot_unlocks_and_updates_picker(self):
        topic = self.report["topics"][2]
        topic["needs"].append(dict(topic["needs"][0], label="Another angle"))
        topic["required"] = 2
        save(self.path, self.report)
        save(self.path.with_name("picker.json"), dict(
            report_sha256=digest(self.path), run_id="r", mode="fixture", as_of="2026-12-28",
            pitches=[dict(topic_id=i) for i in ("docking", "movement", "orbit")],
            skipped=[], leading_topic_id="docking", ready_topic_id="movement"))
        self.store = Store(self.root, self.path, "test")
        self.store.attach(dict(self.data, cost_usd="0.00"))
        view = self.store.shortlist()
        self.assertEqual(view["picker"]["ready_topic_id"], "movement")
        self.assertEqual(view["report"]["topics"][2]["covered"], 1)
        self.assertEqual(self.need()["sources"][-1]["cost_usd"], 0)
        with self.assertRaises(ValueError):
            self.store.create("docking")
        self.store.attach(dict(self.data, need_index=1, shot_key=excerpts.shot_key(topic, 1)))
        self.assertEqual(self.store.shortlist()["picker"]["ready_topic_id"], "docking")
        self.assertEqual(len(self.store.create("docking")["scenes"]), 2)
        self.assertEqual(self.store.picker["ready_topic_id"], "movement")

    def test_detach_keeps_draft_and_stale_detach_cannot_remove_replacement(self):
        attachment = self.store.attach(self.data)
        before = self.store.create("docking")
        payload = dict(self.target, **attachment)
        self.assertEqual(self.request("/api/detach", payload)[0], 200)
        self.assertFalse(self.need()["covered"])
        with self.assertRaises(ValueError):
            self.store.create("docking")
        self.store.attach(dict(self.data, credit="Different"))
        self.assertEqual(self.request("/api/detach", payload)[0], 409)
        self.assertTrue(self.need()["covered"])
        after = self.store.get(before["episode_id"])
        self.assertFalse(after["problems"])
        self.assertEqual(after["scenes"], before["scenes"])

    def test_damage_blocks_use_and_reimport_repairs(self):
        self.store.attach(self.data)
        ep = self.store.create("docking")
        visual = ep["scenes"][0]["visual"]
        for key in ("preview_ref", "private_ref"):
            (self.root / visual[key]).write_bytes(b"corrupt")
            self.assertFalse(self.need()["covered"])
            self.assertTrue(self.store.get(ep["episode_id"])["problems"])
            with self.assertRaises(ValueError):
                self.store.create("docking")
            self.store.attach(self.data)
            self.assertTrue(self.need()["covered"])
        with self.store.transaction() as db:
            row = json.loads(db.execute("SELECT body FROM excerpts").fetchone()[0])
            db.execute("UPDATE excerpts SET body=?", (json.dumps(dict(row, credit="changed")),))
        self.assertFalse(self.need()["covered"])

    def test_two_tabs_cannot_overwrite_each_other(self):
        def attach():
            try:
                self.store.attach(self.data)
                return "saved"
            except Conflict:
                return "stale"

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(list(pool.map(lambda _: attach(), range(2))), ["saved", "stale"])

    def test_choose_only_from_completed_ratings_without_altering_them(self):
        from tests.test_evaluate import build
        record = build()
        path = self.path.with_name("evaluation.json")
        first, second = record["order"][:2]
        record["ratings"][first] = "make"
        save(path, record)
        payload = dict(item_id=first, shot="The pilot waves before landing", evaluation_id=record["evaluation_id"])
        self.assertEqual(self.store.shortlist()["favourites"], [])
        self.assertEqual(self.request("/api/choose", payload)[0], 400)
        record["ratings"].update({i: "skip" for i in record["order"][1:]})
        save(path, record)
        before = path.read_bytes()
        self.assertEqual([i["item_id"] for i in self.store.shortlist()["favourites"]], [first])
        for change in ({"item_id": second}, {"shot": " "}, {"shot": "NSFW footage"},
                       {"evaluation_id": "old"}, {"approved": True}):
            self.assertEqual(self.request("/api/choose", dict(payload, **change))[0], 400)
        self.assertEqual(self.request("/api/choose", payload, auth="bad")[0], 401)
        with patch("scout.network.request", side_effect=AssertionError("network")):
            self.assertEqual(self.request("/api/choose", payload)[0], 201)
        self.assertEqual(self.request("/api/choose", payload)[0], 409)
        self.store = Store(self.root, self.path, "test")
        view = self.store.shortlist()
        self.assertEqual(view["favourites"], [])
        topic = view["report"]["topics"][-1]
        self.assertTrue(topic["chosen"])
        self.assertEqual(topic["status"], "blocked")
        target = dict(topic_id=first, need_index=0, shot_key=topic["needs"][0]["shot_key"])
        self.assertEqual(self.request("/api/unchoose", self.target)[0], 400)
        self.assertEqual(self.request("/api/unchoose", target)[0], 200)
        self.assertEqual(len(self.store.shortlist()["favourites"]), 1)
        self.assertEqual(self.request("/api/choose", payload)[0], 201)
        with self.assertRaises(ValueError):
            self.store.create(first)
        self.store.attach(dict(self.data, topic_id=first, shot_key=topic["needs"][0]["shot_key"]))
        self.assertEqual(self.request("/api/unchoose", target)[0], 409)
        ep = self.store.create(first)
        self.assertEqual(ep["scenes"][0]["label"], payload["shot"])
        self.assertEqual(ep["title"], record["items"][first]["title"])
        self.assertIsNone(ep["approval"])
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.path.read_bytes(), self.before)
