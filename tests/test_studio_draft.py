import copy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio import animate, draft, heart, shots, sources, toon
from studio.__main__ import Handler
from studio.store import Conflict
from tests.test_studio_animate import voice

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "emu_war_script.json"
NOTES = dict(topic="The Goose Row", collected_at="2026-12-28T00:00:00Z", sources=[
    dict(title="First page", url="https://example.org/a", first=1, sentences=[
        "In 1901 the village of Ambridge bought 2,500 geese.", "Mayor Alice Bell called them “a sensible purchase”.",
        "The geese ate twelve gardens."]),
    dict(title="Second page", url="https://example.org/b", first=4, sentences=["Around 2,500 geese reached Ambridge in 1901."])])
SCRIPT = dict(title="The Goose Row", tone="playful", scenes=[
    dict(id="start", youtube="In 1901, Ambridge buys 2,500 geese.", tiktok="In 1901, Ambridge buys 2,500 geese.", uses=[1, 4],
         basis="Both pages.", set="field", cast=[dict(who="settler", slot="left", says=[["2,500 geese", "Hm."]])]),
    dict(id="end", youtube="They eat twelve gardens.", tiktok="They eat twelve gardens. The mayor is quiet.", uses=[3],
         basis="First page.", set="room", cast=[dict(who="minister", slot="right", at="twelve", until="gardens")])])


class DraftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.folder = Path(temp.name), Path(temp.name) / "goose"
        self.folder.mkdir()
        for patcher in (patch.object(heart, "synthesize", voice), patch.object(draft, "ROOT", self.root),
                        patch.object(animate, "CUTS", dict(youtube=(500, 59_000), tiktok=(500, 90_000)))):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.folder / "sources.json").write_text(json.dumps(NOTES), encoding="utf-8")
        self.write(SCRIPT)

    def write(self, script):
        (self.folder / "script.json").write_text(json.dumps(script), encoding="utf-8")

    def refuse(self, message, **change):
        script = copy.deepcopy(SCRIPT)
        script["scenes"][0].update(change)
        with self.assertRaisesRegex(ValueError, message):
            draft.compose(script, NOTES)

    def test_lines_that_leave_their_sources_are_refused(self):
        self.assertNotIn("music", draft.compose(SCRIPT, NOTES))
        self.assertEqual(draft.compose(dict(SCRIPT, music="chase"), NOTES)["music"], "chase")
        self.refuse("The YouTube line has 3,000", youtube="In 1901, Ambridge buys three thousand geese.")
        self.refuse("The YouTube line has Paris", youtube="In 1901, Paris buys 2,500 geese.")
        self.refuse("“a terrible idea”", youtube="In 1901, 2,500 geese are “a terrible idea”.")
        self.refuse("The picture has 9,000", numbers=[dict(label="GEESE", count=9000, at=0)])
        self.refuse("The picture has 1,950", stamp="1950")
        self.refuse("no source sentence 40", uses=[1, 4, 40])
        self.refuse("cite source sentences", uses=[])
        self.refuse("doesn't say “a goat”", cast=[dict(who="settler", slot="left", at="a goat")])
        self.refuse("Scene 1: unknown slot", cast=[dict(who="settler", slot="roof")])
        script = copy.deepcopy(SCRIPT)
        script["scenes"][0].update(youtube="In 1901, that's 5,000 goose feet.", note="Two feet each.",
                                   cast=[dict(who="settler", slot="left")])
        self.assertIn("The YouTube line has 5,000", " ".join(draft.concerns(draft.compose(script, NOTES)["scenes"][0], NOTES)))

    def test_amounts_match_between_digits_and_words(self):
        for text, found in {"Twenty thousand emus": {20000}, "two hundred and fifty": {250}, "1.5 million": {1.5e6},
                            "twenty-one of 1,859": {21, 1859}, "One zero": set(), "In 1932, 2,500 left": {1932, 2500}}.items():
            self.assertEqual(draft.amounts(text), found, text)

    def test_wikipedia_outage_keeps_supplied_sources_numbered_from_one(self):
        pages = copy.deepcopy(NOTES["sources"])
        links = [page["url"] for page in pages]
        for page in pages:
            del page["first"]
        with patch.object(sources, "wikipedia", side_effect=ValueError("HTTP 429")), \
                patch.object(sources, "web_page", side_effect=pages):
            slug = draft.new("River", links, root=self.root)
        notes = json.loads((self.root / slug / "sources.json").read_text())
        self.assertIn("HTTP 429", notes["warnings"][0])
        self.assertEqual(sources.lookup(notes), sources.lookup(NOTES))
        self.assertIn("4. Around 2,500 geese", (self.root / slug / "brief.md").read_text())

    def test_missing_or_invalid_evidence_cannot_create_a_story(self):
        with patch.object(sources, "wikipedia", side_effect=ValueError("HTTP 429")):
            with self.assertRaisesRegex(ValueError, "HTTP 429"):
                draft.new("River", root=self.root)
            with self.assertRaisesRegex(ValueError, "public https"):
                draft.new("River", ["file:///private"], root=self.root)
        self.assertFalse((self.root / "river").exists())

    def test_source_text_becomes_whole_sentences(self):
        text = ['Mr. J. Smith left at 5 p.m. He was “very cross.” Then he slept for a week.[3]', "Menu", "Short one."]
        self.assertEqual(sources.sentences(text), ["Mr. J. Smith left at 5 p.m. He was “very cross.”", "Then he slept for a week."])
        for link in ("http://example.org/a", "https://127.0.0.1/a", "https://printer.local/a", "file:///etc/hosts"):
            with self.assertRaisesRegex(ValueError, "public https link"):
                sources.web_page(link)

    def test_example_script_stages_and_crowding_is_noticed(self):
        for scene in json.loads(EXAMPLE.read_text(encoding="utf-8"))["scenes"]:
            stage, items = shots.stage(scene)
            self.assertIn(stage["kind"], animate.STAGES)
            self.assertTrue(all(i["kind"] in animate.ITEMS for i in items))
        scene = dict(stage=dict(kind="room"), stamp="", items=[
            dict(kind="figure", look="judge", x=500, y=600, size=1.3, enter="none"),
            dict(kind="label", text="RIGHT ON HIS FACE", x=500, y=455, enter="none")])
        rows = animate.Scene(scene, [dict(start_ms=0, end_ms=3000, text="Hello there.")], 90)
        self.assertRegex(shots.crowding(rows)[0], "judge and “RIGHT ON HIS FACE” overlap")

    def test_a_crowd_draws_exactly_the_number_asked_for(self):
        for n in range(2, 31):
            for slot in ("left", "centre"):
                stage, items = shots.stage(dict(cast=[dict(who="cannon", crowd=n, slot=slot)]))
                scene = animate.Scene(dict(stage=stage, items=items), [dict(start_ms=0, end_ms=3000, text="Guns.")], 90)
                with patch.object(scene, "_body") as body:
                    scene.draw(2.9)
                self.assertEqual(body.call_count, n, (n, slot))
                spots = [call.args[3:5] for call in body.call_args_list]
                self.assertEqual(len(set(spots)), n)
                self.assertTrue(all(40 < x < 1040 for x, _ in spots), (n, slot))

    def test_a_small_number_is_never_shown_wrong_and_a_big_one_settles_fast(self):
        def shown(count, t):
            stage, items = shots.stage(dict(numbers=[dict(label="WATER STOP", count=count, at=0)]))
            scene = animate.Scene(dict(stage=stage, items=items), [dict(start_ms=0, end_ms=3000, text="One stop.")], 90)
            return [text.rpartition("}")[2] for text in scene.draw(t)]
        for t in (.2, .4, 2):
            self.assertIn("1", shown(1, t))
            self.assertNotIn("0", shown(1, t))
        self.assertNotIn("20,000", shown(20_000, .3))
        self.assertIn("20,000", shown(20_000, .7))

    def test_a_train_runs_on_rails_that_stay_still(self):
        stage, items = shots.stage(dict(set="rails", cast=[dict(who="train", slot="left", goes=dict(to="off_right", at=0)),
                                                           dict(who="train", lane="far", facing="left")]))
        self.assertEqual((stage, [i["y"] for i in items]), (dict(kind="field", rails=True), [shots.LANES["far"], shots.LANES["near"]]))
        scene = animate.Scene(dict(stage=stage, items=[]), [dict(start_ms=0, end_ms=3000, text="Trains.")], 90)
        rails = [[d for d in scene.draw(t) if "6B412D"[4:] + "6B412D"[2:4] + "6B412D"[:2] in d] for t in (.5, 2)]
        self.assertTrue(rails[0] and rails[0] == rails[1])
        with self.assertRaisesRegex(ValueError, "a train needs the rails set"):
            shots.stage(dict(set="field", cast=[dict(who="train")]))

    def test_a_shirt_flag_is_never_mirrored(self):
        for flip in (False, True):
            pen = toon.Pen()
            toon.figure(pen, toon.place(500, 900, 1, flip=flip), 0, "italy", still=True)
            def left(colour):  # Where the stripe of this colour starts across the screen.
                shape = next(i for i in pen.items if rf"\1c{toon._bgr(colour)}" in i)
                numbers = [float(n) for n in shape.rpartition("}")[2].split() if n not in "mlb"]
                return min(numbers[::2])
            self.assertLess(left("3E8E57"), left(toon.RED), flip)

    def test_a_pin_stays_on_its_place_as_the_globe_turns(self):
        place = [-18.5, 65]
        setting, items = shots.stage(dict(set="globe", place=[-19, 63], pins=[dict(text="ICELAND", place=place, ring=7)]))
        self.assertEqual((items[0]["kind"], items[0]["geo"], items[0]["ring"]), ("pin", place, 7))
        scene = animate.Scene(dict(stage=setting, items=items), [dict(start_ms=0, end_ms=3000, text="Iceland.")], 90)
        for t in (.1, 2.5):
            x, y, seen = toon.project((*scene.view(t), 830), *place)
            self.assertTrue(seen)
            self.assertTrue(any(f"\\pos({x:.1f},{y-46*.8:.1f})" in drawn and "ICELAND" in drawn for drawn in scene.draw(t)), t)
        for wrong in (dict(set="sea", pins=[dict(text="ICELAND", place=place)]), dict(set="globe", place=place, pins=[["ICELAND", 640, 470]])):
            with self.assertRaisesRegex(ValueError, "a pin needs text and a place"):
                shots.stage(wrong)

    def test_a_truck_changes_lanes_on_the_road_and_nowhere_else(self):
        scene = dict(set="road", cast=[dict(who="truck", slot="left", lane="near", facing="left", goes=dict(to="left", lane="far", at="now")),
                                       dict(who="truck", slot="right", lane="far"), dict(who="settler")])
        stage, items = shots.stage(scene)
        self.assertEqual(stage, dict(kind="field", road=True))
        person, far, near = items  # The nearer lane is drawn last, over the other one.
        self.assertEqual((near["y"], near["to"][1]), (shots.LANES["near"], shots.LANES["far"]))
        self.assertTrue(near["flip"] and near["x"] == near["to"][0])
        self.assertLess(person["y"], far["y"])
        for wrong in (dict(set="field", cast=[dict(who="truck", lane="near")]), dict(set="road", cast=[dict(who="truck", lane="middle")])):
            with self.assertRaisesRegex(ValueError, "unknown lane"):
                shots.stage(wrong)

    def test_an_edit_rechecks_the_line_and_clears_the_approval(self):
        draft.build("goose")
        first = draft.view("goose")
        self.assertEqual([len(s["evidence"]) for s in first["scenes"]], [2, 1])
        self.assertEqual(first["scenes"][0]["invented"], ["Hm."])
        self.assertIn("This rests on one source.", first["scenes"][1]["concerns"])
        draft.approve("goose", first["version"], "me")
        self.assertTrue(draft.view("goose")["approved"])
        draft.reword("goose", first["version"], "end", "youtube", "They eat ninety sheds.")
        now = draft.view("goose")
        self.assertFalse(now["approved"])
        self.assertIn("The YouTube line has 90", " ".join(now["scenes"][1]["concerns"]))
        self.assertEqual(now["scenes"][1]["lines"]["tiktok"], SCRIPT["scenes"][1]["tiktok"])
        _, spec = draft.current("goose")
        cues = {tuple(i["cuts"]): (i["at"], i["until"]) for i in spec["scenes"][1]["items"]}
        self.assertEqual(cues[("tiktok",)], ("twelve", "gardens"))
        self.assertTrue(all(isinstance(c, float) for c in cues[("youtube",)]))
        for late in (lambda: draft.approve("goose", first["version"], "me"),
                     lambda: draft.reword("goose", first["version"], "end", "youtube", "Hi.")):
            with self.assertRaises(Conflict):
                late()
        with self.assertRaisesRegex(ValueError, "different lines"):
            draft.reword("goose", now["version"], "end", "both", "They eat.")
        draft.reword("goose", now["version"], "end", "youtube", "")
        self.assertEqual(list(draft.view("goose")["scenes"][1]["lines"]), ["tiktok"])

    def test_one_line_per_scene_makes_one_cut_for_both_platforms(self):
        single = copy.deepcopy(SCRIPT)
        for scene in single["scenes"]:
            scene["line"] = scene.pop("tiktok")
            scene.pop("youtube")
        self.write(single)
        seconds, _ = draft.build("goose")
        self.assertEqual(seconds["youtube"], seconds["tiktok"])
        seen = draft.view("goose")
        self.assertTrue(seen["shared"] and draft.listing()[0]["shared"])
        self.assertEqual(seen["limits"], dict(youtube=[.5, 90], tiktok=[.5, 90]))
        self.assertEqual(seen["scenes"][1]["lines"], dict.fromkeys(animate.CUTS, "They eat twelve gardens. The mayor is quiet."))
        draft.reword("goose", seen["version"], "end", "both", "They eat twelve gardens.")
        self.assertTrue(draft.view("goose")["shared"])
        with patch.object(animate, "CUTS", dict(youtube=(500, 59_000), tiktok=(60_000, 90_000))):
            with self.assertRaisesRegex(ValueError, "The shared cut runs .* between 60 and 90"):
                draft.build("goose")
        single["scenes"][0]["youtube"] = "Hello."
        with self.assertRaisesRegex(ValueError, "Scene 1: give it one line, without a separate youtube line"):
            draft.compose(single, NOTES)
        self.write(SCRIPT)
        draft.build("goose")
        self.assertFalse(draft.view("goose")["shared"])

    def test_length_outside_the_limits_is_refused_and_nothing_is_saved(self):
        with patch.object(animate, "CUTS", dict(youtube=(500, 1000), tiktok=(500, 90_000))):
            with self.assertRaisesRegex(ValueError, "The youtube cut runs .* Scenes: start"):
                draft.build("goose")
        self.assertFalse((self.folder / "story.json").exists())

    def test_more_sources_keep_earlier_numbers(self):
        page = dict(title="Third", url="https://example.org/c", sentences=["Some geese later moved to the next village."])
        with patch.object(sources, "web_page", return_value=page):
            draft.add("goose", page["url"])
            with self.assertRaisesRegex(ValueError, "already a source"):
                draft.add("goose", page["url"])
        self.assertIn("5. Some geese later moved", (self.folder / "brief.md").read_text(encoding="utf-8"))
        draft.build("goose")

    def request(self, path, data=None, auth="test"):
        body = json.dumps(data).encode() if data else b""
        wire = (f"{'POST' if data else 'GET'} {path} HTTP/1.0\r\nHost: 127.0.0.1:8765\r\nOrigin: http://127.0.0.1:8765\r\n"
                f"Authorization: Bearer {auth}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body
        out = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(wire), sendall=out.write)
        Handler(connection, ("127.0.0.1", 1234), SimpleNamespace(store=None, host="127.0.0.1:8765", token="test"))
        head, reply = out.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(reply) if b"application/json" in head else reply

    def test_studio_routes_need_the_key_the_exact_fields_and_the_current_version(self):
        self.assertEqual(self.request("/api/stories", auth="bad")[0], 401)
        self.assertEqual(self.request("/api/stories")[1][0]["version"], None)
        draft.build("goose")
        self.assertEqual(self.request("/api/stories/..%2fgoose")[0], 400)
        version = self.request("/api/stories/goose")[1]["version"]
        base = dict(story="goose", version=version)
        self.assertEqual(self.request("/api/story", dict(base, action="approve", approved_by="someone"))[0], 400)
        self.assertEqual(self.request("/api/story", dict(base, action="delete"))[0], 400)
        self.assertEqual(self.request("/api/story", dict(base, action="approve", story="../goose"))[0], 400)
        self.assertEqual(self.request("/api/story", dict(base, action="approve", version="0"*64))[0], 409)
        self.assertEqual(self.request("/api/story", dict(base, action="cut", cut="youtube"))[0], 400)
        status, picture = self.request("/api/story", dict(base, action="still", scene_id="start", cut="youtube", share=1))
        self.assertEqual((status, picture[:4]), (200, b"\x89PNG"))
        self.assertTrue(self.request("/api/story", dict(base, action="approve"))[1]["approved"])
        with patch.object(draft, "new", return_value="fresh") as new:
            self.assertEqual(self.request("/api/story", dict(action="new", topic="A row", links=[])), (201, {"story": "fresh"}))
            self.assertEqual(self.request("/api/story", dict(action="new", topic="A row", links="x"))[0], 400)
        new.assert_called_once_with("A row", [])


if __name__ == "__main__":
    unittest.main()
