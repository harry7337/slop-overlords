"""Original diagrams and narration tones. Offline, with synthetic footage and speech."""
from copy import deepcopy
from random import Random
import unittest
from unittest.mock import patch

from studio import diagram, editor, heart, story, vertical
from tests import test_studio_vertical as shared  # Importing the class itself would run its tests twice.

SPEECH, fake_voice = shared.SPEECH, shared.fake_voice


def piece(**changes):
    return dict(dict(label="Cooper", shape="person", accent=True, at_ms=1000, done_ms=2000,
                     x=0, y=500, to_x=1000, to_y=500), **changes)


def moment(at_ms, label="Then", accent=False):
    return dict(label=label, accent=accent, at_ms=at_ms)


def drawing(**changes):
    return dict(dict(kind="map", title="The theory", span_ms=3000, start_ms=1000, end_ms=3000,
                     items=[piece()]), **changes)


class DiagramRules(unittest.TestCase):
    def test_only_complete_drawings_inside_the_scene_are_saved(self):
        diagram.validate(None, 3000, 1500)
        diagram.validate(drawing(), 3000, 1500)
        timeline = dict(kind="timeline", items=[moment(1000), moment(1000), moment(2500)])
        diagram.validate(drawing(**timeline), 3000, 1500)
        for bad in (dict(kind="chart"), dict(extra=1), dict(title=" "), dict(title="x" * 37), dict(title="a\nb"),
                    dict(span_ms=2999), dict(end_ms=3001), dict(start_ms=1.5), dict(start_ms=2500),
                    dict(items=[]), dict(items=[piece()] * 9), dict(items=[piece(label="")]),
                    dict(items=[piece(label="x" * 17)]), dict(items=[piece(shape="star")]),
                    dict(items=[piece(accent=1)]), dict(items=[piece(x=1001)]), dict(items=[piece(to_y=None)]),
                    dict(items=[piece(at_ms=999)]), dict(items=[piece(done_ms=1000)]),
                    dict(items=[piece(done_ms=3001)]), dict(items=[moment(1000)]),
                    dict(timeline, items=[moment(1000)]), dict(timeline, items=[moment(2000), moment(1500)])):
            with self.subTest(bad), self.assertRaises(ValueError):
                diagram.validate(drawing(**bad), 3000, 1500)

    def test_a_drawing_never_hides_the_whole_shot(self):
        with self.assertRaisesRegex(ValueError, "real shot"):
            diagram.validate(drawing(start_ms=0, items=[piece()]), 3000, 3000)
        with self.assertRaisesRegex(ValueError, "0.4 s"):
            diagram.validate(drawing(start_ms=300), 3000, 800)
        diagram.validate(drawing(start_ms=0, end_ms=2000), 3000, 3000)  # The shot can follow the drawing.

    def test_saved_timings_always_fit_a_new_scene_length(self):
        rng = Random(4)
        kept = 0
        for _ in range(3000):
            span, shot = rng.randint(1500, 40000), rng.randint(200, 40000)
            span = max(span, shot)
            start = rng.randint(min(1000, shot//2), span)
            end = rng.randint(start, span)
            if end - start < 1000:
                continue
            times = sorted(rng.randint(start, end-1) for _ in range(3))
            d = drawing(span_ms=span, start_ms=start, end_ms=end,
                        **(dict(kind="timeline", items=[moment(t) for t in times]) if rng.random() < .5 else
                           dict(items=[piece(at_ms=t, done_ms=rng.randint(t+1, end)) for t in times])))
            diagram.validate(d, span, shot)
            before = deepcopy(d)
            shot = rng.randint(200, 40000)
            span = max(shot, rng.randint(1000, 40000))
            fitted = diagram.fit(d, span, shot)
            self.assertEqual(d, before)
            diagram.validate(fitted, span, shot)
            kept += fitted is not None
        self.assertGreater(kept, 1000)
        self.assertEqual(diagram.fit(drawing(), 3000, 1500), drawing())

    def test_text_is_escaped_and_every_drawing_is_labelled(self):
        for kind, items in (("map", [piece(label="{\\p1}m 0 0")]), ("timeline", [moment(1000, "{\\b1}"), moment(1500)])):
            drawn = diagram.events(drawing(kind=kind, title="{\\fs9}", items=items), 5000, 4000, False,
                                   vertical._literal, vertical._width)
            text = "".join(e[4] for e in drawn)
            for raw in ("{\\p1}m", "{\\b1}", "{\\fs9}"):
                self.assertNotIn(raw, text)
            self.assertIn("ILLUSTRATION", text)
            self.assertTrue(all(6000 <= a <= b <= 8000 for _, _, a, b, _ in drawn))


    def test_new_title_waits_for_the_plan_and_the_trail_follows_its_piece(self):
        d = drawing(items=[piece(at_ms=1200, done_ms=2800)])
        drawn = diagram.events(d, 0, 4000, False, vertical._literal, vertical._width)
        self.assertEqual([e[2] for e in drawn if e[1] == "Title"], [1000 + diagram.FADE_MS])
        dots = [e for e in drawn if e[0] == 5]
        self.assertGreater(len(dots), 15)
        for _, _, start, _, content in dots[:-1]:  # The last one is the highlight's ring.
            x = int(content.split("\\pos(")[1].split(",")[0])
            piece_x = 90 + 900 * (start - 1450) / 1350
            self.assertGreaterEqual(piece_x - x, diagram.CLEAR - 2)
        whole = diagram.events(drawing(start_ms=0, end_ms=2000, items=[piece(at_ms=0)]), 0, 4000, False,
                               vertical._literal, vertical._width)
        self.assertEqual([e[2] for e in whole if e[1] == "Title"], [0])  # Nothing to cover at the cut.


class ToneRules(unittest.TestCase):
    def test_every_line_has_both_takes_in_every_tone(self):
        for label, lines in story.BEATS.items():
            self.assertEqual(lines.keys(), story.TONES.keys(), label)
            self.assertEqual(len({take for pair in lines.values() for take in pair}), 6, label)
        episode = dict(work="Breaking Bad · S4", scenes=[dict(label=f"Shot {i}.") for i in range(3)])
        takes = {story.line(episode, scene, alternate, tone) for scene in episode["scenes"]
                 for alternate in (False, True) for tone in story.TONES}
        self.assertEqual(len(takes), 18)
        self.assertTrue(all("{" not in t and "Shot" in t for t in takes))

    def test_heavy_subjects_start_in_the_quieter_tone(self):
        def topic(title, label="A look"):
            return dict(title=title, work="Any", needs=[dict(label=label)])
        self.assertEqual(story.suggest(topic("Why does Walt smile at Gus?")), "playful")
        self.assertEqual(story.suggest(topic("The last scene", "A father grieving at the funeral")), "storyteller")


@patch("studio.heart.synthesize", side_effect=fake_voice)
class EpisodeTests(unittest.TestCase):
    setUpClass = classmethod(shared.VerticalTests.setUpClass.__func__)
    setUp, change, trim, compose, cut, frames = (getattr(shared.VerticalTests, name) for name in (
        "setUp", "change", "trim", "compose", "cut", "frames"))

    def retone(self, tone):
        ep = self.episode
        self.episode = self.store.change(ep["episode_id"], ep["revision"], ep["approval"] and
                                         ep["approval"]["approval_id"], "tone", fields={"tone": tone})

    def test_map_covers_the_commentary_card_and_its_piece_moves(self, speak):
        SPEECH["Long"] = 2700
        self.trim(0, 0, 500, "Long")
        row = self.cut()["scenes"][0]
        end = row["duration_ms"]
        self.compose(0, diagram=drawing(span_ms=end, start_ms=500, end_ms=end,
                                        items=[piece(at_ms=500, done_ms=end-200)]))
        timeline = self.cut()
        self.assertEqual(timeline["scenes"][0]["diagram"]["start_ms"], 500)
        frames = self.frames(self.cut("video"), 108, 192)
        self.assertEqual(len(frames), sum(r["frames"] for r in timeline["scenes"]))

        def gold(frame):  # The highlighted person, inside the plan and away from the demo's amber square.
            return [x for y in range(68, 100) for x in range(108)
                    for r, g, b in [frame[3*(y*108+x):3*(y*108+x)+3]] if r > 200 and g > 150 and b < 110]
        early, late = gold(frames[22]), gold(frames[row["frames"]-3])
        self.assertTrue(early and late)
        self.assertLess(max(early), 60)
        self.assertGreater(max(late), 85)
        corner = 3*(30*108+3)  # Navy plan where the card would be plain ink.
        r, g, b = frames[row["frames"]-3][corner:corner+3]
        self.assertGreater(b - r, 25)

    def test_drawing_follows_a_rewritten_line_and_leaves_when_there_is_no_room(self, speak):
        SPEECH.update(Long=2700, Longer=5700)
        self.trim(0, 0, 500, "Long")
        end = self.cut()["scenes"][0]["duration_ms"]
        self.compose(0, diagram=drawing(span_ms=end, start_ms=500, end_ms=end, items=[piece(at_ms=500, done_ms=end)]))
        self.trim(0, 0, 500, "Longer")
        row = self.cut()["scenes"][0]
        self.assertEqual((row["diagram"]["span_ms"], row["diagram"]["end_ms"]), (row["duration_ms"],) * 2)
        self.trim(0, 0, 500, "First")
        self.assertIsNone(self.cut()["scenes"][0]["diagram"])
        self.assertTrue(self.cut("video").is_file())

    def test_a_changed_drawing_needs_new_approval_but_not_new_clip_terms(self, speak):
        SPEECH["Long"] = 2700
        self.trim(0, 0, 500, "Long", cleared=True)
        self.trim(1, 0, 500, "Second", cleared=True)
        ep = self.episode
        self.episode = self.store.change(ep["episode_id"], ep["revision"], None, "approve")
        before = editor.subject(self.episode)
        end = self.cut()["scenes"][0]["duration_ms"]
        self.compose(0, diagram=drawing(span_ms=end, end_ms=end, items=[piece()]))
        self.assertIsNone(self.episode["approval"])
        self.assertFalse(self.episode["pending_rights"])
        self.assertNotEqual(editor.subject(self.episode), before)

    def test_cuts_saved_before_diagrams_still_open(self, speak):
        old = {k: v for k, v in vertical.DEFAULT.items() if k != "diagram"}
        self.episode["scenes"][0]["vertical"] = dict(old, framing="fill")
        timeline, *_ = vertical.plan(self.root, self.episode, self.root)
        self.assertIsNone(timeline["scenes"][0]["diagram"])

    def test_tone_rewrites_supplied_lines_only_and_changes_the_pace(self, speak):
        self.episode = self.store.create("movement")
        self.assertEqual(self.episode["tone"], "playful")
        self.cut()
        self.assertEqual(speak.call_args.args[2], story.TONES["playful"]["speed"])
        first = self.episode["scenes"][0]
        self.compose(0, captions=[dict(start_ms=0, end_ms=400, text="Mine")], framing="fill")
        second = self.episode["scenes"][1]
        self.trim(1, second["source_in_ms"], second["source_out_ms"], "My own words.", cleared=True)
        self.retone("genz")
        a, b = self.episode["scenes"]
        self.assertEqual(a["narration"], story.BEATS[a["label"]]["genz"][0])
        self.assertNotEqual(a["narration"], first["narration"])
        self.assertEqual((a["vertical"]["captions"], a["vertical"]["framing"]), (None, "fill"))
        self.assertEqual(a["claims"][0]["text"], a["narration"])
        self.assertEqual(b["narration"], "My own words.")
        self.assertTrue(b["usage_decision_id"])
        self.cut()
        self.assertEqual(speak.call_args.args[2], story.TONES["genz"]["speed"])
        self.retone("storyteller")
        self.cut()
        self.assertIsNone(speak.call_args.args[2])
        for bad in ("storyteller", "pirate", None):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.retone(bad)

    def test_older_drafts_keep_their_original_voice_and_approval(self, speak):
        old = deepcopy(self.episode)
        del old["tone"]
        self.assertIsNone(story.pace(old))
        self.assertEqual(heart.cache_key(story.pace(old)), heart.cache_key())
        self.assertNotEqual(editor.subject(old), editor.subject(dict(old, tone="playful")))


if __name__ == "__main__":
    unittest.main()
