"""NASA video discovery. Files are leads for review, never blanket clearances."""

import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit

from .model import Candidate, DiscoveryError
from .network import get_json, get_text

_API = "https://images-api.nasa.gov"
_GUIDE = "https://www.nasa.gov/nasa-brand-center/images-and-media/"
_CHECKS = (
    "Acknowledge NASA. Review third-party rights, music, people and logos "
    "for the intended use. Do not imply endorsement."
)
_SVS_URL = re.compile(r"https://science\.nasa\.gov/svs/[a-z0-9_-]+/?", re.I)
_SVS_ID = re.compile(r"(?:svs:|https://svs\.gsfc\.nasa\.gov/)(\d{1,8})/?", re.I)


def _text(value):
    return " ".join(unescape(value).split()) if isinstance(value, str) else ""


def _description(date, body):
    day = _text(date)[:10]
    prefix = day + " · " if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""
    return prefix + _text(body)[:1200]


def _assets(url, host, prefix):
    # The Images API still emits HTTP links. Only keep known asset paths,
    # force TLS and drop query parameters, including any tracking fields.
    if not isinstance(url, str) or not url.startswith(("http://" + host + "/", "https://" + host + "/")):
        return ""
    path = urlsplit(url).path
    decoded = unquote(path)
    if not path.startswith(prefix) or ".." in decoded.split("/") or "\\" in decoded:
        return ""
    return "https://" + host + "/" + path[1:].replace(" ", "%20")


def _items(response):
    collection = response.get("collection") if isinstance(response, dict) else None
    if not isinstance(collection, dict) or not isinstance(collection.get("items"), list):
        raise DiscoveryError("NASA returned an invalid collection.")
    return [item for item in collection["items"] if isinstance(item, dict)]


def _seconds(value):
    match = re.fullmatch(r"(?:(\d+):(\d\d):)?(\d+(?:\.\d+)?)(?: s)?", str(value))
    if match:
        hours, minutes, seconds = match.groups()
        return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds)
    return None


def _catalog_item(data):
    identifier = quote(data["nasa_id"], safe="")
    page = "https://images.nasa.gov/details/" + identifier
    choices = []
    metadata = ""
    try:
        entries = _items(get_json(_API + "/asset/" + identifier))
    except DiscoveryError:
        entries = []
    for entry in entries:
        url = _assets(entry.get("href"), "images-assets.nasa.gov", "/video/")
        if url.lower().endswith(".mp4"):
            choices.append(url)
        elif url.endswith("/metadata.json"):
            metadata = url

    # Prefer a compact proxy over a multi-gigabyte master. Do not use a
    # preview (potentially a short excerpt) in place of the whole source.
    variants = ("~small", "~medium", "~mobile", "~large", "~orig")
    media = min(
        (url for url in choices if not url.lower().endswith("~preview.mp4")),
        key=lambda url: next((i for i, v in enumerate(variants) if url.lower().endswith(v + ".mp4")), len(variants)),
        default="",
    )
    details = {}
    if media and metadata:
        try:
            info = get_json(metadata)
            if isinstance(info, dict):
                details = info
        except DiscoveryError:
            pass  # Optional original metadata can be missing for older items.
    credits = ["NASA"]
    for key in ("center", "photographer", "secondary_creator", "credit"):
        value = _text(data.get(key))
        if value and value not in credits:
            credits.append(value)
    return Candidate(
        provider="nasa", title=_text(data.get("title")) or data["nasa_id"],
        page_url=page, media_url=media, rights="review" if media else "reference",
        license="NASA media guidelines", license_url=_GUIDE,
        credit=" / ".join(credits),
        note=_CHECKS if media else "No full MP4 confirmed from the NASA manifest. " + _CHECKS,
        description=_description(data.get("date_created"), data.get("description")),
        # Original-file byte size is not the size of the selected proxy.
        duration=_seconds(details.get("QuickTime:Duration")), silent=False,
    )


class _SVSPage(HTMLParser):
    """Read only metadata and the download list on a specific NASA SVS page."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.downloads = {}
        self.paragraphs = []
        self.in_paragraph = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self.meta.setdefault(attrs.get("property"), attrs.get("content") or "")
        elif tag == "a" and "smd-downloads-modal__item" in (attrs.get("class") or "").split():
            url = _assets(attrs.get("href"), "assets.science.nasa.gov", "/content/dam/science/cds/svs/")
            if url.lower().endswith(".mp4"):
                self.downloads[url] = attrs.get("title") or ""
        elif tag == "p" and "wp-block-paragraph" in (attrs.get("class") or "").split():
            self.in_paragraph = True

    def handle_endtag(self, tag):
        if tag == "p":
            self.in_paragraph = False

    def handle_data(self, data):
        if self.in_paragraph and _text(data).lower() != "view full credits":
            self.paragraphs.append(data)


def _svs(url):
    parser = _SVSPage()
    parser.feed(get_text(url))
    page = parser.meta.get("og:url", url)
    title = _text(parser.meta.get("og:title")).removesuffix(" - NASA Science")
    if not _SVS_URL.fullmatch(page) or not title:
        raise DiscoveryError("NASA did not return a specific SVS title.")
    # Only pair a file with the page if it is the featured video and
    # explicitly offered for download, not a related or embedded video.
    featured = _assets(parser.meta.get("og:video"), "assets.science.nasa.gov", "/content/dam/science/cds/svs/")
    media = featured if featured in parser.downloads else ""
    size_hint = re.search(r"\(([\d.]+ [KMG]B)\)", parser.downloads.get(media, ""))
    prefix = "Listed size " + size_hint[1] + ". " if size_hint else ""
    if not media:
        prefix = "No matching MP4 in the NASA download list. "
    return Candidate(
        provider="nasa", title=title, page_url=page, media_url=media,
        rights="review" if media else "reference", license="NASA SVS usage guidelines",
        license_url="https://science.nasa.gov/svs/svs-faq/",
        credit="NASA Scientific Visualization Studio", note=prefix + _CHECKS,
        description=_description(parser.meta.get("article:published_time"), " ".join(parser.paragraphs)),
        silent=False,
    )


def search(query: str, limit: int = 5) -> list:
    """Search the NASA library, or resolve 'nasa:ID', 'svs:30624' or an SVS URL."""
    query = query.strip()
    if not query or limit < 1:
        return []
    svs = _SVS_ID.fullmatch(query)
    if svs:
        return [_svs(f"https://svs.gsfc.nasa.gov/{svs[1]}/")]
    if _SVS_URL.fullmatch(query):
        return [_svs(query)]
    if "://" in query or query.lower().startswith("svs:"):
        raise DiscoveryError("Use a NASA SVS title URL, svs:ID, nasa:ID or search terms.")
    params = {"media_type": "video", "page_size": min(limit, 100)}
    if query.lower().startswith("nasa:"):
        if not query[5:].strip():
            raise DiscoveryError("Missing NASA catalog ID.")
        params["nasa_id"] = query[5:].strip()
    else:
        params["q"] = query
    records = _items(get_json(_API + "/search", params))
    results = []
    seen = set()
    for record in records:
        data = record.get("data")
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            continue
        item = data[0]
        ident = item.get("nasa_id")
        if not isinstance(ident, str) or not ident or ident in seen or ident in (".", ".."):
            continue
        if item.get("media_type") == "video":
            results.append(_catalog_item(item))
            seen.add(ident)
        if len(results) == limit:
            break
    return results
