"""Public viewer questions about films and TV. Never send scripts, queries or episode history."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import html
import json
import re
import time
from urllib.parse import urlencode

from scout import network
from scout.model import DiscoveryError
from scout.storage import save


HOSTS = {"api.stackexchange.com"}
PAGES = {"movies.stackexchange.com"}
API = "https://api.stackexchange.com/2.3/questions?"
LIMIT = 4 * 1024 * 1024
DAY = 86400
CATALOGUE_PAGES = 3
CATALOGUE_DAILY = 10
FAILED = "Could not read viewer questions. Retry later or use saved questions."


def _get(params, folder, offline, max_age):
    """Fetch one page, reusing a saved copy. The provider allows 300 anonymous requests a day."""
    query = urlencode(sorted(dict(params, site="movies", filter="withbody", pagesize=100).items()))
    path = folder / (hashlib.sha256(query.encode()).hexdigest() + ".json")
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if offline or time.time() - saved["timestamp"] < max_age:
            return saved["items"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if offline:
        raise ValueError("No saved viewer questions for this date. Run online first.")
    try:
        with network.request(API + query, HOSTS, timeout=15) as response:
            body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError
        data = json.loads(body.decode("utf-8"))
        items = data["items"]
        if not isinstance(items, list):
            raise ValueError
    except (OSError, DiscoveryError, ValueError, KeyError, TypeError):
        raise ValueError(FAILED) from None
    save(path, {"timestamp": time.time(), "items": items})
    if type(data.get("backoff")) is int:
        time.sleep(min(data["backoff"], 30))
    return items


def _lead(item):
    """Keep only what the picker needs. Skip malformed rows and requests to name a film."""
    try:
        network.check_url(item["link"], PAGES)
        tags = [t for t in item["tags"] if isinstance(t, str)]
        title = " ".join(html.unescape(item["title"]).split())
        text = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", item["body"])).split())
        if any(t.startswith("identify-") for t in tags) or not tags or not 0 < len(title) <= 300:
            return None
        return dict(lead_id="q-%d" % item["question_id"], source="question", title=title, tags=tags,
                    text=text[:700], url=item["link"], views=int(item["view_count"]),
                    date=datetime.fromtimestamp(item["creation_date"], timezone.utc).date().isoformat())
    except (DiscoveryError, KeyError, TypeError, ValueError, OverflowError, OSError):
        return None


def recent(as_of: date, folder, *, days=7, offline=False):
    """Questions asked in the days up to and including as_of, newest first."""
    first = as_of - timedelta(days=days - 1)
    start = int(datetime(first.year, first.month, first.day, tzinfo=timezone.utc).timestamp())
    rows = _get(dict(sort="creation", order="desc", fromdate=start, todate=start + days * DAY - 1),
                folder, offline, DAY)
    leads = [lead for lead in map(_lead, rows) if lead]
    return [lead for lead in leads if first.isoformat() <= lead["date"] <= as_of.isoformat()]


def catalogue(as_of: date, folder, *, offline=False):
    """A rotating daily handful of well-loved older questions, so a quiet week still has ideas."""
    leads = {}
    for page in range(1, CATALOGUE_PAGES + 1):
        for lead in map(_lead, _get(dict(sort="votes", order="desc", tagged="plot-explanation",
                                        page=page), folder, offline, 7 * DAY)):
            if lead and lead["date"] < (as_of - timedelta(days=30)).isoformat():
                leads[lead["lead_id"]] = lead
    # A stable shuffle spreads the most popular questions across the rotation.
    order = sorted(leads.values(), key=lambda x: hashlib.sha256(x["lead_id"].encode()).hexdigest())
    if not order:
        return []
    start = as_of.toordinal() * CATALOGUE_DAILY % len(order)
    return (order[start:] + order[:start])[:CATALOGUE_DAILY]
