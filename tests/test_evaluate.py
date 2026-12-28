from datetime import date
import json
from pathlib import Path
import random
import tempfile
import unittest

from studio import evaluate, picker
from tests import test_studio  # Import the module, so its own tests don't run twice.


def pools(days=2, size=8):
    for d in range(days):
        yield date(2026, 12, 20 + d), [
            dict(lead_id=f"q-{d}{i}", title=f"Why does pilot {d}{i}00 wave?", tags=[f"film{d}{i}00"], views=1,
                 text=f"The pilot {d}{i}00 waves at the empty tower before landing.", date="2026-12-20",
                 url=f"https://example.org/{d}{i}") for i in range(size)]


def replies(days=2, size=8):
    return {f"q-{d}{i}": dict(adult=False, evidence=f"The pilot {d}{i}00 waves at the empty tower before landing",
                              work="", shot=f"The pilot {d}{i}00 waves at the empty tower.",
                              hook=f"Why does pilot {d}{i}00 wave?") for d in range(days) for i in range(size)}


def build(days=2):
    model = picker.Recorded(replies(days), [f"q-{d}{i}" for d in range(days) for i in range(8)])
    return evaluate.build(pools(days), model, random.Random(4))


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "evaluation.json"
        self.record = build()
        self.path.write_text(json.dumps(self.record))
        self.round = evaluate.Evaluation(self.path)

    def test_picks_and_random_ideas_never_overlap(self):
        shown = [i for d in self.record["days"] for i in d["picks"] + d["random"]]
        self.assertEqual((len(shown), len(set(shown))), (12, 12))
        self.assertEqual(self.record["days"][0]["picks"], ["q-00", "q-01", "q-02"])
        self.assertCountEqual(self.record["order"], shown)

    def test_roles_stay_hidden_until_the_last_rating(self):
        for i, ident in enumerate(self.record["order"]):
            view = self.round.view()
            self.assertIsNone(view["results"])
            self.assertEqual({frozenset(x) for x in view["items"]},
                             {frozenset(("work", "title", "text", "url", "item_id", "rating"))})
            self.assertEqual(self.round.progress(), dict(rated=i, total=12))
            view = self.round.rate(ident, "make")
        self.assertEqual(view["results"]["days_with_a_story"], 2)
        with self.assertRaisesRegex(ValueError, "finished"):
            self.round.rate(self.record["order"][0], "skip")

    def test_verdict_needs_both_steady_days_and_a_clear_gap(self):
        def verdict(pick, other, days=10):
            record = build(days)
            for d in record["days"]:
                record["ratings"].update({i: pick for i in d["picks"]})
                record["ratings"].update({i: other for i in d["random"]})
            return evaluate.results(record)["verdict"]
        self.assertEqual(verdict("make", "skip"), "consistent")
        self.assertEqual(verdict("make", "make"), "good_ideas_not_from_ranking")
        self.assertEqual(verdict("maybe", "skip"), "not_yet")

    def test_chance_matches_known_values(self):
        self.assertAlmostEqual(evaluate.chance(3, 3, 0, 3), 1 / 20)
        self.assertAlmostEqual(evaluate.chance(0, 3, 2, 3), 1.0)
        self.assertAlmostEqual(evaluate.chance(0, 3, 0, 3), 1.0)

    def test_bad_ratings_and_damaged_files(self):
        for ident, rating in (("nope", "make"), (self.record["order"][0], "great"), (["x"], "make")):
            with self.assertRaises(ValueError):
                self.round.rate(ident, rating)
        self.path.write_text("{")
        self.assertIsNone(self.round.progress())
        with self.assertRaises(ValueError):
            self.round.view()

    def test_daily_picks_are_not_rated_later(self):
        runs = self.path.parent / "runs"
        runs.mkdir()
        (runs / "one.json").write_text(json.dumps(dict(pitches=[dict(topic_id="q-00")])))
        self.assertEqual(evaluate.already_shown(self.path.parent), {"q-00"})

    def test_too_few_questions_is_reported(self):
        with self.assertRaisesRegex(ValueError, "fewer days"):
            evaluate.build(pools(1, 5), picker.Recorded({}, []), random.Random(1))


class EvaluationServerTests(unittest.TestCase):
    setUp, request = test_studio.EditorTests.setUp, test_studio.EditorTests.request

    def test_rating_needs_the_private_key_and_hides_the_picks(self):
        self.assertEqual(self.request("/api/evaluation")[0], 400)
        record = build()
        (self.library / "evaluation.json").write_text(json.dumps(record))
        self.assertEqual(self.request("/api/evaluation", auth="bad")[0], 401)
        status, view = self.request("/api/evaluation")
        self.assertEqual((status, view["results"]), (200, None))
        self.assertNotIn("picks", json.dumps(view))
        body = dict(item_id=record["order"][0], rating="maybe")
        self.assertEqual(self.request("/api/rate", dict(body, role="pick"))[0], 400)
        self.assertEqual(self.request("/api/rate", body)[0], 200)
        self.assertEqual(self.request("/api")[1]["evaluation"], dict(rated=1, total=12))
        self.assertEqual(self.request("/rate")[0], 200)
