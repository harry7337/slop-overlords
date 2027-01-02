"""Exercise Crafter with a stand-in for the Codex CLI and no live requests."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio import agent, animate, crafter, heart, series
from tests.test_studio_animate import voice
from tests.test_studio_draft import NOTES, SCRIPT
from tests.test_studio_vertical import ring


class CrafterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runs = self.root / "runs"
        self.instructions = self.root / "direction.md"
        self.instructions.write_text("First direction.")
        self.answer = "First treatment."
        self.shots = self.root / "shots.json"
        self.catalog = dict(work="Fixture", shots=[
            dict(id="a", episode="S02E03", start=42.125, available_ms=4000, description="An empty room.", pan=.3),
            dict(id="b", episode="S02E03", start=88.625, available_ms=2000, description="A door slams.",
                 original_ms=1000, gain_db=-4),
            dict(id="c", episode="S02E04", start=56.25, available_ms=3000, description="Outside.")])
        crafter.save(self.shots, self.catalog)
        self.plan = dict(title="The door", tone="playful", scenes=[
            dict(id="a", line="All quiet.", position="top", marks=[ring()]),
            dict(id="c", line="For now.", extra=True), dict(id="b", original=True)])
        # These shots last a second or two. The limits for a real cut have tests of their own.
        limits = patch.multiple(crafter, OPENING_MS=0, SHOW_MS=0)
        limits.start()
        self.addCleanup(limits.stop)
        # Keep the CLI double local to Crafter so draft timing can still run FFmpeg.
        finder = patch.object(agent, "shutil")
        finder.start().which.return_value = "codex"
        self.addCleanup(finder.stop)
        cli = patch.object(agent, "subprocess")
        self.cli = cli.start().run
        self.cli.side_effect = self.reply
        self.addCleanup(cli.stop)

    def reply(self, argv, **options):
        Path(argv[argv.index("--output-last-message") + 1]).write_text(self.answer)
        return SimpleNamespace(returncode=0)

    def trial(self, **changes):
        args = dict(topic="Test brief", instructions=self.instructions, shots=None, sources=None,
                    render=False, media=None)
        args.update(changes)
        with redirect_stdout(io.StringIO()):
            return crafter.run(SimpleNamespace(**args), self.runs)

    def test_same_brief_fresh_sessions_and_independent_directions(self):
        first = self.trial()
        self.answer = "Second treatment."
        alternate = self.root / "alternate.md"
        alternate.write_text("Revised direction.")
        second = self.trial(instructions=alternate)
        self.assertNotEqual(first, second)
        self.assertEqual((first / "answer.md").read_text().strip(), "First treatment.")
        self.assertEqual((second / "answer.md").read_text().strip(), self.answer)
        self.assertEqual((first / "instructions.md").read_text().strip(), "First direction.")
        self.assertEqual(crafter.read_json(first / "input.json"), crafter.read_json(second / "input.json"))
        self.assertNotEqual(crafter.read_json(first / "run.json")["prompt_sha256"],
                            crafter.read_json(second / "run.json")["prompt_sha256"])
        old, new = self.cli.call_args_list
        self.assertNotEqual(old.kwargs["cwd"], new.kwargs["cwd"])
        self.assertIn("Revised direction.", new.kwargs["input"])
        self.assertNotIn("First direction.", new.kwargs["input"])
        self.assertNotIn("First treatment.", new.kwargs["input"])
        argv = new.args[0]
        self.assertIn("--ephemeral", argv)
        self.assertIn("--no-read-memories", argv)
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertNotIn("Test brief", " ".join(argv))

    def test_invalid_inputs_stop_before_session(self):
        for options in (dict(topic=" "), dict(render=True), dict(shots=self.shots, render=True),
                        dict(media=self.root)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.trial(**options)
        self.catalog["shots"][1]["id"] = "a"
        crafter.save(self.shots, self.catalog)
        with self.assertRaises(ValueError):
            self.trial(shots=self.shots)
        self.cli.assert_not_called()

    def test_local_tv_coordinates_restored_in_selected_order(self):
        self.answer = json.dumps(self.plan)
        media = self.root / "private episodes"
        media.mkdir()
        with patch.object(series, "build", return_value={"youtube": 53000, "tiktok": 71000}) as build:
            folder = self.trial(shots=self.shots, media=media, render=True)
        prompt = self.cli.call_args.kwargs["input"]
        self.assertIn("A door slams.", prompt)
        for local in ("S02E03", "42.125", "gain_db", str(media)):
            self.assertNotIn(local, prompt)
        self.assertIn("mock-heroic brass", prompt)
        script = crafter.read_json(folder / "script.json")
        build.assert_called_once_with(script, media, folder / "cuts", limits=[4000, 3000, 2000])
        first, extra, sound = script["scenes"]
        self.assertEqual((first["start"], first["pan"], first["position"], first["marks"]),
                         (42.125, .3, "top", [ring()]))
        self.assertTrue(extra["extra"])
        self.assertEqual(extra["episode"], "S02E04")
        self.assertEqual((sound["start"], sound["original_ms"], sound["gain_db"]), (88.625, 1000, -4))
        self.assertNotIn("line", sound)
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "rendered")

    def test_reject_invented_repeated_or_overdubbed_material(self):
        choices = crafter.shot_choices(self.catalog)
        crafter.tv_script(self.plan, self.catalog["work"], choices)
        for change in (dict(id="missing"), dict(id="c", line="Repeated.", original=False),
                       dict(start=0), dict(line="Voice over."), dict(id="a"), dict(original_ms=6000),
                       dict(original="true", line="Ambiguous."), dict(marks=[dict(ring(), end_ms=1001)])):
            with self.subTest(change=change), patch.dict(self.plan["scenes"][-1], change):
                with self.assertRaises(ValueError):
                    crafter.tv_script(self.plan, self.catalog["work"], choices)

    def test_a_square_shot_stays_square_until_the_plan_says_otherwise(self):
        self.catalog["shots"][0]["square"] = True
        choices = crafter.shot_choices(self.catalog)
        self.assertTrue(crafter.shown(choices["a"], choices)["square"])
        scene = next(s for s in self.plan["scenes"] if s["id"] == "a")
        for change, expected in ((dict(), (.3, True)), (dict(pan=.6), (.6, True)), (dict(pan=.6, square=False), (.6, False)), (dict(pan=None), (None, False))):
            with self.subTest(change=change), patch.dict(scene, change):
                row = crafter.tv_script(self.plan, self.catalog["work"], choices)["scenes"][0]
                self.assertEqual((row["pan"], row["square"]), expected)
        for bad in (dict(pan=None, square=True), dict(square="yes")):
            with self.subTest(bad=bad), patch.dict(scene, bad), self.assertRaises(ValueError):
                crafter.tv_script(self.plan, self.catalog["work"], choices)

    def talk(self, **changes):
        def part(n, start, ms, **more):
            return dict(start=start, original_ms=ms, description=f"Speaker {n}.", words=f"Line {n}.", captions=[dict(start_ms=0, end_ms=500, text=f"Line {n}.")], **more)
        return dict(dict(id="row", episode="S02E03", start=90, available_ms=9000, original_ms=9000, gain_db=6, description="1. Speaker 1. 2. Speaker 2.",
                         says="Line 1. Line 2.", parts=[part(1, 90, 4000, pan=.2), part(2, 94, 5000)]), **changes)

    def test_an_exchange_is_one_decision_and_a_scene_for_every_shot(self):
        self.catalog["shots"].append(self.talk())
        self.catalog["shots"][1]["start"] = 91  # The door slams during the row.
        crafter.save(self.shots, self.catalog)
        self.plan["scenes"].insert(1, dict(id="row", original=True, label="2004 film"))
        self.answer = json.dumps(self.plan)
        with patch.object(series, "build", return_value={}) as build:
            folder = self.trial(shots=[self.shots], media=[self.root], render=True, sound="dialogue", kind="A scene worth hearing")
        task = crafter.read_json(folder / "input.json")
        self.assertEqual(task["kind_of_video"], "A scene worth hearing")
        self.assertEqual({k: v for k, v in task["shots"][-1].items() if k != "description"},
                         dict(id="row", says="Line 1. Line 2.", available_ms=9000, original_ms=9000, fills_phone="1 of 2 shots", shows_the_same_moment_as=["b"]))
        prompt = self.cli.call_args.kwargs["input"]
        self.assertIn("The original dialogue carries this one.", prompt)
        for private in ("captions", "S02E03", "gain_db"):
            self.assertNotIn(private, prompt)
        several = self.talk(parts=[dict(p, pan=.5, square=True) for p in self.talk()["parts"]])
        self.assertEqual(crafter.shown(several, {})["fills_phone"], "0 of 2 shots, and 2 as a square")
        one, two = crafter.read_json(folder / "script.json")["scenes"][1:3]
        self.assertEqual((one["start"], one["pan"], one["joined"], two["start"], two["pan"], two["joined"]), (90, .2, False, 94, None, True))
        for row, line in ((one, "Line 1."), (two, "Line 2.")):
            self.assertEqual((row["speech"], row["gain_db"], row["label"], row["says"], row["captions"][0]["text"]), (True, 6, "2004 film", line, line))
        self.assertEqual(build.call_args.kwargs["limits"], [4000, 4000, 5000, 3000, 2000])
        meta = crafter.read_json(folder / "run.json")
        self.assertEqual((meta["kind"], meta["sound"]), ("A scene worth hearing", "dialogue"))

    def test_an_exchange_keeps_its_subtitles_where_the_spotter_put_them_unless_told(self):
        def placed(first=None, **asked):
            talk = self.talk()
            talk["parts"][1]["position"] = "top"
            talk["parts"][0].update(first or {})
            choices = crafter.shot_choices(dict(shots=[*self.catalog["shots"], talk]))
            plan = dict(self.plan, scenes=[*self.plan["scenes"], dict(id="row", original=True, **asked)])
            return [(s.get("position"), s.get("label")) for s in crafter.tv_script(plan, "Fixture", choices)["scenes"][-2:]]
        self.assertEqual(placed(), [(None, None), ("top", None)])
        self.assertEqual(placed(position="bottom"), [("bottom", None)]*2)
        # Both need the top. The label is read first, then the subtitles keep a mouth clear.
        for first in ({}, dict(position="top")):
            self.assertEqual(placed(first, label="2004 film"), [(None, "2004 film"), ("top", None)])
        with patch.object(crafter, "LABEL_MS", 4001):
            self.assertEqual(placed(label="2004 film"), [(None, "2004 film")]*2)

    def test_an_exchange_cannot_be_spoken_over_or_reframed(self):
        choices = crafter.shot_choices(dict(shots=[*self.catalog["shots"], self.talk()]))
        for change in (dict(line="Heart talks."), dict(pan=.5), dict(marks=[ring()]), dict(original=False)):
            plan = dict(self.plan, scenes=[*self.plan["scenes"], dict(dict(id="row", original=True), **change)])
            with self.subTest(change), self.assertRaisesRegex(ValueError, "row is an exchange"):
                crafter.tv_script(plan, "Fixture", choices)
        for change in (dict(original_ms=25001, available_ms=25001), dict(says=" "), dict(parts=[])):
            with self.subTest(change), self.assertRaises(ValueError):
                crafter.shot_choices(dict(shots=[*self.catalog["shots"], self.talk(**change)]))
        with self.assertRaisesRegex(ValueError, "at most 24"):
            crafter.tv_script(dict(self.plan, scenes=self.plan["scenes"]*9), "Fixture", choices)
        with self.assertRaisesRegex(ValueError, "no exchange to play"):
            self.trial(shots=self.shots, sound="dialogue")
        for change in (dict(sound="opera"), dict(kind=" "), dict(kind="x"*61), dict(shots=None, sound="narration")):
            with self.subTest(change), self.assertRaises(ValueError):
                self.trial(**dict(dict(shots=self.shots), **change))
        self.cli.assert_not_called()

    def test_the_show_speaks_first_and_heart_says_little(self):
        kept = dict(opening_ms=5000, words=[6, 9])
        choices = crafter.shot_choices(dict(shots=[*self.catalog["shots"], self.talk()]))
        def refused(*scenes):
            try:
                crafter.tv_script(dict(self.plan, scenes=[dict(s) for s in scenes]), "Fixture", choices, kept)
            except ValueError as exc:
                return str(exc)
        row, slam = dict(id="row", original=True), dict(id="b", original=True)
        quiet, more = dict(id="a", line="All quiet."), dict(id="c", line="For now.", extra=True)
        self.assertIsNone(refused(row, quiet, more))
        self.assertIn("The YouTube cut plays 0.0 s of the show before Heart speaks. Open on at least 5 s", refused(quiet, row, more))
        self.assertIn("The TikTok cut plays 1.0 s", refused(slam, quiet, row, more))  # A slam alone is still Heart's opening.
        # An opening line added only for TikTok leaves YouTube's alone.
        self.assertEqual(refused(more, row, quiet).count("before Heart speaks"), 1)
        self.assertEqual(refused(row, dict(quiet, line="One two three four five six seven."), more), "Heart says 7 words in the YouTube cut. Use 6 at most and give the time to the show.")
        self.assertIn("10 words in the TikTok cut. Use 9", refused(row, quiet, dict(more, line="One two three four five six seven eight.")))
        # A narrated cut opens the same way and has no limit after that.
        crafter.tv_script(dict(self.plan, scenes=[row, dict(quiet, line="Word " * 7), more]), "Fixture", choices, dict(opening_ms=5000))

    def test_a_new_cut_is_led_by_its_dialogue_and_needs_enough_of_it(self):
        crafter.save(self.shots, dict(self.catalog, shots=[*self.catalog["shots"], self.talk()]))
        args = SimpleNamespace(topic="Test brief", instructions=self.instructions, shots=self.shots, sources=None)
        with patch.multiple(crafter, OPENING_MS=5000, SHOW_MS=10000):
            folder = crafter.prepare(args, self.runs)
            meta = crafter.read_json(folder / "run.json")
            self.assertEqual((meta["sound"], meta["rules"]), ("dialogue", dict(opening_ms=5000, words=list(crafter.WORDS))))
            self.assertIn("never on Heart", (folder / "prompt.md").read_text())
            self.plan["scenes"].insert(1, dict(id="row", original=True))
            (folder / "answer.md").write_text(json.dumps(self.plan))
            with self.assertRaisesRegex(agent.Unusable, "before Heart speaks"):
                crafter.finish(folder)
            self.plan["scenes"].insert(0, self.plan["scenes"].pop(1))
            (folder / "answer.md").write_text(json.dumps(self.plan))
            crafter.finish(folder)
        with patch.object(crafter, "SHOW_MS", 10001), self.assertRaisesRegex(ValueError, "has 10 s of original sound"):
            crafter.prepare(args, self.runs)
        # A list with nothing to hear can't open on the show, whoever leads it.
        crafter.save(self.shots, self.catalog)
        with patch.object(crafter, "OPENING_MS", 5000), self.assertRaisesRegex(ValueError, "has 1 s of original sound"):
            crafter.prepare(args, self.runs)

    def test_the_sound_trial_only_runs_when_asked_for(self):
        self.answer = json.dumps(self.plan)
        for asked in (False, True):
            with patch.object(series, "build", return_value={}) as build:
                self.trial(shots=self.shots, media=self.root, render=True, under=asked)
            self.assertEqual(build.call_args.kwargs.get("under", False), asked)

    def test_a_correction_keeps_the_rules_its_first_cut_had(self):
        args = SimpleNamespace(topic="Test brief", instructions=self.instructions, shots=self.shots, sources=None)
        folder = crafter.prepare(args, self.runs)
        meta = crafter.read_json(folder / "run.json")
        del meta["rules"]  # As runs were saved before film and TV cuts had to open on the show.
        crafter.save(folder / "run.json", dict(meta, status="rendered"))
        (folder / "answer.md").write_text(json.dumps(self.plan))
        (folder / "cuts").mkdir()
        (folder / "cuts" / "youtube.mp4").write_bytes(b"cut")
        review = self.root / "review"
        review.mkdir()
        fault = dict(check="story", severity="fix", start_ms=0, end_ms=900, scene_id="s1", problem="Too slow.", fix="Trim it.")
        crafter.save(review / "run.json", dict(scenes=[]))
        crafter.save(review / "report.json", dict(platform="youtube", render_sha256=crafter.digest(folder / "cuts" / "youtube.mp4"), findings=[fault]))
        with patch.multiple(crafter, OPENING_MS=5000, SHOW_MS=50000, OPENS="A rule from later."):
            second = crafter.revise(folder, [review], self.runs)
            self.assertNotIn("rules", crafter.read_json(second / "run.json"))
            self.assertNotIn("A rule from later.", (second / "prompt.md").read_text())
            (second / "answer.md").write_text(json.dumps(self.plan))
            crafter.finish(second)

    def test_a_comparison_takes_two_shot_lists_and_names_each_side(self):
        other = self.root / "new.json"
        crafter.save(other, dict(self.catalog, work="Remake", source="Fixture (2026)"))
        folder = crafter.prepare(SimpleNamespace(topic="Old or new?", instructions=self.instructions, shots=[self.shots, other], sources=None), self.runs)
        task = crafter.read_json(folder / "input.json")
        self.assertEqual(task["work"], "Fixture · Remake")
        self.assertEqual([(s["id"], s["source"]) for s in task["shots"]], [(f"{n}-{i}", w) for n, w in ((1, "Fixture"), (2, "Fixture (2026)")) for i in "abc"])

    def test_the_script_may_name_its_music(self):
        choices = crafter.shot_choices(self.catalog)
        self.assertNotIn("music", crafter.tv_script(self.plan, "Fixture", choices))
        self.assertNotIn("music", crafter.tv_script(dict(self.plan, music=None), "Fixture", choices))
        self.assertEqual(crafter.tv_script(dict(self.plan, music="march"), "Fixture", choices)["music"], "march")
        with self.assertRaisesRegex(ValueError, "Unknown music “polka”. Choose from sneak"):
            crafter.tv_script(dict(self.plan, music="polka"), "Fixture", choices)

    def test_measured_voice_overrun_stops_before_media_access(self):
        self.answer = json.dumps(self.plan)
        spoken = []
        for name, frames in (("first", 24), ("second", 73)):
            spoken.append(self.root / f"{name}.pcm")
            spoken[-1].write_bytes(bytes(2 * series.roughcut.SAMPLES_PER_FRAME * frames))
        with patch.object(series.vertical, "takes", return_value=(spoken, 0)), patch.object(series, "TARGETS", {}), \
                patch.object(series, "locate") as locate, self.assertRaisesRegex(ValueError, "“For now.” runs 3042 ms, its shot 3000 ms"):
            self.trial(shots=self.shots, media=self.root, render=True)
        locate.assert_not_called()
        folder, = self.runs.iterdir()
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "failed")
        self.assertFalse((folder / "cuts").exists())

    def test_failed_run_preserves_response_without_a_script(self):
        self.answer = "Incomplete JSON"
        with self.assertRaises(ValueError):
            self.trial(shots=self.shots)
        folder, = self.runs.iterdir()
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "failed")
        self.assertEqual((folder / "answer.md").read_text().strip(), self.answer)
        self.assertFalse((folder / "script.json").exists())

    def test_a_miss_goes_back_to_the_agent_with_what_was_measured(self):
        better = dict(self.plan, title="The second door")
        replies, built = iter((self.plan, better)), []
        def reply(argv, **options):
            self.answer = json.dumps(next(replies))
            return self.reply(argv, **options)
        def build(script, media, output, limits):
            built.append(script["title"])
            if len(built) == 1:
                raise agent.Unusable("The tiktok cut runs 64.0 s. Keep it between 65 and 90.")
            return dict(tiktok=70000)
        self.cli.side_effect = reply
        with patch.object(series, "build", side_effect=build):
            folder = self.trial(shots=self.shots, media=self.root, render=True)
        self.assertEqual(built, ["The door", "The second door"])
        first, second = (call.kwargs["input"] for call in self.cli.call_args_list)
        self.assertTrue(second.startswith(first))
        for words in ('"title": "The door"', "The tiktok cut runs 64.0 s."):
            self.assertNotIn(words, first)
            self.assertIn(words, second)
        self.assertEqual([json.loads((folder / name).read_text())["title"] for name in ("answer-1.md", "answer.md")], built)
        self.assertEqual((folder / "prompt-2.md").read_text(), second)
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "rendered")

    def test_the_brief_says_what_fits_and_leaves_out_shots_no_line_could(self):
        blink = dict(id="blink", episode="S02E04", start=70.5, available_ms=1084, description="A quick flash.")
        crafter.save(self.shots, dict(self.catalog, shots=[*self.catalog["shots"], blink, dict(blink, id="bang", original_ms=600)]))
        folder = crafter.prepare(SimpleNamespace(topic="Test brief", instructions=self.instructions, shots=self.shots, sources=None), self.runs)
        offered = {s["id"]: s.get("line_fits") for s in crafter.read_json(folder / "input.json")["shots"]}
        self.assertEqual(offered, dict(a=50, b=20, c=35, bang=5))  # The bang can still play its own sound.
        self.assertIn("line_fits is how many characters", (folder / "prompt.md").read_text())

    def test_an_answer_gets_three_goes_and_a_fault_on_this_mac_gets_one(self):
        self.answer = json.dumps(self.plan)
        for fault, asked in ((agent.Unusable("Still too short."), 3), (ValueError("Expected one local video."), 1), (OSError("The disk is full."), 1)):
            self.cli.reset_mock()
            with patch.object(series, "build", side_effect=fault), self.assertRaises(type(fault)):
                self.trial(shots=self.shots, media=self.root, render=True)
            self.assertEqual(self.cli.call_count, asked, fault)
            self.assertEqual(crafter.read_json(max(self.runs.iterdir(), key=lambda f: f.stat().st_mtime_ns) / "run.json")["status"], "failed")

    def test_brief_handed_to_another_agent_and_finished_later(self):
        args = SimpleNamespace(topic="Test brief", instructions=self.instructions, shots=self.shots, sources=None)
        folder = crafter.prepare(args, self.runs)
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "waiting")
        for local in ("S02E03", "42.125"):
            self.assertNotIn(local, (folder / "prompt.md").read_text())
        with self.assertRaisesRegex(ValueError, "Save the answer"):
            crafter.finish(folder)
        # Edits to the shot list after the brief went out must not move the chosen shots.
        crafter.save(self.shots, dict(self.catalog, shots=[]))
        (folder / "answer.md").write_text("Not a plan")
        with self.assertRaises(ValueError):
            crafter.finish(folder)
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "failed")
        (folder / "answer.md").write_text("```json\n" + json.dumps(self.plan, indent=1) + "\n```\n")
        crafter.finish(folder)
        self.assertEqual(crafter.read_json(folder / "run.json")["status"], "draft")
        with patch.object(series, "build", return_value={}) as build:
            crafter.finish(folder, self.root, True)
        self.assertEqual(build.call_args.args[0]["scenes"][0]["start"], 42.125)
        with self.assertRaisesRegex(ValueError, "already has its cuts"):
            crafter.finish(folder, self.root, True)
        self.cli.assert_not_called()

    def test_qa_findings_start_a_new_run_and_leave_the_first_alone(self):
        self.answer = json.dumps(self.plan)
        def build(script, media, output, limits):
            output.mkdir()
            (output / "youtube.mp4").write_bytes(b"cut")
            return {}
        with patch.object(series, "build", side_effect=build):
            first = self.trial(shots=self.shots, media=self.root, render=True, kind="One odd door", sound="narration")
        review = self.root / "review"
        review.mkdir()
        fault = dict(check="picture", severity="fix", start_ms=1200, end_ms=1900, scene_id="s1", problem="The door is cropped out.", fix="Show the full frame.")
        report = dict(platform="youtube", render_sha256=crafter.digest(first / "cuts" / "youtube.mp4"), findings=[fault])
        crafter.save(review / "run.json", dict(scenes=[dict(scene_id="s1", line="All quiet.", shot="An empty room.")]))
        crafter.save(review / "report.json", report)
        before = {p.name: p.read_bytes() for p in first.iterdir() if p.is_file()}
        second = crafter.revise(first, [review], self.runs)
        prompt = (second / "prompt.md").read_text()
        for text in ("The door is cropped out.", '"scene": "All quiet."', '"title": "The door"', "First direction."):
            self.assertIn(text, prompt)
        self.assertNotIn("42.125", prompt)
        meta = crafter.read_json(second / "run.json")
        self.assertEqual((meta["status"], meta["revises"], meta["kind"], meta["sound"]), ("waiting", first.name, "One odd door", "narration"))
        self.assertIn("Heart carries this one.", prompt)
        self.assertEqual((meta["rules"], prompt.count("## Output")), (dict(opening_ms=0), 1))
        self.assertEqual(crafter.read_json(second / "material.json"), self.catalog)
        self.assertEqual({p.name: p.read_bytes() for p in first.iterdir() if p.is_file()}, before)
        self.assertNotIn("was corrected", prompt)
        fixed = self.root / "fixed.json"
        crafter.save(fixed, dict(self.catalog, shots=[dict(self.catalog["shots"][0], description="The door, seen whole.")]
                                 + self.catalog["shots"][1:]))
        third = crafter.revise(first, [review], self.runs, fixed)
        prompt = (third / "prompt.md").read_text()
        self.assertIn("The door, seen whole.", prompt)
        self.assertIn("was corrected", prompt)
        self.assertEqual(crafter.read_json(third / "material.json"), crafter.read_json(fixed))
        self.assertEqual(crafter.read_json(first / "material.json"), self.catalog)
        for change in (dict(render_sha256="0"*64), dict(findings=[dict(fault, severity="note")])):
            crafter.save(review / "report.json", dict(report, **change))
            with self.assertRaises(ValueError):
                crafter.revise(first, [review], self.runs)

    def test_cli_failure_cannot_reuse_an_earlier_answer(self):
        first = self.trial()
        self.cli.side_effect = None
        self.cli.return_value = SimpleNamespace(returncode=1, stderr="Service unavailable")
        with self.assertRaises(ValueError):
            self.trial()
        second, = set(self.runs.iterdir()) - {first}
        self.assertEqual(crafter.read_json(second / "run.json")["status"], "failed")
        self.assertFalse((second / "answer.md").exists())
        self.assertEqual((first / "answer.md").read_text().strip(), self.answer)

    @patch.object(animate, "CUTS", dict(youtube=(500, 59000), tiktok=(500, 90000)))
    @patch.object(heart, "synthesize", voice)
    @patch.object(animate, "render")
    def test_animation_stages_evidence_for_both_previews_without_approval(self, render):
        sources = self.root / "sources.json"
        crafter.save(sources, NOTES)
        self.answer = json.dumps(SCRIPT)
        render.return_value = (self.root / "cut.mp4", 70)
        folder = self.trial(sources=sources, render=True)
        self.assertIn(NOTES["sources"][0]["sentences"][0], self.cli.call_args.kwargs["input"])
        self.assertEqual(crafter.read_json(folder / "cuts" / "sources.json"), NOTES)
        self.assertEqual(crafter.read_json(folder / "script.json"), SCRIPT)
        self.assertEqual([call.args[1:] for call in render.call_args_list],
                         [(cut, folder / "cuts") for cut in ("youtube", "tiktok")])
        self.assertFalse((folder / "cuts" / "approval.json").exists())


if __name__ == "__main__":
    unittest.main()
