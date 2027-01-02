"""Private local shot lists, dual exports, and post-import review boundaries."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from scout.storage import digest, ffmpeg
from studio import editor, excerpts, importer, music, series, spotter, vertical
from studio.store import Store
from tests.test_studio_music import hum
from tests.test_studio_vertical import fake_voice, ring


class SeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        tune = patch.object(music, "compose", side_effect=hum)
        self.compose = tune.start()
        self.addCleanup(tune.stop)
        self.root = Path(temp.name)
        self.media = self.root / "Season one"
        self.media.mkdir()
        self.output = self.root / "private"
        self.file = self.media / "Episode - S01E01.mkv"
        self.rows = [dict(episode="S01E01", start=0.25, pan=0.3, line="First.", mark=ring()),
                     dict(episode="S01E01", start=1.5, pan=None, line="Bonus.", extra=True, position="top")]
        self.spec = dict(work="Test show", title="Tiny cuts", tone="genz", scenes=self.rows)

    def test_reject_paths_unsafe_values_and_empty_variants(self):
        for change in (dict(episode="../file"), dict(start=-1), dict(start=float("nan")),
                       dict(start=True), dict(pan=1.25), dict(square=1), dict(square=True, pan=None), dict(line=" "), dict(extra=True)):
            with patch.dict(self.rows[0], change), self.assertRaises(ValueError):
                series.validate(self.spec)
        with self.assertRaisesRegex(ValueError, "Unknown music “polka”. Choose from sneak"):
            series.validate(dict(self.spec, music="polka"))
        with self.assertRaises(ValueError):
            series.settings(dict(self.rows[0], mark=dict(ring(), end_ms=1001)), 24)

    def test_a_crop_is_a_phone_or_a_square(self):
        for changes, framing in ((dict(pan=None), ("fit", 500)), (dict(), ("fill", 300)), (dict(square=True), ("square", 300)), (dict(square=False), ("fill", 300))):
            made = series.settings(dict(self.rows[0], **changes), 24)
            self.assertEqual((made["framing"], made["pan_x"]), framing, changes)

    def test_unique_episode_in_show_folder_only(self):
        outside = self.root / "Show S01E01.mkv"
        outside.write_bytes(b"not the requested file")
        self.file.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "found 0"):
            series.locate(self.media, ["S01E01"])
        (self.media/"S01E01.mp4").write_bytes(b"first")
        (self.media/"another.s01e01.mkv").write_bytes(b"second")
        with self.assertRaisesRegex(ValueError, "found 2"):
            series.locate(self.media, ["S01E01"])

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    def test_length_checks_and_no_overwrite(self, speak):
        with self.assertRaisesRegex(ValueError, "youtube"):
            series.build(self.spec, self.media, self.output)
        self.assertFalse(self.output.exists())
        with patch.object(series, "TARGETS", {"youtube": (800, 1500), "tiktok": (65000, 90000)}):
            with self.assertRaisesRegex(ValueError, "tiktok"):
                series.build(self.spec, self.media, self.output)
        self.output.mkdir()
        with self.assertRaisesRegex(ValueError, "fresh directory"):
            series.build(self.spec, self.media, self.output)
        self.assertEqual(speak.call_count, 2)

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (800, 1500), "tiktok": (1750, 2500)})
    def test_measured_take_must_fit_supplied_shot_before_reading_media(self, speak):
        with self.assertRaisesRegex(ValueError, r"one: “Bonus\.” runs 1000 ms, its shot 999 ms\.$"):
            series.build(self.spec, self.media, self.output, limits=[1000, 999])
        with self.assertRaisesRegex(ValueError, "“First.” runs .*; “Bonus.” runs"):
            series.build(self.spec, self.media, self.output, limits=[900, 900])
        self.assertFalse(self.output.exists())

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (800, 1500), "tiktok": (1750, 2500)})
    def test_real_video_only_extraction_two_editable_cuts_no_approval(self, speak):
        try:
            binary = ffmpeg()
        except DiscoveryError as exc:
            self.skipTest(str(exc))
        subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:r=24:d=3",
                        "-f", "lavfi", "-i", "sine=frequency=500:d=3", "-c:v", "libx264", "-c:a", "aac",
                        str(self.file)], check=True, timeout=20)
        original = digest(self.file)
        times = series.build(self.spec, self.media, self.output)
        self.assertEqual(times, {"youtube": 1000, "tiktok": 2000})
        self.assertEqual(digest(self.file), original)
        records = [json.loads((self.output/f"{p}.json").read_text()) for p in times]
        self.assertEqual(len({r["music"] for r in records} | {c.args[0] for c in self.compose.call_args_list}), 1)
        self.assertEqual(len({c.args[1] for c in self.compose.call_args_list}), 1)  # One tune for the pair, at two lengths.
        for record in records:
            self.assertIn(record["music"], music.MOODS)
            self.assertAlmostEqual(record["music_db"], music.UNDER_DB, delta=.5)
        self.file.unlink()
        store = Store(self.output, self.output/"report.json", "test")
        self.assertEqual(len(store.shortlist()["episodes"]), 2)
        for summary in store.shortlist()["episodes"]:
            episode = store.get(summary["episode_id"])
            platform, = episode["destinations"]
            timeline = store.portrait(episode["episode_id"], 1, "timeline")
            self.assertEqual(timeline["srt"], (self.output/f"{platform}.srt").read_text())
            self.assertEqual("Bonus." in timeline["srt"], platform == "tiktok")
            self.assertEqual(digest(store.portrait(episode["episode_id"], 1, "video")),
                             digest(self.output/f"{platform}.mp4"))
            self.assertIsNone(episode["approval"])
            self.assertEqual(len(episode["pending_rights"]), len(episode["scenes"]))
            self.assertFalse(episode["problems"])
            with self.assertRaises(ValueError):
                store.change(episode["episode_id"], 1, None, "approve")
            first = episode["scenes"][0]
            receipt = first["visual"]["receipt"]
            self.assertFalse(receipt["confirmed"])
            self.assertEqual(receipt["episode_sha256"], original)
            self.assertEqual(receipt["in_ms"], 250)
            self.assertFalse(receipt["destinations"])
            with self.assertRaises(ValueError):
                excerpts.visual(dict(receipt, confirmed=True))
            edited = store.change(episode["episode_id"], 1, None, "compose", first["scene_id"],
                                  dict(vertical.DEFAULT, position="top"))
            self.assertEqual(edited["revision"], 2)
            self.assertNotEqual(editor.subject(episode), editor.subject(edited))
        speak.assert_called_once()
        (self.output/first["visual"]["private_ref"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            importer.verify(self.output, first["visual"])

    def test_original_audio_requires_a_short_unvoiced_local_interval(self):
        cue = dict(episode="S01E01", start=1.25, original_ms=500)
        self.rows.insert(1, cue)
        series.validate(self.spec)
        for bad in (dict(original_ms=6001), dict(original_ms=True), dict(line="Overlapping voice"),
                    dict(gain_db=19), dict(gain_db=float("nan"))):
            with patch.dict(cue, bad), self.assertRaises(ValueError):
                series.validate(self.spec)
        with patch.dict(self.rows[0], gain_db=1), self.assertRaises(ValueError):
            series.validate(self.spec)

    def test_dialogue_may_run_longer_but_only_over_shots_that_follow_on(self):
        def part(start, ms, **changes):
            return dict(dict(episode="S01E01", start=start, original_ms=ms, gain_db=3, speech=True), **changes)
        talk = [part(1, 7084), part(1+170/24, 1000, joined=True)]
        series.validate(dict(self.spec, scenes=self.rows+talk))
        for bad in ([part(1, 7084, speech=False)], [part(1, 25001)], [part(1, 1000, joined=True)], [talk[0], dict(talk[1], start=9)],
                    [talk[0], dict(talk[1], gain_db=0)], [talk[0], dict(talk[1], episode="S01E02")], [talk[0], dict(talk[1], extra=True)],
                    [dict(self.rows[0], speech=True)]):
            with self.subTest(bad), self.assertRaises(ValueError):
                series.validate(dict(self.spec, scenes=self.rows+bad))

    def test_a_media_list_gives_films_a_code_and_lists_can_be_combined(self):
        film, other = self.media/"A film.mkv", self.media/"Another film.mp4"
        film.write_bytes(b"film")
        other.write_bytes(b"other")
        lists = [self.root/f"{n}.json" for n in range(3)]
        for path, files in zip(lists, (dict(S00E01=film, S00E02=self.media/"gone.mkv"), dict(S01E01=other), dict(S01E01=film))):
            path.write_text(json.dumps(dict(title="Films", files={k: str(v) for k, v in files.items()})))
        self.assertEqual(series.locate(lists[0], {"S00E01"})["S00E01"], (film.resolve(), digest(film)))
        self.assertEqual({k: v[0] for k, v in series.locate(lists[:2], {"S00E01", "S01E01"}).items()}, dict(S00E01=film.resolve(), S01E01=other.resolve()))
        with self.assertRaisesRegex(ValueError, "S00E02, found 0"):
            series.locate(lists[0], {"S00E02"})
        with self.assertRaisesRegex(ValueError, "S01E01, found 2"):
            series.locate(lists, {"S01E01"})

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (3000, 6000), "tiktok": (3000, 7000)})
    def test_a_conversation_is_one_take_of_sound_over_several_shots(self, speak):
        # A film runs at 23.976 frames a second, so its cuts never line up with the cutter's frames.
        colours = dict(red=1.3, green=1.7, blue=3)
        graph = "".join(f"color={c}:size=320x180:r=24000/1001:d={d}[{c}];" for c, d in colours.items())
        graph += "".join(f"[{c}]" for c in colours) + "concat=n=3[v]"
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "aevalsrc='0.1*sin(2*PI*500*t)|0.1*sin(2*PI*500*t)':d=6:s=48000",
                        "-filter_complex", graph, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-g", "48", "-c:a", "aac", str(self.file)],
                       check=True, timeout=30)
        index = dict(cuts=[1335, 3045])  # Where the green and the blue begin, in ms.
        laid = spotter.lay_out(620, 4010, index["cuts"])
        cues = [dict(start_ms=100, end_ms=1500, text="Did you see it?"), dict(start_ms=1500, end_ms=3300, text="See what?")]
        parts = [dict(episode="S01E01", start=round(.62+a/24, 4), original_ms=-(-(b-a)*1000//24), gain_db=-2, speech=True, joined=a > 0, pan=None,
                      says=words, captions=spotter.shared(cues, round(a*1000/24), (b-a)*1000//24)) for (a, b), words in zip(laid, ("Did you", "see it? See", "what?"))]
        self.rows[1:1] = parts
        series.build(self.spec, self.media, self.output, limits=[2000, *(p["original_ms"] for p in parts), 2000])
        srt = (self.output/"youtube.srt").read_text()
        self.assertEqual((srt.count("Did you see it?"), srt.count("See what?"), srt.count("-->")), (1, 1, 3))
        record = json.loads((self.output/"youtube.json").read_text())["scenes"]
        self.assertEqual([(s["original"], s["joined"], s["says"]) for s in record],
                         [(False, False, ""), (True, False, "Did you"), (True, True, "see it? See"), (True, True, "what?")])
        # Every frame shows its own shot, up to the cut and straight after it.
        small = subprocess.run([ffmpeg(), "-v", "error", "-i", str(self.output/"youtube.mp4"), "-vf", "crop=100:100:490:760,scale=1:1", "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        seen = ["red green blue".split()[max(range(3), key=lambda c: small[i+c])] for i in range(0, len(small), 3)][24:]
        self.assertEqual(seen, ["red"]*(laid[0][1]) + ["green"]*(laid[1][1]-laid[1][0]) + ["blue"]*(laid[2][1]-laid[2][0]))
        # The tone neither dips nor clicks where the shots meet.
        pcm = subprocess.run([ffmpeg(), "-v", "error", "-ss", "1.1", "-i", str(self.output/"youtube.mp4"), "-t", "3.1", "-ac", "1", "-ar", "24000",
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        samples = memoryview(pcm).cast("h")
        peaks = [max(samples[i:i+480]) for i in range(0, len(samples)-480, 480)]
        self.assertGreater(min(peaks), .8*max(peaks))
        self.assertLess(max(abs(b-a) for a, b in zip(samples, samples[1:])), 1.25*max(peaks)*2*3.1416*500/24000)

    def test_two_stretches_of_original_sound_each_play_their_own(self):
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:size=64x36:r=24:d=6", "-f", "lavfi", "-i",
                        "aevalsrc='0.1*sin(2*PI*if(lt(t,3),400,1200)*t)':d=6:s=48000", "-c:v", "libx264", "-c:a", "aac", str(self.file)], check=True, timeout=30)
        beat = dict(episode="S01E01", original_ms=1000)
        low, between, high = series.sounds([dict(beat, start=1.0), dict(line="Between."), dict(beat, start=4.0)], [24]*3, {"S01E01": (self.file, "")}, self.root)
        self.assertIsNone(between)
        turns = [sum((a < 0) != (b < 0) for a, b in zip(x, x[1:])) for x in (memoryview(low).cast("h"), memoryview(high).cast("h"))]
        self.assertTrue(780 < turns[0] < 820 and 2350 < turns[1] < 2450, turns)  # Twice each tone's pitch.

    def tones(self, sound):
        """An episode whose actors are a 1000 Hz tone on both sides, over 400 Hz on the left that ends at 4 s."""
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:size=64x36:r=24:d=6", "-f", "lavfi", "-i", f"aevalsrc='{sound}':d=6:s=48000",
                        "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k", str(self.file)], check=True, timeout=30)
        return {"S01E01": (self.file, "")}

    def pitch(self, samples):
        return round(sum((a < 0) != (b < 0) for a, b in zip(samples, samples[1:]))/2 * 24000/len(samples))

    def test_a_scene_runs_on_under_the_narrator_without_its_actors(self):
        files = self.tones("0.2*sin(2*PI*1000*t)+0.1*sin(2*PI*400*t)*lt(t,4)|0.2*sin(2*PI*1000*t)")
        heard = dict(episode="S01E01", start=1.0, original_ms=1000)
        rows = [heard, dict(episode="S01E01", start=5.5, line="One."), dict(episode="S01E01", start=5.0, line="Two."), heard, dict(episode="S01E01", start=0.5, line="Three.")]
        (at, bed), (last, end) = series.beds(rows, [24, 12, 12, 24, 24], files, self.root)
        # Both lines share one take. It starts where the exchange stopped and overlaps its neighbours a little.
        self.assertEqual((at, len(bed), last, len(end)), (22000, 28000, 70000, 26000))
        self.assertAlmostEqual(self.pitch(bed[4000:24000]), 400, delta=8)
        self.assertEqual((bed[0], bed[-1], end[-1]), (0, 0, 0))
        # Past the end of the sound there is nothing to carry on, and that is no reason to fail.
        self.assertEqual(series.beds([dict(heard, start=4.9), dict(heard, line="On.")], [24, 24], files, self.root), [])

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (1900, 2100), "tiktok": (2900, 3100)})
    def test_the_trial_mix_keeps_heart_under_the_actors_and_plays_no_tune(self, speak):
        self.tones("0.2*sin(2*PI*1000*t)+0.1*sin(2*PI*400*t)|0.2*sin(2*PI*1000*t)")
        self.rows[0].update(start=3.0)
        self.rows.insert(0, dict(episode="S01E01", start=1.0, original_ms=1000))
        series.build(self.spec, self.media, self.output, under=True)
        self.compose.assert_not_called()
        for cut in ("youtube", "tiktok"):
            record = json.loads((self.output/f"{cut}.json").read_text())
            self.assertIsNone(record["music"])
            self.assertNotIn("music_db", record)
            self.assertLessEqual(record["voice_db"], music.ACTORS_DB + .2)
            self.assertAlmostEqual(record["under_db"], music.CARRY_DB, delta=.3)

    @patch.object(series, "TARGETS", {})
    @patch.object(series.vertical, "takes", return_value=([], 0))
    def test_original_sound_never_outlasts_its_shot(self, takes):
        lengths = [125, 1200, 1325, 6000]
        frames, _ = series.timing(dict(tone="playful", scenes=[dict(original_ms=ms) for ms in lengths]), self.media)
        for count, ms in zip(frames, lengths):
            self.assertTrue(0 <= ms - count*1000/series.vertical.FPS < 1000/series.vertical.FPS, (count, ms))

    def test_everything_wrong_with_the_length_is_named_at_once(self):
        spoken = []
        for n, seconds in enumerate((40, 30)):
            spoken.append(self.root/f"{n}.pcm")
            spoken[-1].write_bytes(bytes(2 * seconds * series.heart.RATE))
        rows = [dict(line="The long one."), dict(line="The extra one.", extra=True), dict(original_ms=2000, extra=True)]
        def problem(limits, **targets):
            with patch.object(series.vertical, "takes", return_value=(spoken, 0)), patch.object(series, "TARGETS", targets), \
                    self.assertRaises(series.agent.Unusable) as caught:
                series.timing(dict(tone="playful", scenes=rows), self.root, limits)
            return str(caught.exception).split("\n")
        self.assertEqual(problem([50000, 29000, 2000], youtube=(20_000, 59_000), tiktok=(75_000, 90_000)), [
            "The tiktok cut runs 72.0 s. Keep it between 75 and 90.", "The youtube cut runs 40.0 s, which fits.",
            "Seconds each line takes: “The long one.” 40.0; “The extra one.” 30.0.",
            "Shorten each line that outlasts its verified shot, or give it a longer one: “The extra one.” runs 30000 ms, its shot 29000 ms."])
        self.assertEqual(problem([39000, 30000, 2000], youtube=(20_000, 59_000), tiktok=(65_000, 90_000)), [
            "Shorten each line that outlasts its verified shot, or give it a longer one: “The long one.” runs 40000 ms, its shot 39000 ms."])

    def test_dark_shots_are_lifted_and_normal_shots_left_alone(self):
        def halves(*values):  # Two flat halves, so black can be checked apart from the rest.
            path = self.media / f"{values[0]}-{values[1]}.mkv"
            left, right = (f"color=c=0x{v:02x}{v:02x}{v:02x}:s=64x72:r=24:d=1" for v in values)
            subprocess.run([ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", left, "-f", "lavfi", "-i", right,
                            "-filter_complex", "hstack=2,format=yuv420p", "-c:v", "libx264", str(path)], check=True)
            return path

        def seen(path, filters):
            raw = subprocess.run([ffmpeg(), "-v", "error", "-i", str(path), "-frames:v", "1", "-vf",
                                  f"format=yuv420p{filters},extractplanes=y", "-f", "rawvideo", "-"],
                                 check=True, capture_output=True).stdout
            return raw[36*128 + 32], raw[36*128 + 96]

        dark = halves(0, 24)
        gamma, filters = series.lift(dark, "matroska", 0, 24)
        self.assertGreater(gamma, 1.3)
        self.assertLessEqual(seen(dark, filters)[0], 18)
        self.assertGreater(seen(dark, filters)[1], seen(dark, "")[1] + 15)
        self.assertEqual(series.lift(halves(0, 150), "matroska", 0, 24), (1, ""))
        self.assertEqual(series.lift(halves(0, 0), "matroska", 0, 24)[0], 2)

    @patch("studio.heart.synthesize", side_effect=fake_voice)
    @patch.object(series, "TARGETS", {"youtube": (1400, 1600), "tiktok": (2400, 2600)})
    def test_action_audio_has_its_own_timing_receipt_and_caption_gap(self, speak):
        try:
            binary = ffmpeg()
        except DiscoveryError as exc:
            self.skipTest(str(exc))
        subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:r=24:d=3",
                        "-f", "lavfi", "-i", "sine=frequency=500:d=3", "-c:v", "libx264", "-c:a", "aac",
                        str(self.file)], check=True, timeout=20)
        self.rows.insert(1, dict(episode="S01E01", start=1.25, original_ms=500, gain_db=2))
        lengths = series.build(dict(self.spec, music="caper"), self.media, self.output)
        self.assertEqual({c.args[0] for c in self.compose.call_args_list}, {"caper"})
        # Music plays under each line and leaves the show's own half second alone.
        self.assertEqual([c.args[3] for c in self.compose.call_args_list], [[(0, 24000)], [(0, 24000), (36000, 60000)]])
        self.assertEqual(lengths, dict(youtube=1500, tiktok=2500))
        self.assertEqual(speak.call_args.args[0], ["First.", "Bonus."])
        store = Store(self.output, self.output/"report.json", "test")
        eid = next(e["episode_id"] for e in store.shortlist()["episodes"] if "TikTok" in e["title"])
        ep = store.get(eid)
        self.assertEqual(ep["problems"], {})
        scene = ep["scenes"][1]
        self.assertFalse(scene["narration"])
        self.assertFalse(scene["claims"])
        self.assertIn(scene["scene_id"], ep["pending_rights"])
        timeline = store.portrait(eid, 1, "timeline")
        self.assertEqual(timeline["scenes"][1]["captions"], [])
        self.assertIn("00:00:01,500 -->", timeline["srt"])
        for video in [store.portrait(eid, 1, "video"), store.narrated(eid, 1)]:
            pcm = subprocess.check_output([binary, "-loglevel", "error", "-ss", "1.1", "-i", str(video),
                                           "-t", "0.25", "-ac", "1", "-ar", "24000", "-f", "s16le", "-"])
            # 500 Hz fixture is audible throughout and has no synthetic speech over it.
            samples = memoryview(pcm).cast("h")
            self.assertGreater(max(samples), 300)
            self.assertAlmostEqual(sum(a <= 0 < b for a, b in zip(samples, samples[1:])), 125, delta=3)
        self.assertEqual(speak.call_args.args[0], ["First.", "Bonus."])
        from tests.test_studio import fields
        values = fields(scene, narration="My new line.", source_in_ms=0, source_out_ms=500,
                        kind="theory", cleared=False, verified=False, url="", note="")
        store.change(eid, 1, None, "save", scene["scene_id"], values)
        self.assertTrue(store.portrait(eid, 2, "timeline")["scenes"][1]["captions"])
        values.update(narration="", source_in_ms=100)
        store.change(eid, 2, None, "save", scene["scene_id"], values)
        self.assertEqual(store.portrait(eid, 3, "timeline")["scenes"][1]["frames"], 10)
        (self.output/scene["visual"]["sound_ref"]).write_bytes(b"replaced")
        for call in (store.narrated, lambda eid, rev: store.portrait(eid, rev, "timeline")):
            with self.assertRaisesRegex(ValueError, "checksum"):
                call(eid, 3)
