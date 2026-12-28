"""Wikimedia Commons video discovery. No HTML scraping or media requests."""
from html import unescape
import re
import time
from urllib.parse import urlsplit

from .model import Candidate, DiscoveryError
from .network import MEDIA_HOSTS, check_url, get_json


API = "https://commons.wikimedia.org/w/api.php"
FIELDS = (
    "Artist|Credit|ImageDescription|License|LicenseShortName|LicenseUrl|"
    "UsageTerms|AttributionRequired|Copyrighted|Restrictions|NonFree"
)


def _text(value):
    """The API serves the author, source and description as HTML snippets."""
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", str(value))).split())


def _open_license(fields):
    # A free-text reference to "public domain" is insufficient. Require the
    # structured fields to agree, and exclude non-copyright restrictions.
    f = {key: str(v).strip().casefold() for key, v in fields.items()}
    if (f.get("Restrictions") or f.get("NonFree", "false") != "false"
            or f.get("AttributionRequired") != "false"):
        return False
    if f.get("License") == "pd":
        return (f.get("Copyrighted") == "false"
                and f.get("LicenseShortName") == f.get("UsageTerms") == "public domain"
                and f.get("LicenseUrl", "").rstrip("/") in
                ("", "https://creativecommons.org/publicdomain/mark/1.0"))
    # Commons reports Copyrighted=True on works dedicated via the CC0 waiver.
    return (f.get("License") == "cc0" and f.get("LicenseShortName") == "cc0"
            and f.get("Copyrighted") in ("true", "false")
            and f.get("LicenseUrl", "").rstrip("/") in (
                "https://creativecommons.org/publicdomain/zero/1.0",
                "https://creativecommons.org/publicdomain/zero/1.0/deed.en")
            and f.get("UsageTerms") == "creative commons zero, public domain dedication")


def _metadata(entries):
    if not isinstance(entries, list):
        return {}
    return {e["name"]: e["value"] for e in entries if isinstance(e, dict)
            and isinstance(e.get("name"), str) and "value" in e}


def _video_only(info):
    # Commons reports Ogg as a list of all streams, WebM via getID3's
    # separate video and audio branches. Never infer silence from the title.
    tags = _metadata(info.get("metadata"))
    if "audio" in tags:
        return False
    if info.get("mime") in ("application/ogg", "video/ogg"):
        tracks = tags.get("streams")
        return isinstance(tracks, list) and bool(tracks) and all(
            isinstance(t, dict) and _metadata(t.get("value")).get("type") == "Theora"
            for t in tracks
        )
    if info.get("mime") == "video/webm" and tags.get("fileformat") == "webm":
        tracks = _metadata(tags.get("video")).get("streams")
        return isinstance(tracks, list) and bool(tracks) and all(
            isinstance(t, dict) and _metadata(t.get("value")).get("dataformat")
            in ("vp8", "vp9", "V_VP8", "V_VP9", "V_AV1") for t in tracks
        )
    return False


def _candidate(page):
    if not page.get("imageinfo"):
        return None
    info = page["imageinfo"][0]
    if info.get("mediatype") != "VIDEO":
        return None
    page_url = info.get("descriptionurl", "")
    media_url = info.get("url", "")
    check_url(page_url, {"commons.wikimedia.org"})
    check_url(media_url, MEDIA_HOSTS["commons"])
    # Drop imageinfo tracking parameters so searches reuse the same file.
    media_url = urlsplit(media_url)._replace(query="", fragment="").geturl()
    fields = {k: v["value"] for k, v in (info.get("extmetadata") or {}).items()
              if isinstance(v, dict) and "value" in v}
    license_url = str(fields.get("LicenseUrl") or "").replace("http://", "https://", 1)
    if not license_url.startswith("https://creativecommons.org/"):
        license_url = ""
    if "LicenseUrl" in fields and license_url:
        fields["LicenseUrl"] = license_url
    eligible = _open_license(fields)
    silent = _video_only(info)
    notes = ["Commons marks this file as " + fields["LicenseShortName"] + "."
             if eligible else "Check attribution, licensing and restrictions on the file page."]
    if not silent:
        notes.append("No verified video-only stream list.")
    return Candidate(
        provider="commons", title=page["title"].removeprefix("File:"), page_url=page_url,
        media_url=media_url, rights="open" if eligible else "review", silent=silent,
        license=_text(fields.get("LicenseShortName", "")), license_url=license_url,
        credit=_text(fields.get("Artist") or fields.get("Credit") or "")[:500],
        description=_text(fields.get("ImageDescription", ""))[:800],
        note=" ".join(notes), size_bytes=info.get("size"), duration=info.get("duration"),
    )


def search(query: str, limit: int = 5):
    """Search video files or resolve a single exact File: title."""
    query = query.strip()
    if not query or limit < 1:
        return []
    limit = min(limit, 25)
    params = dict(action="query", format="json", formatversion=2, prop="imageinfo",
                  iiprop="size|url|mime|mediatype|metadata|extmetadata",
                  iiextmetadatalanguage="en", iiextmetadatafilter=FIELDS)
    exact = query[:5].casefold() == "file:"
    if exact and "|" in query:
        raise DiscoveryError("Specify only one Commons File: title")
    if exact:
        params.update(titles=query, redirects=1)
    else:
        params.update(generator="search", gsrsearch=query + " filetype:video",
                      gsrnamespace=6, gsrlimit=limit)
    result = get_json(API, params)
    if not exact and result.get("error", {}).get("code") == "cirrussearch-too-busy-error":
        # The search cluster can be overloaded while direct title lookup
        # remains online. A prefix match still works for named films.
        prefix = {k: v for k, v in params.items() if not k.startswith("gsr")}
        prefix.update(generator="allpages", gapnamespace=6, gapprefix=query, gaplimit=25)
        result = get_json(API, prefix)
        if not result.get("query", {}).get("pages"):
            # An empty prefix result is not evidence of an empty full-text search.
            time.sleep(3)
            result = get_json(API, params)
    if "error" in result:
        raise DiscoveryError("Commons: " + str(result["error"].get("info", "Search failed")))
    if "batchcomplete" not in result and "query" not in result:
        raise DiscoveryError("Unexpected Commons metadata response")
    pages = result.get("query", {}).get("pages", [])
    candidates = []
    for page in sorted(pages, key=lambda p: p.get("index", 0)):
        item = _candidate(page)
        if item:
            candidates.append(item)
        if len(candidates) == limit:
            break
    return candidates
