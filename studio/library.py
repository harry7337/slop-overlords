"""Local and archived footage, by film or show. File paths stay in private lists under .studio."""
from collections import Counter
import json
import os
from pathlib import Path
import re

from scout.storage import save
from . import archive

PRIVATE = Path(__file__).resolve().parents[1] / ".studio"
SETTINGS, LISTS = PRIVATE / "library.json", PRIVATE / "library"
LEAST, FILM = 100_000_000, 500_000_000  # Anything smaller is a sample or an extra. A film has no code to go by, so it must be bigger.
EXTRAS = {"featurettes", "extras", "bonus", "deleted scenes", "behind the scenes", "trailers", "sample", "samples"}
CODE = re.compile(r"(?<![A-Z0-9])S\d{2}E\d{2}(?!\d)", re.ASCII)
# Where the name in a file or folder stops and the details of the copy start.
DETAIL = re.compile(r"[\[(]|\b(?:seasons?|complete|collection|extended|remastered|s\d{1,2}(?:e\d{2})?|\d{3,4}p|blu-?ray|web(?:-?dl|-?rip)?|hdtv|dvdrip"
                    r"|remux|x26[45]|h26[45]|hevc|mp4|mkv)\b", re.I)
SMALL = {"A", "An", "And", "At", "For", "In", "Of", "On", "The", "To", "With"}


def words(text):
    return re.findall(r"[^\W_]+", re.sub(r"['’]", "", text.casefold()))


def slug(title):
    return "-".join(words(title))


def titled(name):
    """The film, show or episode a file name is about, and its year if it gives one."""
    name = " ".join(re.sub(r"[._]+", " ", name).split())
    years = [m for m in re.finditer(r"(?<!\d)(?:19\d\d|20[0-3]\d)(?!\d)", name) if m.start()]  # A title may start with a number, such as 1917.
    stops = [m.start() for m in (DETAIL.search(name), *years[-1:]) if m]
    kept = name[:min(stops, default=len(name))].strip(" -–,").split()
    return " ".join(w.lower() if i and w in SMALL else w for i, w in enumerate(kept)), int(years[-1][0]) if years else None


def _videos(root):
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        try:
            if (path.suffix.lower() in (".mkv", ".mp4") and not path.is_symlink() and path.is_file() and path.stat().st_size >= LEAST
                    and not EXTRAS & {p.lower() for p in parts[:-1]} and "sample" not in words(path.stem)):
                yield path, parts
        except FileNotFoundError:  # A concurrent move registers the archived version before unlinking.
            continue


