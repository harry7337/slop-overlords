from datetime import date
from io import BytesIO
import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from studio import headlines


DAY = date(2026, 12, 28)
BASE = "https://news.google.com/rss/articles/"


def item(title, slug, stamp="28 Dec 2026 11:00:00 GMT"):
    return (f"<item><title>{title}</title><link>{BASE}{slug}</link>"
            f"<pubDate>{stamp}</pubDate></item>")


def feed(*items):
    return BytesIO(("<rss><channel>" + "".join(items) + "</channel></rss>").encode())


@patch("studio.headlines.network.request")
class HeadlineTests(unittest.TestCase):
    def test_fresh_distinct_titles_newest_first(self, request):
        request.return_value = feed(
            item("First", "old", "22 Dec 2026 05:00:00 GMT"),
            item("Late", "late", "29 Dec 2026 00:30:00 +0100"),
            item("first", "new", "27 Dec 2026 11:00:00 GMT"),
            item("Replacement", "late"),
            item("Too old", "past", "21 Dec 2026 23:59:59 GMT"),
            item("Future", "next", "29 Dec 2026 00:00:00 GMT"),
            item("No date", "missing", ""),
            item("Lost zone", "naive", "23 Dec 2026 04:00:00"),
            item("  TV    &amp; Film  ", "tv", "22 Dec 2026 00:00:00 GMT"))
        self.assertEqual(headlines.fetch(DAY), [
            dict(title="Late", url=BASE + "late", date="2026-12-28"),
            dict(title="first", url=BASE + "new", date="2026-12-27"),
            dict(title="TV & Film", url=BASE + "tv", date="2026-12-22")])
        request.assert_called_once_with(headlines.FEED, {"news.google.com"}, timeout=10)

    def test_only_news_articles_and_at_most_six(self, request):
        bad = item("Untrusted", "a")
        request.return_value = feed(
            bad.replace("https:", "http:"), bad.replace("news.google.com", "news.google.com.example"),
            bad.replace("news.google.com", "user@news.google.com"), bad.replace("articles", "other"),
            item("", "empty"), item("x" * 301, "long"),
            *(item(str(i), str(i)) for i in range(8)))
        self.assertEqual([x["title"] for x in headlines.fetch(DAY)], list("012345"))
        self.assertEqual(request.call_count, 1)

    def test_reject_empty_oversized_and_malformed_responses(self, request):
        for body in (b"<rss/>", b"<broken>", b"<!DOCTYPE rss><rss/>", b"X" * (headlines.LIMIT + 1)):
            request.return_value = BytesIO(body)
            with self.assertRaises(ValueError):
                headlines.fetch(DAY)

    def test_provider_details_stay_private(self, request):
        request.side_effect = DiscoveryError("internal hostname")
        with self.assertRaises(ValueError) as result:
            headlines.fetch(DAY)
        self.assertNotIn("hostname", str(result.exception))
