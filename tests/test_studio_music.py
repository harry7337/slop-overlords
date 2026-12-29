"""Scout's own tunes and how they sit under a cut. The real player runs only where the local voice is set up."""
from array import array
import json
from math import log10, sin, tau
import os
from pathlib import Path
from random import Random
import tempfile
import unittest
from unittest.mock import patch

from studio import heart, music, tunes

RATE = heart.RATE


def hum(mood, seed, length, plays, tail):
    """A steady note wherever music may play, so other tests need neither NumPy nor a tune."""
    bed = array("h", bytes(2*length))
    for a, b in plays:
        bed[a:b] = array("h", (round(3000*sin(tau*700*i/RATE)) for i in range(b-a)))
    return bed


def level(samples):
    return 10*log10(max(1e-9, sum(v*v for v in samples)/max(1, len(samples))))


class MixTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.voice = array("h", (v//9 for v in array("h", Random(10).randbytes(2*12*RATE))))

    def under(self, compose=hum, **options):
        mix = self.voice[:]
        with patch.object(music, "compose", side_effect=compose) as made:
            db = music.add(mix, "hop", "A story", self.folder, **options)
        return db, array("h", (m-v for m, v in zip(mix, self.voice))), made

    def test_music_sits_under_the_voice_at_the_level_a_phone_plays(self):
        db, bed, _ = self.under()
        self.assertAlmostEqual(db, music.UNDER_DB, delta=.3)
        self.assertAlmostEqual(level(bed)-level(self.voice), music.UNDER_DB, delta=1.5)
        self.assertFalse(list(self.folder.iterdir()))

    def test_one_loud_hit_is_held_back(self):
        def spiky(*args):
            bed = array("h", bytes(2*args[2]))
            bed[1000:1010] = array("h", [32000]*10)
            return bed
        _, bed, _ = self.under(spiky)
        self.assertLessEqual(max(map(abs, bed)), music.PEAK)

    def test_the_shows_own_sound_and_the_breath_before_the_last_line_have_no_music(self):
        quiet, turn = [(3*RATE, 5*RATE)], 10*RATE
        db, bed, made = self.under(quiet=quiet, turn=turn)
        self.assertFalse(any(bed[3*RATE:5*RATE]))
        self.assertFalse(any(bed[turn-music.REST:turn]))
        self.assertTrue(any(bed[:3*RATE]) and any(bed[5*RATE:turn-music.REST]) and any(bed[turn:]))
        self.assertAlmostEqual(db, music.UNDER_DB, delta=.3)
        self.assertEqual(made.call_args.args[3], [(0, 3*RATE), (5*RATE, turn-music.REST), (turn, 12*RATE)])

    def test_too_short_a_gap_stays_quiet_and_a_cut_without_room_says_so(self):
        second = RATE
        self.assertEqual(music.spans(9*second, [(4*second, 5*second), (6*second, 7*second)]), [(0, 4*second), (7*second, 9*second)])
        self.assertEqual(music.spans(second, []), [(0, second)])
        self.assertEqual(music.spans(9*second, [(5*second, 7*second)], 7*second), [(0, 5*second), (7*second, 9*second)])
        db, bed, made = self.under(quiet=[(0, 12*RATE)])
        self.assertIsNone(db)
        self.assertFalse(any(bed))
        made.assert_not_called()


class MoodTests(unittest.TestCase):
    def test_a_script_picks_its_mood_and_a_wrong_one_names_the_choices(self):
        self.assertEqual(music.choose(dict(title="Any", music="caper"), "caper"), "caper")
        for wrong in ("polka", 3, ["hop"], ""):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "Choose from sneak, hop.*tender"):
                music.check(wrong)
        text = music.menu("hop")
        self.assertTrue(all(name in text for name in music.MOODS))
        self.assertIn("last video used hop", text)

    def test_without_one_the_story_decides_and_the_last_video_is_avoided(self):
        story = dict(title="The Pig War", tone="playful")
        first = music.choose(story)
        self.assertEqual(music.choose(dict(story, title="The Pig War · TikTok")), first)  # Both cuts share it.
        self.assertNotEqual(music.choose(story, avoid=first), first)
        self.assertGreater(len({music.choose(dict(story, title=str(n))) for n in range(40)}), 4)
        self.assertIn(music.choose(dict(title="A funeral", tone="playful")), ("tender", "ticking"))

    def test_the_latest_mood_comes_from_another_story(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(music, "RECORDS", [(Path(tmp), "*/*.json")]):
            self.assertIsNone(music.latest())
            for age, (title, mood) in enumerate((("Now · TikTok", "hop"), ("Before · TikTok", "march"), ("Old", "sneak"))):
                path = Path(tmp) / str(age) / "tiktok.json"
                path.parent.mkdir()
                path.write_text(json.dumps(dict(title=title, music=mood)))
                os.utime(path, (1000-age, 1000-age))
            (Path(tmp) / "0" / "youtube.json").write_text("[]")
            self.assertEqual(music.latest(), "hop")
            self.assertEqual(music.latest("Now"), "march")


@unittest.skipUnless((heart.HOME / "bin/python").is_file(), "Needs the local voice environment")
class TuneTests(unittest.TestCase):
    def tune(self, mood, seed=1, seconds=24, plays=None):
        length = seconds*RATE
        return music.compose(mood, seed, length, plays or [(0, length)], 1.2)

    def test_every_mood_is_different_audible_and_unclipped(self):
        made = {mood: self.tune(mood) for mood in music.MOODS}
        self.assertGreaterEqual(len(made), 6)
        self.assertEqual(len({bytes(bed) for bed in made.values()}), len(made))
        for mood, bed in made.items():
            with self.subTest(mood):
                self.assertTrue(8000 < max(map(abs, bed)) < 32000)
                seconds = [level(bed[i:i+2*RATE]) for i in range(0, len(bed)-2*RATE, RATE)]
                self.assertGreater(min(seconds), 45)  # No dead stretch.
                self.assertGreater(max(seconds)-min(seconds), 3)  # It grows and rests.

    def test_the_same_story_repeats_exactly_and_another_differs(self):
        first = self.tune("hop")
        self.assertEqual(first, self.tune("hop"))
        self.assertNotEqual(first, self.tune("hop", seed=2))

    def test_the_tune_stops_and_comes_back(self):
        plays = [(0, 9*RATE), (11*RATE, 24*RATE)]
        bed = self.tune("chase", plays=plays)
        self.assertFalse(any(bed[9*RATE:11*RATE]))
        self.assertGreater(level(bed[8*RATE:8*RATE+RATE//2]), 45)
        self.assertGreater(level(bed[11*RATE:12*RATE]), 45)

    def test_any_length_can_be_scored(self):
        for seconds in (1, 5, 180):
            self.assertEqual(len(self.tune("tender", seconds=seconds)), seconds*RATE)

    def test_a_missing_voice_environment_is_explained(self):
        with patch.object(heart, "HOME", Path("/nowhere")), self.assertRaisesRegex(ValueError, "README"):
            self.tune("hop")


class LayoutTests(unittest.TestCase):
    def test_a_long_tune_opens_changes_rests_and_returns(self):
        for bars in range(2, 130, 2):
            parts = tunes.layout(bars)
            self.assertEqual(sum(n for _, n in parts), bars)
            if bars >= 16:
                names = [name for name, _ in parts]
                self.assertEqual((names[0], names[-2:]), ("intro", ["break", "return"]))
                self.assertTrue({"A", "B"} <= set(names))


if __name__ == "__main__":
    unittest.main()
