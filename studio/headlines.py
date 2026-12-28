"""Optional public story leads. Never send scripts, queries or episode history."""
from datetime import date, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from scout import network
from scout.model import DiscoveryError


HOSTS = {"news.google.com"}
FEED = "https://news.google.com/rss/search?" + urlencode({
    "q": '(movie OR "TV series" OR YouTube OR theatre) ("ending explained" OR "fan theory" OR trailer OR scene) when:7d',
    "hl": "en-US", "gl": "US", "ceid": "US:en",
})
LIMIT = 1024 * 1024


def fetch(as_of: date, limit: int = 6) -> list[dict]:
    """Return a few distinct leads from the last seven UTC dates, newest first."""
    try:
        with network.request(FEED, HOSTS, timeout=10) as response:
            body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError
        xml = body.decode("utf-8-sig")
        if "<!DOCTYPE" in xml or "\0" in xml:
            raise ValueError
        root = ElementTree.fromstring(xml)
    except (OSError, DiscoveryError, ValueError, ElementTree.ParseError):
        raise ValueError("Could not read the public news feed. Retry or use saved headlines.") from None

    candidates = []
    for item in root.findall("./channel/item"):
        title = " ".join(item.findtext("title", "").split())
        url = item.findtext("link", "").strip()
        if not 0 < len(title) <= 300 or len(url) > 2048:
            continue
        try:
            network.check_url(url, HOSTS)
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
            if published.tzinfo is None or not urlsplit(url).path.startswith("/rss/articles/"):
                continue
            day = published.astimezone(timezone.utc).date()
        except (DiscoveryError, ValueError, TypeError, OverflowError):
            continue
        if 0 <= (as_of - day).days < 7:
            candidates.append({"title": title, "url": url, "date": day.isoformat()})
    if not candidates:
        raise ValueError("No recent headlines found. Retry or use saved headlines.")

    leads, titles, urls = [], set(), set()
    for item in sorted(candidates, key=lambda x: x["date"], reverse=True):
        title, url = item["title"].casefold(), item["url"]
        if title in titles or url in urls:
            continue
        leads.append(item)
        titles.add(title)
        urls.add(url)
        if len(leads) == limit:
            break
    return leads
