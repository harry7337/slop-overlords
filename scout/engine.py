"""Turn shot requirements into a ranked, reproducible shortlist."""
import hashlib
import json
import math
import re
import time
from dataclasses import asdict
from urllib.parse import urlsplit

from . import commons, nasa
from .model import Candidate, DiscoveryError
from .network import MEDIA_HOSTS, check_url
from .storage import Library, now, save


PROVIDERS = {"commons": commons.search, "nasa": nasa.search}
CACHE_TTL = 86400
DESTINATIONS = ["YouTube Shorts", "Instagram Reels", "TikTok"]


def _string(d, key):
    if not isinstance(d, dict) or not isinstance(d.get(key), str) or not d[key].strip():
        raise ValueError("Expected nonempty text for %s" % key)
    return d[key].strip()


def _check_fields(record, fields):
    if not isinstance(record, dict):
        raise ValueError("Expected an object")
    unknown = record.keys() - set(fields.split())
    if unknown:
        raise ValueError("Unknown field(s): " + ", ".join(sorted(unknown)))


def validate(config):
    """Fail before making any requests if the brief is malformed."""
    _check_fields(config, "topics")
    topics = config.get("topics")
    if not isinstance(topics, list) or not topics:
        raise ValueError("Include at least one topic")
    seen = set()
    for t in topics:
        _check_fields(t, "id title work needs")
        ident = _string(t, "id")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", ident) or ident in seen:
            raise ValueError("Invalid or duplicate topic id: " + ident)
        seen.add(ident)
        _string(t, "title")
        _string(t, "work")
        if not isinstance(t.get("needs"), list):
            raise ValueError(ident + ": expected a needs list")
        for need in t["needs"]:
            _check_fields(need, "label kind required searches links start end")
            _string(need, "label")
            if need.get("kind") not in ("context", "scene") or type(need.get("required", True)) is not bool:
                raise ValueError(ident + ": use kind scene/context and a boolean required flag")
            start, end = need.get("start", 0), need.get("end")
            for v in (start, end if end is not None else 0):
                if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                    raise ValueError("Clip bounds must be nonnegative seconds")
            if "end" in need and (end is None or end <= start):
                raise ValueError("Clip end must follow start")
            searches, links = need.get("searches", []), need.get("links", [])
            if not isinstance(searches, list) or not isinstance(links, list) or not (searches or links):
                raise ValueError(ident + ": each shot needs a search or a reference link")
            for s in searches:
                _check_fields(s, "provider query limit title_contains")
                if _string(s, "provider") not in PROVIDERS or s["provider"] != s["provider"].strip():
                    raise ValueError("Unknown search provider")
                _string(s, "query")
                if "title_contains" in s:
                    _string(s, "title_contains")
                if type(s.get("limit", 5)) is not int or not 1 <= s.get("limit", 5) <= 10:
                    raise ValueError("Use a result limit of 1 to 10")
            for link in links:
                _check_fields(link, "title url type note")
                _string(link, "title")
                _string(link, "note")
                parsed = urlsplit(_string(link, "url"))
                if (link.get("type") not in ("reference", "request") or
                        parsed.scheme != "https" or not parsed.hostname or parsed.username is not None):
                    raise ValueError("Use an HTTPS reference or request link")
        if not any(n.get("required", True) for n in t["needs"]):
            raise ValueError(ident + ": at least one shot must be required")


