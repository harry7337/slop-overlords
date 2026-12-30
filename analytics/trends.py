"""Which films and shows people are looking up right now, and which short videos about them are being watched.

How popular a title is comes only from Wikipedia, whose page views are open data. YouTube's developer policy (III.E.2 and III.E.4.h) doesn't allow
adding up or scoring other channels' counts. So their videos are only listed, in order of YouTube's own count, as evidence for ideas. That list is
replaced on every refresh and dropped after 30 days.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
import time
from urllib.parse import urlencode

from distribution import accounts, wire
from scout.storage import save
from studio.picker import ADULT
from . import results

STORE = results.STORE.with_name("trends.json")
WIKI, VIEWS = "https://en.wikipedia.org/w/api.php?", "https://wikimedia.org/api/rest_v1/metrics/pageviews/"
HEADERS = {"User-Agent": "MediaScout/0.1 (personal film research)"}
FRESH = timedelta(hours=4)  # Search allows 100 calls a day, and each title costs one. Batches run every five hours.
WORKERS = 3  # Wikipedia turns away more than a few requests at once.
RISING, LOOK, OTHERS = 1.5, 150, 24
COUNTRIES = ("US", "GB", "IN")
FORMS = ("{}", "{} (TV series)", "{} (film series)", "{} (franchise)", "{} (film)")
SCREEN = re.compile(r"\b(films?|movies?|television|TV|sitcom|mini-?series|web series|superhero series|anime|media franchise)\b", re.I)
STORY = re.compile(SCREEN.pattern + r"|\b(series|franchise|novels?|comics?)\b", re.I)
PEOPLE = re.compile(r"\b(act(?:or|ress|ors)|directors?|film-?makers?|producers?|(?:screen)?writers?|singers?|musicians?|comedians?|models?|personality"
                    r"|presenter|host|wrestler|politician|business\w+|rapper|dancer|composer|cinematographer|influencer|born \d{4}|characters?|awards?"
                    r"|festival|company|studio|channel|network|list)\b", re.I)
SCENES = re.compile(SCREEN.pattern + r"|\b(scenes?|act(?:or|ress|ors)|episodes?|trailers?|cameos?|cinema|netflix|hbo|prime video|disney)\b", re.I)
SPENT = "Today's allowance is used up."


class Missing(ValueError):
    pass


def _get(url, headers=HEADERS):
    for last in (False, True):
        status, said, body = wire.call("GET", url, headers, timeout=12)
        data = wire.parsed(body)
        if status == 200 and "error" not in data:
            return data
        if status == 404:
            raise Missing("Nothing there.")
        if last or status not in (200, 429, 500, 502, 503, 504):
            raise ValueError(SPENT if status == 403 and b"quota" in body.lower() else f"It answered {status}.")
        wait = said.get("Retry-After", "")
        if wait.isdigit() and int(wait) > 5:  # It asked for a longer rest, so leave it until next time.
            raise ValueError(f"It asked us to wait {wait} seconds.")
        time.sleep(2)


# --- Wikipedia ------------------------------------------------------------------------------

def _top(today, country=None):
    """The most-read pages of the newest day that is ready, usually yesterday."""
    where = f"top-per-country/{country}" if country else "top/en.wikipedia"
    for back in range(1, 5):
        day = today - timedelta(days=back)
        try:
            rows = _get(f"{VIEWS}{where}/all-access/{day:%Y/%m/%d}")["items"][0]["articles"]
        except Missing:
            continue
        return [r["article"].replace("_", " ") for r in rows if r.get("project", "en.wikipedia") == "en.wikipedia"][:LOOK]
    raise ValueError("Its daily lists are not ready.")


def _pages(names, extra):
    """The real page behind each name, following redirects, as {name: page}. Names without a page are left out."""
    def some(part):
        query, moved, pages = dict(action="query", format="json", formatversion=2, redirects=1, titles="|".join(part), **extra), {}, {}
        for _ in range(6):  # A long answer comes in parts.
            data = _get(WIKI + urlencode(query))
            moved.update({r["from"]: r["to"] for r in data["query"].get("normalized", []) + data["query"].get("redirects", [])})
            for p in data["query"].get("pages", []):
                if not p.get("missing") and not p.get("ns"):
                    pages.setdefault(p["title"], {}).update(p)
            if "continue" not in data:
                break
            query.update(data["continue"])
        ends = {name: moved.get(moved.get(name, name), moved.get(name, name)) for name in part}
        return {name: pages[end] for name, end in ends.items() if end in pages}
    names, out = list(dict.fromkeys(names)), {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for found in pool.map(some, [names[i:i+50] for i in range(0, len(names), 50)]):
            out.update(found)
    return out


def level(days, end):
    """Page views a day over the last three days, beside the usual level over the four weeks before them."""
    order = [f"{end-timedelta(days=n):%Y-%m-%d}" for n in range(31)]
    now, before = sum(days.get(d, 0) for d in order[:3]) / 3, sorted(days[d] for d in order[3:] if d in days)
    usual = before[len(before)//2] if len(before) >= 7 else None  # A newer page has no usual level yet.
    return dict(now=round(now), usual=usual, times=round(now/usual, 1) if usual else None, rising=bool(now and (not usual or now >= RISING*usual)))


def wikipedia(titles, today):
    """How much each of our titles is being read about, and which other films and shows are at the top of the daily lists."""
    with ThreadPoolExecutor(2) as pool:
        world, india = pool.map(lambda country: _top(today, country), (None, "IN"))
    listed = list(dict.fromkeys(world + india))
    named = _pages([form.format(t) for t in titles for form in FORMS] + listed, dict(prop="description"))
    clean = {name: (p["title"], p.get("description", "")) for name, p in named.items() if not ADULT.search(f"{p['title']} {p.get('description', '')}")}
    ours, near = {}, {}
    for title in titles:
        exact = [clean[f] for f in (form.format(title) for form in FORMS) if f in clean]
        own = re.compile(re.escape(title) + r"(?: \(.*\)| season \d+| and the .*)", re.I)
        read = [clean[name] for name in listed if name in clean]
        ours[title] = {page for page, about in exact + [r for r in read if own.fullmatch(r[0])] if STORY.search(about)}
        near[title] = list(dict.fromkeys(page for page, about in read if page not in ours[title] and title in f"{page}, {about}"))
    taken, others = {page for pages in (*ours.values(), *near.values()) for page in pages}, []
    for name in (n for pair in zip(world, india + [None]*len(world)) for n in pair if n in clean):
        page, said = clean[name]
        if page not in taken and SCREEN.search(said) and not PEOPLE.search(said) and not page.startswith(("List of", "Deaths in")):
            others.append(page)
            taken.add(page)
    others, indian = others[:OTHERS], {clean[n][0] for n in india[:100] if n in clean}
    wanted = [p for pages in ours.values() for p in pages] + others
    days = {name: {d: n for d, n in (page.get("pageviews") or {}).items() if n is not None}
            for name, page in _pages(wanted, dict(prop="pageviews", pvipdays=35)).items()}
    ready = Counter(d for counts in days.values() for d in counts)  # The newest day arrives page by page, so use the last one most pages have.
    full = [d for d, n in ready.items() if 2*n > len(days)]
    if not full:
        raise ValueError("It had no page views to give.")
    end, about = datetime.strptime(max(full), "%Y-%m-%d").date(), dict(clean.values())
    def together(pages):
        out = {}
        for day, count in (item for page in pages for item in days.get(page, {}).items()):
            out[day] = out.get(day, 0) + count
        return out
    def each(pages):
        return sorted((dict(level(days.get(p, {}), end), page=p, about=about[p]) for p in pages), key=lambda r: -r["now"])
    return dict(day=end.isoformat(), titles={t: dict(level(together(pages), end), pages=each(pages)[:4], also=near[t][:6]) for t, pages in ours.items()},
                elsewhere=[dict(r, india=r["page"] in indian) for r in each(others)])


# --- YouTube, as evidence only --------------------------------------------------------------

def _videos(key, path, **query):
    return _get(f"https://www.googleapis.com/youtube/v3/{path}?{urlencode(query)}", {"Authorization": f"Bearer {key}"})["items"]


def _shown(videos, limit):
    """Titles and counts as YouTube gives them, most viewed first. Nothing is added up. Reposts share a title, so one is enough."""
    rows, seen = [dict(title=" ".join(v["snippet"]["title"].split())[:110], views=int(v["statistics"].get("viewCount", 0))) for v in videos], set()
    rows = [r for r in sorted(rows, key=lambda r: -r["views"]) if not ADULT.search(r["title"]) and not (r["title"] in seen or seen.add(r["title"]))]
    return rows[:limit]


def _said(video):
    return " ".join([video["snippet"]["title"], *video["snippet"].get("tags", [])])


def _naming(title, video):
    """Whether a video is really about this title. A single common word such as "The Boys" also needs a sign that it means the show."""
    plain = lambda text: re.sub(r"[\W_]+", "", text.casefold())
    tags = [plain(t) for t in re.findall(r"#\w+", video["snippet"]["title"]) + video["snippet"].get("tags", [])]
    common = len(re.sub(r"^(the|a|an) ", "", title, flags=re.I).split()) == 1
    return (title in video["snippet"]["title"] or plain(title) in tags) and (not common or bool(SCENES.search(_said(video))))


def shorts(titles, key, at):
    since = (at-timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    def one(title):
        ids = [v["id"]["videoId"] for v in _videos(key, "search", part="id", q=title, type="video", videoDuration="short", publishedAfter=since,
                                                   order="viewCount", maxResults=40)]
        rows = _videos(key, "videos", part="snippet,statistics", id=",".join(ids), maxResults=50) if ids else []
        return _shown([v for v in rows if _naming(title, v)], 8)
    with ThreadPoolExecutor(8) as pool:
        return dict(titles=dict(zip(titles, pool.map(one, titles))))


def chart(key):
    """Short videos on YouTube's film charts. The charts hold a lot of family comedy, so keep the ones that mention films, shows or scenes."""
    def brief(text):
        found = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?", text)  # Anything with hours is not a short.
        return bool(found) and 60*int(found[1] or 0) + int(found[2] or 0) <= 180
    with ThreadPoolExecutor(len(COUNTRIES)) as pool:
        lists = pool.map(lambda c: _videos(key, "videos", part="snippet,statistics,contentDetails", chart="mostPopular", regionCode=c, videoCategoryId="1",
                                           maxResults=50), COUNTRIES)
        return dict(videos=_shown([v for rows in lists for v in rows if brief(v["contentDetails"]["duration"]) and SCENES.search(_said(v))], 16))


