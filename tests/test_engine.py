import tempfile
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from scout.engine import PROVIDERS, Scout, validate
from scout.model import Candidate, DiscoveryError


FILM = Candidate("commons", "A Silent Film.webm", "https://commons.wikimedia.org/wiki/File:Film",
                 media_url="https://upload.wikimedia.org/film.webm",
                 rights="open", silent=True, duration=10)
RECEIPT = dict(original_path="original.webm", local_path="preview.mp4", duration=9,
               size_bytes=100, sha256="digest", imported_at="2026-01-01T00:00:00Z")
QUERY = {"provider": "commons", "query": "silent film", "title_contains": "Silent Film"}
SHOT = dict(label="Opening shot", kind="scene", searches=[QUERY])
LINK = dict(label="Missing shot", kind="scene", links=[
    dict(type=kind, url="https://example.org/" + kind, title="Studio", note="For review")
    for kind in ("reference", "request")])


def topic(name, *needs):
    return dict(id=name, title=name, work="Silent Film", needs=list(needs))


class EngineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.provider = Mock(return_value=[FILM])
        providers = patch.dict(PROVIDERS, commons=self.provider)
        providers.start()
        self.addCleanup(providers.stop)
        self.scout = Scout(self.root, download=True)
        self.scout.library.existing = Mock(return_value=RECEIPT)
        self.scout.library.acquire = Mock(side_effect=AssertionError("Unexpected transfer"))

    def test_invalid_brief_stops_before_requests(self):
        for bad in (dict(SHOT, end=None), dict(SHOT, start=-1), dict(SHOT, start=3, end=3), dict(SHOT, end=float("nan")),
                    dict(SHOT, searches=[dict(QUERY, provider=" commons")]),
                    dict(SHOT, required="no"), dict(SHOT, required=False), dict(SHOT, searches=[]),
                    dict(SHOT, searches=[dict(QUERY, provider="unknown")]),
                    dict(SHOT, searches=[dict(QUERY, limit=11)]),
                    dict(LINK, links=[dict(LINK["links"][0], url="http://example.org/")])):
            with self.subTest(need=bad), self.assertRaises(ValueError):
                self.scout.run({"topics": [topic("first", SHOT), topic("bad", bad)]})
        with self.assertRaises(ValueError):
            validate({"topics": [topic("one", SHOT), topic("one", SHOT)]})
        self.provider.assert_not_called()

    def test_optional_shots_are_processed_last_but_keep_their_display_order(self):
        optional = dict(SHOT, label="Context", required=False,
                        searches=[dict(QUERY, query="a second film")])
        results = self.scout.run({"topics": [topic("first", optional, LINK), topic("second", SHOT)]})
        self.assertEqual(self.provider.call_args_list[0].args[0], QUERY["query"])
        self.assertEqual(results["topics"][1]["needs"][0]["label"], "Context")

    def test_same_file_from_search_and_exact_lookup_is_listed_once(self):
        need = dict(SHOT, searches=[dict(provider="commons", query="film"),
                                    dict(provider="commons", query="File:A Silent Film.webm")])
        result = self.scout.find_shot(need)
        self.assertEqual(len(result["sources"]), 1)
        self.assertTrue(result["covered"])

    def test_rank_requires_local_coverage_not_links_or_optional_assets(self):
        results = self.scout.run({"topics": [
            topic("empty", LINK, dict(SHOT, required=False)), topic("partial", SHOT, LINK),
            topic("all", SHOT, dict(LINK, required=False)), topic("tie", SHOT),
        ]})["topics"]
        self.assertEqual([r["id"] for r in results], ["all", "tie", "partial", "empty"])
        self.assertEqual([r["status"] for r in results], ["ready", "ready", "blocked", "blocked"])
        self.assertEqual([r["covered"] for r in results], [1, 1, 1, 0])
        self.assertEqual([s["status"] for s in results[-1]["needs"][0]["sources"]],
                         ["reference", "request"])
        self.provider.assert_called_once()
        self.scout.library.acquire.assert_not_called()

    def test_review_audio_and_nonmatching_titles_never_consult_cache(self):
        self.provider.return_value = [replace(FILM, rights="review"),
                                      replace(FILM, title="Unrelated.webm", media_url=FILM.media_url+"2"),
                                      replace(FILM, silent=False, media_url=FILM.media_url+"3")]
        need = self.scout.find_shot(SHOT)
        self.assertFalse(need["covered"])
        self.assertEqual([s["status"] for s in need["sources"]], ["review"] * 3)
        self.scout.library.existing.assert_not_called()
        self.scout.library.acquire.assert_not_called()

    def test_range_checked_against_catalog_then_verified_file(self):
        for bounds in (dict(start=10), dict(end=11), dict(start=9), dict(end=9.5)):
            with self.subTest(**bounds):
                need = self.scout.find_shot(dict(SHOT, **bounds))
                self.assertFalse(need["covered"])
                self.assertEqual(need["sources"][0]["status"], "failed")
        self.assertTrue(self.scout.find_shot(dict(SHOT, start=1, end=9))["covered"])

    def test_offline_cache_and_missing_local_file(self):
        self.scout.discover(QUERY)
        self.provider.reset_mock()
        offline = Scout(self.root, offline=True, download=True)
        with patch.object(offline.library, "acquire") as transfer:
            need = offline.find_shot(SHOT)
            self.assertFalse(need["covered"])
            self.assertEqual(need["sources"][0]["status"], "available")
            missed = offline.find_shot(dict(SHOT, searches=[dict(QUERY, query="new")]))
            self.assertTrue(missed["errors"])
            self.assertFalse(missed["covered"])
            transfer.assert_not_called()
        self.provider.assert_not_called()

    def test_unfiltered_search_and_failed_transfer_do_not_qualify(self):
        self.scout.library.existing.return_value = None
        self.scout.library.acquire.side_effect = DiscoveryError("Transfer failed")
        broad = dict(SHOT, searches=[dict(provider="commons", query="silent film")])
        self.assertEqual(self.scout.find_shot(broad)["sources"][0]["status"], "review")
        self.scout.library.acquire.assert_not_called()
        self.assertFalse(self.scout.find_shot(SHOT)["covered"])
        self.assertFalse(self.scout.find_shot(SHOT)["covered"])
        self.scout.library.acquire.assert_called_once()
