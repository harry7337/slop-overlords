import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from scout.nasa import search


def collection(*items):
    return {"collection": {"items": list(items)}}


ITEM = {"data": [{
    "media_type": "video", "title": "A docking", "nasa_id": "demo",
    "description": "Orbit", "date_created": "2018-01-02T10:00:00Z",
    "center": "JSC", "photographer": "Crew"
}]}
ROOT = "http://images-assets.nasa.gov/video/demo/"
SVS_URL = "https://science.nasa.gov/svs/demo/"
SVS_FILE = "https://assets.science.nasa.gov/content/dam/science/cds/svs/a1/demo.mp4"
SVS_PAGE = f"""
    <meta property="og:title" content="A docking - NASA Science">
    <meta property="og:url" content="{SVS_URL}">
    <meta property="og:video" content="{SVS_FILE}">
    <meta property="article:published_time" content="2015-07-29T23:00:00-04:00">
    <p class="wp-block-paragraph">View full credits</p>
    <p class="wp-block-paragraph">Sped up by a factor of 50.</p>
"""


class NasaCatalogTests(unittest.TestCase):
    @patch("scout.nasa.get_json")
    def test_search_uses_manifest_and_preserves_credit(self, fetch):
        fetch.side_effect = [
            collection(ITEM, ITEM),
            collection(*[{"href": ROOT + name} for name in (
                "demo~orig.mp4", "demo~medium.mp4", "demo~small.mp4?tracking=1",
                "demo~preview.mp4", "metadata.json",
            )]),
            {"QuickTime:Duration": "0:02:01.5", "File:FileSize": "6.8 GiB"},
        ]
        candidate, = search("docking", 2)
        self.assertEqual(fetch.call_args_list[0].args[1], {"q": "docking", "media_type": "video", "page_size": 2})
        self.assertEqual(fetch.call_args_list[1].args[0], "https://images-api.nasa.gov/asset/demo")
        self.assertEqual(candidate.media_url, "https://images-assets.nasa.gov/video/demo/demo~small.mp4")
        self.assertEqual(candidate.rights, "review")
        self.assertFalse(candidate.silent)
        self.assertEqual(candidate.description, "2018-01-02 · Orbit")
        self.assertIn("Crew", candidate.credit)
        self.assertEqual(candidate.duration, 121.5)
        self.assertIsNone(candidate.size_bytes)

    @patch("scout.nasa.get_json")
    def test_no_full_mp4_only_produces_reference(self, fetch):
        fetch.side_effect = [
            collection(ITEM),
            collection({"href": "https://images-assets.nasa.gov.badhost.com/video/demo/demo.mp4"},
                       {"href": ROOT + "demo~preview.mp4"},
                       {"href": ROOT + "%2e%2e/demo.mp4"}),
        ]
        item, = search("nasa:demo")
        self.assertEqual(fetch.call_args_list[0].args[1]["nasa_id"], "demo")
        self.assertEqual(item.rights, "reference")
        self.assertFalse(item.media_url)

    @patch("scout.nasa.get_json")
    def test_partial_failure(self, fetch):
        fetch.side_effect = [collection({}, {"data": []}, ITEM), DiscoveryError("offline")]
        item, = search("docking")
        self.assertEqual(item.rights, "reference")
        fetch.side_effect = [collection(ITEM), collection({"href": ROOT + "demo.mp4"},
                                                        {"href": ROOT + "metadata.json"}),
                             DiscoveryError("metadata missing")]
        item, = search("docking")
        self.assertEqual(item.rights, "review")
        self.assertIsNone(item.duration)

    @patch("scout.nasa.get_json")
    def test_no_results_and_malformed_response(self, fetch):
        fetch.side_effect = [collection(), {"error": "unavailable"}]
        self.assertEqual(search("  "), [])
        self.assertEqual(search("docking", 0), [])
        self.assertEqual(search("no videos"), [])
        with self.assertRaises(DiscoveryError):
            search("no response")

    @patch("scout.nasa.get_text")
    def test_title_page_requires_explicit_download(self, page):
        page.return_value = SVS_PAGE
        item, = search(SVS_URL)
        self.assertEqual(item.rights, "reference")
        self.assertFalse(item.media_url)
        page.return_value += f'<a class="smd-downloads-modal__item" href="{SVS_FILE}" title="File (35.55 MB)">'
        item, = search("svs:30624")
        page.assert_called_with("https://svs.gsfc.nasa.gov/30624/")
        self.assertEqual(item.media_url, SVS_FILE)
        self.assertEqual(item.page_url, SVS_URL)
        self.assertIn("35.55 MB", item.note)
        self.assertEqual(item.title, "A docking")
        self.assertEqual(item.description, "2015-07-29 · Sped up by a factor of 50.")
        self.assertEqual(item.rights, "review")
        self.assertFalse(item.silent)

    @patch("scout.nasa.get_json")
    @patch("scout.nasa.get_text")
    def test_rejects_arbitrary_urls(self, page, fetch):
        for query in ("https://example.com/", "https://svs.gsfc.nasa.gov/30624/../",
                      "nasa:", "https://science.nasa.gov/svs/demo/../"):
            with self.assertRaises(DiscoveryError):
                search(query)
        fetch.assert_not_called()
        page.assert_not_called()