class Scout:
    def __init__(self, root, *, download=False, max_bytes=40_000_000, offline=False, refresh=False):
        self.library = Library(root, max_bytes)
        self.download = download and not offline
        self.offline = offline
        self.refresh = refresh
        self.queries = {}
        self.attempts = {}

    def discover(self, search):
        provider = search["provider"]
        query, limit = search["query"].strip(), search.get("limit", 5)
        spec = [provider, query, limit]
        key = hashlib.sha256(json.dumps(spec).encode()).hexdigest()
        if key in self.queries:
            return self.queries[key]
        path = self.library.root / "cache" / (key + ".json")
        if path.is_file() and not self.refresh:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data["search"] == spec and (self.offline or time.time() - data["timestamp"] < CACHE_TTL):
                    results = [Candidate(**item) for item in data["results"]]
                    self.queries[key] = (results, data["retrieved_at"])
                    return self.queries[key]
            except (KeyError, ValueError, TypeError, OSError):
                pass
        if self.offline:
            raise DiscoveryError("No cached result. Run online first.")
        items = PROVIDERS[provider](query, limit)
        stamp = now()
        save(path, {"search": spec, "timestamp": time.time(), "retrieved_at": stamp,
                    "results": [asdict(c) for c in items]})
        self.queries[key] = (items, stamp)
        return items, stamp

    def inspect(self, c, need, search, stamp, covered):
        row = dict(asdict(c), cost_usd=None, eligible=False, status=c.rights, issue="",
                   local_path=None, start=need.get("start"), end=need.get("end"),
                   query=search.get("query"), retrieved_at=stamp)
        if c.rights in ("reference", "request"):
            return row
        row["status"] = "review"
        if c.rights != "open" or not c.media_url:
            row["issue"] = "Usage requires review. No automatic import."
            return row
        row["cost_usd"] = 0.0
        if c.silent is not True:
            row["issue"] = "Audio or unknown tracks. This pilot imports only verified silent sources."
            return row
        # Search results are leads. A specific file or explicit title filter ties
        # a candidate to the required shot without trusting search rank alone.
        specific = search["provider"] == "commons" and search["query"].strip().lower().startswith("file:")
        match = search.get("title_contains", "").strip().casefold()
        if (not match and not specific) or (match and match not in c.title.casefold()):
            row["issue"] = "Confirm relevance with an exact File: lookup or a matching title filter."
            return row
        try:
            check_url(c.media_url, MEDIA_HOSTS.get(c.provider, set()))
            if c.duration and (need.get("start", 0) >= c.duration or need.get("end", 0) > c.duration):
                raise DiscoveryError("Requested excerpt falls outside the source duration")
            receipt = self.library.existing(c)
            if receipt is None and self.download and not covered:
                if c.media_url not in self.attempts:
                    try:
                        self.attempts[c.media_url] = self.library.acquire(c)
                    except (DiscoveryError, OSError) as exc:
                        self.attempts[c.media_url] = DiscoveryError(str(exc))
                receipt = self.attempts[c.media_url]
                if isinstance(receipt, DiscoveryError):
                    raise receipt
            if not receipt:
                row.update(status="available", issue=("Another candidate covers this shot." if covered
                           else "No verified local copy. Run with --download to import."))
                return row
            if need.get("start", 0) >= receipt["duration"] or need.get("end", 0) > receipt["duration"]:
                raise DiscoveryError("Requested excerpt falls outside the verified video")
            for key in ("original_path", "local_path", "duration", "size_bytes", "sha256", "imported_at"):
                row[key] = receipt[key]
            row.update(eligible=True, status="imported")
        except (DiscoveryError, OSError) as exc:
            row.update(status="failed", issue=str(exc))
        return row

    def find_shot(self, need):
        errors, sources = [], []
        seen = {}
        for search in need.get("searches", []):
            try:
                candidates, stamp = self.discover(search)
                if not candidates:
                    errors.append("%s · %s — no video results" % (search["provider"], search["query"]))
                for item in candidates:
                    handle = item.media_url or item.page_url
                    if handle in seen and sources[seen[handle]]["eligible"]:
                        continue
                    row = self.inspect(item, need, search, stamp, any(s["eligible"] for s in sources))
                    if handle in seen:
                        if row["status"] != "review":
                            sources[seen[handle]] = row
                    else:
                        seen[handle] = len(sources)
                        sources.append(row)
            except (DiscoveryError, OSError, ValueError, TypeError, KeyError) as exc:
                errors.append("%s · %s — %s" % (search["provider"], search["query"], exc))
        for link in need.get("links", []):
            c = Candidate(provider=urlsplit(link["url"]).hostname, title=link["title"],
                          page_url=link["url"], rights=link["type"], note=link["note"])
            sources.append(self.inspect(c, need, {}, None, False))
        return dict(kind=need["kind"], label=need["label"], required=need.get("required", True),
                    covered=any(s["eligible"] for s in sources), sources=sources, errors=errors)

    def run(self, config):
        validate(config)
        # Spend the shared transfer allowance on required shots across the
        # whole brief first, without rearranging the creator's shot order.
        shots = [(topic["id"], i, need) for topic in config["topics"]
                 for i, need in enumerate(topic["needs"])]
        shots.sort(key=lambda shot: not shot[2].get("required", True))
        evaluated = {(ident, i): self.find_shot(need) for ident, i, need in shots}
        results = []
        for topic in config["topics"]:
            needs = [evaluated[topic["id"], i] for i in range(len(topic["needs"]))]
            mandatory = [n for n in needs if n["required"]]
            missing = [n["label"] for n in mandatory if not n["covered"]]
            reason = ("Missing verified footage for " + " · ".join(missing) if missing
                      else "All required shots have verified local files. Ready for editorial review.")
            results.append(dict(id=topic["id"], title=topic["title"], work=topic["work"],
                                status="blocked" if missing else "ready", reason=reason,
                                required=len(mandatory), covered=len(mandatory)-len(missing),
                                needs=needs, errors=[]))
        # Preserve editorial input order for ties. Optional shots never fix a missing requirement.
        results.sort(key=lambda t: t["covered"] / t["required"], reverse=True)
        return dict(generated_at=now(), offline=self.offline, destinations=DESTINATIONS,
                    downloaded_bytes=self.library.downloaded, topics=results)
