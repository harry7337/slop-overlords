"""Send clean and deliberately flawed synthetic cuts through QA. No model, microphone or network."""
from array import array
import json
from math import pi, sin
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from scout.storage import ffmpeg
from studio import agent, qa, roughcut, vertical

LINES = [(0, 1500, "He locks it twice."), (1500, 2900, "Watch the\ncat."), (3900, 5000, "She has a key.")]


def cue(start, end, text):
    return dict(start_ms=start, end_ms=end, text=text)


def spoken(cues, shift=0, drop=(), swap={}):
    """Words as the transcriber reports them, evenly spread over each subtitle."""
    out = []
    for c in cues:
        words = [w for w in c["text"].split()]
        step = (c["end_ms"]-c["start_ms"]) // len(words)
        out += [dict(text=swap.get(w, w), start_ms=c["start_ms"]+i*step+shift, end_ms=c["start_ms"]+(i+1)*step+shift, confidence=1)
                for i, w in enumerate(words) if w not in drop]
    return out


def lettering(text, x=200, y=740, w=500, h=40):
    return dict(text=text, confidence=1, box=dict(x=x, y=y, w=w, h=h))


CUES = [cue(*line) for line in LINES]


LOOK = qa.look  # The tests below replace it.


class ListeningTests(unittest.TestCase):
    def compare(self, heard, beats=(), cues=CUES):
        return [(f["check"], f["severity"]) for f in qa.compare(cues, heard, beats, 5000)]

    def test_numbers_and_apostrophes_match_however_they_are_written(self):
        for a, b in (("In 1932, a fifty-year-old", "in nineteen thirty two a 50-year-old"), ("His kid's 2,140 birds", "his kids 2140 birds"),
                     ("Twenty thousand emus", "20,000 emus"), ("Zero", "0"), ("Thirty percent of it", "30% of it")):
            self.assertEqual(qa.words(a), qa.words(b))

    def test_clean_reading_and_small_slips_need_no_fix(self):
        self.assertEqual(self.compare(spoken(CUES)), [])
        self.assertEqual(self.compare(spoken(CUES, drop=("a",))), [])
        self.assertEqual(self.compare(spoken(CUES, swap={"locks": "lox"})), [])
        self.assertEqual(self.compare(spoken(CUES, swap={"key.": "banjo."})), [("narration", "note")])

    def test_dropped_phrase_drifting_subtitle_and_unwritten_speech(self):
        self.assertEqual(self.compare(spoken(CUES[:2])), [("narration", "fix")])
        self.assertEqual(self.compare(spoken(CUES, shift=-900)), [("subtitles", "fix")]*3)
        many = [cue(i*1000, i*1000+1000, w) for i, w in enumerate("one two three four five six seven eight".split())]
        slipped, = qa.compare(many, spoken(many, shift=900), [], 9000)
        self.assertIn("8 subtitles run about 0.9 s before the voice", slipped["problem"])
        chatter = [dict(text=w, start_ms=3000+i*200, end_ms=3200+i*200, confidence=1) for i, w in enumerate("get out of here".split())]
        heard = sorted(spoken(CUES)+chatter, key=lambda h: h["start_ms"])
        self.assertEqual(self.compare(heard), [("subtitles", "fix")])
        self.assertEqual(self.compare(heard, [[2900, 3900]]), [])  # The show's own sound has no subtitle by design.

    def test_a_word_heard_in_the_pause_before_it_is_not_a_late_subtitle(self):
        def tone(volume, ms):
            return [int(volume*sin(2*pi*440*i/qa.RATE)) for i in range(qa.RATE*ms//1000)]
        early = spoken(CUES[:2]) + spoken(CUES[2:], shift=-750)
        music_then_voice = array("h", tone(8000, 2900) + tone(400, 1000) + tone(8000, 1100))
        already_talking = array("h", tone(8000, 5000))
        self.assertEqual(qa.compare(CUES, early, [], 5000, music_then_voice), [])
        self.assertEqual(len(qa.compare(CUES, early, [], 5000, already_talking)), 1)

    def test_an_actor_who_pauses_after_a_word_has_no_early_subtitle(self):
        def tone(volume, ms):
            return [int(volume*sin(2*pi*440*i/qa.RATE)) for i in range(qa.RATE*ms//1000)]
        line = [CUES[0], cue(2000, 4500, "I am sorry, dear.")]
        heard = spoken(CUES[:1]) + [dict(text=w, start_ms=3200+i*300, end_ms=3500+i*300, confidence=1) for i, w in enumerate("I am sorry, dear.".split())]
        opening = tone(8000, 1500) + tone(0, 500)
        paused, silent = (array("h", opening + first + tone(8000, 1800)) for first in (tone(8000, 250) + tone(0, 950), tone(0, 1200)))
        self.assertEqual(qa.compare(line, heard, [[1900, 5000]], 5000, paused), [])
        for beats, words, samples in (([[1900, 5000]], heard, silent),  # Nobody speaks when the subtitle appears.
                                      ([], heard, paused),  # Heart's lines are timed from Heart's own voice.
                                      ([[1900, 5000]], [*heard[:-4], dict(text="Hmm", start_ms=2000, end_ms=2250, confidence=1), *heard[-4:]], paused)):
            self.assertIn("“I am sorry, dear.” appears 1.2 s before it is spoken.", [f["problem"] for f in qa.compare(line, words, beats, 5000, samples)])

    def test_the_shows_own_dialogue_is_compared_more_gently(self):
        garbled = dict(locks="ferry", it="boat", twice="harbour")
        words = [cue(0, 1500, "He locks it twice again."), CUES[1], CUES[2]]
        self.assertEqual(self.compare(spoken(words, swap=dict(garbled, **{"again.": "sea"})), cues=words), [("narration", "fix")])
        self.assertEqual(self.compare(spoken(words, swap=dict(garbled, **{"again.": "sea"})), [[0, 1500]], words), [("narration", "note")])
        self.assertEqual(self.compare(spoken(words[1:]), [[0, 1500]], words), [("narration", "note")])
        self.assertEqual(self.compare(spoken(CUES, shift=-900), [[0, 5000]]), [("subtitles", "fix")]*3)  # A late subtitle is still a fault.

    def test_dialogue_is_not_taken_for_the_narration_or_judged_shot_by_shot(self):
        def scene(a, b, original, joined=False):
            return dict(start_ms=a, end_ms=b, original=original, joined=joined)
        scenes = [scene(0, 1000, False), scene(1000, 2000, True), scene(2000, 3000, True, True), scene(3000, 4000, True), scene(4000, 5000, False)]
        self.assertEqual(qa.takes(scenes), [[1000, 3000], [3000, 4000]])
        self.assertEqual(qa.takes([{k: v for k, v in s.items() if k != "joined"} for s in scenes[:2]]), [[1000, 2000]])  # From an older cut.

        def tone(volume, ms):
            return [int(volume*sin(2*pi*440*i/qa.RATE)) for i in range(qa.RATE*ms//1000)]
        # Loud dialogue with subtitles, then a silent look, beside a quiet narrator.
        samples = array("h", tone(3000, 1000) + tone(20000, 1000) + tone(0, 1000) + tone(3000, 2000))
        subtitles = [cue(0, 1000, "Watch this."), cue(1000, 1400, "Get out!"), cue(1400, 1700, "Now!"), cue(1700, 2000, "Go!")]
        fault, = qa.loudness_of([[1000, 3000]], samples, subtitles)
        self.assertIn("louder than the narration", fault["problem"])
        self.assertEqual(qa.loudness_of([[0, 5000]], samples, subtitles), [])  # Nobody narrates, so there is nothing to compare.

    def test_original_sound_must_sit_near_the_narration(self):
        def tone(volume, ms):
            return [int(volume*sin(2*pi*440*i/qa.RATE)) for i in range(qa.RATE*ms//1000)]
        for volume, faults in ((6000, 0), (300, 1), (30000, 1), (0, 1)):
            samples = array("h", tone(8000, 2900) + tone(volume, 1000) + tone(8000, 1100))
            self.assertEqual(len(qa.loudness_of([[2900, 3900]], samples, CUES)), faults, volume)
        self.assertEqual(qa.pauses(CUES), [])
        self.assertEqual(qa.pauses([CUES[0], CUES[2]]), [[1500, 3900]])


class ReadingTests(unittest.TestCase):
    def test_music_must_be_heard_but_stay_under_the_voice(self):
        for render, faults in (({}, []), (dict(music_db=-12.2), []), (dict(music_db=None), ["note"]),
                               (dict(music_db=-35.1), ["fix"]), (dict(music_db=-6), ["fix"])):
            self.assertEqual([f["severity"] for f in qa.music_under(render, 5000)], faults, render)

    def test_subtitle_file_order_pace_and_end(self):
        self.assertEqual(qa.reading(CUES, 5000), [])
        self.assertEqual([f["severity"] for f in qa.reading([cue(0, 900, "a"), cue(800, 1200, "b"), cue(1200, 9000, "c")], 5000)], ["fix"]*2)
        self.assertEqual([f["severity"] for f in qa.reading([cue(0, 500, "Far too many words to read")], 5000)], ["note"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cut.srt"
            path.write_text("1\n00:00 --> 00:02\nBroken\n")
            with self.assertRaises(ValueError):
                qa.cues(path)

    def test_burned_in_subtitles_must_be_legible_and_clear_of_faces(self):
        face = dict(x=400, y=700, w=200, h=100)
        for frame, faults in ((dict(text=[lettering("He locks it twice.")], faces=[dict(face, y=300)]), 0),
                              (dict(text=[lettering("EXIT")], faces=[]), 1), (dict(text=[], faces=[]), 1),
                              (dict(text=[lettering("He locks it twice.")], faces=[face]), 1),
                              (dict(text=[lettering("He locks it twice.", w=790)], faces=[]), 1)):
            self.assertEqual(len(qa.on_screen(CUES[:1], [frame])), faults, frame)

    def test_the_show_name_in_the_header_is_not_mistaken_for_a_subtitle(self):
        header, low = lettering("Breaking Bad", x=369, y=98, w=268, h=25), lettering("Breaking Bad.", y=782)
        behind, under = dict(x=559, y=322, w=144, h=81), dict(x=400, y=700, w=200, h=150)
        for text, words, face, faults in (("parent in all of\nBreaking Bad.", [header, lettering("parent in all of", y=737), low], behind, 0),
                                          ("parent in all of\nBreaking Bad.", [header, lettering("parent in all of", y=737), low], under, 1),
                                          ("Breaking Bad.", [header, low], behind, 0), ("Breaking Bad.", [low, header], under, 1),
                                          ("parent in all of\nBreaking Bad.", [header, low], behind, 1)):
            self.assertEqual(len(qa.on_screen([cue(0, 1500, text)], [dict(text=words, faces=[face])])), faults, (text, face))


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.answer = dict(first_notice="The cat.", checks=dict(picture="pass", story="pass"), findings=[], limitations=[])
        self.fault = qa.finding("picture", "fix", 100, 900, "The ring sits on the lamp.", "Move it to the cat.")

    def test_only_a_complete_consistent_answer_counts(self):
        self.assertEqual(qa.judge(self.answer, 5000, True), dict(picture="pass", story="pass"))
        self.assertEqual(qa.judge(self.answer, 5000, False)["picture"], "missing")  # No frames, no picture check.
        good = dict(self.answer, checks=dict(picture="fix", story="pass"), findings=[self.fault])
        self.assertEqual(qa.judge(good, 5000, True)["picture"], "fix")
        for bad in (dict(self.answer, approved=True), dict(self.answer, checks=dict(picture="pass")),
                    dict(self.answer, findings=[self.fault]), dict(good, findings=[]),
                    dict(good, findings=[dict(self.fault, end_ms=9000)]), dict(good, findings=[dict(self.fault, start_ms=900)]),
                    dict(good, findings=[dict(self.fault, check="budget")]), dict(good, findings=[dict(self.fault, fix=" ")]),
                    dict(self.answer, first_notice="")):
            with self.subTest(bad), self.assertRaises(ValueError):
                qa.judge(bad, 5000, True)

    def test_status_never_passes_with_a_fault_a_gap_or_a_changed_file(self):
        done = dict.fromkeys(qa.CHECKS, "pass")
        self.assertEqual(qa.status(done), "pass")
        self.assertEqual(qa.status(done, stale=True), "incomplete")
        self.assertEqual(qa.status(dict(done, story="missing")), "incomplete")
        self.assertEqual(qa.status(dict(done, story="missing", file="fix")), "revise")


class CutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            ffmpeg()
        except DiscoveryError as exc:
            raise unittest.SkipTest(str(exc))
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.master = Path(tmp.name)
        # Two seconds of black and silence in the second cut.
        for name, picture, sound in (("clean", "null", "anull"),
                                     ("flawed", "drawbox=t=fill:c=black:enable='between(t,2,4)'", "volume=0:enable='between(t,2,4)'")):
            roughcut._run(["-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=24:d=5", "-f", "lavfi", "-i", "sine=f=300:r=48000:d=5",
                           "-vf", picture, "-af", f"loudnorm=I=-14:TP=-1.5,asetnsamples=1024,{sound}", "-c:v", "libx264", "-preset", "ultrafast",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.master / f"{name}.mp4")], "Couldn't make the test cut.")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runs = self.root / "runs"
        self.video = self.root / "youtube.mp4"
        self.heard, self.seen = spoken(CUES), None
        for name, value in (("hear", lambda wav: self.heard), ("look", self.look),
                            ("LENGTHS", dict(youtube=(4000, 6000), tiktok=(65000, 90000)))):
            patcher = patch.object(qa, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.place("clean")

    def look(self, frames):
        self.assertTrue(all(Path(f).is_file() for f in frames))
        return [dict(text=[lettering(line) for line in c["text"].split("\n")], faces=[]) for c in CUES], "look"

    def place(self, name):
        self.video.write_bytes((self.master / f"{name}.mp4").read_bytes())
        self.video.with_suffix(".srt").write_text("".join(
            f"{i+1}\n{vertical._clock(c['start_ms'])} --> {vertical._clock(c['end_ms'])}\n{c['text']}\n\n" for i, c in enumerate(CUES)))
        vertical.record(self.video, "The door", [
            dict(scene_id=f"s{i}", start_ms=a, end_ms=b, line=line, original=not line, shot="A door.", marks=marks)
            for i, (a, b, line, marks) in enumerate([
                (0, 1500, "He locks it twice.", [dict(kind="ring", start_ms=200, end_ms=900)]), (1500, 2900, "Watch the cat.", []),
                (2900, 3900, "", []), (3900, 5000, "She has a key.", [])])], "ep", 1)

    def answer(self, folder, **changes):
        qa.save(folder / "answer.md", dict(dict(first_notice="The cat.", checks=dict(picture="pass", story="pass"),
                                                findings=[], limitations=[]), **changes))

    def test_clean_cut_waits_for_the_reviewer_then_passes(self):
        folder = qa.prepare(self.video, True, root=self.runs)
        report = qa.read(folder / "report.json")
        self.assertEqual((report["status"], report["findings"]), ("incomplete", []))
        prompt = (folder / "prompt.md").read_text()
        self.assertIn("sheet-1.jpg", prompt)
        self.assertTrue((folder / "marks-1.jpg").is_file())
        self.assertNotIn(str(self.root), prompt)
        self.assertFalse((folder / "voice.wav").exists())
        with self.assertRaisesRegex(ValueError, "Save the review"):
            qa.finish(folder)
        self.answer(folder)
        report = qa.read(qa.finish(folder) / "report.json")
        self.assertEqual((report["status"], report["episode_id"], report["revision"]), ("pass", "ep", 1))
        self.assertEqual(report["render_sha256"], qa.digest(self.video))
        # A corrected answer replaces the last one instead of adding to it.
        self.answer(folder, checks=dict(picture="fix", story="pass"),
                    findings=[qa.finding("picture", "fix", 1600, 2000, "The cat is hidden.", "Move the subtitle.")])
        for _ in range(2):
            report = qa.read(qa.finish(folder) / "report.json")
        self.assertEqual((report["status"], [f["scene_id"] for f in report["findings"]]), ("revise", ["s1"]))
        self.assertIn("The cat is hidden.", (folder / "report.md").read_text())

    def test_one_file_for_both_platforms_gets_one_review_at_the_tiktok_length(self):
        for suffix in (".mp4", ".srt", ".json"):
            (self.root / f"tiktok{suffix}").write_bytes(self.video.with_suffix(suffix).read_bytes())
        self.assertEqual(len(qa.find(self.root)), 2)  # The publisher still writes a post for each.
        only, = qa.unique(qa.find(self.root))
        self.assertEqual(only.name, "tiktok.mp4")
        for video in (only, self.video):
            report = qa.read(qa.prepare(video, root=self.runs) / "report.json")
            self.assertEqual(report["platform"], "tiktok")
            self.assertIn("The tiktok cut runs 5.0 s, outside 65–90 s.", [f["problem"] for f in report["findings"]])
        only.write_bytes(b"another cut")
        self.assertEqual(len(qa.unique(qa.find(self.root))), 2)
        self.assertEqual(qa.read(qa.prepare(self.video, root=self.runs) / "report.json")["platform"], "youtube")

    def test_frames_stay_here_unless_asked_for(self):
        folder = qa.prepare(self.video, root=self.runs)
        self.assertNotIn("sheet-1.jpg", (folder / "prompt.md").read_text())
        self.assertEqual(qa.read(folder / "run.json")["frames"], [])
        self.answer(folder)
        self.assertEqual(qa.read(qa.finish(folder) / "report.json")["status"], "incomplete")

    def test_recut_during_review_leaves_it_incomplete(self):
        folder = qa.prepare(self.video, True, root=self.runs)
        self.answer(folder)
        self.place("flawed")
        report = qa.read(qa.finish(folder) / "report.json")
        self.assertEqual(report["status"], "incomplete")
        self.assertIn("changed after this review", report["limitations"][-1])

    def test_blank_picture_silence_and_wrong_length_are_found_and_timed(self):
        self.place("flawed")
        with patch.object(qa, "LENGTHS", dict(youtube=(20000, 59000))):
            report = qa.read(qa.prepare(self.video, root=self.runs) / "report.json")
        self.assertEqual(report["status"], "revise")
        found = {f["problem"].split()[2]: f for f in report["findings"] if f["severity"] == "fix"}
        self.assertEqual({"cut", "area", "2.0"} - set(found), set(), found)
        for key in ("area", "2.0"):
            self.assertAlmostEqual(found[key]["start_ms"], 2000, delta=80)
            self.assertAlmostEqual(found[key]["end_ms"], 4000, delta=80)

    def test_a_stuck_reader_falls_back_to_the_plainer_one_and_says_so(self):
        for stuck, used, calls in ((True, "fast", [("look",), ("look", "fast")]), (False, "look", [("look",), ("look",)])):
            made = []
            def senses(*args, lines=(), timeout=240):
                made.append(args)
                return None if stuck and args == ("look",) else [dict(text=[], faces=[])]*len(lines)
            with patch.object(qa, "_senses", senses):
                seen, reader = LOOK(["a", "b"])
            self.assertEqual((len(seen), reader, made), (2, used, calls))
        with patch.object(qa, "_senses", return_value=None):
            self.assertEqual((LOOK(["a"]), qa.faces(["a"])), ((None, None), None))
        with patch.object(qa, "_senses", return_value=[dict(text=[], faces=["one"]), dict(text=[], faces=[])]):
            self.assertEqual((qa.faces(["a", "b"]), qa.faces(["a"])), ([["one"], []], None))
        with patch.object(qa, "look", lambda frames: (self.look(frames)[0], "fast")):
            report = qa.read(qa.prepare(self.video, True, root=self.runs) / "report.json")
        self.assertEqual((report["checks"]["subtitles"], report["findings"]), ("pass", []))
        self.assertIn("plainer reader", " ".join(report["limitations"]))

    def test_what_the_plainer_reader_misses_goes_to_the_reviewer(self):
        def miss(frames):
            seen = self.look(frames)[0]
            seen[0]["text"] = [lettering("smudge")]
            return seen, "fast"
        with patch.object(qa, "look", miss):
            folder = qa.prepare(self.video, True, root=self.runs)
            alone = qa.read(qa.prepare(self.video, False, root=self.runs) / "report.json")
        report = qa.read(folder / "report.json")
        self.assertEqual([(f["check"], f["severity"]) for f in report["findings"]], [("subtitles", "note")])
        self.assertEqual((report["checks"]["subtitles"], alone["checks"]["subtitles"]), ("pass", "missing"))
        self.assertTrue((folder / "subtitles-1.jpg").is_file())
        self.assertIn("subtitles-1.jpg", (folder / "prompt.md").read_text())
        self.answer(folder, findings=[dict(check="subtitles", severity="fix", start_ms=0, end_ms=900, problem="Smeared.", fix="Move it.")])
        self.assertEqual(qa.read(qa.finish(folder) / "report.json")["checks"]["subtitles"], "fix")

    def test_missing_tools_or_scene_list_are_reported_as_gaps(self):
        self.heard = None
        self.video.with_suffix(".json").write_text(json.dumps(dict(render_sha256="old", scenes=[1])))
        with patch.object(qa, "look", return_value=(None, None)):
            folder = qa.prepare(self.video, True, root=self.runs)
        self.answer(folder)
        report = qa.read(qa.finish(folder) / "report.json")
        self.assertEqual((report["status"], report["checks"]["narration"], report["checks"]["subtitles"]), ("incomplete", "missing", "missing"))
        self.assertIn("No scene list", " ".join(report["limitations"]))

    def test_reviewer_outage_keeps_the_brief_and_local_checks(self):
        folder = qa.prepare(self.video, True, root=self.runs)
        with patch.object(agent, "shutil") as tools, patch.object(agent, "subprocess") as cli:
            tools.which.return_value = "codex"
            cli.run.return_value = SimpleNamespace(returncode=1, stderr="Usage limit")
            with self.assertRaisesRegex(ValueError, "--finish"):
                agent.ask("Brief", folder, [folder / "sheet-1.jpg"])
            argv = cli.run.call_args.args[0]
        self.assertEqual(argv[argv.index("--image")+1], str(folder / "sheet-1.jpg"))
        self.assertEqual(argv[-1], "-")
        self.assertEqual(qa.read(folder / "report.json")["status"], "incomplete")

    def test_finds_a_pair_and_refuses_a_cut_without_subtitles(self):
        self.assertEqual(qa.find(self.root), [self.video])
        self.video.with_suffix(".srt").unlink()
        with self.assertRaises(ValueError):
            qa.prepare(self.video, root=self.runs)
        with self.assertRaises(ValueError):
            qa.find(self.runs.parent / "missing")


if __name__ == "__main__":
    unittest.main()
