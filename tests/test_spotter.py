"""Find, describe and check shots in a small synthetic episode. No model, microphone or network."""
from array import array
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from scout.model import DiscoveryError
from scout.storage import ffmpeg
from studio import crafter, qa, spotter

BOX = "drawbox=x='{x}':y=70:w=20:h=20:color=white:t=fill"
# A box drifting right, two dark shots, a small box far right, and a box crossing the whole frame.
SCENES = [(3, "gray", BOX.format(x="60+20*t")), (2, "0x080808", "drawbox=x=0:y=0:w=80:h=180:color=0x181818:t=fill"),
          (3, "0x080808", "drawbox=x=240:y=0:w=80:h=180:color=0x181818:t=fill"),
          (3, "0x305030", BOX.format(x="228")), (3, "0x503030", BOX.format(x="90*t"))]
# A conversation over three shots. Its middle line runs on over the first cut.
TALK = [(500, 1400, "Who ate my pie?"), (1700, 3300, "It was the dog. I saw him."), (4400, 5600, "We don't have a dog.")]
SRT = "1\n00:00:00,400 --> 00:00:01,900\n<i>Where did it\ngo?</i>\n\n2\n00:00:11,500 --> 00:00:13,000\nOver there, on the ladder.\n"


def tearDownModule():
    pass  # Python 3.9 forgets the cleanups below without this.


def setUpModule():
    global SHARED, EPISODE, CHAT
    try:
        binary = ffmpeg()
    except DiscoveryError as exc:
        raise unittest.SkipTest(str(exc))
    SHARED = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(SHARED.cleanup)
    finder = patch.object(qa, "faces", return_value=None)
    finder.start()
    unittest.addModuleCleanup(finder.stop)
    EPISODE = Path(SHARED.name)/"Test show"/"Test show - S01E02.mkv"
    EPISODE.parent.mkdir()
    graph = "".join(f"color={colour}:size=320x180:r=24:d={d},{draw}[v{i}];" for i, (d, colour, draw) in enumerate(SCENES))
    graph += "".join(f"[v{i}]" for i in range(len(SCENES))) + f"concat=n={len(SCENES)}[v]"
    subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i",
                    "aevalsrc='if(between(t,8.5,8.9),0.3*sin(3000*t),0.0005*sin(1200*t))':d=14:s=48000",
                    "-filter_complex", graph, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-g", "48", "-c:a", "aac", str(EPISODE)],
                   check=True, timeout=30)
    EPISODE.with_suffix(".srt").write_text(SRT)
    CHAT = EPISODE.with_name("Test show - S01E03.mkv")
    graph = "".join(f"color={c}:size=320x180:r=24:d={d},{BOX.format(x=x)}[v{i}];" for i, (c, d, x) in enumerate((("0x305030", 2, 40), ("0x503030", 2, 228), ("0x303050", 4, "70*t"))))
    speaking = "+".join(f"between(t,{a/1000},{b/1000})" for a, b, _ in TALK)
    subprocess.run([binary, "-loglevel", "error", "-f", "lavfi", "-i", f"aevalsrc='(0.0005+0.08*({speaking}))*sin(2000*t)':d=8:s=48000",
                    "-filter_complex", graph + "[v0][v1][v2]concat=n=3[v]", "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-g", "48", "-c:a", "aac", str(CHAT)],
                   check=True, timeout=30)
    CHAT.with_suffix(".srt").write_text("".join(f"{n}\n00:00:0{a//1000},{a%1000:03} --> 00:00:0{b//1000},{b%1000:03}\n{text}\n\n" for n, (a, b, text) in enumerate(TALK, 1)))


