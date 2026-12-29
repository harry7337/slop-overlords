from array import array
import copy
import json
from math import sin, tau
from pathlib import Path
from random import Random
import re
import tempfile
import unittest
from unittest.mock import patch
import wave

from studio import animate, heart, roughcut, toon

STORY = Path(__file__).resolve().parents[1] / "examples" / "pig_war.json"


def voice(lines, folder, speed=None):
    """A buzz as long as each line would take to say, with a rest after each sentence."""
    for i, line in enumerate(lines):
        pcm = array("h")
        for sentence in re.split(r"(?<=[.!?]) ", line):
            pcm.extend(int(9000*sin(n*.05)) for n in range(len(sentence)*1350))
            pcm.extend([0]*(heart.RATE*heart.PAUSE_MS//1000))
        with wave.open(str(folder / f"{i}.wav"), "wb") as out:
            out.setparams((1, 2, heart.RATE, 0, "NONE", ""))
            out.writeframes(pcm.tobytes())


class AnimateTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(STORY.read_text(encoding="utf-8"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        patcher = patch.object(heart, "synthesize", voice)
        patcher.start()
        self.addCleanup(patcher.stop)
        music = patch.object(animate, "MUSIC", self.folder / "fixture.wav")
        music.start()
        self.addCleanup(music.stop)

    def noise_bed(self, seconds):
        """A non-musical, stereo noise recording at a different sample rate."""
        with wave.open(str(animate.MUSIC), "wb") as out:
            out.setparams((2, 2, 16000, 0, "NONE", ""))
            out.writeframes(Random(19).randbytes(round(64000 * seconds)))

    def test_music_sits_below_voice_and_fades_without_changing_duration(self):
        rate = heart.RATE
        voice = array("h", Random(10).randbytes(8*rate))
        voice = array("h", (v//9 for v in voice))
        for seconds in (.5, 6):
            with self.subTest(seconds=seconds), tempfile.TemporaryDirectory() as tmp:
                self.noise_bed(seconds)
                mix = voice[:]
                under = animate._add_music(mix, Path(tmp))
                self.assertTrue(-19 < under < -14, under)
                self.assertEqual(len(mix), len(voice))
                bed = [m-v for m, v in zip(mix, voice)]
                self.assertEqual((bed[0], bed[-1]), (0, 0))
                middle = bed[rate:2*rate]
                ratio = sum(v*v for v in middle)/sum(v*v for v in voice[rate:2*rate])
                self.assertTrue(.015 < ratio < .04, ratio)
                self.assertLessEqual(max(map(abs, bed)), 4096)
                self.assertLess(max(map(abs, bed[:240])), 60)
                self.assertLess(max(map(abs, bed[-240:])), 10)

    def test_a_tune_buried_in_bass_is_still_heard_on_a_phone(self):
        rate = heart.RATE
        tune = array("h", (round(6000*sin(tau*55*i/rate) + 300*sin(tau*523*i/rate)) for i in range(4*rate)))
        with wave.open(str(animate.MUSIC), "wb") as out:
            out.setparams((1, 2, rate, 0, "NONE", ""))
            out.writeframes(tune.tobytes())
        mix = array("h", (v//9 for v in array("h", Random(10).randbytes(8*rate))))
        under = animate._add_music(mix, self.folder)
        self.assertTrue(-24 < under < -12, under)

    def test_music_fallback_is_explicit_and_a_broken_recording_is_refused(self):
        mix = array("h", [100] * heart.RATE)
        with self.assertWarnsRegex(UserWarning, "narration and effects only"):
            self.assertIsNone(animate._add_music(mix, self.folder))
        self.assertEqual(set(mix), {100})
        animate.MUSIC.write_bytes(b"not a WAV")
        with self.assertRaisesRegex(ValueError, "animation.wav"):
            animate._add_music(mix, self.folder)

    def refuse(self, change, message):
        spec = copy.deepcopy(self.spec)
        change(spec)
        with self.assertRaisesRegex(ValueError, message):
            animate.validate(spec)

    def test_sample_story_is_valid_and_mistakes_are_named(self):
        animate.validate(self.spec)
        scene = lambda spec: spec["scenes"][0]
        self.refuse(lambda s: scene(s)["items"][2].update(at="a goat"), "Scene 1: the youtube line doesn't say “a goat”")
        self.refuse(lambda s: scene(s)["items"][2].update(at=1.4), "share from 0 to 1")
        self.refuse(lambda s: scene(s)["items"][2].update(colour="red"), "unknown item or setting in pig")
        self.refuse(lambda s: scene(s)["items"][0].update(look="wizard"), "unknown look")
        self.refuse(lambda s: scene(s).update(basis=" "), "what the line is based on")
        self.refuse(lambda s: scene(s).update(lines={"instagram": "Hi."}), "youtube, tiktok or both")
        self.refuse(lambda s: s["scenes"][2]["items"][0].update(geo=[0, 0]), "need a globe")
        self.refuse(lambda s: s.pop("charts"), "one of the story's charts")
        self.refuse(lambda s: s["scenes"][2]["stage"].update(land=[[0, 0]]), "one of the story's charts")
        self.refuse(lambda s: s.update(sources=[{"url": "http://example.com"}]), "https")

    def test_each_cut_gets_its_own_lines_scenes_and_items(self):
        short, long = (animate.scenes_for(self.spec, cut) for cut in animate.CUTS)
        self.assertLess(len(short), len(long))
        self.assertNotIn("whisky", [s["id"] for s in short])
        share = [next(s for s in cut if s["id"] == "share") for cut in (short, long)]
        self.assertEqual([sum(i.get("look") == "general" for i in s["items"]) for s in share], [0, 1])
        self.assertLess(animate.CUTS["youtube"][1], 60_000)
        self.assertGreater(animate.CUTS["tiktok"][0], 60_000)

    def test_a_cut_outside_its_platform_length_is_refused(self):
        spec = dict(self.spec, scenes=self.spec["scenes"][:2])
        for cut in animate.CUTS:
            with self.assertRaisesRegex(ValueError, f"The {cut} cut runs"):
                animate.plan(spec, cut, self.folder)

    def test_cues_land_while_their_words_are_on_screen(self):
        captions = [dict(start_ms=0, end_ms=1000, text="Small problem."),
                    dict(start_ms=1000, end_ms=2500, text="There were\ntwo channels.")]
        self.assertEqual(animate.cue_time("Small", captions, 2500), 0)
        self.assertEqual(animate.cue_time("There", captions, 2500), 1000)
        self.assertTrue(1500 < animate.cue_time("two  Channels", captions, 2500) < 1900)
        self.assertEqual(animate.cue_time(.5, captions, 2500), 1250)

    def test_every_scene_draws_from_first_frame_to_last(self):
        with patch.object(animate, "CUTS", dict.fromkeys(animate.CUTS, (0, 10**6))):
            for cut in animate.CUTS:
                for row in animate.plan(self.spec, cut, self.folder):
                    scene = animate.Scene(row["scene"], row["captions"], row["frames"])
                    for i in range(9):
                        drawn = scene.draw((row["frames"]-1)/animate.FPS*i/8)
                        self.assertTrue(drawn)
                        self.assertFalse([d for d in drawn if re.search(r"nan|inf|e[-+]\d", d.split("}", 1)[0])])

    def test_globe_shows_the_side_that_faces_us(self):
        view = (-46, 42, 500, 830)
        x, y, seen = toon.project(view, -46, 42)
        self.assertEqual((round(x), round(y), seen), (540, 830, True))
        self.assertTrue(toon.project(view, 0, 51)[2])
        self.assertGreater(toon.project(view, 0, 51)[0], 540)
        self.assertFalse(toon.project(view, 134, -25)[2])
        pen = toon.Pen()
        toon.globe(pen, (-123, 47, 1500, 830), 0)
        self.assertLess(max(map(len, pen.items)), 60_000)

    def test_still_shapes_become_one_event_and_text_is_escaped(self):
        scene = dict(stage=dict(kind="burst", colours=["112233", "445566"]), stamp=r"{\fs900}HI",
                     items=[dict(kind="flag", x=500, y=500, enter="none")])
        text = animate._script(dict(scene=scene, frames=60, captions=[dict(start_ms=0, end_ms=2000, text="Hi")]))
        events = [e for e in text.splitlines() if e.startswith("Dialogue")]
        self.assertEqual(sum("112233"[4:]+"2211" in e for e in events), 1)
        self.assertNotIn(r"{\fs900}HI", text)
        self.assertIn("0:00:01.98", text)

    def test_years_large_numbers_and_money_are_spelled_out_for_the_voice(self):
        for line, said in {"In 1859, war.": "In eighteen fifty-nine, war.", "the 1920s": "the nineteen twenties",
                           "1905 or 1900": "nineteen oh five or nineteen hundred", "in 2024.": "in twenty twenty-four.",
                           "$1500, 1,859 and 2001": "1500 dollars, 1859 and 2001", "2,140 of 1,500,000.": "2140 of 1500000.",
                           "a £2.5 million film, €1": "a 2.5 million pound film, 1 euro", "12,13": "12,13"}.items():
            self.assertEqual(heart.spoken(line), said)

    def test_every_look_and_prop_draws_and_a_cue_can_start_a_move(self):
        items = [dict(kind="figure", look=look, x=500, y=600, enter="none") for look in sorted(toon.LOOKS)]
        items += [dict(kind=name, x=500, y=600, enter="none") for name in toon.PROPS]
        items += [dict(kind="emu", x=500, y=600, enter="none", hat=hat) for hat in ("bicorne", "crown", "bowler")]
        walk = dict(kind="emu", x=200, y=600, to=[800, 600], go="now", by=1, enter="none")
        spec = dict(self.spec, scenes=[dict(id="a", lines=dict.fromkeys(animate.CUTS, "Wait for it, then now it runs."),
                                            basis="Test.", stage=dict(kind="burst", colours=["112233", "445566"]), items=[*items, walk])])
        animate.validate(spec)
        scene = animate.Scene(animate.scenes_for(spec, "youtube")[0], [dict(start_ms=0, end_ms=3000, text="Wait for it, then now it runs.")], 90)
        self.assertGreater(len(scene.draw(1)), len(items))
        runner = scene.items[-1]
        self.assertTrue(1 < runner["go"] < 3)
        spec["scenes"][0]["items"] = [dict(walk, hat="fez")]
        with self.assertRaisesRegex(ValueError, "unknown flag or hat"):
            animate.validate(spec)

    def test_a_short_story_renders_with_picture_sound_and_subtitles(self):
        self.noise_bed(.5)
        spec = dict(self.spec, scenes=[dict(id="a", lines=dict(youtube="Oh no. A pig."), basis="Test.",
                                            stage=dict(kind="field"),
                                            items=[dict(kind="pig", x=500, y=600, at="A pig", sound="pop")])])
        with patch.object(animate, "CUTS", dict(youtube=(500, 9000))):
            animate.validate(spec)
            path, seconds = animate.render(spec, "youtube", self.folder)
        info = roughcut._run(["-i", str(path), "-f", "null", "-"], "unreadable").stderr
        self.assertRegex(info, r"1080x1920.*30 fps")
        self.assertIn("48000 Hz", info)
        self.assertRegex(info, "Duration: 00:00:0%d" % int(seconds))
        self.assertIn("A pig.", path.with_suffix(".srt").read_text())
        self.assertIsInstance(json.loads(path.with_suffix(".json").read_text())["music_db"], float)  # QA judges the level.


if __name__ == "__main__":
    unittest.main()
