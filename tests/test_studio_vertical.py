"""Vertical edits, subtitle timing and real miniature 1080 × 1920 renders, all offline."""
from array import array
from copy import deepcopy
from pathlib import Path
from random import Random
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from scout.model import DiscoveryError
from scout.storage import ffmpeg
from studio import demo, heart, music, vertical
from studio.store import Conflict, Store
from tests.test_studio import fields as scene_fields
from tests.test_studio_music import hum

SPEECH = {}  # Line -> milliseconds of synthetic speech before Heart's closing pause.


def fake_voice(lines, folder, speed=None):
    for i, line in enumerate(lines):
        with wave.open(str(folder / f"{i}.wav"), "wb") as wav:
            wav.setparams((1, 2, heart.RATE, 0, "NONE", ""))
            wav.writeframes(Random(10).randbytes(48 * SPEECH.get(line, 700)))
            wav.writeframes(bytes(48 * heart.PAUSE_MS))


def ring(**changes):
    return dict(kind="ring", start_ms=0, end_ms=500, x=200, y=200, to_x=800, to_y=200, **changes)


class CueTests(unittest.TestCase):
    def check(self, **changes):
        vertical.validate(dict(deepcopy(vertical.DEFAULT), **changes), 2000, 1000)

    def test_only_complete_ordered_edits_inside_the_scene_are_saved(self):
        line = dict(start_ms=0, end_ms=2000, text="One line\nand another")
        self.check(captions=[line], marks=[ring()], framing="fill", position="top")
        self.check(captions=[])
        for bad in (dict(framing="zoom"), dict(pan_x=1001), dict(pan_y=1.5), dict(position="left"),
                    dict(extra=1), dict(marks=None), dict(marks=[ring()] * 13),
                    dict(marks=[ring(), ring()]),               # Overlap
                    dict(marks=[dict(ring(), end_ms=1001)]),    # A mark can't outlast the footage
                    dict(marks=[dict(ring(), kind="star")]), dict(marks=[dict(ring(), to_x=-1)]),
                    dict(captions=[dict(line, end_ms=2001)]), dict(captions=[dict(line, end_ms=49)]),
                    dict(captions=[dict(line, text="a\nb\nc")]), dict(captions=[dict(line, text=" ")]),
                    dict(captions=[dict(line, text="x" * 31)]), dict(captions=[dict(line, start_ms=True)])):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.check(**bad)

    def test_a_label_is_short_and_stays_clear_of_the_subtitles(self):
        self.check(label="2004 film")
        for framing in ("square", "fill"):
            self.check(label="2004 film", framing=framing)
        for bad in ("", " ", "x"*25, "two\nlines", 2004):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.check(label=bad)
        with self.assertRaises(ValueError):
            self.check(label="2004 film", position="top")
        scene = dict(duration_ms=1000, shot_ms=1000, diagram=None, captions=[])
        drawn = vertical._overlays(dict(work="Test show", scenes=[dict(vertical=dict(vertical.DEFAULT, **s)) for s in (
            dict(label="2004 film", framing="fill"), dict(label="2026 series"), {}, dict(framing="square"), dict(label="Look up", framing="square"))]),
            dict(scenes=[dict(scene, start_ms=n*1000, end_ms=(n+1)*1000) for n in range(5)]))
        self.assertEqual([re.sub(r"\{.*?\}", "", line.split(",,", 1)[1].split(",", 4)[-1]) for line in drawn.splitlines() if ",Title," in line or ",Caption," in line],
                         ["2004 film", "2026 series", "Test show", "Look up"])  # A square leaves no room for the title.

    def test_nothing_sits_behind_the_apps_own_tabs(self):
        cue = dict(start_ms=0, end_ms=1000, text="Two lines\nup here")
        scene = dict(start_ms=0, end_ms=1000, duration_ms=1000, shot_ms=1000, captions=[cue])
        def heights(diagram=None, **changes):
            drawn = vertical._overlays(dict(work="Test show", scenes=[dict(vertical=dict(vertical.DEFAULT, **changes))]), dict(scenes=[dict(scene, diagram=diagram)]))
            return [(int(y), int(size)) for y, size in re.findall(r"\\pos\(\d+,(\d+)\)\\fs(\d+)", drawn)]
        for changes, lines in ((dict(position="top", framing="fill"), 2), (dict(label="2004 film", framing="fill"), 1), ({}, 1),
                               (dict(position="top", framing="square"), 2), (dict(label="2004 film", framing="square"), 1)):
            y, size = heights(**changes)[0]
            self.assertGreaterEqual(y - lines*size/2, vertical.TABS-1, changes)
        with patch.object(vertical.diagram, "events", return_value=[]):  # A diagram needs the room, so its subtitles stay above it.
            self.assertEqual(heights(diagram=dict(kind="map"), position="top", framing="fill")[0][0], 190)

    def test_automatic_phrases_keep_every_word_and_fit_the_editor_limits(self):
        for text in ("A few seconds later, it towers over the crowd.",
                     "Wait. Did it leave the tickets at home? " * 4,
                     "Supercalifragilisticexpialidociousness again and again",
                     "One pneumonoultramicroscopicsilicovolcanoconiosis",
                     "A pasted\u200b line\twith  odd spacing."):
            phrases = list(vertical._phrases(text))
            spoken = "".join(c for c in text if c.isprintable() and c != " ")
            self.assertEqual(re.sub(r"\s", "", "".join(phrases)), spoken)
            self.check(captions=[dict(start_ms=i*50, end_ms=i*50+50, text=p) for i, p in enumerate(phrases)])

    def test_automatic_subtitles_change_when_speech_resumes_after_each_sentence(self):
        # Sentences take uneven times, so an even share of the take would land mid-word.
        lengths = {"Long flash.": 1100, "Two short ones.": 700, "Nothing.": 1500, "He waits one more lap.": 900}
        rest, noise, expected, clock = 260, Random(3), [], 0
        samples = array("h")
        for length in lengths.values():
            samples.extend(noise.randint(-9000, 9000) for _ in range(24*length))
            samples.extend([0] * 24 * rest)
            clock += length + rest
            expected.append(clock)
        samples.extend([0] * 24 * (heart.PAUSE_MS - rest))
        with tempfile.TemporaryDirectory() as tmp:
            pcm = Path(tmp) / "take.pcm"
            pcm.write_bytes(samples.tobytes())
            cues = vertical._auto(" ".join(lengths), pcm, 60_000)
        self.assertEqual([c["text"] for c in cues], list(lengths))
        for cue, end in zip(cues[:-1], expected):
            self.assertAlmostEqual(cue["end_ms"], end, delta=20)
        self.assertEqual([c["start_ms"] for c in cues[1:]], [c["end_ms"] for c in cues[:-1]])

    def test_subtitles_allow_for_how_long_a_number_takes_to_say(self):
        noise, line = Random(3), "In 1932, Australia sent the army to fight emus."
        self.assertEqual(heart.aloud("986 emus from 9,860 bullets and $5"),
                         "nine hundred eighty-six emus from nine thousand eight hundred sixty bullets and five dollars")
        with tempfile.TemporaryDirectory() as tmp:
            pcm = Path(tmp) / "take.pcm"
            pcm.write_bytes(array("h", (noise.randint(-9000, 9000) for _ in range(24*3300))).tobytes())
            first, _ = vertical._auto(line, pcm, 60_000)
        self.assertTrue(1600 < first["end_ms"] < 1950, first)  # Counting characters gave 1300.

    def test_phrases_break_at_a_comma_instead_of_stranding_a_pronoun(self):
        self.assertEqual(list(vertical._phrases("A few seconds later, it towers over the crowd.")),
                         ["A few seconds later,", "it towers over\nthe crowd."])

    def test_script_text_cannot_become_subtitle_markup(self):
        text = vertical._literal("{\\p1}m 0 0\nnext")
        self.assertNotIn("{", text)
        self.assertNotIn("}", text)
        self.assertEqual(re.findall(r"\\.", text), [r"\N"])


