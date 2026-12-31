"""Exercise the scheduled publisher with local fixtures and fake platform responses."""
from datetime import datetime, timedelta
import os
from unittest.mock import patch

from distribution import batch, deliver, post
from tests.test_distribution import ANSWER, Case


class BatchTests(Case):
    def setUp(self):
        super().setUp()
        self.now = datetime.now().astimezone().replace(hour=5, minute=3, second=0, microsecond=0)
        for name, value in (("clock", self.now), ("free_gib", 10)):
            stub = patch.object(batch, name, return_value=value)
            stub.start()
            self.addCleanup(stub.stop)
        standing = dict(given_at="2026-12-29", words="standing", daily_limit=5)
        self.schedule = dict(given_at="2026-12-29", words="recurring", starts="2025-01-01",
                             daily_limit=20, per_batch=5, standing=standing, accounts=post.accounts(self.home))
        deliver.save(self.home/"standing.json", standing)
        deliver.save(self.home/"schedule.json", self.schedule)

    def pair(self, title="The Emu War", verdict="pass"):
        # Keep file times aligned with the simulated clock even before 05:00.
        rendered_at = self.now.timestamp() + 1
        for platform, result in (("youtube", "pass"), ("tiktok", verdict)):
            video = self.cut(platform, content=title.encode(), title=title, verdict=result)
            os.utime(video, (rendered_at, rendered_at))
        return self.written()

    def test_no_early_start_or_duplicate_trigger(self):
        tomorrow = (self.now.date()+timedelta(days=1)).isoformat()
        deliver.save(self.home/"schedule.json", dict(self.schedule, starts=tomorrow))
        with self.assertRaises(ValueError):
            batch.start(self.home)
        deliver.save(self.home/"schedule.json", self.schedule)
        self.assertEqual(batch.start(self.home), self.now.strftime("%Y-%m-%d-05"))
        with self.assertRaises(ValueError):
            batch.start(self.home)

    def test_low_disk_prevents_start(self):
        batch.free_gib.return_value = 0
        with self.assertRaises(ValueError):
            batch.start(self.home)

    def test_expired_slot_cannot_send_an_earlier_run(self):
        slot = batch.start(self.home)
        folder = self.pair()
        batch.clock.return_value = self.now + timedelta(hours=4)
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertFalse(list(folder.glob("*.approved.json")))

    def test_hold_pair_when_one_cut_predates_batch(self):
        slot = batch.start(self.home)
        folder = self.pair()
        earlier = self.now.timestamp() - 1
        os.utime(self.cuts/"tiktok.mp4", (earlier, earlier))
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertFalse(list(folder.glob("*.approved.json")))

    def test_revocation_or_changed_account_holds_both_cuts(self):
        slot = batch.start(self.home)
        folder = self.pair()
        deliver.save(self.home/"accounts.json", dict(self.schedule["accounts"], youtube=dict(id="another")))
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        deliver.save(self.home/"accounts.json", self.schedule["accounts"])
        (self.home/"standing.json").unlink()
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertFalse(list(folder.glob("*.approved.json")))
        self.assertEqual((self.google.starts, len(self.buffer.files)), (0, 0))

    def test_preflight_rejects_failed_second_cut_without_partial_approval(self):
        slot = batch.start(self.home)
        folder = self.pair(verdict="incomplete")
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertFalse(list(folder.glob("*.approved.json")))
        self.assertEqual((self.google.starts, len(self.buffer.files)), (0, 0))

    def test_preview_then_one_delivery_per_destination(self):
        slot = batch.start(self.home)
        folder = self.pair()
        batch.publish(slot, folder, self.home, self.runs)
        self.assertFalse(list(folder.glob("*.approved.json")))
        self.assertEqual((self.google.starts, len(self.buffer.files)), (0, 0))
        batch.publish(slot, folder, self.home, self.runs, live=True)
        for platform in ("youtube", "tiktok"):
            manifest, approval = post.approved(folder, platform)
            self.assertEqual(manifest["destination"], platform)
            self.assertEqual(approval["reviewer_id"], "standing permission")
            self.assertEqual(approval["confirmed"], [])
        with self.assertRaises(ValueError):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (1, 1))

    def test_per_batch_limit_holds_a_different_story(self):
        deliver.save(self.home/"schedule.json", dict(self.schedule, per_batch=1))
        slot = batch.start(self.home)
        batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        other = self.pair(title="A Different Story")
        with self.assertRaises(ValueError):
            batch.publish(slot, other, self.home, self.runs, live=True)
        self.assertFalse(list(other.glob("*.approved.json")))
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (1, 1))

    def test_ordinary_publisher_cannot_reuse_scheduled_approval(self):
        slot = batch.start(self.home)
        folder = self.pair()
        post.approve(folder, ["youtube"], dict(mode="now"), None, self.home, self.runs,
                     permission=batch.grant(self.schedule, slot))
        self.assertFalse(post.holds(folder, "youtube", self.home, self.runs))
        batch.clock.return_value = self.now + timedelta(hours=4)
        self.assertTrue(post.holds(folder, "youtube", self.home, self.runs))
        batch.clock.return_value = self.now
        (self.home/"schedule.json").unlink()
        self.assertTrue(post.holds(folder, "youtube", self.home, self.runs))

    def test_daily_limit_carries_over_to_next_slot(self):
        deliver.save(self.home/"schedule.json", dict(self.schedule, daily_limit=1))
        slot = batch.start(self.home)
        batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        batch.clock.return_value = self.now + timedelta(hours=5)
        with self.assertRaises(ValueError):
            batch.start(self.home)

    def test_failed_delivery_stays_counted(self):
        deliver.save(self.home/"schedule.json", dict(self.schedule, per_batch=1))
        slot = batch.start(self.home)
        self.buffer.trouble = "vanish"
        with self.assertRaises(ValueError):
            batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        with self.assertRaises(ValueError):
            batch.publish(slot, self.pair("Another story"), self.home, self.runs, live=True)
        self.assertEqual((self.google.starts, len(self.buffer.files)), (1, 1))

    def held(self, *titles):
        """A batch in which YouTube was full. Each story keeps its own files, as real ones do."""
        slot = batch.start(self.home)
        for title in titles:
            self.google.trouble = ["full"]
            self.assertEqual(self.go(slot, title)["results"], dict(youtube="held", tiktok="queued"))
        return slot

    def go(self, slot, title):
        self.cuts = self.root/title
        self.cuts.mkdir()
        return batch.publish(slot, self.pair(title), self.home, self.runs, live=True)

    def results(self, slot):
        return [job["results"]["youtube"] for job in deliver.read(self.home/"batches"/slot/"batch.json")["jobs"]]

    def test_a_post_that_was_not_checked_is_turned_away_before_the_story_is_used_up(self):
        slot = batch.start(self.home)
        folder = self.pair()
        self.judged(folder, tiktok=dict(hashtags="fix"))
        with self.assertRaisesRegex(ValueError, "wants a fix on TikTok"):
            batch.publish(slot, folder, self.home, self.runs, live=True)
        self.assertEqual(deliver.read(self.home/"batches"/slot/"batch.json")["jobs"], [])
        self.judged(folder)
        self.assertEqual(batch.publish(slot, folder, self.home, self.runs, live=True)["results"]["tiktok"], "queued")

    def test_a_full_youtube_still_posts_to_tiktok_and_a_later_batch_sends_the_rest(self):
        first = self.held("Story one", "Story two")
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (0, 2))
        self.now += timedelta(hours=5)
        batch.clock.return_value = self.now
        slot = batch.start(self.home)
        job = self.go(slot, "Story three")
        self.assertEqual([(c["story"], c["state"]) for c in job["late"]], [("story-one", "published")])  # Oldest first, one at a time.
        self.assertEqual((self.google.body["snippet"]["title"], self.google.body["status"]["privacyStatus"]), (ANSWER["youtube"]["title"], "public"))
        self.assertEqual((self.results(first), self.google.starts, len(self.buffer.posts)), (["published", "held"], 2, 3))
        self.assertEqual(self.go(slot, "Story four")["late"][0]["story"], "story-two")
        self.assertEqual(self.go(slot, "Story five")["late"], [])
        self.assertEqual((self.results(first), self.google.starts, len(self.buffer.posts)), (["published"]*2, 5, 5))

    def test_a_full_buffer_still_posts_to_youtube_and_a_later_batch_sends_the_rest(self):
        first = batch.start(self.home)
        for trouble, story in (("full", "Story one"), ("full-post", "Story two")):  # Full before the upload, then between the file and the post.
            self.buffer.trouble = trouble
            with self.subTest(trouble):
                self.assertEqual(self.go(first, story)["results"], dict(youtube="published", tiktok="held"))
        self.assertEqual((self.google.starts, self.buffer.posts), (2, []))
        self.now += timedelta(hours=5)
        batch.clock.return_value = self.now
        slot, self.buffer.trouble = batch.start(self.home), "sharing"
        for story, sent in (("Story three", ["story-one"]), ("Story four", ["story-two"]), ("Story five", [])):  # Oldest first, one at a time.
            with self.subTest(story):
                self.assertEqual([(c["platform"], c["story"], c["state"], c["link"]) for c in self.go(slot, story)["late"]],
                                 [("tiktok", s, "published", "https://tiktok.com/@test/video/7") for s in sent])
        self.assertEqual([job["results"] for job in deliver.read(self.home/"batches"/first/"batch.json")["jobs"]], [dict(youtube="published", tiktok="published")]*2)
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (5, 5))

    def test_a_held_tiktok_cut_waits_when_buffer_fills_up_again(self):
        slot, self.buffer.trouble = batch.start(self.home), "full"
        self.go(slot, "Story one")
        self.buffer.trouble = "sharing"
        send = deliver.send
        def fills_up(manifest, *args, **kwargs):  # Room for the new story and no more.
            if manifest["destination"] == "tiktok" and self.buffer.posts:
                self.buffer.trouble = "full"
            return send(manifest, *args, **kwargs)
        with patch.object(deliver, "send", side_effect=fills_up):
            job = self.go(slot, "Story two")
        self.assertEqual([(c["story"], c["state"]) for c in job["late"]], [("story-one", "held")])
        self.assertIn("limit is used up", job["late"][0]["note"])
        self.assertEqual((job["results"]["tiktok"], len(self.buffer.posts)), ("published", 1))
        self.assertEqual(batch.current(self.home, slot)[3], 3)

    def test_the_batch_stops_when_both_platforms_are_full(self):
        slot = batch.start(self.home)
        self.google.trouble, self.buffer.trouble = ["full"], "full"
        job = self.go(slot, "Story one")
        self.assertEqual((job["results"], job["late"]), (dict(youtube="held", tiktok="held"), []))
        with self.assertRaisesRegex(ValueError, "both full"):
            batch.current(self.home, slot)
        self.now += timedelta(hours=5)
        batch.clock.return_value, self.buffer.trouble = self.now, "sharing"
        self.assertEqual([(c["platform"], c["story"]) for c in self.go(batch.start(self.home), "Story two")["late"]], [("youtube", "story-one"), ("tiktok", "story-one")])

    def test_waiting_for_tiktok_stops_when_buffer_fills_up(self):
        slot, self.buffer.trouble = batch.start(self.home), "full-look"
        job = batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        self.assertEqual((job["results"]["tiktok"], self.buffer.asked, len(self.buffer.posts)), ("sending", 3, 1))  # The post is with Buffer, so never send it again.
        self.assertEqual(batch.current(self.home, slot)[3], 4)

    def test_a_held_cut_waits_while_youtube_is_full(self):
        slot = self.held("Story one")
        self.google.trouble = [None, None, "full"]  # Room for the new story and no more.
        self.assertEqual(self.go(slot, "Story two")["late"][0]["state"], "held")
        self.assertEqual((self.results(slot), self.google.starts), (["held", "published"], 1))
        self.assertEqual(self.go(slot, "Story three")["late"][0]["state"], "published")
        self.assertEqual(self.results(slot), ["published"]*3)

    def test_held_cuts_from_other_days_never_take_the_place_of_new_stories(self):
        slot = self.held("Story one")
        path, = (self.home/"runs").glob("*/youtube.approved.json")
        saved = deliver.read(path)
        saved["approval"]["approved_at"] = "2026-01-01T00:00:00Z"
        deliver.save(path, saved)
        for limit, sent in ((14, []), (15, ["story-one"])):  # The rest of today's new stories come first.
            deliver.save(self.home/"schedule.json", dict(self.schedule, daily_limit=limit))
            with self.subTest(limit):
                self.assertEqual([c["story"] for c in self.go(slot, f"New {limit}")["late"]], sent)

    def test_a_held_cut_that_changed_or_went_out_by_hand_is_not_sent(self):
        slot = self.held("Story one", "Story two", "Story three")
        (self.root/"Story one"/"youtube.mp4").unlink()
        where = deliver.path_for(dict(story="story-two", destination="youtube"), self.home)
        deliver.save(where, dict(deliver.read(where), state="published", note=None))
        job = self.go(slot, "Story four")
        self.assertEqual([(c["story"], c["state"]) for c in job["late"]], [("story-one", "held"), ("story-three", "published")])
        self.assertEqual((self.results(slot), self.google.starts), (["held", "published", "published", "published"], 2))

    def test_a_cut_queued_before_the_first_batch_goes_out_without_a_new_tiktok_post(self):
        self.cuts = self.root/"Campaign"
        self.cuts.mkdir()
        folder = self.pair("Campaign")
        waiting = self.home/"batches"/"2026-12-29-campaign"
        waiting.mkdir(parents=True)
        deliver.save(waiting/"batch.json", dict(slot=waiting.name, jobs=[dict(story="campaign", publisher_run=folder.name, results=dict(youtube="held"))]))
        slot = batch.start(self.home)
        self.assertEqual([(c["story"], c["state"]) for c in self.go(slot, "Story one")["late"]], [("campaign", "published")])
        self.assertEqual((self.results(waiting.name), self.google.starts, len(self.buffer.posts)), (["published"], 2, 1))

    def test_a_held_cut_the_creator_removed_stays_removed(self):
        slot = self.held("Story one")
        where = deliver.path_for(dict(story="story-one", destination="youtube"), self.home)
        deliver.save(where, dict(deliver.read(where), state="cancelled"))
        self.assertEqual(self.go(slot, "Story two")["late"], [])
        self.assertEqual(self.google.starts, 1)

    def test_trouble_with_a_held_cut_stops_the_batch_after_the_new_story(self):
        slot = self.held("Story one")
        self.google.trouble = [None, None, "refuse"]
        with self.assertRaisesRegex(ValueError, "story-two is out. The held YouTube cut of story-one returned failed"):
            self.go(slot, "Story two")
        with self.assertRaisesRegex(ValueError, "needs review"):
            self.go(slot, "Story three")
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (1, 2))

    def test_one_file_with_one_review_goes_to_both_platforms(self):
        slot = batch.start(self.home)
        long = self.cut("tiktok", title="The Emu War")
        for suffix in (".mp4", ".json"):
            long.with_suffix(suffix).replace(long.with_suffix(suffix + ".kept"))
        short = self.cut("youtube", title="The Emu War")
        for report in self.runs.glob("youtube-*/report.json"):
            report.unlink()  # Only the shared file was reviewed.
        for video in (short, long):
            for suffix in (".mp4", ".json"):
                video.with_suffix(suffix).write_bytes(long.with_suffix(suffix + ".kept").read_bytes())
            os.utime(video, (self.now.timestamp() + 1,)*2)
        self.assertEqual(short.read_bytes(), long.read_bytes())
        answer = dict(ANSWER, youtube=dict(ANSWER["youtube"], title="The emus won", caption="Nobody filed the paperwork.",
                                           translations={k: dict(title="T", caption="C") for k in ANSWER["youtube"]["translations"]}))
        job = batch.publish(slot, self.written(answer), self.home, self.runs, live=True)
        self.assertEqual(job["results"], dict(youtube="published", tiktok="queued"))
        self.assertEqual(self.google.got, long.read_bytes())

    def test_any_other_youtube_refusal_still_stops_before_tiktok(self):
        slot = batch.start(self.home)
        self.google.trouble = ["refuse"]
        with self.assertRaisesRegex(ValueError, "youtube returned failed"):
            batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        with self.assertRaisesRegex(ValueError, "needs review"):
            batch.publish(slot, self.pair("Another story"), self.home, self.runs, live=True)
        self.assertEqual((self.google.starts, len(self.buffer.files)), (0, 0))

    def test_waits_for_tiktok_to_take_a_post_that_buffer_is_sharing(self):
        slot = batch.start(self.home)
        for trouble, story, result in (("sharing", "The Emu War", "published"), ("bounced", "Another story", "failed")):
            self.buffer.trouble, self.buffer.looks = trouble, 0
            folder = self.pair(story)
            with self.subTest(trouble), patch.object(batch.time, "sleep") as sleep:
                if result == "failed":
                    with self.assertRaisesRegex(ValueError, "tiktok returned failed"):
                        batch.publish(slot, folder, self.home, self.runs, live=True)
                else:
                    self.assertEqual(batch.publish(slot, folder, self.home, self.runs, live=True)["results"]["tiktok"], result)
                    m, _ = post.approved(folder, "tiktok")
                    saved = deliver.read(deliver.path_for(m, self.home))
                    self.assertEqual(saved["state"], "published")
                    self.assertTrue(saved["published_at"])
                self.assertEqual(sleep.call_count, 2)
        with self.assertRaisesRegex(ValueError, "needs review"):
            batch.current(self.home, slot)

    def test_a_slow_tiktok_post_does_not_stop_the_batch(self):
        slot = batch.start(self.home)
        self.buffer.trouble = "sharing"
        with patch.object(batch.time, "sleep"), patch.object(batch.tiktok, "look", side_effect=OSError("No answer.")) as look:
            job = batch.publish(slot, self.pair(), self.home, self.runs, live=True)
        self.assertEqual((job["results"]["tiktok"], look.call_count, len(self.buffer.posts)), ("sending", 5, 1))
        self.assertEqual(sum(batch.WAITS), 180)
        self.assertEqual(batch.current(self.home, slot)[3], 4)