# --- One refresh ----------------------------------------------------------------------------

def refresh(titles, store=STORE, at=None):
    """Read each source that has gone stale. One that fails leaves the others alone and keeps its own last answer."""
    at, notes, titles = at or datetime.now(timezone.utc), [], list(titles)
    saved = {name: part for name, part in results.read(store).items() if at - results.clock(part["at"]) < results.KEEP}
    stale = [n for n in ("wikipedia", "shorts", "chart") if n not in saved or at - results.clock(saved[n]["at"]) >= FRESH
             or not set(titles) <= set(saved[n].get("titles", titles))]
    names, jobs, key = dict(wikipedia="Wikipedia", shorts="YouTube's search", chart="YouTube's film chart"), {}, None
    with ThreadPoolExecutor(3) as pool:
        if "wikipedia" in stale:
            jobs["wikipedia"] = pool.submit(wikipedia, titles, at.date())
        try:
            key = accounts.google_token() if {"shorts", "chart"} & set(stale) else None
        except (OSError, ValueError) as exc:
            notes.append(f"YouTube's lists are not up to date. {exc}")
        if key and "shorts" in stale:
            jobs["shorts"] = pool.submit(shorts, titles, key, at)
        if key and "chart" in stale:
            jobs["chart"] = pool.submit(chart, key)
        for name, job in jobs.items():
            try:
                saved[name] = dict(job.result(), at=at.isoformat(timespec="seconds"))
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                why = str(exc) if isinstance(exc, (OSError, ValueError)) else "Its answer was not as expected."
                age = (f"These numbers are from {results.ago(results.clock(saved[name]['at']), at)}." if name in saved else
                       "There is nothing saved to use instead.")
                notes.append(f"{names[name]} didn't answer properly. {why} {age}")
    store.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save(store, saved)
    return saved, notes
