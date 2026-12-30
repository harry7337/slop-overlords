"""Collect what a story is based on, as numbered sentences a script can cite.

Nothing here writes or judges. It keeps a private copy of each page so every line can be checked
against the words it came from, and so a draft can be repeated offline.
"""
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode, urlsplit

from scout import network
from scout.model import DiscoveryError
from scout.storage import now


WIKI = "https://en.wikipedia.org/w/api.php?"
LIMIT = 4*1024*1024
SENTENCES = 400  # For each source. Long pages put the story first.
MAX_SOURCES = 5
STOP = re.compile(r"^(see also|references|notes|citations|bibliography|further reading|external links|sources)$", re.I)
SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "button", "figure"}
BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "blockquote", "td", "dd"}
# A full stop after one of these doesn't end a sentence.
SHORT = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Sir|Gen|Col|Maj|Capt|Lt|Sgt|Gov|Sen|Rep|No|vs|c|ca|approx|Jr|Sr|Co|Inc|Ltd)"
                   r"|\b[A-Z]|\b[ap]\.m|\bU\.[SK])\.$")


def _get(url, hosts):
    try:
        with network.request(url, hosts, timeout=20) as response:
            kind, charset = response.headers.get_content_type(), response.headers.get_content_charset()
            body = response.read(LIMIT+1)
    except (OSError, DiscoveryError) as exc:
        raise ValueError(f"Couldn't read {urlsplit(url).hostname}. {exc}.") from None
    if len(body) > LIMIT:
        raise ValueError("That page is too large to use as a source.")
    try:
        return kind, body.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return kind, body.decode("utf-8", errors="replace")


class _Page(HTMLParser):
    """The readable text of a page, without menus and scripts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.blocks, self.open, self.hidden, self.titled = "", [], None, 0, False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.hidden += 1
        elif tag == "title":
            self.titled = not self.title
        elif tag in BLOCKS and not self.hidden:
            self.handle_endtag(tag)
            self.open = []

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.hidden = max(0, self.hidden-1)
        elif tag == "title":
            self.titled = False
        elif tag in BLOCKS and self.open is not None:
            self.blocks.append("".join(self.open))
            self.open = None

    def handle_data(self, data):
        if self.titled:
            self.title += data
        elif self.open is not None and not self.hidden:
            self.open.append(data)


def sentences(paragraphs):
    """Split into sentences, keeping initials, titles and quotations together."""
    out = []
    for text in paragraphs:
        text = " ".join(re.sub(r"\[(?:\d+|[a-z]|citation needed|note \d+)\]", "", text).split())
        held = ""
        for part in re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”’']))\s+(?=[\"“‘'(]?[A-Z0-9])", text):
            held = f"{held} {part}".strip()
            if not SHORT.search(held):
                out.append(held)
                held = ""
        if held:
            out.append(held)
    # Headings, captions and menu items carry no facts.
    return [s for s in out if len(s.split()) >= 5 and s[-1] in ".!?\"”’')"][:SENTENCES]


def wikipedia(topic):
    """The article that best matches the topic. The creator sees which one was used."""
    query = dict(action="query", format="json", formatversion=2, generator="search", gsrsearch=topic, gsrlimit=1,
                 prop="extracts|info", explaintext=1, inprop="url", redirects=1)
    _, body = _get(WIKI + urlencode(query), {"en.wikipedia.org"})
    try:
        page = json.loads(body)["query"]["pages"][0]
        title, url, text = page["title"], page["fullurl"], page["extract"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise ValueError(f"No Wikipedia article found for “{topic}”. Add a source link instead.") from None
    paragraphs = []
    for line in text.splitlines():
        heading = re.fullmatch(r"\s*=+\s*(.*?)\s*=+\s*", line)
        if heading and STOP.match(heading[1]):
            break
        if not heading:
            paragraphs.append(line)
    return dict(title=f"Wikipedia · {title}", url=url, sentences=sentences(paragraphs))


def web_page(url):
    """One page the creator chose. It can redirect only within its own site."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or "." not in host or re.fullmatch(r"[\d.]+", host) or host.endswith((".local", ".internal")):
        raise ValueError("Use a public https link as a source.")
    bare = host[4:] if host.startswith("www.") else host
    kind, body = _get(url, {bare, "www." + bare, host})
    if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
        raise ValueError(f"{host} returned {kind}. Use a web page as a source.")
    if kind == "text/plain":
        found, title = sentences(body.split("\n\n")), ""
    else:
        page = _Page()
        page.feed(body)
        found, title = sentences(page.blocks), " ".join(page.title.split())
    if not found:
        raise ValueError(f"{host} has no readable text. Try another source.")
    return dict(title=(title or host)[:120], url=url, sentences=found)


def gather(topic, links=()):
    """Every source for a topic. Sentence numbers run through all of them, so one number is one sentence."""
    topic = " ".join(topic.split())
    if not 3 <= len(topic) <= 120:
        raise ValueError("Give the story a topic of 3 to 120 characters.")
    links = list(dict.fromkeys(links))
    if len(links) >= MAX_SOURCES:
        raise ValueError(f"Use up to {MAX_SOURCES-1} extra links.")
    pages, warnings = [], []
    try:
        article = wikipedia(topic)
        if not article["sentences"]:
            raise ValueError("The Wikipedia article has no usable sentences.")
        pages.append(article)
    except ValueError as exc:
        if not links:
            raise
        warnings.append(f"Wikipedia omitted. {exc}")
    # Every explicitly supplied page is still required and checked by web_page.
    pages.extend(map(web_page, links))
    number = 0
    for page in pages:
        page["first"] = number+1
        number += len(page["sentences"])
    notes = dict(topic=topic, gathered_at=now(), sources=pages)
    if warnings:
        notes["warnings"] = warnings
    return notes


def lookup(notes):
    """Sentence number to its source and words."""
    return {s["first"]+i: dict(number=s["first"]+i, source=n, text=text)
            for n, s in enumerate(notes["sources"]) for i, text in enumerate(s["sentences"])}
