"""Share out the places, write a brief and check made-up answers. No model, account or network."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch

from analytics import results, trends
from distribution import deliver
from studio import crafter, draft, ideas, library, questions, spotter

NOW = datetime(2026, 12, 30, 18, tzinfo=timezone.utc)
ANIMATED = results.ANIMATED
SRT = "1\n00:00:01,000 --> 00:00:03,000\nWho let the kites out this time?\n\n2\n00:00:04,000 --> 00:00:06,000\nIt was only ever the wind, Father.\n"


def post(title, views, story="A story", **changes):
    return dict(dict(title=title, views=views, story=story, status="ok" if views is not None else "pending", work=title, kind=None, sound=None, original=None,
                     average_seconds=None, seen=NOW, at=NOW-timedelta(hours=20), platform_post_id="SECRET-ID"), **changes)


def idea(place=1, **changes):
    row = dict(place=place, title="The Promise the Father Breaks", work="Paper Kites", kind="old-and-new", sound="dialogue", hook="He promised once.",
               angle="We hear the promise in the first film, then watch him break it in the second.",
               sources=[dict(code="S00E01", quote="It was only ever the wind", moment="He looks away.")], why_now="The new series is out.")
    return dict(row, **changes)


def drawn(place=2, **changes):
    return idea(place, **dict(dict(title="The Clock That Ran Backwards", work="Clock (tower)", kind="animated-story", sound=None, sources=[],
                                   angle="A town votes to turn its clock round and misses every train."), **changes))


class IdeasTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.private, self.runs = self.root/".studio", self.root/".studio"/"ideas"
        (self.private/"publisher"/"deliveries").mkdir(parents=True)
        srt = self.root/"first.srt"
        srt.write_text(SRT)
        self.footage = {"Paper Kites": dict(title="Paper Kites", files={c: f"/PRIVATE/{c}.mkv" for c in ("S00E01", "S00E02")}, subtitles={"S00E01": str(srt)},
                                            names={"S00E01": "The First Kite (2001)", "S00E02": "Return of the Kite (2005)"}),
                        "Night Bakery": dict(title="Night Bakery", files={"S01E01": "/PRIVATE/b.mkv"}, subtitles={}, names={"S01E01": "S01E01"}),
                        "The Crew": dict(title="The Crew", files={"S01E01": "/PRIVATE/c.mkv"}, subtitles={}, names={"S01E01": "S01E01"})}
        self.popular = {t: dict(now=n, usual=10, times=n/10, rising=n > 15, pages=[dict(page=t, about="Series", now=n)], also=[])
                        for t, n in (("Paper Kites", 900), ("The Crew", 40), ("Night Bakery", 10))}
        self.week = dict(youtube=[post(t, v) for t, v in (("Paper Kites", 90), ("Night Bakery", 80), ("Paper Kites", 70), ("Paper Kites", 60), (ANIMATED, 5), (ANIMATED, 1))],
                         tiktok=[post(ANIMATED, 300), post("Paper Kites", 20), post("Paper Kites", None)])
        self.spots = [dict(title=t, why="Because.") for t in ("Paper Kites", ANIMATED, "Night Bakery", "The Crew", "Paper Kites")]
        for change in (patch.object(library, "PRIVATE", self.private), patch.object(library, "LISTS", self.private/"library"), patch.object(deliver, "HOME", self.private/"publisher"),
                       patch.object(ideas, "RUNS", self.runs), patch.object(library, "update", lambda: (self.footage, [])), patch.object(ideas, "waiting", lambda folder: {"q-2"}),
                       patch.object(questions, "_get", self.questions)):
            change.start()
            self.addCleanup(change.stop)

    def questions(self, query, folder, offline, age):
        if query["tagged"] == "the-crew":
            raise ValueError("No answer.")
        return [dict(question_id=n, link=f"https://movies.stackexchange.com/q/{n}", tags=[query["tagged"]], title=t, body="", view_count=5, creation_date=0)
                for n, t in ((1, "Why did the kite come back?"), (2, "A question still waiting for its rating"))]

    def facts(self, **changes):
        listed = dict(wikipedia=dict(day="2026-12-28", titles=self.popular, elsewhere=[dict(page="Big Film", about="2026 film", now=5000, usual=None, times=None, rising=True, india=True)]),
                      shorts=dict(titles={"Paper Kites": [dict(title="Kites old\u202e vs new\x1b[31m", views=1)]}), chart=dict(videos=[]))
        return dict(dict(at=NOW, footage=self.footage, notes=[], week=self.week, popular=listed, places=self.spots), **changes)

    def check(self, *rows, past=(), animated=False):
        return ideas.check(json.dumps(dict(ideas=rows)), self.spots, self.footage, past, animated)

    def refused(self, *rows, **how):
        return [d["reason"] for d in self.check(*rows, idea(1), **how)[1]]

    # Places

    def test_places_follow_results_and_leave_room_for_something_new(self):
        spots = ideas.places(self.week, self.popular, self.footage)
        self.assertEqual([p["title"] for p in spots], ["Paper Kites", ANIMATED, "Night Bakery", "The Crew", "Paper Kites"])
        self.assertEqual(spots[0]["why"], "3 of our 5 most-watched YouTube posts this week are from Paper Kites.")
        self.assertIn("40 times a day on Wikipedia, and we haven't posted it this week", spots[3]["why"])

    def test_places_change_when_the_results_do(self):
        self.week["youtube"] = [post(t, v) for t, v in (("The Crew", 90), ("The Crew", 80), (ANIMATED, 70))]
        self.week["tiktok"] = [post("The Crew", 5)]
        self.assertEqual([p["title"] for p in ideas.places(self.week, self.popular, self.footage)], ["The Crew", "The Crew", ANIMATED, "Paper Kites", "The Crew"])

    def test_places_still_make_sense_with_little_to_go_on(self):
        none = dict(youtube=[], tiktok=[])
        named = lambda *args: [p["title"] for p in ideas.places(*args)]
        self.assertEqual(named(none, self.popular, self.footage), ["Paper Kites", ANIMATED, "The Crew", "Paper Kites", "Night Bakery"])
        self.assertEqual(named(none, {}, self.footage), ["Paper Kites", ANIMATED, "Night Bakery", "Paper Kites", "The Crew"])
        self.assertEqual(named(self.week, self.popular, {}), [ANIMATED]*5)
        self.assertEqual(named(none, {}, {}), [ANIMATED]*5)
        uncounted = dict(youtube=[post("The Crew", None), post("The Crew", 0)], tiktok=[post("The Crew", None)])
        self.assertEqual(named(uncounted, self.popular, self.footage), ["Paper Kites", ANIMATED, "The Crew", "Paper Kites", "Night Bakery"])
        every = dict(youtube=[post(t, n) for t, n in (("Paper Kites", 9), ("Paper Kites", 8), ("Night Bakery", 7), ("The Crew", 6), ("The Crew", 5))], tiktok=[])
        self.assertEqual(ideas.places(every, self.popular, self.footage)[3], dict(title="Night Bakery", why="People look it up 10 times a day on Wikipedia, and we've posted it least this week."))

    def test_places_are_shared_by_largest_remainder(self):
        for names, seats in (("aabbb", dict(a=1, b=2)), ("abc", dict(a=1, b=1, c=1)), ("abcde", dict(a=1, b=1, c=1, d=0, e=0)), ("aaaaa", dict(a=3))):
            self.assertEqual(ideas.share(names, 3), seats)

    # The brief

    def test_the_brief_has_what_an_agent_needs_and_nothing_private(self):
        (self.private/"crafter-runs"/"20261229T100000Z-aaaaaaaa").mkdir(parents=True)
        (self.private/"crafter-runs"/"20261229T100000Z-aaaaaaaa"/"input.json").write_text(json.dumps(dict(topic="A kite in a tree", work="Paper Kites", shots=[])))
        (self.private/"spotter-runs"/"20261201T100000Z-aaaaaaaa").mkdir(parents=True)
        (self.private/"spotter-runs"/"20261201T100000Z-aaaaaaaa"/"run.json").write_text(json.dumps(dict(idea="An old idea", work="The Crew")))
        (self.private/"publisher"/"deliveries"/"SECRET-ID.json").write_text(json.dumps(dict(story="The bread that sang · TikTok", state="failed", scheduled_at=NOW.isoformat())))
        run = ideas.begin(self.facts(), root=self.runs)
        text = (run/"prompt.md").read_text(encoding="utf-8")
        for words in ("1. Paper Kites. Because.", "S00E01 The First Kite (2001)", "90 views · A story · Paper Kites", "900, 90 times its usual level, rising", "1 view · Kites old vs new[31m",
                      "Why did the kite come back?", "Paper Kites: A kite in a tree", "The bread that sang", "Big Film, 2026 film: 5,000, new, also in India's list", "`let-it-play`", "not counted yet"):
            self.assertIn(words, text)
        for words in ("PRIVATE", "SECRET-ID", str(self.root), "waiting for its rating", "An old idea", "\x1b", "\u202e"):
            self.assertNotIn(words, text)
        self.assertIn("Couldn't read viewer questions about The Crew.", (run/"overview.md").read_text())

    def test_no_story_repeats_however_many_the_batches_make(self):
        for n in range(200):  # Ten days at 20 a day. The oldest is the one to look for.
            made = NOW - timedelta(hours=1+n)
            title = f"The Lantern Nobody Lit {n}" if n < 199 else "Nine Umbrellas Crossed Budapest"
            (self.private/"publisher"/"deliveries"/f"{n}.json").write_text(json.dumps(dict(story=title, state="published", published_at=made.isoformat())))
        run = ideas.begin(self.facts(), root=self.runs)
        text = (run/"prompt.md").read_text(encoding="utf-8")
        self.assertIn("The Lantern Nobody Lit 0", text)
        self.assertNotIn("Budapest", text)  # The brief stays readable.
        (run/"answer.md").write_text(json.dumps(dict(ideas=[idea(), drawn(title="Nine Umbrellas Crossed Budapest", angle="Look up.")])))
        self.assertIn("- Nine Umbrellas Crossed Budapest: It repeats another story.", ideas.finish(run).read_text(encoding="utf-8"))

    def test_viewer_questions_leave_out_any_still_waiting_for_a_rating(self):
        self.assertEqual(ideas.asked(["Paper Kites"]), ({"Paper Kites": ["Why did the kite come back?"]}, []))
        with patch.object(ideas, "waiting", side_effect=ValueError("Could not read the saved ratings.")):
            self.assertEqual(ideas.asked(["Paper Kites"]), ({}, ["Viewer questions were left out. Could not read the saved ratings."]))

    def test_the_creators_overview_leaves_out_other_peoples_numbers(self):
        shown = "\n".join(ideas.overview(self.facts(notes=["Wikipedia didn't answer."])))
        self.assertNotIn("Kites old", shown)
        self.assertIn("1 newer post hasn't been counted yet. Buffer updates TikTok's numbers about once a day.", shown)
        self.assertIn("1 more is below these.", shown)
        self.assertNotIn("below these", "\n".join(ideas.overview(self.facts(), posts=6)))
        self.assertIn("- Wikipedia didn't answer.", shown)
        self.assertIn("has no results", "\n".join(ideas.overview(self.facts(week=dict(youtube=[], tiktok=[]), popular={}))))

    # The answer

    def test_a_good_answer_is_ready_to_make(self):
        kept, dropped = self.check(drawn(), idea(3, title="Bread at Midnight", work="Night Bakery", kind="let-it-play", sources=[dict(code="S01E01", quote="Leave the ovens on", moment="She laughs.")]), idea(1))
        self.assertEqual((dropped, [(i["place"], i["library"], i["footage"]) for i in kept]), ([], [(1, "Paper Kites", "ready"), (2, ANIMATED, "none needed"), (3, "Night Bakery", "ready")]))
        self.assertEqual((kept[0]["sources"][0]["name"], kept[0]["check"], kept[1]["sound"]), ("The First Kite (2001)", [], None))

    def test_a_quote_the_film_never_says_is_flagged_and_goes_second(self):
        wrong = idea(1, title="A Kite With No Name", angle="Someone names it after a dog.", sources=[dict(code="S00E01", quote="I shall call it Gerald forever", moment="He names it.")])
        kept, _ = self.check(wrong, idea(1))
        self.assertEqual([i["title"] for i in kept], ["The Promise the Father Breaks", "A Kite With No Name"])
        self.assertIn("“I shall call it Gerald forever” isn't in the subtitles of The First Kite (2001)", kept[1]["check"][0])
        self.assertNotIn("Gerald", " ".join(ideas.steps(kept[1])))

    def test_an_idea_without_footage_says_what_is_missing(self):
        both = [dict(code="S00E01", quote="", moment="The old kite."), dict(code=None, quote="Unknown words from it", moment="The kite in the new series.")]
        kept, _ = self.check(idea(1, sources=both))
        self.assertEqual((kept[0]["footage"], kept[0]["sources"][1]["quote"]), ("missing", ""))
        self.assertIn("This needs footage we don't have", ideas.report("# Top", self.spots, kept, []))

    def test_bad_ideas_are_dropped_with_a_reason(self):
        other = dict(title="Somebody Hides the Lantern", angle="A lantern goes missing twice.")
        for reason, row in (("exactly these keys", dict(place=1)), ("exactly these keys", "words"), ("title is missing", idea(title=" ")), ("angle is missing or too long", idea(angle="x"*500)),
                            ("place isn't on the list", idea(9)), ("place isn't on the list", idea(True)), ("short name", idea(kind="Old and new")), ("suitable", idea(hook="The nude scene.")),
                            ("only an animated story", idea(2, **other)), ("its place is for Paper Kites", idea(work="The Crew", **other)), ("dialogue or narration", idea(sound=None, **other)),
                            ("one to six moments", idea(sources=[], **other)), ("needs a code", idea(sources=[dict(code="S00E01")], **other)),
                            ("S09E09, which isn't", idea(sources=[dict(code="S09E09", quote="", moment="A door.")], **other)), ("isn't in the footage list", idea(sources=[dict(code=["S00E01"], quote="", moment="A door.")], **other))):
            with self.subTest(reason):
                self.assertIn(reason, self.refused(row)[0])

    def test_a_story_is_not_told_twice(self):
        kept, dropped = self.check(idea(1), idea(5))
        self.assertEqual((len(kept), dropped[0]["reason"]), (1, "It repeats another story."))
        kept, dropped = self.check(idea(1), idea(5, title="The Lantern Nobody Lit", angle="Three people walk past it."), past=["Paper Kites: the promise the father breaks"])
        self.assertEqual(([i["title"] for i in kept], len(dropped)), (["The Lantern Nobody Lit"], 1))
        # Sharing only the name of the film isn't a repeat.
        self.assertEqual(len(self.check(idea(1, title="Paper Kites, Top Three"), past=["Paper Kites, Old and New"])[0]), 1)

    def test_at_least_half_the_film_ideas_let_the_scene_talk(self):
        spoken = [idea(1), idea(5, title="The Lantern Nobody Lit", angle="Three people walk past it.", sound="narration")]
        self.assertEqual(len(self.check(*spoken)[0]), 2)
        with self.assertRaisesRegex(ValueError, "Only 1 of the 3 film and TV ideas"):
            self.check(*spoken, idea(4, title="Rope", work="The Crew", sound="narration", angle="Nobody ties it.", sources=[dict(code="S01E01", quote="", moment="A knot.")]))

    def test_a_broken_answer_is_refused_whole(self):
        for text in ("Sorry, I can't.", "[]", '{"ideas": []}', '{"ideas": [], "more": 1}'):
            with self.assertRaises(ValueError):
                ideas.check(text, self.spots, self.footage)
        with self.assertRaisesRegex(ValueError, "None of the ideas can be used: Untitled"):
            self.check(dict(place=1))
        self.assertEqual(len(ideas.check("```json\n" + json.dumps(dict(ideas=[idea()])) + "\n```", self.spots, self.footage)[0]), 1)

    def test_a_run_without_footage_only_takes_animated_stories(self):
        self.assertIn("This time no footage can be used", ideas.brief(self.facts(), True, {}, []))
        kept, dropped = self.check(idea(1), drawn(1, title="Where Every Kite Goes", work="Paper Kites", angle="A map of every lost kite."), animated=True)
        self.assertEqual(([i["title"] for i in kept], dropped[0]["reason"]), (["Where Every Kite Goes"], "It needs footage, and only an animated story fits there."))

    # What happens next

    def test_the_next_commands_fit_the_tools(self):
        two = idea(sources=[dict(code="S00E01", quote="It was only ever the wind", moment="Then."), dict(code="S00E02", quote="I never said the wind", moment="Now."),
                            dict(code="S00E01", quote="", moment="Again.")])
        first, second, brief, cut = ideas.steps(self.check(two)[0][0])
        self.assertIn("--work 'Paper Kites' --episode S00E01 --media .studio/library/paper-kites.json --sound dialogue --near 'It was only ever the wind' --handoff", first)
        self.assertIn("--episode S00E02", second)
        self.assertTrue(brief.endswith("--shots SHOTS_1 --shots SHOTS_2 --kind old-and-new --sound dialogue --handoff"), brief)
        self.assertEqual(cut, "./crafter --finish RUN --media .studio/library/paper-kites.json --render")
        *found, cut = ideas.steps(self.check(two)[0][0], "--frames")
        self.assertTrue(len(found) == 2 and all(line.endswith(" --frames") for line in found), found)
        self.assertTrue(cut.endswith("--shots SHOTS_1 --shots SHOTS_2 --kind old-and-new --sound dialogue --media .studio/library/paper-kites.json --render"), cut)
        story = self.check(drawn(work="Café Régence's clock"), idea())[0][1]
        with patch.object(draft.sources, "gather", lambda topic, links: dict(topic=topic, sources=[])), patch.object(draft, "brief", lambda notes: ""):
            self.assertIn(f"library/stories/{draft.new(story['work'], root=self.root/'stories')}/sources.json", ideas.steps(story)[1])
        question = self.check(idea(title="Who Owns the Kite?", angle="A child asks."))[0][0]
        self.assertIn("'Who Owns the Kite? A child asks.'", ideas.steps(question)[-2])

    def test_the_tools_accept_those_commands(self):
        folder, asked = self.root/"made", []
        folder.mkdir()
        (folder/"run.json").write_text(json.dumps(dict(mode="tv", status="done")))
        kept, _ = self.check(idea(1, sources=[dict(code=c, quote=q, moment="Look.") for c, q in (("S00E01", "It was only ever the wind"), ("S00E02", "I never said the wind"))]), drawn())
        with patch.object(spotter, "begin", lambda *a, **k: asked.append(k) or folder), patch.object(spotter, "handed", lambda run: None), \
                patch.object(crafter, "run", lambda args: asked.append(vars(args)) or folder), patch.object(crafter, "prepare", lambda args: asked.append(vars(args)) or folder), \
                patch.object(crafter, "finish", lambda run, media, render: asked.append((str(run), media, render)) or folder), \
                patch.object(draft, "new", lambda topic, links: asked.append(topic) or "x"), \
                patch.object(draft, "ROOT", self.root), redirect_stdout(io.StringIO()):
            (self.root/"x").mkdir()
            (self.root/"x"/"sources.json").write_text(json.dumps(dict(sources=[])))
            for line in (line for route in ("--handoff", "--frames") for i in kept for line in ideas.steps(i, route)):
                name, *rest = shlex.split(line)
                with patch("sys.argv", [name, *rest]):
                    draft.main(rest[2:]) if "python" in name else (spotter if "spotter" in name else crafter).main()
        self.assertEqual([list(a["near"]) for a in asked[:2]], [["It was only ever the wind"], ["I never said the wind"]])
        self.assertEqual((asked[0]["sound"], len(asked[2]["shots"]), asked[2]["kind"], asked[2]["sound"]), ("dialogue", 2, "old-and-new", "dialogue"))
        media = [Path(".studio/library/paper-kites.json")]
        self.assertEqual((asked[3], asked[4], asked[6]), (("RUN", media, True), "Clock (tower)", ("RUN", None, True)))
        self.assertEqual((len(asked), asked[9]["media"], asked[9]["render"], asked[9]["handoff"], asked[10]), (12, media, True, False, "Clock (tower)"))  # Then through Codex.

    def test_the_report_puts_the_first_choice_at_the_top_of_each_place(self):
        run = ideas.begin(self.facts(), root=self.runs)
        (run/"answer.md").write_text(json.dumps(dict(ideas=[drawn(), idea(1), idea(3, title="Rope", angle="Nobody ties it.")])))
        text = ideas.finish(run).read_text(encoding="utf-8")
        self.assertLess(text.index("## What's working"), text.index("## Ideas"))
        for words in ("### 1. The Promise the Father Breaks", "mostly original dialogue", "./spotter", "`RUN` stands for", "studio.draft new 'Clock (tower)'", "## Left out", "its place is for Night Bakery"):
            self.assertIn(words, text)
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(json.loads((run/"run.json").read_text())["status"], "done")
        self.assertEqual(len(json.loads((run/"ideas.json").read_text())["ideas"]), 2)

    def test_numbers_are_removed_after_30_days_and_ideas_stay(self):
        old, new = (self.runs/f"{(NOW-timedelta(days=d)):%Y%m%dT%H%M%SZ}-aaaaaaaa" for d in (30, 29))
        for folder in (old, new, self.runs/"notes"):
            folder.mkdir(parents=True)
            for name in ("prompt.md", "overview.md", "report.md", "ideas.json"):
                (folder/name).write_text("x")
        ideas.tidy(NOW, self.runs)
        self.assertEqual([sorted(p.name for p in f.iterdir()) for f in (old, new, self.runs/"notes")], [["ideas.json"], *[["ideas.json", "overview.md", "prompt.md", "report.md"]]*2])

    def test_looking_asks_nobody_and_saves_no_run(self):
        out = io.StringIO()
        with (patch("sys.argv", ["picker", "--look"])), patch.object(ideas, "gather", lambda: self.facts()), patch.object(ideas.agent, "ask", side_effect=AssertionError), redirect_stdout(out):
            ideas.main()
        self.assertIn("Kites old vs new", out.getvalue())
        self.assertIn("4. The Crew. Because.", out.getvalue())
        self.assertFalse(self.runs.exists())

    def test_one_command_asks_an_agent_and_prints_the_report(self):
        out = io.StringIO()
        with (patch("sys.argv", ["picker"])), patch.object(ideas, "gather", lambda: self.facts()), patch.object(ideas.agent, "ask", lambda text, folder: json.dumps(dict(ideas=[idea()]))), redirect_stdout(out):
            ideas.main()
        self.assertIn("### 1. The Promise the Father Breaks", out.getvalue())
        self.assertEqual(len(list(self.runs.iterdir())), 1)  # In the test's own folder, never the creator's.
        self.assertIn(" --frames\n", out.getvalue())  # Ideas that came through Codex are found through Codex.
        self.assertNotIn("--handoff", out.getvalue())
        with patch("sys.argv", ["picker", "--handoff"]), patch.object(ideas, "gather", lambda: self.facts(at=NOW+timedelta(hours=1))), redirect_stdout(out):
            ideas.main()
        run = max(self.runs.iterdir())
        (run/"answer.md").write_text(json.dumps(dict(ideas=[idea()])))
        text = ideas.finish(run).read_text(encoding="utf-8")
        self.assertIn(" --handoff\n", text)
        self.assertNotIn("--frames", text)

    def test_a_source_that_fails_is_named_and_the_rest_carry_on(self):
        with patch.object(results, "posts", lambda footage: []), patch.object(results, "refresh", lambda rows, at: ["YouTube didn't give today's numbers."]), \
                patch.object(results, "week", lambda rows, at: self.week), patch.object(trends, "refresh", lambda titles, at: ({}, ["Wikipedia didn't answer properly."])):
            facts = ideas.gather(NOW)
        self.assertEqual(facts["notes"], ["YouTube didn't give today's numbers.", "Wikipedia didn't answer properly."])
        self.assertEqual(facts["places"][0]["title"], "Paper Kites")
        self.assertIn("Wikipedia has given nothing yet.", "\n".join(ideas.overview(facts)))


if __name__ == "__main__":
    unittest.main()
