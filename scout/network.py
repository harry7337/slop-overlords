"""Bounded HTTPS requests. A redirect cannot expand the original trust boundary."""
import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager

from .model import DiscoveryError

PUBLIC_APIS = {
    "commons.wikimedia.org", "images-api.nasa.gov", "images-assets.nasa.gov",
    "images.nasa.gov", "svs.gsfc.nasa.gov", "science.nasa.gov", "assets.science.nasa.gov",
}
MEDIA_HOSTS = {
    "commons": {"upload.wikimedia.org"},
    "nasa": {"images-assets.nasa.gov", "assets.science.nasa.gov", "svs.gsfc.nasa.gov"},
}
METADATA_LIMIT = 6 * 1024 * 1024


def check_url(url, hosts):
    try:
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme == "https" and parsed.hostname in hosts
                and parsed.port in (None, 443) and parsed.username is None
                and "\\" not in url and not any(ord(c) <= 32 for c in url)):
            return
    except (ValueError, TypeError):
        pass
    raise DiscoveryError("Unexpected destination or non-HTTPS URL")


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@contextmanager
def request(url, hosts, timeout=15):
    check_url(url, hosts)
    agent = os.environ.get("SCOUT_USER_AGENT", "SCCAAE-MediaScout/0.1 (personal film research)")
    req = urllib.request.Request(url, headers={"User-Agent": agent, "Accept-Encoding": "identity"})
    opener = urllib.request.build_opener(CheckedRedirect(hosts))
    try:
        with opener.open(req, timeout=timeout) as response:
            if response.status != 200:
                raise DiscoveryError("Unexpected HTTP status %s" % response.status)
            yield response
    except urllib.error.HTTPError as exc:
        exc.close()
        raise DiscoveryError("Provider returned HTTP %s" % exc.code) from exc
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as exc:
        raise DiscoveryError("Provider connection failed: %s" % exc) from exc


def get_text(url, params=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    with request(url, PUBLIC_APIS) as response:
        body = response.read(METADATA_LIMIT + 1)
    if len(body) > METADATA_LIMIT:
        raise DiscoveryError("Metadata response exceeds 6 MiB")
    return body.decode("utf-8-sig", errors="replace")


def get_json(url, params=None):
    try:
        return json.loads(get_text(url, params))
    except ValueError as exc:
        raise DiscoveryError("Expected JSON from the catalog") from exc
