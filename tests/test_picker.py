"""Offline topic picker tests with saved questions, saved replies and no network."""
from datetime import date
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from studio import picker
from studio.store import Store
from tests.test_studio_importer import fixture


SAMPLE = json.loads((Path(__file__).parent.parent / "examples" / "topic_picker.json").read_text(encoding="utf-8"))
DAY = date(2026, 12, 28)


def model(**changes):
    return picker.Recorded(dict(SAMPLE["replies"], **changes.get("replies", {})),
                           changes.get("preference", SAMPLE["preference"]))


def own():
    return list(picker.creator_pitches(SAMPLE["ideas"]))


def lead(ident="q-1"):
    return next(x for x in SAMPLE["questions"] if x["lead_id"] == ident)


class PitchTests(unittest.TestCase):
    def reply(self, **changes):
        return dict(SAMPLE["replies"]["q-1"], **changes)

    def test_keeps_a_named_moment_and_quotes_the_viewer(self):
        p, reason = picker.pitch(lead(), self.reply())
        self.assertIsNone(reason)
        self.assertEqual((p["topic_id"], p["work"]), ("q-1", "Harbour Lights"))
        self.assertIn(p["rationale"].split("“")[1].rstrip("”"), lead()["text"])
        self.assertEqual(p["inspiration_urls"], ["https://example.org/questions/1"])
        self.assertTrue(p["needs"][0]["links"][0]["url"].startswith("https://www.youtube.com/results?"))

    def test_invented_or_missing_moments_are_left_out(self):
        for reply in (self.reply(evidence=""), self.reply(evidence="a flickering neon sign reflects on wet pavement"),
                      None, "text", {}):
            self.assertIsNone(picker.pitch(lead(), reply)[0], reply)

    def test_invented_details_fall_back_to_the_viewers_words(self):
        p, _ = picker.pitch(lead(), self.reply(shot="A spy photographs seven frightened dancers.",
                                               hook="Which dancer murdered the photographer?"))
        self.assertEqual(p["shot"], SAMPLE["replies"]["q-1"]["evidence"])
        self.assertEqual(p["hook"], lead()["title"])

    def test_adult_content_is_excluded_by_either_check(self):
        self.assertIn("Adult", picker.pitch(lead("q-5"), SAMPLE["replies"]["q-5"])[1])
        self.assertIn("Adult", picker.pitch(lead(), self.reply(adult=True))[1])

    def test_the_question_tag_overrides_a_wrong_film_name(self):
        for wrong in ("Titanic", "Harbour Lights, maps and signals", "", "The"):
            self.assertEqual(picker.pitch(lead(), self.reply(work=wrong))[0]["work"], "Harbour Lights")
        self.assertEqual(picker.pitch(lead(), self.reply(work="Harbour Lights (2012)"))[0]["work"],
                         "Harbour Lights (2012)")

    def test_dialogue_stays_in_one_quote(self):
        item = dict(lead(), text='Dr. Reed waits. He says, "Leave the lamp. Take the map." Then he goes.')
        self.assertEqual(picker.viewer_quote(item, "Leave the lamp. Take the map"),
                         'He says, "Leave the lamp. Take the map."')