def whole(path):
    """Whether all of a file has arrived. A download shows its full size from the start, with a gap where the rest will go."""
    held = path.stat()
    if 0 < held.st_blocks*512 < held.st_size*.99:  # Some disks don't count blocks and report none.
        return False
    with path.open("rb", buffering=0) as file:
        for n in range(64):
            file.seek(max(0, held.st_size-4096)*n//63)
            if not any(file.read(4096)):
                return False
    return True


def _subtitles(video):
    """The fullest English .srt beside the video or in its Subtitles folder. A forced track only covers foreign lines."""
    found = []
    for folder in (video.parent, *(video.parent / name for name in ("Subtitles", "Subs"))):
        for path in folder.glob("*.srt") if folder.is_dir() else ():
            rest = path.stem[len(video.stem):] if path.stem.startswith(video.stem) else None
            if rest is None or path.is_symlink() or "forced" in rest.lower() or not set(words(rest)) <= {"en", "eng", "english", "sdh"}:
                continue
            found.append(("sdh" not in rest.lower(), path.stat().st_size, path))  # SDH also describes the sounds.
    return max(found)[2] if found else None


def _saved(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def shelf(folders, lists=LISTS):
    """Every title with footage here, as {title: media list}, and a note for anything left out."""
    found, notes, closed = {}, [], []
    for root in folders:
        try:
            os.listdir(root)
        except OSError:
            closed.append(root)
            continue
        for path, parts in _videos(root):
            codes = CODE.findall(path.stem.upper())
            before = CODE.split(path.stem.upper())[0]
            title = titled(parts[0] if len(parts) > 1 else path.stem)[0] or titled(path.stem[:len(before)])[0]
            try:
                if not title or (not codes and path.stat().st_size < FILM):
                    continue
            except FileNotFoundError:
                continue
            entry = found.setdefault(slug(title), dict(title=title, episodes=[], films=[], files=0, left=Counter()))
            entry["files"] += 1
            try:
                reason = None if whole(path) else "haven't finished downloading"
            except OSError:
                reason = "can't be opened"
            if reason:
                entry["left"][reason] += 1
                continue
            if codes:
                name = titled(path.stem[path.stem.upper().index(codes[-1]) + len(codes[-1]):].lstrip(" ._-"))[0]
                entry["episodes"] += [(code, name or code, path) for code in dict.fromkeys(codes)]
            else:
                name, year = titled(path.stem)
                entry["films"].append((year or 9999, f"{name or title} ({year})" if year else name or title, path))
    titles = {}
    for key, entry in sorted(found.items()):
        old = _saved(lists / f"{key}.json").get("files", {})
        rows = entry["episodes"] + _numbered(entry["films"], {path: code for code, path in old.items() if code.startswith("S00")})
        made = dict(title=entry["title"], files={}, subtitles={}, names={})
        for code, name, path in sorted(rows, key=lambda row: row[0]):
            if sum(code == other for other, *_ in rows) > 1:
                note = f"{entry['title']} has two files for {code}, so it was left out. Keep one of them."
                notes += [] if note in notes else [note]
                continue
            made["files"][code], made["names"][code] = str(path.resolve()), name
            if words_file := _subtitles(path):
                made["subtitles"][code] = str(words_file.resolve())
        notes += [f"{entry['title']}: {n} of {entry['files']} files {reason}, so they were left out." for reason, n in entry["left"].items()]
        if made["files"]:
            titles[entry["title"]] = made
    if closed:
        notes.append("A footage folder can't be opened, so this goes by what was in it last time. Check that its disk is connected and that this app may read it.")
    for made in (_saved(path) for path in sorted(lists.glob("*.json")) if closed):
        if made.get("title") not in titles and any(root in Path(file).parents for root in closed for file in made.get("files", {}).values()):
            titles[made["title"]] = made
    return titles, notes


def _numbered(films, known):
    """Films have no code, so give them S00E01 onwards in year order. One that already has a number keeps it, because
    shot lists refer to it."""
    free = (code for code in (f"S00E{n:02}" for n in range(1, 100)) if code not in known.values())
    return [(known.get(str(path.resolve())) or next(free), name, path) for _, name, path in sorted(films, key=lambda film: film[:2])]


def update(settings=SETTINGS, lists=LISTS):
    """Look through the saved folders again and write each title's private media list for the spotter and Crafter."""
    folders = [Path(p) for p in _saved(settings).get("folders", [])]
    home = lists.parent / "b2"
    archive.prune(home)
    titles, notes = shelf(folders, lists)
    archive.merge(titles, archive.catalog(home))
    if not folders:
        notes.append("No footage folder is set. Add one with ./picker --footage FOLDER.")
    for title, made in titles.items():
        if _saved(where(title, lists)) != made:
            lists.mkdir(mode=0o700, parents=True, exist_ok=True)
            save(where(title, lists), made)
    return titles, notes


def add(folder, settings=SETTINGS):
    if not folder.is_dir():
        raise ValueError("That folder can't be found.")
    folders = _saved(settings).get("folders", [])
    if str(folder.resolve()) not in folders:
        settings.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        save(settings, dict(folders=[*folders, str(folder.resolve())]))


def where(title, lists=None):
    return (lists or LISTS) / f"{slug(title)}.json"


def known(work, titles):
    """The title a work belongs to, so "Harry Potter and the Goblet of Fire" counts as Harry Potter."""
    said = words(work)
    for title, made in titles.items():
        if any(words(re.sub(r" \(\d{4}\)$", "", name)) == said for code, name in made["names"].items() if code.startswith("S00")):
            return title
    return max((t for t in titles if words(t) == said[:len(words(t))]), key=len, default=None)


def contents(made):
    """A title's films and episodes in a few words. Paths stay out, so an agent can read this."""
    named = [f"{code} {name}" for code, name in made["names"].items() if name != code]
    runs = []
    for season, number in ((int(code[1:3]), int(code[4:])) for code, name in made["names"].items() if name == code):
        if runs and runs[-1][0] == season and runs[-1][2] == number-1:
            runs[-1][2] = number
        else:
            runs.append([season, number, number])
    return "; ".join(named + [f"S{s:02}E{a:02}" + (f" to S{s:02}E{b:02}" if b > a else "") for s, a, b in runs])
