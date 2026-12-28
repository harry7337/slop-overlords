import unittest
from unittest.mock import patch

from scout.commons import search
from scout.model import DiscoveryError


def _tags(**tags):
    return [{"name": name, "value": value} for name, value in tags.items()]


def _page(**rights):
    fields = dict(Artist="<a>Louis Le Prince</a>", ImageDescription="A &amp; B",
                  LicenseShortName="Public domain", License="pd", UsageTerms="Public domain",
                  Copyrighted="False", AttributionRequired="false", Restrictions="")
    fields.update(rights)
    return {
        "title": "File:Roundhay Garden Scene.ogv",
        "imageinfo": [{
            "mediatype": "VIDEO", "mime": "application/ogg", "size": 391606,
            "duration": 2.087, "url": "https://upload.wikimedia.org/film.ogv?utm_source=commons",
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Roundhay_Garden_Scene.ogv",
            "metadata": _tags(streams=[{"name": 2479, "value": _tags(type="Theora")}]),
            "extmetadata": {k: {"value": v} for k, v in fields.items()},
        }],
    }


def _search(page):
    with patch("scout.commons.get_json", return_value={"query": {"pages": [page]}}):
        return search(page["title"])[0]


class CommonsTests(unittest.TestCase):
    @patch("scout.commons.get_json")
    def test_exact_lookup_preserves_provenance_and_uses_original_url(self, api):
        page = _page()
        api.return_value = {"query": {"pages": [page]}}
        result, = search(page["title"])
        params = api.call_args.args[1]
        self.assertEqual(params["titles"], page["title"])
        self.assertNotIn("generator", params)
        self.assertEqual(result.media_url, "https://upload.wikimedia.org/film.ogv")
        self.assertEqual(result.page_url, page["imageinfo"][0]["descriptionurl"])
        self.assertEqual(result.size_bytes, 391606)
        self.assertEqual(result.rights, "open")
        self.assertTrue(result.silent)
        self.assertEqual(result.credit, "Louis Le Prince")
        self.assertEqual(result.description, "A & B")

    def test_only_unambiguous_license_data_enables_import(self):
        cc0 = _page(License="cc0", LicenseShortName="CC0", Copyrighted="True",
                    LicenseUrl="http://creativecommons.org/publicdomain/zero/1.0/deed.en",
                    UsageTerms="Creative Commons Zero, Public Domain Dedication")
        item = _search(cc0)
        self.assertEqual(item.rights, "open")
        self.assertEqual(item.license_url, "https://creativecommons.org/publicdomain/zero/1.0/deed.en")
        cc0["imageinfo"][0]["extmetadata"]["LicenseUrl"]["value"] = "https://example.org/cc0"
        self.assertEqual(_search(cc0).rights, "review")
        for override in ({"License": "cc-by-4.0"}, {"Restrictions": "personality"},
                         {"Copyrighted": "True"}, {"AttributionRequired": "true"},
                         {"UsageTerms": "some rights reserved"}, {"NonFree": True},
                         {"LicenseShortName": "Public domain / special terms"}):
            with self.subTest(override=override):
                self.assertEqual(_search(_page(**override)).rights, "review")
        missing = _page()
        del missing["imageinfo"][0]["extmetadata"]
        self.assertEqual(_search(missing).rights, "review")

    def test_silence_depends_on_streams_not_license_or_title(self):
        page = _page()
        info = page["imageinfo"][0]
        info["metadata"][0]["value"].append({"name": 2, "value": _tags(type="Vorbis")})
        self.assertFalse(_search(page).silent)
        info["mime"] = "video/webm"
        info["metadata"] = _tags(fileformat="webm", video=_tags(
            streams=[{"name": 0, "value": _tags(dataformat="V_VP9")}]))
        self.assertTrue(_search(page).silent)
        info["metadata"].extend(_tags(audio=_tags(dataformat="A_OPUS")))
        self.assertFalse(_search(page).silent)
        for absent in ([], _tags(video=[]), _tags(streams=[])):
            info["metadata"] = absent
            self.assertFalse(_search(page).silent)

    @patch("scout.commons.get_json")
    def test_search_uses_video_namespace_and_skips_nonvideos(self, api):
        image = _page()
        image["imageinfo"][0]["mediatype"] = "BITMAP"
        first, second = _page(), _page()
        first.update(title="File:One.ogv", index=1)
        second.update(title="File:Two.ogv", index=2)
        api.return_value = {"query": {"pages": [second, image, {"missing": True}, first]}}
        self.assertEqual([r.title for r in search("Garden", 2)], ["One.ogv", "Two.ogv"])
        params = api.call_args.args[1]
        self.assertEqual(params["gsrnamespace"], 6)
        self.assertEqual(params["gsrsearch"], "Garden filetype:video")
        self.assertEqual(params["gsrlimit"], 2)
        api.return_value = {"batchcomplete": True}
        self.assertEqual(search("absent"), [])

    @patch("scout.commons.get_json")
    def test_busy_search_uses_file_title_prefix(self, api):
        api.side_effect = [{"error": {"code": "cirrussearch-too-busy-error"}},
                           {"query": {"pages": [_page()]}}]
        result, = search("Roundhay Garden Scene")
        self.assertTrue(result.silent)
        self.assertEqual(api.call_args.args[1]["gapprefix"], "Roundhay Garden Scene")

    def test_untrusted_destinations_rejected(self):
        for key in ("url", "descriptionurl"):
            page = _page()
            page["imageinfo"][0][key] = "https://example.org/other"
            with self.assertRaises(DiscoveryError):
                _search(page)

    @patch("scout.commons.get_json")
    def test_invalid_input_and_api_errors(self, api):
        self.assertEqual(search("  "), [])
        with self.assertRaises(DiscoveryError):
            search("File:one|File:two")
        api.assert_not_called()
        api.return_value = {"error": {"info": "API maintenance"}}
        with self.assertRaisesRegex(DiscoveryError, "maintenance"):
            search("Garden")