class RankTests(unittest.TestCase):
    def rank(self, **options):
        return picker.shortlist(SAMPLE["questions"], options.pop("model", model()), own=own(), **options)

    def test_every_format_is_welcome_and_copyright_is_no_penalty(self):
        pitches, skipped = self.rank(news=SAMPLE["headlines"])
        self.assertEqual([p["topic_id"] for p in pitches], SAMPLE["preference"])
        self.assertEqual([p["editorial_rank"] for p in pitches], [1, 2, 3, 4, 5])
        self.assertEqual({s["topic_id"] for s in skipped}, {"q-4", "q-5"})
        self.assertTrue(pitches[1]["timely"])
        self.assertIn("https://example.org/news/1", pitches[1]["inspiration_urls"])

    def test_order_bias_is_a_tie_not_a_win(self):
        class Biased(picker.Recorded):
            def compare(self, pairs):
                return ["first"] * len(pairs)
        pitches, _ = self.rank(model=Biased(SAMPLE["replies"], []))
        self.assertEqual({p["wins"] for p in pitches}, {2.0})

    def test_unfinished_comparisons_stop_the_run(self):
        class Broken(picker.Recorded):
            def compare(self, pairs):
                return [None] * len(pairs)
        with self.assertRaisesRegex(ValueError, "didn't finish"):
            self.rank(model=Broken(SAMPLE["replies"], []))

    def test_large_pools_keep_creator_ideas_and_the_strongest_questions(self):
        leads, replies = [], {}
        for i in range(20):
            leads.append(dict(lead(), lead_id=f"x-{i}", title=f"Why does captain {i:04} fold the map?",
                              tags=[f"film-{i:04}"], url=f"https://example.org/x/{i}"))
            replies[f"x-{i}"] = dict(SAMPLE["replies"]["q-1"], work="")
        chosen = picker.Recorded(replies, [f"x-{i}" for i in range(20)])
        with patch.object(picker, "same_angle", return_value=False):
            pitches, skipped = picker.shortlist(leads, chosen, own=own())
        ids = [p["topic_id"] for p in pitches]
        self.assertEqual(len(ids), picker.SHORTLIST)
        self.assertTrue({"gus", "movement"} <= set(ids))
        self.assertEqual(ids[0], "x-0")
        self.assertEqual(len(skipped), 14)

    def test_repeats_are_skipped_but_a_waiting_creator_idea_is_not(self):
        pitches = {p["topic_id"]: p for p in self.rank()[0]}
        reworded = dict(pitches["q-1"], topic_id="other", inspiration_urls=[])
        kept, skipped = self.rank(used=[reworded], pitched=[pitches["gus"], pitches["q-3"]])
        self.assertEqual([p["topic_id"] for p in kept], ["gus", "movement", "q-2"])
        self.assertEqual({s["reason"] for s in skipped if s["topic_id"] in ("q-1", "q-3")},
                         {"Used recently.", "Already led a recent day."})


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "picks"

    def run_picker(self, day=DAY, ready=("movement",), questions=None, **options):
        def find_shot(scout, need):
            label = need["label"]
            covered = any(n["label"] == label for p in own() if p["topic_id"] in ready for n in p["needs"])
            return dict(kind=need["kind"], label=label, required=True, covered=covered, sources=[], errors=[])
        with patch.object(picker.Scout, "find_shot", find_shot):
            return picker.run(self.output, day, SAMPLE["questions"] if questions is None else questions,
                              options.pop("model", model()), own=options.pop("own", own()),
                              studio=self.root / "studio", offline=True, **options)

    def test_blocked_favourite_leads_and_the_best_ready_idea_is_kept(self):
        record, report = self.run_picker()
        self.assertEqual((record["leading_topic_id"], record["ready_topic_id"]), ("gus", "movement"))
        # Scout sorts by coverage. The editorial order must survive separately.
        self.assertEqual(report["topics"][0]["id"], "movement")
        self.assertEqual(record["pitches"][0]["topic_id"], "gus")
        self.assertEqual(record["usage"]["billed_usd"], "0")

    def test_the_favourite_moves_up_once_its_footage_is_verified(self):
        self.assertEqual(self.run_picker(ready=("gus", "movement"))[0]["ready_topic_id"], "gus")

    def test_no_ready_footage_leaves_no_draft_choice(self):
        self.assertIsNone(self.run_picker(ready=())[0]["ready_topic_id"])

    def test_yesterdays_story_is_not_repeated_but_a_rerun_is_stable(self):
        first, _ = self.run_picker(date(2026, 12, 27))
        self.assertEqual(self.run_picker(date(2026, 12, 27))[0]["pitches"], first["pitches"])
        today, _ = self.run_picker()
        self.assertNotIn("movement", [p["topic_id"] for p in today["pitches"]])
        self.assertEqual(today["leading_topic_id"], "gus")

    def test_ideas_waiting_to_be_rated_stay_hidden(self):
        self.output.mkdir()
        path = self.output / "evaluation.json"
        path.write_text(json.dumps(dict(items={"q-1": {}, "q-9": {}}, ratings={"q-9": "make"})))
        record, _ = self.run_picker()
        self.assertNotIn("q-1", [p["topic_id"] for p in record["pitches"]])
        self.assertIn("Held back", next(s["reason"] for s in record["skipped"] if s["topic_id"] == "q-1"))
        path.write_text(json.dumps(dict(items={"q-1": {}}, ratings={"q-1": "make"})))
        self.assertIn("q-1", [p["topic_id"] for p in self.run_picker()[0]["pitches"]])
        path.write_text("{")
        with self.assertRaisesRegex(ValueError, "saved ratings"):
            self.run_picker()

    def test_a_failed_run_keeps_the_last_results(self):
        self.run_picker()
        before = {p.name: p.read_bytes() for p in self.output.glob("*.json")}
        with self.assertRaisesRegex(ValueError, "unchanged"):
            self.run_picker(questions=[lead("q-4")], own=[])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.output.glob("*.json")})

    def test_no_picks_reports_missing_replies_and_feed_errors_without_titles(self):
        with self.assertRaises(ValueError) as failure:
            self.run_picker(questions=[lead()], own=[], model=model(replies={"q-1": None}),
                            errors=["Recent questions failed.", "News failed."])
        message = str(failure.exception)
        self.assertIn("1 × No usable reply", message)
        self.assertIn("Recent questions failed.", message)
        self.assertIn("News failed.", message)
        self.assertNotIn(lead()["title"], message)

    def test_empty_feed_is_distinct_from_a_missing_model_reply(self):
        with self.assertRaisesRegex(ValueError, "No viewer questions"):
            self.run_picker(questions=[], own=[])

    def test_a_record_from_another_report_is_ignored(self):
        _, report = self.run_picker()
        path = self.output / "report.json"
        self.assertEqual(picker.load(path, report)["leading_topic_id"], "gus")
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        self.assertIsNone(picker.load(path, report))

    def test_drafted_episodes_count_as_used_and_studio_serves_the_picks(self):
        library = self.root / "library"
        fixture(library)
        store = Store(self.root / "studio", library / "report.json", "tester")
        self.assertIsNone(store.shortlist()["picker"])
        episode = store.create("movement")
        with store.transaction() as db:
            body = json.dumps(dict(episode, created_at="2026-12-27T09:00:00+00:00"))
            db.execute("UPDATE revisions SET body=? WHERE episode_id=?", (body, episode["episode_id"]))
        used, _ = picker.history(self.output, self.root / "studio", DAY)
        self.assertEqual([u["topic_id"] for u in used], ["movement"])
        self.run_picker()
        served = Store(self.root / "studio", self.output / "report.json", "tester").shortlist()["picker"]
        self.assertEqual((served["mode"], served["leading_topic_id"]), ("fixture", "gus"))
        self.assertNotIn("movement", [p["topic_id"] for p in served["pitches"]])

    def test_sample_command_runs_offline(self):
        path = Path(picker.__file__).parent.parent / "examples" / "topic_picker.json"
        with patch("scout.network.request", side_effect=AssertionError("network")), \
                patch.object(picker.subprocess, "run", side_effect=AssertionError("model")), \
                patch("builtins.print"):
            self.assertEqual(picker.main(["--sample", str(path), "--output", str(self.output),
                                          "--reuse", str(self.root), "--studio", str(self.root / "studio")]), 0)
        self.assertEqual(json.loads((self.output / "picker.json").read_text())["mode"], "fixture")

    def test_one_source_outage_keeps_the_other(self):
        with patch.object(picker.questions, "recent", side_effect=ValueError("Recent failed.")), \
                patch.object(picker.questions, "catalogue", return_value=[lead()]):
            leads, news, errors = picker.gather(DAY, self.output, offline=True)
        self.assertEqual((leads, news, errors), ([lead()], [], ["Recent failed."]))


class OnDeviceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = picker.OnDevice(Path(tmp.name))
        self.model.binary.write_bytes(b"built")

    def reply(self, output="", code=0):
        return subprocess.CompletedProcess([], code, stdout=output, stderr="")

    def test_answers_are_reused_and_failures_are_retried(self):
        pair = ({**own()[0]}, {**own()[1]})
        with patch.object(picker.subprocess, "run", return_value=self.reply("null\n")) as run:
            self.assertEqual(self.model.compare([pair]), [None])
            run.return_value = self.reply('"first"\n')
            self.assertEqual(self.model.compare([pair]), ["first"])
            self.assertEqual(self.model.compare([pair]), ["first"])
            self.assertEqual(run.call_count, 2)
        self.assertEqual(self.model.calls["compare"], 2)

    def test_timeouts_short_output_and_a_missing_model(self):
        with patch.object(picker.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            self.assertEqual(self.model.pitch([lead()]), [None])
        with patch.object(picker.subprocess, "run", return_value=self.reply("")):
            self.assertEqual(self.model.pitch([lead()]), [None])
        with patch.object(picker.subprocess, "run", return_value=self.reply(code=2)):
            with self.assertRaisesRegex(ValueError, "Apple Intelligence"):
                self.model.pitch([lead()])