def said(cues):
    """Words as this Mac reports them, evenly spread over each line."""
    return [dict(text=w, start_ms=a+(b-a)*n//len(text.split()), end_ms=a+(b-a)*(n+1)//len(text.split()), confidence=1)
            for a, b, text in cues for n, w in enumerate(text.split())]


def described(shot, name, text, keep, **changes):
    return dict(dict(shot=shot, id=name, from_ms=0, to_ms=2900, description=text, keep=keep, sound_ms=None), **changes)


def verdict(name, **changes):
    return dict(dict(id=name, description="right", crop="none", sound="none", problem="", correction=""), **changes)


STILL = [[0, 71, 78], [1500, 71, 78], [2900, 71, 78]]


def shape(piece):
    return "full" if piece.get("pan") is None else "square" if piece.get("square") else "phone"


class SpotterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        enough = patch.multiple(spotter, ENOUGH=0, TALKED=0)  # The test episodes last a few seconds.
        enough.start()
        self.addCleanup(enough.stop)

    def folder(self, name):
        (self.root/name).mkdir()
        return self.root/name

    def begin(self, code="S01E02", media=None, **changes):
        # Every test shares one reading of the episode.
        return spotter.begin("Who saw the box?", "Test show", code, media or EPISODE.parent, self.root/"runs", Path(SHARED.name)/"episodes", **changes)

    def reply(self, run, data):
        step = spotter.read_json(run/"run.json")["status"]
        (run/step/"answer.md").write_text("```json\n" + json.dumps(data) + "\n```")
        return spotter.finish(run)

    def pixels(self, file):
        return subprocess.run([ffmpeg(), "-v", "error", "-i", str(file), "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout

    def test_cut_is_one_frame_however_dark_and_movement_is_not(self):
        score = [.1]*40
        score[10] = 1.4           # A cut between two dark shots.
        score[20:26] = [2, 3, 3.5, 4, 3.2, 2]   # A fast arm.
        score[33] = 14
        self.assertEqual(spotter.cuts([(i*42, s, bytes(576)) for i, s in enumerate(score)]), [420, 1386])

    def test_cut_inside_fast_action_is_found_by_comparing_pictures(self):
        across, down = bytes(60 + 5*x for _ in range(18) for x in range(32)), bytes(60 + 9*y for y in range(18) for _ in range(32))

        def swing(picture, i):  # An arm a quarter of the frame wide sweeps across it.
            return bytes(110 if 0 <= n % 32 - 4*i + 8 < 8 else v for n, v in enumerate(picture))
        swings = [swing(across, i) for i in range(8)]
        self.assertEqual(spotter.cuts([(i*42, 2.5, b) for i, b in enumerate(swings)]), [])
        self.assertEqual(spotter.cuts([(i*42, 2.5, b) for i, b in enumerate(swings[:4] + [swing(down, i) for i in range(4, 8)])]), [168])
        # A strobe hides this cut from FFmpeg, which only counts how much more changed than in the frame before.
        clip = self.root/"strobe.mp4"
        scene = "color=0x505050:s=320x180:r=24:d=2,drawbox=x=0:y=0:w={}:h={}:color=0x707070:t=fill,eq=brightness='.12*mod(n,2)':eval=frame"
        subprocess.run([ffmpeg(), "-loglevel", "error", "-filter_complex", f"{scene.format(160, 180)}[a];{scene.format(320, 90)}[b];[a][b]concat=n=2[v]",
                        "-map", "[v]", "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=30)
        frames = spotter._scan(clip, spotter.probe(clip), self.folder("strobe"))
        self.assertEqual(spotter.cuts(frames), [2000])

    def test_long_take_is_split_but_never_across_a_cut(self):
        numbered = spotter.shots(dict(cuts=[4000, 4300, 34000], duration_ms=40000))
        self.assertEqual(numbered, {1: (0, 3958), 3: (4300, 14186), 4: (14186, 24072), 5: (24072, 33958), 6: (34000, 39958)})

    def test_parts_of_a_long_episode_join_without_a_false_cut(self):
        info = dict(spotter.probe(EPISODE), duration_ms=14000)
        whole = spotter.cuts(spotter._scan(EPISODE, info, self.folder("one")))
        with patch.object(spotter, "PART_MS", 3500):
            parts = spotter._scan(EPISODE, info, self.folder("four"))
        self.assertEqual((spotter.cuts(parts), len(parts)), (whole, 14*24))
        self.assertEqual(sorted(p.name for p in (self.root/"one"/"stills").iterdir()), sorted(p.name for p in (self.root/"four"/"stills").iterdir()))
        # Grain changes every frame, so a decoder that starts partway through sees its second frame as a cut.
        grain = self.root/"grain.mp4"
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "color=gray:s=320x180:r=24:d=8,noise=alls=60:allf=t",
                        "-pix_fmt", "yuv420p", str(grain)], check=True, timeout=30)
        with patch.object(spotter, "PART_MS", 2000):
            self.assertEqual(spotter.cuts(spotter._scan(grain, dict(spotter.probe(grain), duration_ms=8000), self.folder("grain"))), [])

    def test_study_finds_true_boundaries_words_and_sudden_sounds_once(self):
        run = self.begin()
        index = spotter.read_json(Path(spotter.read_json(run/"run.json")["study"])/"index.json")
        # The cutter's clock starts with the earliest stream, here a sliver of audio before the first picture.
        late = -index["offset_ms"]
        self.assertTrue(0 <= late < 30)
        self.assertEqual(index["cuts"], [t+late for t in (3000, 5000, 8000, 11000)])
        numbered = spotter.shots(index)
        self.assertEqual({n: b-a for n, (a, b) in numbered.items() if 1 < n < 5}, {2: 1958, 3: 2958, 4: 2958})
        for n, side in ((2, 10), (3, 300)):  # The first and last frames of each dark shot belong to it.
            a, b = numbered[n]
            (files,), _ = spotter._frames(EPISODE, a, [0, b-a], [f"crop=8:8:{side}:80,format=gray"], self.root, f"n{n}")
            self.assertTrue(all(min(self.pixels(f)) > 18 for f in files), n)
        self.assertEqual([line["text"] for line in index["lines"]], ["Where did it go?", "Over there, on the ladder."])
        self.assertEqual([round(t/100) for t in index["hits"]], [85])
        with patch.object(spotter, "_scan", side_effect=AssertionError("read twice")):
            self.begin()

    def test_footage_counts_each_moment_once(self):
        shots = [dict(start=10, available_ms=5000), dict(start=10, available_ms=2000), dict(start=13, available_ms=4000),  # One moment, three ways.
                 dict(start=30, available_ms=1100), dict(start=40, available_ms=700, original_ms=600),  # Too short for a line, but one has its own sound.
                 dict(start=52, available_ms=3000)]
        talk = [dict(parts=[dict(start=50, original_ms=4000), dict(start=54, original_ms=6000)])]
        self.assertEqual(spotter.held(shots, []), 11)
        self.assertEqual(spotter.held(shots, talk), 18)

    def test_a_thin_choice_is_asked_about_once_and_then_accepted(self):
        run, choice = self.begin(), dict(picks=[dict(shot=1, why=""), dict(shot=4, why="")])
        with patch.object(spotter, "ENOUGH", 100):
            with self.assertRaisesRegex(spotter.agent.Unusable, "run to 6 s.*at least 100 s to choose from"):
                self.reply(run, choice)
            self.assertEqual(spotter.read_json(run/"run.json")["status"], "find")
            self.reply(run, choice)  # The scene may have no more to give.
        self.assertEqual(spotter.read_json(run/"run.json")["status"], "describe")

    @patch.object(qa, "hear", return_value=None)
    def test_a_video_led_by_dialogue_asks_once_for_enough_of_it(self, hear):
        talk = dict(id="who-ate-it", from_shot=1, to_shot=3, words=" ".join(t for *_, t in TALK), why="It is funny.")
        invented = dict(talk, id="made-up", words="I baked it for the king of France and all of his horses.")
        choice = dict(picks=[dict(shot=1, why=""), dict(shot=3, why="")], exchanges=[talk, invented])
        with patch.object(spotter, "TALKED", 60):
            run = self.begin("S01E03")  # Led by its dialogue unless told otherwise.
            self.assertIn("it opens on an exchange", (run/"find"/"prompt.md").read_text())
            with self.assertRaisesRegex(spotter.agent.Unusable, r"match the sound run to \d+ s, and this video needs 60 s.*made-up was turned away: Its words don't match"):
                self.reply(run, choice)
            self.reply(run, choice)
            self.assertEqual(spotter.read_json(run/"run.json")["status"], "describe")
            narrated = self.begin("S01E03", sound="narration")
            self.reply(narrated, choice)
            self.assertEqual(spotter.read_json(narrated/"run.json")["status"], "describe")

    def test_idea_and_episode_become_a_list_crafter_accepts(self):
        run = self.begin()
        self.assertTrue((run/"find"/"sheet-01.jpg").is_file())
        self.reply(run, dict(picks=[dict(shot=n, why="Needed.") for n in (4, 1, 5, 3)]))
        self.assertEqual([p.name for p in sorted((run/"describe").glob("*.jpg"))], [f"shot-000{n}-1.jpg" for n in (1, 3, 4, 5)])
        box = [dict(what="white box", at=STILL)]
        self.reply(run, dict(shots=[
            described(4, "box-bangs", "A white box sits still. A bang.", box, from_ms=400, sound_ms=900),
            described(4, "box-still", "A white box sits still.", box),
            described(1, "box-drifts", "A white box drifts right.", [dict(what="white box", at=[[0, 18, 26], [1500, 28, 35], [2900, 37, 44]])], sound_ms=800),
            described(5, "box-crosses", "A white box crosses the room.", [dict(what="white box", at=[[0, 0, 7], [1500, 42, 49], [2900, 81, 88]])]),
            described(3, "a-guess", "A man hides in the dark.", [dict(what="man", at=STILL)]),
            described(3, "no-name", "It is dark.", [dict(what="cat", at=STILL)])]))
        middle = spotter.read_json(run/"described.json")
        self.assertEqual(middle["dropped"], [])  # Positions for something unnamed cost the crop, not the shot.
        self.assertEqual(middle["notes"], ["box-drifts: no original sound. Nothing sudden is heard there."])
        self.assertEqual({s["id"]: "pan" in s for s in middle["shots"]},
                         {"box-drifts": True, "a-guess": True, "box-still": True, "box-bangs": True, "box-crosses": False, "no-name": False})
        self.reply(run, dict(shots=[verdict("box-bangs", crop="keeps", sound="fits"), verdict("box-still", crop="loses", problem="Too near the edge."),
                                    verdict("box-drifts", crop="keeps", description="wrong", problem="It is grey.", correction="A pale box  drifts."), verdict("box-crosses"),
                                    verdict("a-guess", description="wrong", crop="loses", problem="There is no man."),
                                    verdict("no-name", description="wrong", problem="Nothing can be seen.")]))
        made = spotter.read_json(run/"shots.json")
        self.assertEqual([(s["id"], round(s["start"], 1), s["available_ms"], shape(s)) for s in made["shots"]],
                         [("box-drifts", 0, 2900, "phone"), ("box-still", 8, 2900, "square"), ("box-bangs", 8.4, 2500, "phone"), ("box-crosses", 11, 2900, "full")])
        bang, = [s for s in made["shots"] if "original_ms" in s]
        self.assertEqual(bang["original_ms"], 900)
        self.assertAlmostEqual(bang["gain_db"], -7, delta=1)  # The bang fills most of 0.4 s at about -15 dBFS.
        self.assertEqual(made["shots"][0]["description"], "A pale box drifts.")
        report = (run/"report.md").read_text()
        for text in ("a-guess: There is no man.", "box-still: a square, not a phone crop. Too near the edge.", "2 fill a phone and 1 plays as a square. The rest", "no-name", "box-drifts: description corrected. It is grey.",
                     "# 4 checked shots, 9 s of footage", "**Thin.**"):
            self.assertIn(text, report)

        with patch.object(crafter, "OPENING_MS", 0):  # One second of sound is too little for a real cut.
            given = crafter.prepare(SimpleNamespace(shots=run/"shots.json", sources=None, topic="Who saw the box?", instructions=crafter.INSTRUCTIONS),
                                    self.root/"crafter")
        briefs = [run/step/"prompt.md" for step in spotter.STEPS] + [given/"prompt.md"]
        for text in [p.read_text() for p in briefs]:
            for private in ("S01E02", str(EPISODE.parent), "8.4", ".mkv", "00:0"):
                self.assertNotIn(private, text)
        self.assertNotIn("Who saw the box?", (run/"check"/"prompt.md").read_text())  # The checker judges the frames, not the story.
        with self.assertRaisesRegex(ValueError, "finished"):
            spotter.finish(run)

    def test_crop_holds_what_is_named_through_the_real_cutter_filter(self):
        crop = 100*9/16/(16/9)

        def found_for(*keep, end=2900, dar=16/9):
            return spotter.crop_for([dict(what=str(n), at=at) for n, at in enumerate(keep)], 0, end, dar)
        self.assertEqual(found_for([[0, 1, 99], [1500, 1, 99], [2900, 1, 99]]), {})
        self.assertEqual(found_for([[0, 71, 78], [900, 71, 78]]), {})  # Nobody knows where it went.
        big = [[0, 48, 80], [1500, 50, 84], [2900, 52, 85]]
        face = found_for(big)
        self.assertEqual(shape(face), "phone")
        self.assertTrue(48 < face["pan"]*(100-crop) < 56, face)  # Wider than the crop, so its outer edges may go.
        self.assertEqual(shape(found_for(big, [[0, 86, 89]])), "square")
        for at in (STILL, [[0, 0, 7], [1500, 5, 9], [2900, 10, 15]], [[0, 90, 100], [1500, 85, 95], [2900, 80, 90]]):
            left = found_for(at)["pan"]*(100-crop)
            self.assertTrue(left <= min(a for _, a, _ in at) and max(b for _, _, b in at) <= left+crop+.1, (at, left))
        # The hand-made crop that lost the fly sat at 0.48.
        for n, (piece, found) in enumerate(((found_for(STILL), True), (dict(pan=.48), False), (dict(pan=.6, square=True), True), (dict(pan=0, square=True), False))):
            size = "64:64" if piece.get("square") else "36:64"
            (files,), _ = spotter._frames(EPISODE, 8000, [0, 1500, 2900], [f"{spotter._crop(piece)},scale={size},format=gray"], self.root, f"t{n}")
            for file in files:
                self.assertEqual(sum(v > 200 for v in self.pixels(file)) > 40, found, (piece, file.name))

    def test_a_widescreen_film_keeps_its_close_crops(self):
        film = 2.4
        self.assertEqual(round(spotter.crop_width(film)), 23)
        for what, text, found in (("Snape's face", "Snape's pale face above his wand.", True), ("the wolf's head and chest", "The wolf's head and hairy chest.", True),
                                  ("Snape’s face", "Snape's face.", True), ("cat", "It is dark, so concatenate.", False), ("Ron", "Hermione stares.", False)):
            self.assertEqual(spotter.named(what, text), found, what)
        teacher, girl, boy = (dict(what=w, at=[[0, *a], [340, *b], [688, *c]]) for w, a, b, c in (
            ("teacher", (69, 76), (67, 73), (67, 73)), ("girl", (54, 63), (54, 62), (50, 60)), ("boy", (64, 69), (64, 69), (61, 66))))
        self.assertEqual(shape(spotter.crop_for([teacher, boy, girl], 0, 688, film)), "square")  # All three fit one.
        crop, end = spotter.tighten([teacher, boy, girl], 0, 688, film)  # The girl at the edge is let go. The teacher and boy fill the phone.
        self.assertEqual((end, shape(crop)), (688, "phone"))
        self.assertTrue(crop["pan"]*(100-23.4) <= 61 and crop["pan"]*(100-23.4)+23.4 >= 76, crop)
        crop, end = spotter.tighten([teacher, boy, girl], 0, 688, film, (True,))  # A version meant as a square keeps all three.
        self.assertEqual((end, shape(crop)), (688, "square"))
        self.assertTrue(crop["pan"]*(100-41.7) <= 50 and crop["pan"]*(100-41.7)+41.7 >= 76, crop)
        drifts = [dict(what="wolf", at=[[0, 42, 52], [2000, 44, 54], [3000, 60, 70], [4000, 80, 90]])]
        self.assertEqual(spotter.crop_for(drifts, 0, 4000, film), {})
        crop, end = spotter.tighten(drifts, 0, 4000, film)  # The first part holds, so only the end goes.
        self.assertTrue(2000 <= end <= 3000 and shape(crop) == "phone", end)
        self.assertEqual(spotter.tighten([dict(what="car", at=[[0, 0, 10], [500, 45, 55], [1000, 90, 100]])], 0, 1000, film), ({}, 1000))

    def test_a_square_takes_over_when_a_phone_crop_loses_something(self):
        for dar in (2.4, 16/9):
            phone, square = spotter.crop_width(dar), spotter.crop_width(dar, True)
            for pan in (0, .05, .5, .93, 1):
                left, wide = pan*(100-phone), spotter.wider(dict(pan=pan), dar)
                start = wide["pan"]*(100-square)
                self.assertTrue(wide["square"] and start <= left+.1 and left+phone <= start+square+.1, (dar, pan, wide))
        self.assertEqual(spotter.wider(dict(pan=.5, square=True), 2.4), {})  # Only the full frame is left.
        self.assertEqual(spotter.wider(dict(pan=.5), 1), {})

    def test_tight_versions_and_crops_that_hold_in_part_become_their_own_entries(self):
        run = self.begin()
        self.reply(run, dict(picks=[dict(shot=n, why="Needed.") for n in (4, 1, 5)]))
        for width in ('"phone_width": 32', '"square_width": 56'):
            self.assertIn(width, (run/"describe"/"prompt.md").read_text())
        still, crossing = [dict(what="white box", at=STILL)], [dict(what="white box", at=[[0, 0, 7], [1500, 42, 49], [2900, 81, 88]])]
        self.reply(run, dict(shots=[
            described(4, "box-still", "A white box sits still.", still),
            described(1, "box-drifts", "A white box drifts right.", [dict(what="white box", at=[[0, 18, 26], [1500, 28, 35], [2900, 37, 44]])]),
            described(5, "box-crosses", "A white box crosses the room.", crossing),
            described(5, "box-crosses-square", "A white box.", crossing),
            described(5, "box-lost-close", "A white box.", [dict(what="white box", at=[[0, 0, 7], [500, 50, 57], [2900, 81, 88]])]),
            described(4, "box-still-close", "A white box.", still)]))
        middle = spotter.read_json(run/"described.json")
        self.assertEqual([d["id"] for d in middle["dropped"]], ["box-lost-close"])  # Too fast to hold for a second, and listed in full.
        square, = [s for s in middle["shots"] if s["id"] == "box-crosses-square"]
        self.assertTrue(shape(square) == "square" and 1500 <= square["available_ms"] < 2900, square)
        with self.assertRaisesRegex(ValueError, "box-drifts doesn't match"):
            self.reply(run, dict(shots=[verdict("box-still", crop="keeps"), verdict("box-still-close", crop="keeps"), verdict("box-crosses-square", crop="keeps"),
                                        verdict("box-drifts", crop=[1800, 0]), verdict("box-crosses")]))
        self.reply(run, dict(shots=[
            verdict("box-still", crop="keeps"),
            verdict("box-still-close", crop=[400, 2920], problem="It starts cut off.", correction="A white box, whole."),
            verdict("box-crosses-square", crop=[0, 1200], problem="It runs off.", correction="A white box sets off."),
            verdict("box-drifts", crop=[0, 1800], problem="It drifts out.", correction="A box begins to drift."), verdict("box-crosses")]))
        made = {s["id"]: s for s in spotter.read_json(run/"shots.json")["shots"]}
        self.assertEqual({k: (round(s["start"], 1), s["available_ms"], shape(s), s["description"]) for k, s in made.items()}, {
            "box-drifts-close": (0, 1800, "phone", "A box begins to drift."), "box-drifts": (0, 2900, "square", "A white box drifts right."),
            "box-still": (8, 2900, "phone", "A white box sits still."), "box-still-close": (8.4, 2500, "phone", "A white box, whole."),
            "box-crosses-square": (11, 1200, "square", "A white box sets off."), "box-crosses": (11, 2900, "full", "A white box crosses the room.")})
        self.assertIn("box-drifts-close: phone crop for 1.8 s of the shot. It drifts out.", (run/"report.md").read_text())

    @patch.object(qa, "hear", return_value=None)
    def test_an_exchange_becomes_one_entry_split_at_the_cameras_cuts(self, hear):
        run = self.begin("S01E03", sound="dialogue")
        self.assertIn("mostly the show's own dialogue", (run/"find"/"prompt.md").read_text())
        talk = dict(id="who-ate-it", from_shot=1, to_shot=3, words=" ".join(t for *_, t in TALK), why="It is funny.")
        invented = dict(talk, id="made-up", words="I baked it for the king of France and all of his horses.")
        with self.assertRaisesRegex(ValueError, "None of the exchanges can be used: made-up, Its words don't match"):
            self.reply(run, dict(picks=[dict(shot=1, why=""), dict(shot=3, why="")], exchanges=[invented]))
        self.reply(run, dict(picks=[dict(shot=1, why=""), dict(shot=3, why="")], exchanges=[talk, invented]))
        self.assertEqual([p.name for p in sorted((run/"describe").glob("*.jpg"))],
                         ["shot-0001-1.jpg", "shot-0003-1.jpg", "who-ate-it-1-1.jpg", "who-ate-it-2-1.jpg", "who-ate-it-3-1.jpg"])
        shots = [described(1, "box-left", "A white box.", [dict(what="white box", at=[[0, 12, 20], [1000, 12, 20], [1900, 12, 20]])], to_ms=1900),
                 described(3, "box-runs", "A white box runs.", [dict(what="white box", at=[[0, 0, 7], [1900, 41, 48], [3800, 83, 90]])], to_ms=3800)]
        parts = [dict(id=f"who-ate-it-{n}", from_ms=0, description="A white box waits.", keep=[dict(what="white box", at=[[0, *at], [800, *at], [1700, *at]])])
                 for n, at in ((1, (12, 20)), (2, (71, 78)), (3, (0, 99)))]
        with self.assertRaisesRegex(ValueError, "every part of every exchange, and no others"):
            self.reply(run, dict(shots=shots, parts=parts[:2]))
        with self.assertRaisesRegex(ValueError, "exact words of every exchange once"):
            self.reply(run, dict(shots=shots, parts=parts))
        words = [dict(id="who-ate-it", words=talk["words"])]
        with self.assertRaisesRegex(ValueError, "own id"):
            self.reply(run, dict(shots=[*shots, dict(shots[0], id="who-ate-it-2")], parts=parts, exchanges=words))
        self.reply(run, dict(shots=shots, parts=parts, exchanges=words))
        middle = spotter.read_json(run/"described.json")["exchanges"][0]["parts"]
        self.assertEqual([shape(p) for p in middle], ["phone", "phone", "full"])  # The last box is wider than any crop.
        verdicts = [verdict("box-left", crop="keeps"), verdict("box-runs"), verdict("who-ate-it-1", crop="keeps"), verdict("who-ate-it-3")]
        with self.assertRaisesRegex(ValueError, "corrected description for who-ate-it-2"):  # It can't be dropped, so it needs true words.
            self.reply(run, dict(shots=[*verdicts, verdict("who-ate-it-2", crop="keeps", description="wrong", problem="It is a dog.")]))
        self.reply(run, dict(shots=[*verdicts, verdict("who-ate-it-2", crop="loses", description="wrong", problem="It moves.", correction="A box  moves.")]))
        made = spotter.read_json(run/"shots.json")["shots"]
        whole, = [s for s in made if "parts" in s]
        self.assertEqual((whole["id"], whole["says"]), ("who-ate-it", talk["words"]))
        self.assertEqual([(shape(p), p["description"]) for p in whole["parts"]], [("phone", "A white box waits."), ("square", "A box moves."), ("full", "A white box waits.")])
        self.assertTrue(.2 < whole["start"] < .5 and 5600 < whole["start"]*1000+whole["original_ms"] < 6200, whole["start"])
        for p, cut in zip(whole["parts"][1:], (2, 4)):  # Each part starts on its own first frame, never on the shot before.
            self.assertTrue(0 <= p["start"]-cut < 2/24, (p["start"], cut))
        self.assertEqual([[c["text"] for c in p["captions"]] for p in whole["parts"]],
                         [["Who ate my pie?", "It was the dog."], ["It was the dog.", "I saw him."], ["We don't have a dog."]])
        self.assertEqual(" ".join(p["words"] for p in whole["parts"]), talk["words"])
        report = (run/"report.md").read_text()
        for text in ("2 checked shots and 1 exchange, 8 s of footage", "who-ate-it: ", "3 shots. 1 fills a phone and 1 plays as a square.", "made-up: Its words don't match", "who-ate-it-2: a square, not a phone crop."):
            self.assertIn(text, report)
        for step in spotter.STEPS:
            for private in ("S01E03", str(EPISODE.parent), ".mkv", "gain_db"):
                self.assertNotIn(private, (run/step/"prompt.md").read_text())
        plan = dict(title="The pie", tone="playful", scenes=[dict(id="box-left", line="Someone ate a pie."), dict(id="who-ate-it", original=True),
                                                             dict(id="box-runs", line="There it goes.", extra=True)])
        choices = crafter.shot_choices(spotter.read_json(run/"shots.json"))
        script = crafter.tv_script(plan, "Test show", choices)
        self.assertEqual([s.get("joined") for s in script["scenes"]], [None, False, True, True, None])
        self.assertEqual([shape(s) for s in script["scenes"][1:4]], ["phone", "square", "full"])

    def test_one_long_shot_can_move_its_crop_from_one_speaker_to_the_other(self):
        lines = [(0, 1500, "Who ate my pie?"), (2000, 3400, "It was the dog.")]
        whole = dict(id="who", length_ms=4000, says="Who ate my pie? It was the dog.", heard=said(lines), listed=[],
                     parts=[dict(id="who-1", start=10.0, frames=96, original_ms=4000, captions=[], words="")])

        def view(start, end, left, name="woman"):
            return dict(id="who-1", from_ms=start, description=f"A {name} speaks.", keep=[dict(what=name, at=[[t, left, left+12] for t in (start, (start+end)//2, end)])])
        notes = []
        one, two = spotter.pictured([view(1900, 4000, 80, "man"), view(0, 1900, 8)], [json.loads(json.dumps(whole))], 2.35, notes)[0]["parts"]
        self.assertEqual(([one["id"], two["id"]], [one["frames"], two["frames"]], notes), (["who-1", "who-2"], [46, 50], []))
        self.assertAlmostEqual(two["start"], one["start"]+46/24, places=3)  # The sound underneath has to run straight on.
        self.assertTrue(one["pan"] < .2 < .8 < two["pan"], (one["pan"], two["pan"]))
        self.assertEqual([(p["words"], p["description"]) for p in (one, two)], [("Who ate my pie?", "A woman speaks."), ("It was the dog.", "A man speaks.")])
        self.assertEqual([c["text"] for c in two["captions"]], ["It was the dog."])
        both = view(0, 4000, 8)
        both["keep"][0]["at"] = [[t, 8, 92] for t in (0, 2000, 4000)]
        only, = spotter.pictured([both], [json.loads(json.dumps(whole))], 2.35, notes)[0]["parts"]
        self.assertNotIn("pan", only)
        only, = spotter.pictured([view(0, 4000, 8), view(3500, 4000, 80, "man")], [json.loads(json.dumps(whole))], 2.35, notes)[0]["parts"]
        self.assertEqual((only["frames"], notes), (96, ["who-1: left out a view that would only flash by."]))
        with self.assertRaisesRegex(ValueError, "time it starts"):
            spotter.pictured([dict(view(0, 4000, 8), from_ms="now")], [json.loads(json.dumps(whole))], 2.35, notes)

    def test_subtitles_move_up_only_where_they_would_cover_a_mouth(self):
        lines = [dict(start_ms=100, end_ms=800, text="Who?"), dict(start_ms=900, end_ms=1600, text="Me?")]
        part = lambda **changes: dict(dict(start=.2, original_ms=1700, pan=.2, captions=lines), **changes)
        usual, low = dict(x=200, y=200, w=500, h=350), dict(x=50, y=430, w=780, h=440)
        above, aside, tall = dict(x=300, y=140, w=200, h=150), dict(low, x=720, w=200), dict(x=100, y=180, w=700, h=700)
        parts = [part(), part(), part(captions=[]), part(captions=lines[:1]), part(), part(), part(square=True), part()]
        del parts[-1]["pan"]  # On a square or a full frame they sit below the picture.
        with patch.object(qa, "faces", return_value=[[], [low], [usual], [usual], [tall], [low], [above], [aside], []]) as faces:
            spotter.raised(CHAT, [dict(parts=parts[:3]), dict(parts=parts[3:])])
        self.assertEqual([p.get("position") for p in parts], ["top", None, None, "top", None, None, None, None])  # A forehead may be crossed.
        self.assertEqual(len(faces.call_args.args[0]), 9)  # One still in the middle of each line.
        alone = part()
        spotter.raised(CHAT, [dict(parts=[alone])])  # Without Apple's tools they stay where they are.
        self.assertNotIn("position", alone)

    def test_a_crop_slides_a_little_to_clear_the_face_beside_it(self):
        main, beside = dict(x=300, y=300, w=60, h=140), dict(x=420, y=280, w=60, h=150)  # The crop runs from 137 to 453, so it slices the second.
        shots = [dict(start=8, original_ms=2000, pan=.2, room=room) for room in ([5, 26], [5, 26], [5, 26], [13, 14], [5, 26], [5, 14])]
        stills = [[main, beside]]*3 + [[main, dict(beside, h=90)]]*3 + [[beside]]*3 + [[main, beside]]*3 + [[main]]*3 + [[main, beside]]*3
        with patch.object(qa, "faces", return_value=stills) as faces:
            spotter.framed(EPISODE, [dict(parts=shots)], 16/9)
        self.assertEqual(len(faces.call_args.args[0]), 18)
        # Someone small in the background, a main face the Mac can't see, or no room to move all leave it alone.
        self.assertEqual([p["pan"] for p in shots[1:5]], [.2]*4)
        both, alone = (shots[n]["pan"]*(1000-316) for n in (0, 5))
        self.assertTrue(both+316 >= 475 and both < 180, both)
        self.assertTrue(alone+316 <= 425 and alone > 90, alone)  # With room on the other side only, it leaves the second face out.
        square = dict(start=8, original_ms=2000, pan=.2, square=True, room=[0, 30])  # From 87 to 650, so both faces are in it already.
        with patch.object(qa, "faces", return_value=[[main, beside]]*3):
            spotter.framed(EPISODE, [dict(parts=[square])], 16/9)
        self.assertEqual(square["pan"], .2)
        self.assertFalse(any("room" in p for p in shots))
        with patch.object(qa, "faces", return_value=None):  # Without Apple's tools.
            spotter.framed(EPISODE, [dict(parts=[dict(shots[1], room=[5, 26])])], 16/9)

    def test_no_still_shows_the_shot_after(self):
        taken = []
        with patch.object(spotter, "_sheet", side_effect=lambda images, *a, **k: taken.extend(map(self.pixels, images))):
            spotter.strips(CHAT, {("part", "part"): (0, 2000)}, self.folder("stills"))
        self.assertEqual(len(taken), 9)
        self.assertTrue(all(still[140*480+75] > 200 for still in taken))  # The box jumps away at the cut, on the frame at 2 seconds.

    def test_stills_match_the_cutter_when_a_film_runs_at_its_own_speed(self):
        film = self.root/"film.mkv"  # 100 white frames take a hair longer here than 100 of the cutter's, then it cuts to black.
        subprocess.run([ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "color=white:size=32x32:r=24000/1001:d=6,drawbox=t=fill:color=black:enable='gte(n,100)'",
                        "-c:v", "libx264", str(film)], check=True, timeout=30)
        (stills,), at = spotter._frames(film, 0, [n*spotter.FRAME for n in (0, 99, 100, 101)], ["scale=32:32"], self.root, "f")
        self.assertEqual([self.pixels(still)[0] > 128 for still in stills], [True, True, True, False], at)
        self.assertEqual(spotter.lay_out(0, 5000, [round(100*1001/24)])[0], (0, 101))

    def test_the_words_may_fix_a_mishearing_but_not_change_what_is_said(self):
        heard = said([(0, 600, "Good morning."), (900, 2000, "Expecto petronum he cried."), (2400, 3000, "Then it fled.")])
        words, before, after = spotter.timed("“Expecto Patronum!” he cried.", heard)
        self.assertEqual([w["text"] for w in words], ["“Expecto", "Patronum!”", "he", "cried."])
        self.assertEqual((words[0]["start_ms"], words[-1]["end_ms"], before, after), (900, 2000, 600, 2400))
        # “it” also ends the line before. The nearer one counts, so the exchange doesn't begin with someone else's words.
        heard = said([(0, 900, "I will never eat it"), (1500, 2400, "again and again and again"), (3000, 3900, "Is it raining outside today?")])
        self.assertEqual(spotter.timed("It raining outside today?", heard)[0][0]["start_ms"], heard[-4]["start_ms"])
        heard = said([(0, 1000, "Don't worry about it."), (1800, 2400, "Yeah, forget him.")])  # So does this “him”.
        words, _, after = spotter.timed("Don't worry about him.", heard)
        self.assertEqual((words[-1]["text"], words[-1]["end_ms"], after), ("him.", 1000, 1800))
        for bad, reason in (("Good morning to you. Then it fled.", "leave out"), ("Good evening everyone in the hall tonight.", "don't match"), ("Fled.", "don't match")):
            with self.assertRaisesRegex(ValueError, reason):
                spotter.timed(bad, said([(0, 600, "Good morning to you."), (900, 2000, "Expecto patronum he cried out loud."), (2400, 3000, "Then it fled.")]))

    def test_scanned_subtitles_get_their_capital_i_back(self):
        srt = "1\n00:00:01,000 --> 00:00:02,000\nl-l'll ask. lt's late, l think.\n\n2\n00:00:03,000 --> 00:00:04,000\nLive a little, love. C'est l'amour.\n"
        self.assertEqual([line["text"] for line in spotter._lines(srt)], ["I-I'll ask. It's late, I think.", "Live a little, love. C'est l'amour."])

    def test_words_the_mac_missed_come_from_the_subtitles_or_are_left_off(self):
        heard = said([(0, 500, "No."), (3000, 5000, "Point it at the wardrobe"), (6000, 7000, "Well done, everyone.")])
        lines = [dict(text="No.", start_ms=0, end_ms=500), dict(text="Point it at the wardrobe...", start_ms=2900, end_ms=5000),
                 dict(text="Ha! Riddikulus!", start_ms=7600, end_ms=9000), dict(text="Well done, everyone.", start_ms=11000, end_ms=12000)]
        said_so = "Point it at the wardrobe... Ha! Riddikulus!"
        self.assertEqual(" ".join(w["text"] for w in spotter.timed(said_so, heard)[0]), "Point it at the wardrobe...")
        words, _, after = spotter.timed(said_so, heard[:-3], spotter._spread_words(lines, 0, 12000))
        self.assertEqual(([w["text"] for w in words[-2:]], words[-1]["start_ms"], words[-1]["end_ms"], after), (["Ha!", "Riddikulus!"], 8300, 9000, None))
        # Sounding alike counts over a pause. A different word there belongs to someone else.
        for other, kept in (("Ridiculous!", 7), ("Wonderful!", 6)):
            self.assertEqual(len(spotter.timed(said_so, [*heard[:-3], *said([(8000, 8300, "Ha!"), (9000, 9600, other)])])[0]), kept)

    def test_a_last_word_the_mac_missed_stays_out_of_the_next_line(self):
        line, heard = "As long as you see it, we'll see it.", said([(0, 2000, "As long as you see it, we'll see"), (2600, 3400, "Now, when I")])
        listed = spotter._spread_words([dict(text=line, start_ms=0, end_ms=2900), dict(text="Now, when I", start_ms=2700, end_ms=3400)], 0, 4000)
        words, _, after = spotter.timed(line, heard, listed)
        self.assertEqual((words[-1], after), (dict(text="it.", start_ms=2000, end_ms=2260), 2600))
        # With something else heard before it, the subtitle is the better guide.
        later = spotter._spread_words([dict(text="As long as you see it, we'll see", start_ms=0, end_ms=2000), dict(text="it.", start_ms=3300, end_ms=3600)], 0, 4000)
        self.assertEqual(spotter.timed(line, heard, later)[0][-1], dict(text="it.", start_ms=3300, end_ms=3600))
        # Its subtitle can also outlast the sound. The word still gets shown.
        self.assertEqual(spotter.timed(line, heard[:-3], listed, 2200)[0][-1], dict(text="it.", start_ms=2000, end_ms=2200))

    def test_the_sound_stops_once_the_last_word_is_heard_whole(self):
        # The word is timed as ending at 2.6 s. It really runs on to 2.95 s, and the next line starts at 3.4 s.
        samples = array("h", [(8000 if n//40 % 2 else -8000) if n < 2950*16 or n > 3400*16 else 0 for n in range(5000*16)])

        def hear(wav):
            with wave.open(str(wav)) as sound:
                ms = sound.getnframes()//16-1000  # Half a second of silence is added at each end.
            return said([(0, 2600, "He has the wrist "+("rock" if ms < 2900 else "rocket" if ms < 3500 else "rocket You're"))])
        with tempfile.TemporaryDirectory() as tmp, patch.object(qa, "hear", side_effect=hear):
            # Never under half a second of another shot, unless the film itself cuts that fast.
            for cuts, low, high in (([], 2950, 3400), ([3100], 2950, 3100), ([2700], 3200, 3400), ([2700, 3000], 3000, 3000)):
                with self.subTest(cuts=cuts):
                    self.assertTrue(low <= spotter.stop(samples, 2600, 3250 if not cuts else 3400, cuts, "He has the wrist rocket.", Path(tmp)) <= high)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        self.assertLessEqual(spotter.stop(samples, 2600, 2700, [], "He has the wrist rocket."), 2715)  # Without Apple's tools.

    def test_a_mumble_can_be_written_as_one(self):
        heard = said([(0, 1200, "What frightens you most?"), (3000, 3400, "Sorry?"), (3900, 4700, "Professor Snape.")])
        words, *_ = spotter.timed("What frightens you most? (mumbles) Sorry? Professor Snape.", heard)
        self.assertEqual([(c["text"], c["start_ms"]) for c in spotter.written(words, 0, 5000)][1:],
                         [("(mumbles)", 1160), ("Sorry?", 2960), ("Professor Snape.", 3860)])  # The answer waits for its own words.

    def test_a_shortened_subtitle_can_be_put_right_from_what_was_heard(self):
        heard = said([(0, 2400, "And I believe you live with your grandmother?"), (2600, 5000, "Yes, but I don't want that boggart to turn into her.")])
        made = dict(id="x", length_ms=5200, heard=heard, listed=[], parts=[dict(id="x-1", start=10.0, frames=60, original_ms=2500), dict(id="x-2", start=12.5, frames=65, original_ms=2709)])
        spotter.subtitled(made, spotter._plain("-You live with your grandmother? -I don't want it to turn into her."))
        self.assertEqual(made["says"], "You live with your grandmother? I don't want it to turn into her.")
        full = "And I believe you live with your grandmother? Yes, but I don't want that boggart to turn into her."
        spotter.subtitled(made, full)
        self.assertEqual([made["says"], " ".join(p["words"] for p in made["parts"])], [full]*2)
        self.assertEqual(made["parts"][0]["captions"][0], dict(start_ms=0, end_ms=made["parts"][0]["captions"][0]["end_ms"], text="And I believe you live"))

    def test_subtitles_follow_the_words_and_run_on_over_a_cut(self):
        words = said([(1000, 2000, "Turn to page"), (3500, 4200, "394."), (4300, 5600, "You heard me, all of you.")])
        cues = spotter.written(words, 900, 5000)
        self.assertEqual([c["text"] for c in cues], ["Turn to page", "394.", "You heard me,\nall of you."])
        self.assertLess(cues[0]["end_ms"], cues[1]["start_ms"]-1000)  # A long pause clears the screen.
        self.assertEqual(cues[1]["end_ms"], cues[2]["start_ms"])      # A short one doesn't blink.
        self.assertEqual(cues[2]["end_ms"], 5000)                     # Neither does the last one, just before the end.
        quick = spotter.written(said([(0, 200, "Oh."), (300, 1900, "I was at home."), (4000, 4200, "No.")]), 0, 5000)
        self.assertEqual([c["text"] for c in quick], ["Oh.\nI was at home.", "No."])  # A flash of a word joins the next line.
        # The Mac stretches a word over the pause after it, so the starts give the pause away.
        for text, pace, lines in (("One, two, three.", 900, ["One,", "two,", "three."]), ("He went into the cave.", 900, ["He went into the cave."]),
                                  ("- Not you, perhaps.", 900, ["- Not you,", "perhaps."]), ("This is it.", 1600, ["This", "is", "it."])):
            slow = spotter.written([dict(text=w, start_ms=n*pace, end_ms=n*pace+pace, confidence=1) for n, w in enumerate(text.split())], 0, 9000)
            self.assertEqual([c["text"] for c in slow], lines)
        both = [spotter.shared(cues, a, b) for a, b in ((0, 4000), (4000, 1000))]
        self.assertEqual([both[0][-1]["text"], both[1][0]["text"]], [cues[2]["text"]]*2)
        self.assertEqual((both[0][-1]["end_ms"], both[1][0]["start_ms"]), (4000, 0))
        self.assertEqual(spotter.lay_out(0, 4000, [80, 1000, 1100, 3900]), [(0, 24), (24, 96)])  # A shot of a few frames would only flash.

    @patch.object(qa, "hear")
    def test_a_films_own_subtitles_replace_the_transcript_on_its_own_clock(self, hear):
        lines = ["What have you done with the last of my pies?", "Nobody in this house has seen a single pie.", "Then why is there gravy on your chin again?",
                 "That is a very old and private wound, sir.", "I will ask the dog what he knows about it.", "The dog has always been a terrible liar, sir.",
                 "Then I shall count the pies myself tonight.", "You will find that there are none to count.", "How could you know that if nobody has looked?"]
        heard = said([(3000*n+2500, 3000*n+4500, t.replace("gravy", "navy")) for n, t in enumerate(lines)])
        path = self.root/"film.srt"

        def subtitles(late, encoding="utf-16"):
            path.write_bytes("".join(f"{n}\r\n00:00:{(3000*n+late)//1000:02},{(3000*n+late)%1000:03} --> 00:00:{(3000*n+late+2000)//1000:02},000\r\n"
                                     f"{'[THUNDER] ' if n == 2 else ''}<i>{t}</i>\r\n\r\n" for n, t in enumerate([*lines, "♪ La la la ♪"])).encode(encoding))
        subtitles(500)
        script = spotter.script_for(path, heard)
        self.assertEqual([s["text"] for s in script], lines)
        self.assertEqual(script[2]["start_ms"], 8500)  # Moved two seconds, onto the film's clock.
        self.assertIsNone(spotter.script_for(path, said([(0, 9000, "Another film entirely, with its own words and no pies at all.")])))
        # Only the few minutes around a quoted line go to the agent.
        index = dict(lines=heard, script=script)
        with patch.object(spotter, "NEAR_MS", 4000):
            self.assertEqual(list(spotter.around(index, {1: (0, 2000), 2: (9000, 11000), 3: (14000, 20000), 4: (24000, 26000)}, ["there gravy on your chin"])), [2])
        for quote in ("a line nobody ever says here", "the pies"):
            with self.assertRaisesRegex(ValueError, "Couldn't find"):
                spotter.around(index, {}, [quote])

    @patch.object(qa, "hear", return_value=None)
    def test_a_quote_narrows_the_whole_run(self, hear):
        with patch.object(spotter, "NEAR_MS", 2000):
            run = self.begin(near=["there, on the ladder"])
            self.assertEqual(spotter.read_json(run/"run.json")["near"], ["there, on the ladder"])
            self.assertNotIn("Where did it go?", (run/"find"/"prompt.md").read_text())
            with self.assertRaisesRegex(ValueError, "not 1"):
                self.reply(run, dict(picks=[dict(shot=1, why=""), dict(shot=5, why="")]))
            before = len(list((self.root/"runs").iterdir()))
            with self.assertRaisesRegex(ValueError, "Couldn't find"):
                self.begin(near=["to be or not to be"])
            self.assertEqual(len(list((self.root/"runs").iterdir())), before)

    def test_a_film_in_a_media_list_brings_its_subtitles_and_name(self):
        listed = self.root/"films.json"
        listed.write_text(json.dumps(dict(title="Test films", files=dict(S00E01=str(EPISODE)), subtitles=dict(S00E01=str(EPISODE.with_suffix(".srt"))),
                                          names=dict(S00E01="The box (1999)"))))
        study = spotter.study(EPISODE, "listed", Path(SHARED.name)/"episodes")
        heard = dict(study[1], note="The dialogue was transcribed by this Mac and has mistakes.")
        with patch.object(spotter, "study", return_value=(study[0], heard)), patch.object(spotter, "script_for", return_value=[dict(text="Hello?", start_ms=0, end_ms=900)]) as script:
            run = self.begin("S00E01", listed)
        script.assert_called_once()
        self.assertEqual(spotter.read_json(run/"run.json")["source"], "The box (1999)")
        text = (run/"find"/"prompt.md").read_text()
        self.assertIn("Hello?", text)
        self.assertIn("the film's own subtitles", text)

    def test_a_stretch_too_short_to_use_leaves_the_whole_shot(self):
        shot = dict(id="box", episode="S01E02", start=8, available_ms=2900, description="A box.", pan=.5)
        for name, changes in (("short", dict(crop=[0, 900], correction="A box.")), ("unsaid", dict(crop=[0, 2000]))):
            folder = self.folder(name)
            (folder/"answer.md").write_text(json.dumps(dict(shots=[verdict("box", problem="It leaves.", **changes)])))
            (kept,), dropped, notes = spotter.judge(folder, [shot])
            self.assertEqual((kept, dropped, notes), (dict(shot, square=True), [], ["box: a square, not a phone crop. It leaves."]))
            (kept,), dropped, notes = spotter.judge(folder, [dict(shot, square=True)])
            self.assertEqual((kept, dropped, notes), ({k: v for k, v in shot.items() if k != "pan"}, [], ["box: full frame only. It leaves."]))
        folder = self.folder("other")  # The new words describe the full picture, so a square might not show all of it.
        (folder/"answer.md").write_text(json.dumps(dict(shots=[verdict("box", crop="loses", description="wrong", problem="Two boxes.", correction="Two boxes, far apart.")])))
        (kept,), _, _ = spotter.judge(folder, [shot])
        self.assertEqual((shape(kept), kept["description"]), ("full", "Two boxes, far apart."))

    def test_original_sound_needs_a_bang_whole_words_and_enough_level(self):
        shot, line = dict(start=8.4, available_ms=2500), dict(text="Hey", start_ms=9100, end_ms=9500)
        index = dict(hits=[8500], lines=[])
        self.assertEqual(spotter.beat(EPISODE, shot, 900, index)["original_ms"], 900)
        self.assertEqual(spotter.beat(EPISODE, shot, 900, dict(index, lines=[line]))["original_ms"], 1150)  # Let the word finish.
        self.assertEqual(spotter.beat(EPISODE, dict(shot, available_ms=1000), 900, dict(index, lines=[line]))["original_ms"], 1000)  # A shout up to the cut.
        for changes, wanted, reason in ((dict(hits=[]), 900, "sudden"), (dict(lines=[dict(line, start_ms=8000)]), 900, "starts in the middle"),
                                        (dict(lines=[dict(line, end_ms=10700)]), 900, "stops in the middle"), ({}, 9000, "6 seconds"), ({}, True, "6 seconds")):
            with self.assertRaisesRegex(ValueError, reason):
                spotter.beat(EPISODE, shot, wanted, dict(index, **changes))
        with self.assertRaisesRegex(ValueError, "too quiet"):
            spotter.beat(EPISODE, dict(start=9.2, available_ms=1500), 900, dict(index, hits=[9300]))

    def test_dialogue_falls_back_to_this_mac_and_ignores_forced_tracks(self):
        info = spotter.probe(EPISODE)
        with patch.object(qa, "hear", return_value=[dict(text="Hi", start_ms=100, end_ms=300, confidence=1)]) as hear:
            lines, _, note = spotter._listen(EPISODE, info, self.root)
            self.assertEqual((lines[0]["text"], note), ("Where did it go?", ""))
            bare = self.root/"S01E03.mkv"
            bare.symlink_to(EPISODE)
            forced = dict(info, subtitles=[dict(index=2, codec="subrip", language="eng", forced=True), dict(index=3, codec="hdmv_pgs_subtitle", language="eng", forced=False)])
            lines, _, note = spotter._listen(bare, forced, self.root)
            self.assertEqual(lines[0]["text"], "Hi")
            self.assertIn("transcribed", note)
            hear.return_value = None
            self.assertIn("No dialogue", spotter._listen(bare, info, self.root)[2])

    def test_embedded_text_subtitles_are_read(self):
        both = self.root/"S01E04.mkv"
        subprocess.run([ffmpeg(), "-loglevel", "error", "-i", str(EPISODE), "-i", str(EPISODE.with_suffix(".srt")), "-map", "0", "-map", "1", "-c", "copy",
                        "-metadata:s:s:0", "language=eng", str(both)], check=True, timeout=20)
        info = spotter.probe(both)
        self.assertEqual(info["subtitles"], [dict(index=2, language="eng", codec="subrip", forced=False)])
        self.assertEqual(spotter._subtitles(both, info, self.root)[0], dict(text="Where did it go?", start_ms=400, end_ms=1900))

    def test_sudden_sounds_leave_out_speech(self):
        quiet, loud = [20]*(qa.RATE//2), [9000, -9000]*(qa.RATE//10)
        samples = array("h", quiet + loud + quiet + loud + quiet)
        self.assertEqual(spotter.hits(samples, []), [500, 1200])
        self.assertEqual(spotter.hits(samples, [dict(text="Oi", start_ms=1150, end_ms=1400)]), [500])

    def test_bad_answers_and_files_stop_with_a_reason(self):
        run = self.begin()
        with self.assertRaisesRegex(ValueError, "Save the answer"):
            spotter.finish(run)
        for picks in ([dict(shot=1, why="")], [dict(shot=1, why=""), dict(shot=99, why="")], [dict(shot=1, why=""), dict(shot=1, why="")]):
            with self.assertRaisesRegex(ValueError, "Pick 2 to 40"):
                self.reply(run, dict(picks=picks))
        self.reply(run, dict(picks=[dict(shot=1, why=""), dict(shot=4, why="")]))
        box = [dict(what="box", at=STILL)]
        with self.assertRaisesRegex(ValueError, "own id"):
            self.reply(run, dict(shots=[described(4, "a b", "A box.", box)]))
        with self.assertRaisesRegex(ValueError, "Fewer than two"):
            self.reply(run, dict(shots=[described(4, "one", "A box.", box), described(5, "not-supplied", "A box.", box), described(4, "outside", "A box.", box, to_ms=9000),
                                        described(4, "short", "A box.", box, to_ms=300), described(4, "blank", "", box)]))
        self.reply(run, dict(shots=[described(4, "one", "A box.", box), described(1, "two", "A box.", [dict(what="box", at=[[0, 18, 26]])])]))
        for rows in ([verdict("one", crop="keeps")], [verdict("one"), verdict("two")], [verdict("one", crop="keeps", sound="fits"), verdict("two")]):
            with self.assertRaises(ValueError):
                self.reply(run, dict(shots=rows))
        broken = self.root/"Season"/"S01E05.mkv"
        broken.parent.mkdir()
        broken.write_bytes(bytes(4096))
        with self.assertRaisesRegex(ValueError, "still downloading"):
            spotter.begin("An idea", "Test show", "S01E05", broken.parent, self.root/"runs", self.root/"episodes")
        half = EPISODE.read_bytes()
        broken.write_bytes(half[:len(half)//2])
        with self.assertRaisesRegex(ValueError, "still downloading"):
            spotter.begin("An idea", "Test show", "S01E05", broken.parent, self.root/"runs", self.root/"episodes")

    def test_hosted_route_needs_consent_for_frames_and_walks_every_step(self):
        command = ["spotter", "Who saw the box?", "--work", "Test show", "--episode", "S01E02", "--media", str(EPISODE.parent)]
        with patch("sys.argv", command), redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit):
            spotter.main()
        self.assertIn("--frames", error.getvalue())
        box = [dict(what="box", at=STILL)]
        replies = dict(find=dict(picks=[dict(shot=1, why=""), dict(shot=4, why="")]),
                       describe=dict(shots=[described(4, "one", "A box.", box), described(1, "two", "A grey room.", [dict(what="room", at=[[0, 0, 100]])])]),
                       check=dict(shots=[verdict("one", crop="keeps"), verdict("two")]))
        seen, sent = [], []

        def ask(prompt, folder, images):
            seen.append((folder.name, len(images), all(i.is_file() for i in images)))
            sent.append(prompt)
            return "Sorry, here are my notes." if seen == [("find", 1, True)] else json.dumps(replies[folder.name])
        run = self.begin()
        with patch("sys.argv", command+["--frames"]), patch.object(spotter, "begin", return_value=run), patch.object(spotter.agent, "ask", side_effect=ask), \
                redirect_stdout(io.StringIO()) as out:
            spotter.main()
        self.assertEqual(seen, [("find", 1, True), ("find", 1, True), ("describe", 2, True), ("check", 2, True)])
        self.assertIn("It isn't valid JSON.", sent[1])  # An answer that can't be read goes back once more, with the reason.
        self.assertNotIn(str(run), sent[1])
        self.assertIn(str(run/"shots.json"), out.getvalue())


if __name__ == "__main__":
    unittest.main()