@patch("studio.heart.synthesize", side_effect=fake_voice)
class VerticalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.binary = ffmpeg()
        except DiscoveryError as exc:
            raise unittest.SkipTest(str(exc))
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.report = demo.build(Path(tmp.name) / "demo")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tune = patch.object(music, "compose", side_effect=hum)
        tune.start()
        self.addCleanup(tune.stop)
        SPEECH.clear()
        self.root = Path(tmp.name)
        self.store = Store(self.root, self.report, "test-reviewer")
        self.episode = self.store.create("movement")
        self.trim(0, 0, 500, "First")
        self.trim(1, 0, 500, "Second")

    def change(self, action, index, fields):
        ep = self.episode
        self.episode = self.store.change(ep["episode_id"], ep["revision"],
                                         ep["approval"] and ep["approval"]["approval_id"],
                                         action, ep["scenes"][index]["scene_id"], fields)

    def trim(self, index, start, end, line, **changes):
        self.change("save", index, scene_fields(self.episode["scenes"][index], source_in_ms=start,
                    source_out_ms=end, narration=line, kind="theory", **changes))

    def compose(self, index, **changes):
        old = self.episode["scenes"][index].get("vertical", vertical.DEFAULT)
        self.change("compose", index, dict(deepcopy(old), **changes))

    def cut(self, file="timeline"):
        return self.store.portrait(self.episode["episode_id"], self.episode["revision"], file)

    def frames(self, path, width=54, height=96):
        raw = subprocess.run([self.binary, "-nostdin", "-loglevel", "error", "-i", str(path), "-an", "-vf",
                              f"scale={width}:{height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                             capture_output=True, check=True, timeout=60).stdout
        size = width * height * 3
        return [raw[i:i+size] for i in range(0, len(raw), size)]

    @staticmethod
    def amber(frame, top, bottom, width=54):
        """Columns holding the demo's amber square or a yellow mark, within a band of rows."""
        return [x for y in range(top, bottom) for x in range(width)
                for r, g, b in [frame[3*(y*width+x):3*(y*width+x)+3]] if r > 170 and g > 110 and b < 130]

    def test_saved_captions_survive_a_length_change_in_an_earlier_scene(self, speak):
        # 26 frames last 1083.3 ms. Rounding that on the episode clock gives 1083
        # or 1084 depending on the scenes in front, which must not break a saved cue.
        SPEECH["Second"] = 780
        rows = self.cut()["scenes"]
        self.assertEqual(rows[1]["frames"], 26)
        end = rows[1]["duration_ms"]
        for frames in range(24, 28):
            SPEECH[f"First {frames}"] = frames * 1000 // 24 - heart.PAUSE_MS
            self.trim(0, 0, 500, f"First {frames}")
            self.compose(1, captions=[dict(start_ms=0, end_ms=end, text="All the way")])
            row = self.cut()["scenes"][1]
            self.assertEqual(row["duration_ms"], end)
            self.assertLessEqual(row["start_ms"] + end, row["end_ms"])
            self.assertLessEqual(row["auto_captions"][-1]["end_ms"], end)

    def test_render_has_portrait_size_sound_marks_and_scene_order(self, speak):
        self.compose(0, marks=[ring()])
        timeline, path = self.cut(), self.cut("video")
        info = subprocess.run([self.binary, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
        self.assertIn("1080x1920", info)
        self.assertIn("24 fps", info)
        self.assertIn("bt709", info)
        frames, large = self.frames(path), self.frames(path, 270, 480)
        self.assertEqual(len(frames), sum(r["frames"] for r in timeline["scenes"]))
        # The ring sits between the header and the picture, so only it is yellow here. It moves right, then leaves.
        early, late = self.amber(large[3], 90, 116, 270), self.amber(large[9], 90, 116, 270)
        self.assertTrue(early and late)
        self.assertLess(max(early), min(late))
        self.assertFalse(self.amber(large[14], 90, 116, 270))
        # The second shot starts with its square on the opposite side.
        cut = timeline["scenes"][0]["frames"]
        self.assertLess(max(self.amber(frames[2], 30, 60)), 15)
        self.assertGreater(min(self.amber(frames[cut+1], 30, 60)), 40)
        audio = array("h", subprocess.run([self.binary, "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1",
                      "-ar", "24000", "-f", "s16le", "pipe:1"], capture_output=True, check=True).stdout)
        self.assertGreater(max(audio[:12000]), 500)

    def test_untagged_sd_and_hd_footage_keep_their_colours(self, speak):
        red = (192, 48, 32)
        for size, matrix in (("320x180", "bt601"), ("1280x720", "bt709")):
            for framing in ("fit", "square", "fill"):
                with self.subTest(size=size, framing=framing):
                    clip = self.root / f"{size}.mp4"
                    subprocess.run([self.binary, "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                    f"color=c=0xc03020:s={size}:d=0.1,format=gbrp,scale=out_color_matrix={matrix}"
                                    ":flags=accurate_rnd,format=yuv420p,setparams=colorspace=unknown",
                                    "-c:v", "libx264", "-qp", "0", str(clip)], check=True, timeout=20)
                    found = vertical._matrix(["-i", str(clip)])
                    self.assertEqual(found, matrix)
                    layout = vertical._layout(dict(vertical.DEFAULT, framing=framing), found)
                    pixel = subprocess.run([self.binary, "-loglevel", "error", "-i", str(clip), "-vf",
                                            layout + ",crop=8:8:536:806,format=yuv444p,scale=in_color_matrix=bt709"
                                            ":flags=accurate_rnd,format=rgb24", "-frames:v", "1", "-f", "rawvideo",
                                            "pipe:1"], capture_output=True, check=True, timeout=20).stdout[:3]
                    self.assertTrue(all(abs(a-b) <= 4 for a, b in zip(pixel, red)), tuple(pixel))

    def test_a_square_fills_the_panel_and_leaves_room_for_the_subtitles(self, speak):
        # A widescreen frame, black but for a white block from 60 to 70% of its width.
        source = ["-f", "lavfi", "-i", "color=c=black:s=960x400:d=0.1,drawbox=x=576:y=0:w=96:h=400:color=white:t=fill"]
        def rows(pan):
            layout = vertical._layout(dict(vertical.DEFAULT, framing="square", pan_x=pan), "bt709")
            data = subprocess.run([self.binary, "-loglevel", "error", *source, "-vf", layout + ",scale=54:96:flags=area,format=gray", "-frames:v", "1",
                                   "-f", "rawvideo", "pipe:1"], capture_output=True, check=True, timeout=20).stdout
            return [data[y*54:(y+1)*54] for y in range(96)]
        middle = rows(500)  # The square runs from 29 to 71% of the width, so the block is near its right edge.
        lit = [y for y, row in enumerate(middle) if max(row) > 200]
        self.assertTrue(12 <= lit[0] <= 15 and 65 <= lit[-1] <= 68, (lit[0], lit[-1]))
        self.assertEqual({x > 36 for x, v in enumerate(middle[40]) if v > 200}, {True})
        self.assertFalse(any(max(row) > 200 for row in rows(0)))  # From 0 to 42% the block is out of the picture.

    def test_short_gap_holds_the_picture_and_long_gap_shows_commentary(self, speak):
        def picture(frame):  # The demo's navy backdrop is far bluer than the card.
            r, g, b = frame[3*(42*54+27):3*(42*54+27)+3]
            return b - r > 20
        for speech, holds in ((350, True), (1200, False)):
            with self.subTest(speech=speech):
                line = f"Line {speech}"
                SPEECH[line] = speech
                self.trim(0, 0, 500, line)
                row = self.cut()["scenes"][0]
                self.assertGreater(row["duration_ms"], row["shot_ms"])
                frames = self.frames(self.cut("video"))
                self.assertTrue(picture(frames[11]))
                self.assertEqual(picture(frames[row["frames"]-1]), holds)

    def test_portrait_crop_pans_across_the_original(self, speak):
        self.trim(0, 0, 500, "First")
        self.compose(0, framing="fill", pan_x=0)
        self.assertTrue(self.amber(self.frames(self.cut("video"))[2], 20, 70))
        self.compose(0, framing="fill", pan_x=1000)
        self.assertFalse(self.amber(self.frames(self.cut("video"))[2], 20, 70))

    def test_layout_edits_reuse_speech_and_unchanged_cuts(self, speak):
        first = self.cut("video")
        self.assertEqual(speak.call_count, 1)
        self.assertEqual(speak.call_args.args[0], ["First", "Second"])
        self.assertEqual(self.cut("video"), first)
        self.compose(0, position="top")
        self.assertNotEqual(self.cut("video"), first)
        self.assertEqual(speak.call_count, 1)
        self.trim(1, 0, 500, "Rewritten")
        self.cut()
        self.assertEqual(speak.call_args.args[0], ["Rewritten"])

    def test_lettering_ends_with_its_shot_to_the_frame(self, speak):
        for frame in range(1, 24*90):
            hours, minutes, seconds = vertical._clock(frame*1000//vertical.FPS, True).split(":")
            shown = int(minutes)*60 + float(seconds)
            self.assertLessEqual(shown, frame/vertical.FPS)
            self.assertGreater(shown, (frame-1)/vertical.FPS)

    def test_a_sudden_loud_sound_keeps_headroom_after_encoding(self, speak):
        target = self.root / "bang.m4a"  # A steady level, then a burst of clicks.
        subprocess.run([ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=6,volume=0.2",
                        "-f", "lavfi", "-i", "aevalsrc='if(lt(mod(t,0.05),0.001),1,0)':d=0.6:s=24000,adelay=3000", "-filter_complex",
                        f"[0][1]amix=2:normalize=0,{vertical.LOUD}", "-c:a", "aac", "-b:a", "160k", str(target)], check=True)
        log = subprocess.run([ffmpeg(), "-hide_banner", "-nostats", "-i", str(target), "-af", "ebur128=peak=true:framelog=quiet",
                              "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
        self.assertLess(float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)[-1]), -1.5)

    def test_srt_matches_custom_cues_on_the_episode_clock(self, speak):
        self.compose(1, captions=[dict(start_ms=100, end_ms=600, text="Look\nhere")])
        timeline = self.cut()
        start = timeline["scenes"][1]["start_ms"]
        self.assertEqual(start, 1000)
        self.assertTrue(timeline["srt"].endswith("00:00:01,100 --> 00:00:01,600\nLook\nhere\n\n"))

    def test_edits_need_the_current_revision_and_fresh_approval(self, speak):
        stale = self.episode
        for index in (0, 1):
            self.trim(index, 0, 500, "First" if not index else "Second", cleared=True)
        ep = self.episode
        self.episode = self.store.change(ep["episode_id"], ep["revision"], None, "approve")
        self.assertEqual(self.episode["state"], "editorial_approved")
        self.compose(0, position="top")
        self.assertIsNone(self.episode["approval"])
        self.assertFalse(self.episode["pending_rights"])  # Subtitle position leaves the footage alone.
        self.compose(0, framing="fill")
        self.assertEqual(self.episode["pending_rights"], [self.episode["scenes"][0]["scene_id"]])
        with self.assertRaises(Conflict):
            self.store.portrait(stale["episode_id"], stale["revision"], "timeline")
        with self.assertRaises(ValueError):
            self.compose(0, marks=[dict(ring(), end_ms=501)])

    def test_changing_the_line_or_trim_resets_only_the_stale_cues(self, speak):
        cue = dict(start_ms=0, end_ms=400, text="Mine")
        self.compose(0, framing="fill", captions=[cue], marks=[ring()])
        self.compose(1, captions=[cue])
        self.trim(0, 0, 500, "A new line")
        edit = self.episode["scenes"][0]["vertical"]
        self.assertIsNone(edit["captions"])
        self.assertEqual((edit["framing"], edit["marks"]), ("fill", [ring()]))
        self.trim(0, 100, 500, "A new line")
        self.assertEqual(self.episode["scenes"][0]["vertical"]["marks"], [])
        self.assertEqual(self.episode["scenes"][1]["vertical"]["captions"], [cue])

    def test_changed_footage_stops_before_speech(self, speak):
        visual = self.episode["scenes"][0]["visual"]
        (self.root / visual["private_ref"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.cut()
        speak.assert_not_called()


if __name__ == "__main__":
    unittest.main()
