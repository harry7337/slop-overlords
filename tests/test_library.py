"""Read a made-up footage folder. The files are empty shells, so no video is opened."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from studio import library


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home, self.lists, self.settings = (Path(temp.name)/n for n in ("shows", "lists", "library.json"))
        self.home.mkdir()
        for name, size in (("LEAST", 10), ("FILM", 50)):
            change = patch.object(library, name, size)
            change.start()
            self.addCleanup(change.stop)

    def video(self, name, size=60):
        path = self.home/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x"*size)
        return path

    def shelf(self):
        return library.shelf([self.home], self.lists)

    def test_every_naming_style_becomes_a_title_with_named_episodes(self):
        self.video("Lost Harbour (2008) Season 1-2 Complete 1080p/Season 1/Lost Harbour - S01E02 - The Tide's Out (1080p x265).mkv", 20)
        self.video("Night.Bakery.S01.1080p.WEB-DL/Night.Bakery.S01E01.1080p.WEB-DL.mkv", 20)
        self.video("Night Bakery S02 (720p)/Night Bakery - S02E03 - Bread and Salt (720p).mkv", 20)
        self.video("Season 1/The Quiet Moon S01E04.mp4", 20)
        titles, notes = self.shelf()
        self.assertEqual({t: made["names"] for t, made in titles.items()}, {
            "Lost Harbour": {"S01E02": "The Tide's Out"}, "Night Bakery": {"S01E01": "S01E01", "S02E03": "Bread and Salt"}, "The Quiet Moon": {"S01E04": "S01E04"}})
        self.assertEqual(notes, [])
        self.assertEqual(library.contents(titles["Night Bakery"]), "S02E03 Bread and Salt; S01E01")

    def test_films_are_numbered_by_year_and_keep_their_number_when_another_arrives(self):
        self.video("Paper Kites Collection 1080p/Return.Of.The.Kite.2005.1080p.BluRay/Return.Of.The.Kite.2005.1080p.BluRay.mkv")
        first = self.video("Paper Kites Collection 1080p/The.First.Kite.2001.1080p/The.First.Kite.2001.1080p.mkv")
        library.add(self.home, self.settings)
        titles, _ = library.update(self.settings, self.lists)
        self.assertEqual(titles["Paper Kites"]["names"], {"S00E01": "The First Kite (2001)", "S00E02": "Return of the Kite (2005)"})
        self.assertEqual(json.loads((self.lists/"paper-kites.json").read_text())["files"]["S00E01"], str(first.resolve()))
        self.video("Paper Kites Collection 1080p/Kite.Zero.1999.1080p/Kite.Zero.1999.1080p.mkv")
        titles, _ = library.update(self.settings, self.lists)
        self.assertEqual(titles["Paper Kites"]["names"], {"S00E01": "The First Kite (2001)", "S00E02": "Return of the Kite (2005)", "S00E03": "Kite Zero (1999)"})

    def test_a_download_with_gaps_is_not_footage_yet(self):
        self.video("Night Bakery/Night Bakery S01E01.mkv", 40000)
        late = self.video("Night Bakery/Night Bakery S01E02.mkv", 40000)
        late.write_bytes(b"x"*20000 + bytes(20000))
        self.video("Lost Harbour/Lost Harbour S01E01.mkv").write_bytes(bytes(60))
        titles, notes = self.shelf()
        self.assertEqual({t: list(made["files"]) for t, made in titles.items()}, {"Night Bakery": ["S01E01"]})
        self.assertEqual(notes, ["Lost Harbour: 1 of 1 files haven't finished downloading, so they were left out.",
                                 "Night Bakery: 1 of 2 files haven't finished downloading, so they were left out."])
        late.write_bytes(b"x"*40000)
        self.assertEqual(list(self.shelf()[0]["Night Bakery"]["files"]), ["S01E01", "S01E02"])
        with late.open("r+b") as file:  # A gap the disk never filled in.
            file.truncate(4000000)
        self.assertFalse(library.whole(late))

    def test_samples_extras_links_and_small_files_are_not_footage(self):
        real = self.video("Night Bakery/Night Bakery S01E01.mkv")
        self.video("Night Bakery/Featurettes/Night Bakery S01E02 Bloopers.mkv")
        self.video("Night Bakery/night.bakery.s01e03.sample.mkv")
        self.video("Night Bakery/Night Bakery S01E04.mkv", 5)
        self.video("Night Bakery/A long trailer with no code.mkv", 30)
        self.video("Night Bakery/Night Bakery S01E05.txt")
        (self.home/"Night Bakery/Night Bakery S01E06.mkv").symlink_to(real)
        self.assertEqual(list(self.shelf()[0]["Night Bakery"]["files"]), ["S01E01"])

    def test_two_files_for_one_episode_are_left_out_and_named(self):
        for name in ("Night Bakery S01E01.mkv", "Night Bakery S01E01 v2.mkv", "Night Bakery S01E02.mkv"):
            self.video("Night Bakery/" + name)
        titles, notes = self.shelf()
        self.assertEqual(list(titles["Night Bakery"]["files"]), ["S01E02"])
        self.assertEqual(notes, ["Night Bakery has two files for S01E01, so it was left out. Keep one of them."])

    def test_the_fullest_english_subtitles_are_used(self):
        video = self.video("Kite/The.Kite.2001.mkv")
        folder = video.parent/"Subtitles"
        folder.mkdir()
        for name, size in (("The.Kite.2001.English.srt", 40), ("The.Kite.2001.English.SDH.srt", 90), ("The.Kite.2001.English.Forced.srt", 99),
                           ("The.Kite.2001.French.srt", 80), ("Another.Film.English.srt", 99)):
            (folder/name).write_bytes(b"s"*size)
        made = self.shelf()[0]["Kite"]
        self.assertEqual(Path(made["subtitles"]["S00E01"]).name, "The.Kite.2001.English.srt")
        (video.parent/"The.Kite.2001.srt").write_bytes(b"s"*60)
        self.assertEqual(Path(self.shelf()[0]["Kite"]["subtitles"]["S00E01"]).name, "The.Kite.2001.srt")

    def test_a_work_finds_its_title(self):
        titles = {"Paper Kites": dict(names={"S00E01": "The First Kite (2001)"}), "Paper": dict(names={"S01E01": "S01E01"})}
        for work, title in (("Paper Kites and the Long Winter", "Paper Kites"), ("The First Kite", "Paper Kites"), ("paper", "Paper"), ("Papery", None), ("Kites", None)):
            self.assertEqual(library.known(work, titles), title, work)

    def test_episodes_are_listed_as_runs(self):
        names = {code: code for code in ("S01E01", "S01E02", "S01E03", "S01E05", "S02E06")}
        self.assertEqual(library.contents(dict(names=names)), "S01E01 to S01E03; S01E05; S02E06")

    def test_a_missing_folder_is_explained(self):
        self.assertIn("No footage folder is set", library.update(self.settings, self.lists)[1][0])
        with self.assertRaisesRegex(ValueError, "can't be found"):
            library.add(self.home/"nowhere", self.settings)
        library.add(self.home, self.settings)
        library.add(self.home, self.settings)
        self.assertEqual(json.loads(self.settings.read_text())["folders"], [str(self.home.resolve())])
        self.home.rmdir()
        titles, notes = library.update(self.settings, self.lists)
        self.assertEqual((titles, len(notes)), ({}, 1))
        self.assertIn("can't be opened", notes[0])

    def test_a_folder_this_app_may_not_read_goes_by_the_last_list(self):
        self.video("Night Bakery/Night Bakery S01E01.mkv")
        library.add(self.home, self.settings)
        before, _ = library.update(self.settings, self.lists)
        (self.lists/"old-show.json").write_text(json.dumps(dict(title="Old Show", files=dict(S01E01="/elsewhere/old.mkv"), names={}, subtitles={})))
        with patch.object(library.os, "listdir", side_effect=PermissionError):
            titles, notes = library.update(self.settings, self.lists)
        self.assertEqual(titles, before)
        self.assertIn("what was in it last time", notes[0])
        with patch.object(library, "whole", side_effect=PermissionError):
            self.assertEqual(self.shelf(), ({}, ["Night Bakery: 1 of 1 files can't be opened, so they were left out."]))


if __name__ == "__main__":
    unittest.main()
