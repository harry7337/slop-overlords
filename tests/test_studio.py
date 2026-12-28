"""Offline editor, optimistic concurrency and HTTP boundary tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio import editor, heart, importer
from studio.__main__ import Handler
from studio.store import Conflict, Store
from tests.test_studio_importer import fixture


def fields(scene, **changes):
    visual = scene["visual"]
    return {
        "asset_id": visual["asset_id"], "source_in_ms": 120, "source_out_ms": 1200,
        "narration": "A test line.", "kind": "observation", "url": visual["source"]["page_url"],
        "note": "Fixture evidence.", "verified": True, "cleared": True,
        "basis": "Synthetic data", "purpose": "Test", "evidence": "Synthetic receipt",
        "credits": "Test author", "constraints": "Local only", **changes,
    }


class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Path(tmp.name) / "library"
        self.root = Path(tmp.name) / "private"
        self.path = self.library / "report.json"
        fixture(self.library)
        self.store = Store(self.root, self.path, "test-reviewer")

    def edit(self, ep, action="save", index=0, **changes):
        scene = ep["scenes"][index]
        return self.store.change(ep["episode_id"], ep["revision"],
                                 ep["approval"] and ep["approval"]["approval_id"], action,
                                 scene["scene_id"], fields(scene, **changes) if action == "save" else None)

    def approve(self, ep):
        return self.store.change(ep["episode_id"], ep["revision"], None, "approve")

    def confirm(self, ep):
        return self.store.change(ep["episode_id"], ep["revision"], None, "approve_with_rights",
                                 confirmed_scenes=ep["pending_rights"])

    def test_automatic_theory_is_ready_to_watch_but_has_no_rights_decision(self):
        first = self.store.create("movement")
        self.assertFalse(first["problems"])
        self.assertEqual(len(first["pending_rights"]), 2)
        for scene in first["scenes"]:
            self.assertTrue(scene["narration"])
            self.assertEqual(scene["claims"][0]["kind"], "theory")
            self.assertFalse(scene["claims"][0]["sources"])
            self.assertTrue(all(scene["usage"][key] for key in editor.USAGE_FIELDS))
            self.assertIsNone(scene["usage_decision_id"])
        with self.assertRaises(ValueError):
            self.approve(first)
        with self.assertRaises(ValueError):
            self.confirm(dict(first, pending_rights=first["pending_rights"][:1]))
        approved = self.confirm(first)
        self.assertEqual(approved["state"], "editorial_approved")
        self.assertFalse(approved["pending_rights"])
        self.assertEqual(approved["approval"]["revision"], 2)
        for scene in approved["scenes"]:
            self.assertEqual(scene["usage"]["reviewer_id"], "test-reviewer")
            self.assertEqual(scene["usage"]["sha256"], scene["visual"]["sha256"])
        with self.assertRaises(Conflict):
            self.confirm(first)

    def test_creative_edits_and_optional_inspiration(self):
        ep = self.store.create("orbit")
        for kind in ("theory", "interpretation"):
            ep = self.edit(ep, kind=kind, url="", note="", verified=False)
            self.assertFalse(ep["problems"])
            self.assertFalse(ep["scenes"][0]["claims"][0]["sources"])
        ep = self.edit(ep, kind="theory", verified=False, url="https://example.org/forum", note="")
        self.assertFalse(ep["problems"])
        self.assertEqual(ep["scenes"][0]["claims"][0]["sources"][0]["url"], "https://example.org/forum")
        self.assertEqual(self.approve(ep)["state"], "editorial_approved")

    def test_combined_approval_rolls_back_when_checks_fail(self):
        first = self.store.create("orbit")
        ep = self.edit(first, kind="fact", verified=False, url="", note="", cleared=False)
        self.assertTrue(ep["problems"])
        with self.assertRaises(ValueError):
            self.confirm(ep)
        self.assertEqual(ep, self.store.get(ep["episode_id"]))
        ep = self.edit(ep, kind="theory", cleared=False, verified=False)
        (self.root / ep["scenes"][0]["visual"]["private_ref"]).unlink()
        with self.assertRaises(ValueError):
            self.confirm(ep)
        self.assertEqual(self.store.get(ep["episode_id"])["revision"], ep["revision"])

    def test_legacy_prefill_is_an_append_and_never_overwrites_edits(self):
        episode = importer.draft(self.store.report, "orbit", self.library, self.root)
        episode.update(episode_id=editor.uid(), revision=1, state="draft")
        episode["scenes"][0].update(usage=None, proposal=None)
        with self.store.transaction() as db:
            self.store.append(db, episode)
        ep = self.store.change(episode["episode_id"], 1, None, "prefill")
        self.assertEqual(ep["revision"], 2)
        self.assertTrue(ep["scenes"][0]["narration"])
        edited = self.edit(ep, narration="My custom line.")
        with self.assertRaises(ValueError):
            self.store.change(ep["episode_id"], edited["revision"], None, "prefill")
        self.assertEqual(self.store.get(ep["episode_id"]), edited)

    @patch("studio.roughcut.build")
    def test_preview_reuses_unchanged_tracks_and_rechecks_access(self, build):
        build.side_effect = lambda root, episode, output: output.write_bytes(b"narrated")
        ep = self.store.create("orbit")
        body = dict(episode_id=ep["episode_id"], revision=ep["revision"])
        self.assertEqual(self.request("/api/narrated", body, auth="bad")[0], 401)
        build.assert_not_called()
        self.assertEqual(self.request("/api/narrated", body), (200, b"narrated"))
        approved = self.confirm(ep)
        self.assertEqual(self.request("/api/narrated", body)[0], 409)
        self.store.narrated(ep["episode_id"], approved["revision"])
        self.assertEqual(build.call_count, 1)
        changed = self.edit(approved, narration="A different story")
        self.store.narrated(ep["episode_id"], changed["revision"])
        self.assertEqual(build.call_count, 2)
        (self.root / ep["scenes"][0]["visual"]["preview_ref"]).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.store.narrated(ep["episode_id"], changed["revision"])

    @patch("studio.roughcut.build")
    def test_heart_replaces_legacy_preview_and_cache_depends_on_delivery(self, build):
        build.side_effect = lambda root, episode, output: output.write_bytes(b"Heart")
        ep = self.store.create("orbit")
        self.assertEqual(ep["draft_voice"], "Kokoro Heart")
        args = ep["episode_id"], ep["revision"]
        with patch("studio.heart.cache_key", return_value="samantha-v1"):
            legacy = self.store.narrated(*args)
            legacy.write_bytes(b"legacy")
        self.assertEqual((heart.VOICE, heart.SPEED), ("af_heart", 0.88))
        current = self.store.narrated(*args)
        self.assertEqual(current.read_bytes(), b"Heart")
        self.assertEqual(legacy.read_bytes(), b"legacy")
        with patch.dict("studio.story.TONES", playful=dict(name="Playful", speed=1.2)):
            self.assertNotEqual(self.store.narrated(*args), current)
        self.assertEqual(build.call_count, 3)

    def test_reopen_after_scout_replacement_and_media_removal(self):
        first = self.store.create("movement")
        saved = self.edit(first, narration="My own line.")
        shutil.rmtree(self.library / "media")
        self.path.write_text(json.dumps(dict(self.store.report, topics=[])))
        reopened = Store(self.root, self.path, "test-reviewer")
        self.assertEqual(reopened.shortlist()["episodes"][0]["revision"], 2)
        got = reopened.get(first["episode_id"])
        self.assertEqual(got, saved)
        self.assertEqual(got["scenes"][0]["narration"], "My own line.")
        self.assertEqual(got["scenes"][0]["scene_id"], first["scenes"][0]["scene_id"])
        self.assertEqual(got["scenes"][1], first["scenes"][1])
        self.assertEqual(got["topic"], first["topic"])

    def test_only_alternatives_for_this_shot_can_be_used(self):
        first = self.store.create("movement")
        a, b = first["scenes"]
        for invalid in ("unverified", "../preview.mp4", b["visual"]["asset_id"]):
            with self.assertRaises(ValueError):
                self.edit(first, asset_id=invalid)
        replacement = a["alternatives"][1]
        changed = self.edit(first, asset_id=replacement["asset_id"], verified=False, cleared=False)
        self.assertEqual(changed["scenes"][0]["visual"], replacement)
        self.assertEqual(changed["scenes"][1], b)
        with self.assertRaises(ValueError):
            self.approve(changed)

    def test_reject_incomplete_evidence_bad_types_and_invalid_trims(self):
        first = self.store.create("orbit")
        for changes in (dict(verified=1), dict(url="http://example.org"), dict(url="https://a@b"),
                        dict(url="https://site:bad"), dict(note="  "), dict(purpose=""), dict(basis=" "),
                        dict(source_in_ms=1200), dict(source_out_ms=10501), dict(source_in_ms=True),
                        dict(source_in_ms=-1), dict(source_out_ms=9.5), dict(kind="rumour"),
                        dict(usage_decision_id="forged"), dict(visual={}), dict(narration="")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.edit(first, **changes)
        self.assertEqual(self.store.get(first["episode_id"]), first)
        pending = self.edit(first, verified=False, note="")
        with self.assertRaises(ValueError):
            self.approve(pending)
        pending = self.edit(pending, cleared=False)
        with self.assertRaises(ValueError):
            self.approve(pending)

    def test_proposal_survives_reload_accept_invalidates_confirmations(self):
        original = self.edit(self.store.create("movement"))
        proposed = self.edit(original, "propose")
        self.assertEqual(self.store.get(proposed["episode_id"]), proposed)
        self.assertEqual(proposed["scenes"][0]["narration"], "A test line.")
        self.assertEqual(proposed["scenes"][1], original["scenes"][1])
        discarded = self.edit(proposed, "discard")
        self.assertEqual(discarded["scenes"], original["scenes"])
        again = self.edit(discarded, "propose")
        self.assertEqual(again["scenes"], proposed["scenes"])
        accepted = self.edit(again, "accept")
        scene = accepted["scenes"][0]
        self.assertEqual(scene["narration"], proposed["scenes"][0]["proposal"])
        self.assertEqual(scene["claims"][0]["review_status"], "creative")
        self.assertEqual(scene["claims"][0]["sources"], [])
        self.assertIsNone(scene["usage_decision_id"])
        self.assertEqual(scene["usage"]["constraints"], "Local only")
        self.assertEqual(accepted["scenes"][1], original["scenes"][1])

    def test_concurrent_edits_only_one_writer_wins(self):
        first = self.store.create("movement")
        def save(index):
            try:
                return self.edit(first, index=index)["revision"]
            except Conflict:
                return "stale"
        with ThreadPoolExecutor(2) as workers:
            self.assertCountEqual(list(workers.map(save, [0, 1])), [2, "stale"])
        with self.assertRaises(Conflict):
            self.approve(first)

    def test_approval_is_bound_to_exact_revision_and_separate_from_draft(self):
        ep = self.edit(self.store.create("movement"))
        with self.assertRaises(ValueError):
            self.approve(ep)
        ready = self.edit(ep, index=1)
        self.assertFalse(ready["problems"])
        missing = deepcopy(ready)
        missing["scenes"].pop()
        self.assertIn("episode", editor.problems(missing, self.root))
        approved = self.approve(ready)
        record = approved["approval"]
        self.assertEqual(record["stage"], "editorial")
        self.assertEqual(record["revision"], ready["revision"])
        self.assertEqual(record["reviewer_id"], "test-reviewer")
        self.assertEqual(record["subject_sha256"], editor.subject(ready))
        self.assertEqual(Store(self.root, self.path, "other").get(ep["episode_id"]), approved)
        with self.assertRaises(Conflict):
            self.edit(ready)
        with self.assertRaises(Conflict):
            self.approve(ready)
        changed = self.edit(approved, source_in_ms=121)
        self.assertIsNone(changed["approval"])
        self.assertEqual(changed["state"], "draft")
        self.assertNotEqual(editor.subject(changed), record["subject_sha256"])
        with self.store.transaction(False) as db:
            rows = db.execute("SELECT body FROM approvals").fetchall()
            self.assertEqual([json.loads(r[0]) for r in rows], [record])
            for (body,) in db.execute("SELECT body FROM revisions"):
                self.assertNotIn("approval", json.loads(body))

    def test_recheck_private_media_before_approval_and_playback(self):
        ready = self.edit(self.store.create("orbit"))
        visual = ready["scenes"][0]["visual"]
        for key in ("preview_ref", "private_ref"):
            path = self.root / visual[key]
            original = path.read_bytes()
            path.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                self.approve(ready)
            with self.assertRaises(ValueError):
                self.store.preview(ready["episode_id"], visual["asset_id"])
            path.write_bytes(original)
        self.approve(ready)
        path.unlink()
        reopened = self.store.get(ready["episode_id"])
        self.assertTrue(reopened["problems"])
        self.assertEqual(reopened["state"], "draft")

    def test_activity_and_local_usage(self):
        ep = self.store.create("movement")
        sid = self.store.review(ep["episode_id"])["session_id"]
        self.store.review(ep["episode_id"], sid, 1234)
        self.edit(ep, "propose")
        self.store.review(ep["episode_id"], sid, 123, end=True)
        with self.store.transaction(False) as db:
            events = [json.loads(r[0]) for r in db.execute("SELECT body FROM events ORDER BY rowid")]
            usage = [json.loads(r[0]) for r in db.execute("SELECT body FROM usage")]
        self.assertEqual(events[-1]["active_ms"], 1234)
        self.assertEqual(events[-1]["session_id"], events[-2]["session_id"])
        self.assertEqual(events[-1]["event_type"], "review_ended")
        self.assertTrue(any(e["topic_id"] == "docking" and e["event_type"] == "shot_missing"
                            for e in events if "topic_id" in e))
        self.assertCountEqual([u["unit"] for u in usage], ["bytes", "characters"])
        self.assertTrue(all(u["quantity"] > 0 and u["billed_usd"] == "0" for u in usage))

    def request(self, path, data=None, auth="test", host="127.0.0.1:8765", origin="http://127.0.0.1:8765"):
        """Exercise the HTTP handler in memory, even where opening ports is disabled."""
        body = json.dumps(data).encode() if data else b""
        wire = (f"{'POST' if data else 'GET'} {path} HTTP/1.0\r\nHost: {host}\r\nOrigin: {origin}\r\n"
                f"Authorization: Bearer {auth}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n").encode() + body
        out = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(wire), sendall=out.write)
        server = SimpleNamespace(store=self.store, host="127.0.0.1:8765", token="test")
        Handler(connection, ("127.0.0.1", 1234), server)
        head, response = out.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(response) if b"application/json" in head else response

    def test_http_privacy_blocked_topic_and_forged_approval(self):
        self.assertEqual(self.request("/api", auth="bad")[0], 401)
        self.assertEqual(self.request("/api", origin="https://example.org")[0], 403)
        self.assertEqual(self.request("/api", host="example.org")[0], 403)
        self.assertEqual(self.request("/../studio.sqlite3")[0], 404)
        self.assertEqual(self.request("/api/create", dict(topic_id="docking"))[0], 400)
        status, ep = self.request("/api/create", dict(topic_id="movement"))
        self.assertEqual(status, 201)
        command = dict(episode_id=ep["episode_id"], revision=1, action="approve", approval_id=None)
        self.assertEqual(self.request("/api/change", dict(command, approved=True))[0], 400)
        self.assertEqual(self.request("/api/change", command)[0], 400)
        a, b = ep["scenes"]
        preview = "/api/" + ep["episode_id"] + "/" + a["visual"]["asset_id"]
        self.assertEqual(self.request(preview, auth="")[0], 401)
        self.assertEqual(self.request(preview), (200, b"preview factory A"))
        edit = dict(command, action="save", scene_id=a["scene_id"], fields=fields(a))
        forged = dict(edit, fields=fields(a, asset_id=b["visual"]["asset_id"]))
        self.assertEqual(self.request("/api/change", forged)[0], 400)
        self.assertEqual(self.request("/api/change", edit)[0], 200)
        self.assertEqual(self.request("/api/change", edit)[0], 409)
