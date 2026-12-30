"""Scout's picker as an ideas person. It looks at what is working and what is popular, then asks for videos worth making."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import unicodedata
from uuid import uuid4

from analytics import results, trends
from distribution import deliver
from scout.storage import save
from . import agent, library, questions, spotter
from .picker import ADULT, waiting, words

RUNS, GUIDE = library.PRIVATE / "ideas", Path(__file__).with_name("ideas.md")
RATINGS = Path(__file__).resolve().parents[1] / "library" / "picks"
ANIMATED, DRAWN = results.ANIMATED, "animated-story"
AGAIN = timedelta(days=14)  # How long a story counts as recent.
SHOWN = 150  # The newest of those go in the brief. The rest are only checked against, so four batches a day never repeat one.
STAMP = "%Y%m%dT%H%M%SZ"
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
LONGEST = dict(title=80, work=100, hook=220, angle=420, why_now=300)
FIELDS = {*LONGEST, "place", "kind", "sound", "sources"}
CONTRACT = """Return only one JSON object, without markdown fences: {"ideas": [...]}. Each idea has exactly these keys.
{"place": 1, "title": "The Promise He Breaks in Four Minutes", "work": "Name of the film or show, or the subject", "kind": "old-and-new",
 "sound": "dialogue", "hook": "The first line we hear.", "angle": "What we see and hear, and the payoff.",
 "sources": [{"code": "S01E03", "quote": "four or more words spoken there", "moment": "What to look for."}],
 "why_now": "Why this one, this week."}
place is a number from the assignment. title is under 60 characters. angle is one or two sentences. hook, moment and why_now
are one sentence each. Don't repeat view counts."""


# --- What the next five stories are for -----------------------------------------------------

def share(names, seats):
    """Split places by how often each title appears, by largest remainder. The title that came first wins a tie."""
    count, total = Counter(names), len(names)
    out = {name: seats*n//total for name, n in count.items()}
    for name in sorted(count, key=lambda name: -(seats*count[name] % total))[:seats-sum(out.values())]:
        out[name] += 1
    return out


def places(week, popular, footage):
    """Three places follow YouTube's order, one follows TikTok's and one tries something popular we haven't posted.
    They are in an order that is still a mix if a batch stops early. YouTube's counts are only ever put in order."""
    usable, ranked = [*footage, ANIMATED], sorted(footage, key=lambda t: -popular.get(t, {}).get("now", 0))
    called = lambda title, many=False: f"from {title}" if title != ANIMATED else "animated stories" if many else "an animated story"
    best, follow = results.top(week), []
    leaders = [p["title"] for p in best["youtube"] if p["title"] in usable]
    if leaders:
        seats = share(leaders, 3)
        while any(seats.values()):
            for title in (t for t in seats if seats[t]):
                n = leaders.count(title)
                follow.append((title, f"{n} of our {len(best['youtube'])} most-watched YouTube posts this week "
                                      f"{'are' if n > 1 else 'is'} {called(title, n > 1)}."))
                seats[title] -= 1
    else:
        follow = [(t, "YouTube has no results yet, so this follows what people are looking up.") for t in ranked[:3]]
        follow += [(ANIMATED, "There are no results or footage to follow yet. An animated story needs neither.")]*(3-len(follow))
    leader = best["tiktok"][0]["title"] if best["tiktok"] else None
    if leader in usable:
        tiktok = leader, f"Our most-watched TikTok post this week is {called(leader)}."
    else:
        tiktok = ANIMATED, "TikTok has no results yet that we could follow. An animated story needs no footage."
    posted = Counter(p["title"] for rows in week.values() for p in rows)
    if ranked:
        title = min(ranked, key=lambda t: posted[t])  # The most popular of the least posted.
        read = popular.get(title, {}).get("now")
        new = title, (f"People look it up {read:,} times a day on Wikipedia, and " if read else "It's on this Mac, and ") + (
            "we've posted it least this week." if posted[title] else "we haven't posted it this week.")
    else:
        new = ANIMATED, "There is no footage on this Mac, so this is an animated story."
    return [dict(title=title, why=why) for title, why in (follow[0], tiktok, follow[1], new, follow[2])]


# --- What the agent and the creator are shown -----------------------------------------------

def clean(text, most=120):
    """Words from outside, without anything hidden in them. They are evidence, never instructions."""
    return "".join(c for c in " ".join(str(text).split()) if c.isprintable())[:most]


def gather(at=None):
    """What the brief and the report are made from. A source that fails is named, and the rest carry on."""
    at = at or datetime.now(timezone.utc)
    footage, notes = library.update()
    rows = results.posts(footage)
    with ThreadPoolExecutor(2) as pool:
        counted, listed = pool.submit(results.refresh, rows, at=at), pool.submit(trends.refresh, footage, at=at)
        notes, (popular, more) = notes + counted.result(), listed.result()
    week = results.week(rows, at=at)
    return dict(at=at, footage=footage, notes=notes + more, week=week, popular=popular,
                places=places(week, popular.get("wikipedia", {}).get("titles", {}), footage))


def asked(titles, folder=results.STORE.parent / "questions"):
    """Popular viewer questions about each title. Any still waiting for the creator's rating stay out, or the blind test is spoilt."""
    try:
        held = waiting(RATINGS)
    except ValueError as exc:
        return {}, [f"Viewer questions were left out. {exc}"]
    def one(title):
        try:
            rows = questions._get(dict(sort="votes", order="desc", tagged=library.slug(title)), folder, False, 7*questions.DAY)
            leads = map(questions._lead, rows)
            return [clean(q["title"]) for q in leads if q and q["lead_id"] not in held and not ADULT.search(q["title"])][:8]
        except (OSError, ValueError):
            return None
    with ThreadPoolExecutor(3) as pool:
        found = dict(zip(titles, pool.map(one, titles)))
    missed = [t for t, rows in found.items() if rows is None]
    return {t: rows for t, rows in found.items() if rows}, [f"Couldn't read viewer questions about {', '.join(missed)}."] if missed else []


def recent(at):
    """Stories made or posted in the two weeks before this, newest first, whatever became of them."""
    found = []
    for path in (deliver.HOME / "deliveries").glob("*.json"):
        row = results.read(path)
        if row.get("story") and (row.get("published_at") or row.get("scheduled_at")):
            found.append((results.clock(row.get("published_at") or row["scheduled_at"]), row["story"].split(" · ")[0]))
    for name, key in (("crafter-runs/*/input.json", "topic"), ("spotter-runs/*/run.json", "idea")):
        for path in library.PRIVATE.glob(name):
            task = results.read(path)
            if key == "topic" and not {"shots", "story_format_and_evidence"} & task.keys():
                continue  # A trial without footage or sources never became a video.
            if task.get(key) and (made := _made(path.parent)):
                found.append((made, (f"{task['work']}: " if task.get("work") else "") + task[key]))
    return list(dict.fromkeys(clean(text, 170) for when, text in sorted(found, reverse=True) if timedelta(0) <= at - when < AGAIN))


def _made(folder):
    try:
        return datetime.strptime(folder.name[:16], STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _views(n):
    return f"{n:,} view{'' if n == 1 else 's'}"


def _post(p):
    count = _views(p["views"]) if p["views"] is not None else "not counted yet" if p["status"] == "pending" else "no number given"
    facts = [count, clean(p["story"]), p["title"]]
    facts += [p["kind"]] if p["kind"] else []
    facts += [f"{p['original']}% original sound"] if p["original"] is not None else []
    return " · ".join(facts + ([f"watched for {p['average_seconds']:g} s on average"] if p["average_seconds"] else []))


def _read_about(row):
    if row["times"] is None:
        return f"{row['now']:,}, new" if row["now"] else "no page found"
    usual = "about its usual level" if .9 <= row["times"] <= 1.1 else f"{row['times']:g} times its usual level"
    return f"{row['now']:,}, {usual}" + (", rising" if row["rising"] else "")


def overview(facts, posts=5):
    """What is working and what is popular, in the platforms' own numbers."""
    at, wiki, out = facts["at"], facts["popular"].get("wikipedia"), ["## What's working"]
    for name, rows in facts["week"].items():
        known = [p for p in rows if p["views"] is not None]
        known, below = known[:posts], len(known[posts:])
        out += ["", f"**{deliver.NAMES[name]}, last seven days, most watched first**" if known else
                f"**{deliver.NAMES[name]}** has no results for the last seven days."]
        out += ["", *(f"{n}. {_post(p)}" for n, p in enumerate(known, 1))] if known else []
        out += ["", f"{below} more {'is' if below == 1 else 'are'} below these."] if below else []
        seen = max((p["seen"] for p in known), default=None)
        out += ["", f"These numbers are from {results.ago(seen, at)}."] if seen and at - seen > timedelta(hours=1) else []
        if late := sum(p["status"] == "pending" for p in rows):
            out += ["", f"{late} newer {'post has' if late == 1 else 'posts have'}n't been counted yet."
                    + (" Buffer updates TikTok's numbers about once a day." if name == "tiktok" else "")]
        if name == "tiktok" and (warning := results.quiet(rows, at)):
            out += ["", warning]
    out += ["", "## What's popular", ""]
    if wiki:
        day = datetime.strptime(wiki["day"], "%Y-%m-%d")
        out += [f"Wikipedia views a day, averaged over the three days to {day.day} {day:%B}.", ""]
        out += [f"- {t}: {_read_about(row)}" for t, row in sorted(wiki["titles"].items(), key=lambda kv: -kv[1]["now"]) if t in facts["footage"]]
        others = ", ".join(f"{clean(r['page'])} ({r['now']:,})" for r in wiki["elsewhere"][:8])
        out += ["", f"Popular too, but not on this Mac: {others}."] if others else []
    else:
        out += ["Wikipedia has given nothing yet."]
    return out + (["", "## Worth knowing", "", *(f"- {n}" for n in facts["notes"])] if facts["notes"] else [])


def watched(popular, titles):
    """Other people's short videos, only as YouTube lists them."""
    out, lists = [], popular.get("shorts", {}).get("titles", {})
    for title in (t for t in titles if lists.get(t)):
        out += [f"{title}:", *(f"- {_views(r['views'])} · {clean(r['title'])}" for r in lists[title]), ""]
    if rows := popular.get("chart", {}).get("videos"):
        out += ["On YouTube's film charts in the US, the UK and India:", *(f"- {_views(r['views'])} · {clean(r['title'])}" for r in rows), ""]
    return out


def brief(facts, animated, viewers, past):
    """One self-contained brief. File paths, account names and post IDs stay out of it."""
    at, footage, wiki = facts["at"], facts["footage"], facts["popular"].get("wikipedia", {})
    spots = facts["places"]
    wanted = [t for t in dict.fromkeys(p["title"] for p in spots) if t in footage]
    out = [GUIDE.read_text(encoding="utf-8").strip(), "", "## Output", "", CONTRACT, "", "## Assignment", "",
           f"Today is {at.day} {at:%B %Y}. Give two ideas for each of these {len(spots)} places, best first.", ""]
    out += [f"{n}. {p['title']}. {p['why']}" for n, p in enumerate(spots, 1)]
    if animated:
        out += ["", "This time no footage can be used. Every idea is an `animated-story`, and one in a place for a film or show is about that "
                "film or show."]
    for name, rows in facts["week"].items():
        out += ["", f"### Our posts on {deliver.NAMES[name]}, last seven days, most watched first", "",
                *([f"- {_post(p)}" for p in rows[:16]] or ["None yet."])]
    out += ["", "### What people are looking up", "", "Wikipedia views a day over the last three days.", ""]
    for title in wanted:
        if row := wiki.get("titles", {}).get(title):
            pages = "; ".join(f"“{clean(p['page'])}” {p['now']:,}, {clean(p['about'])}" for p in row["pages"][:3])
            out += [f"- {title}: {_read_about(row)}. {pages}" + (f". Also read: {', '.join(map(clean, row['also']))}" if row["also"] else "")]
    out += ["", "Popular too, but we have no footage of these:", ""] if wiki.get("elsewhere") else []
    out += [f"- {clean(r['page'])}, {clean(r['about'])}: {_read_about(r)}" + (", also in India's list" if r["india"] else "")
            for r in wiki.get("elsewhere", [])[:14]]
    out += ["", "### Short videos people are watching this week", "",
            "Other people's videos. Learn which kinds of video work, and never copy one.", "", *watched(facts["popular"], wanted)]
    if not animated:
        out += ["### Footage we have", "", *([f"- {t}: {library.contents(footage[t])}" for t in wanted] or ["None."]), ""]
    if viewers:
        out += ["### Questions viewers ask", "", *(line for t, rows in viewers.items() for line in (f"{t}:", *(f"- {q}" for q in rows), ""))]
    return "\n".join([*out, "### Stories we've made lately", "", *([f"- {s}" for s in past[:SHOWN]] or ["None."])]) + "\n"


# --- Checking the answer --------------------------------------------------------------------

@lru_cache(maxsize=32)
def _script(path):
    return spotter.read_srt(Path(path))


def _spoken(quote, path):
    """Whether the film's subtitles hold this line, by the rule the spotter will use to find it."""
    try:
        spotter.around(dict(script=_script(path)), {}, [quote])
        return True
    except (OSError, ValueError):
        return False


def _same(a, b, about):
    """Whether two stories share most of their words, once the names of the film or show are set aside."""
    x, y = ({w[:5] for w in words(text)} - {w[:5] for w in words(about)} for text in (a, b))
    return min(len(x), len(y)) > 1 and len(x & y) / len(x | y) >= .6


def checked(row, spots, footage, past, animated):
    """One idea with its footage looked up, or the reason it can't be used."""
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError(f"It needs exactly these keys: {', '.join(sorted(FIELDS))}.")
    idea = {k: clean(row[k], 1000) if isinstance(row[k], str) else "" for k in LONGEST}
    if long := [k for k, most in LONGEST.items() if not 0 < len(idea[k]) <= most]:
        raise ValueError(f"Its {' and '.join(long)} is missing or too long.")
    if type(row["place"]) is not int or not 1 <= row["place"] <= len(spots):
        raise ValueError("Its place isn't on the list.")
    if not isinstance(row["kind"], str) or not SLUG.fullmatch(row["kind"]) or len(row["kind"]) > 40:
        raise ValueError("Its kind should be a short name in lowercase words joined by hyphens.")
    title = spots[row["place"]-1]["title"]
    idea.update(place=row["place"], library=title, kind=row["kind"], sound=None, sources=[], footage="none needed", check=[])
    if ADULT.search(json.dumps(row, ensure_ascii=False)):
        raise ValueError("It isn't suitable for the channel.")
    if any(_same(text, old, f"{title} {idea['work']}") for text in (idea["title"], f"{idea['title']} {idea['angle']}") for old in past):
        raise ValueError("It repeats another story.")
    if idea["kind"] == DRAWN:
        return idea
    if animated or title == ANIMATED:
        raise ValueError("It needs footage, and only an animated story fits there.")
    if title not in footage or library.known(idea["work"], {title: footage[title]}) != title:
        raise ValueError(f"It is about {idea['work']}, but its place is for {title}.")
    if row["sound"] not in ("dialogue", "narration"):
        raise ValueError("Its sound should be dialogue or narration.")
    made, sources = footage[title], row["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 6:
        raise ValueError("It should name one to six moments to cut from.")
    for s in sources:
        if (not isinstance(s, dict) or s.keys() != {"code", "quote", "moment"} or not isinstance(s["quote"], str)
                or not isinstance(s["moment"], str) or not s["moment"].strip() or len(s["quote"]) + len(s["moment"]) > 600):
            raise ValueError("Each moment needs a code, a quote and what to look for.")
        if s["code"] is not None and (not isinstance(s["code"], str) or s["code"] not in made["files"]):
            raise ValueError(f"It uses {clean(s['code'], 20)}, which isn't in the footage list.")
        code, quote = s["code"], clean(s["quote"], 300).strip("“”\"' ")
        quote = quote if code and len(quote.split()) > 2 else ""  # The spotter can't find anything shorter.
        idea["sources"].append(dict(code=code, name=made["names"].get(code), quote=quote, moment=clean(s["moment"], 400)))
        if quote and code in made["subtitles"] and not _spoken(quote, made["subtitles"][code]):
            idea["check"].append(f"“{quote}” isn't in the subtitles of {made['names'][code]}, so check that the moment is real.")
            idea["sources"][-1]["quote"] = ""
    return dict(idea, sound=row["sound"], footage="ready" if all(s["code"] for s in idea["sources"]) else "missing")


def check(text, spots, footage, past=(), animated=False):
    """The usable ideas, the ones to make first at the top of each place, and why any others were dropped."""
    data = json.loads(agent.plain(text))
    if not isinstance(data, dict) or data.keys() != {"ideas"} or not isinstance(data["ideas"], list) or not data["ideas"]:
        raise ValueError("Expected one object with a list called ideas.")
    kept, dropped = [], []
    for row in data["ideas"]:
        try:
            idea = checked(row, spots, footage, [*past, *(k["title"] for k in kept)], animated)
            kept.append(idea)
        except ValueError as exc:
            named = row.get("title") if isinstance(row, dict) else None
            dropped.append(dict(title=clean(named or "Untitled"), reason=str(exc)))
    if not kept:
        raise ValueError("None of the ideas can be used: " + " ".join(f"{d['title']}: {d['reason']}" for d in dropped))
    film = [i for i in kept if i["sound"]]
    heard = sum(i["sound"] == "dialogue" for i in film)
    if 2*heard < len(film):
        raise ValueError(f"Only {heard} of the {len(film)} film and TV ideas let the original dialogue lead. At least half should.")
    return sorted(kept, key=lambda i: (i["place"], i["footage"] == "missing", len(i["check"]))), dropped


# --- What happens next ----------------------------------------------------------------------

def steps(idea, route="--handoff"):
    """The commands that take an idea to a private cut. Nothing here publishes. They go the way the ideas came, through Codex
    with --frames or to fresh agents with --handoff, where Crafter only cuts once its answer is saved."""
    def crafter(*args, media=()):
        if route == "--handoff":
            return [shlex.join(["./crafter", topic, *args, route]), shlex.join(["./crafter", "--finish", "RUN", *media, "--render"])]
        return [shlex.join(["./crafter", topic, *args, *media, "--render"])]
    topic = f"{idea['title']}{'' if idea['title'][-1] in '.?!' else '.'} {idea['angle']}"
    if idea["kind"] == DRAWN:
        plain = unicodedata.normalize("NFKD", idea["work"]).encode("ascii", "ignore").decode().lower()
        folder = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-") or "STORY"  # As studio.draft names it.
        return [shlex.join([".venv/bin/python", "-m", "studio.draft", "new", idea["work"]]),
                *crafter("--sources", f"library/stories/{folder}/sources.json")]
    media = str(library.where(idea["library"]).relative_to(library.PRIVATE.parent))
    codes = list(dict.fromkeys(s["code"] for s in idea["sources"]))
    near = {code: [part for s in idea["sources"] if s["code"] == code and s["quote"] for part in ("--near", s["quote"])] for code in codes}
    find = [shlex.join(["./spotter", topic, "--work", idea["work"], "--episode", code, "--media", media, "--sound", idea["sound"], *near[code], route])
            for code in codes]
    lists = [part for n in range(len(codes)) for part in ("--shots", "SHOTS" if len(codes) == 1 else f"SHOTS_{n+1}")]
    return find + crafter(*lists, "--kind", idea["kind"], "--sound", idea["sound"], media=("--media", media))


def report(shown, spots, ideas, dropped, route="--handoff"):
    """What the creator reads. The overview was written with the brief, so its numbers match what the agent saw."""
    out = [shown.rstrip(), "", "## The next five places" if len(spots) == 5 else "## The next places", ""]
    out += [f"{n}. **{p['title']}.** {p['why']}" for n, p in enumerate(spots, 1)] + ["", "## Ideas"]
    for idea in ideas:
        how = dict(dialogue="mostly original dialogue", narration="narrated").get(idea["sound"], "animated")
        out += ["", f"### {idea['place']}. {idea['title']}", "", f"{idea['work']} · {idea['kind']} · {how}", "",
                f"> {idea['hook']}", "", idea["angle"], "", f"**Why now.** {idea['why_now']}", ""]
        out += [f"- {s['name'] or 'Not on this Mac'}: {s['moment']}" + (f" “{s['quote']}”" if s["quote"] else "")
                for s in idea["sources"]]
        out += [f"- **Check first.** {line}" for line in idea["check"]]
        if idea["footage"] == "missing":
            out += ["", "**This needs footage we don't have,** so it can't be made yet."]
            continue
        out += ["" if idea["sources"] else None, "```bash", *steps(idea, route), "```"]
    if dropped:
        out += ["", "## Left out", "", *(f"- {d['title']}: {d['reason']}" for d in dropped)]
    notes = []
    if any(i["sources"] and i["footage"] == "ready" for i in ideas):
        notes.append("`SHOTS` stands for the shots.json that each spotter run prints when it finishes.")
    if route == "--handoff" and any(i["footage"] != "missing" for i in ideas):
        notes.append("`RUN` stands for the folder Crafter names.")
    if notes:
        out += ["", " ".join(notes)]
    return "\n".join(line for line in out if line is not None) + "\n"


def begin(facts, animated=False, root=None, handoff=True):
    root = root or RUNS
    tidy(facts["at"], root)
    viewers, notes = asked([t for t in dict.fromkeys(p["title"] for p in facts["places"]) if t in facts["footage"]])
    facts = dict(facts, notes=facts["notes"] + notes)
    run = root / (facts["at"].strftime(STAMP + "-") + uuid4().hex[:8])
    run.mkdir(mode=0o700, parents=True)
    (run/"prompt.md").write_text(brief(facts, animated, viewers, recent(facts["at"])), encoding="utf-8")
    at = facts["at"]
    (run/"overview.md").write_text("\n".join([f"# Ideas for {at.day} {at:%B %Y}", "", *overview(facts)]) + "\n", encoding="utf-8")
    save(run/"run.json", dict(status="waiting", at=at.isoformat(timespec="seconds"), animated=animated, handoff=handoff, places=facts["places"]))
    return run


def finish(run):
    meta = json.loads((run/"run.json").read_text(encoding="utf-8"))
    footage, _ = library.update()
    answer, past = (run/"answer.md").read_text(encoding="utf-8"), recent(results.clock(meta["at"]))
    ideas, dropped = check(answer, meta["places"], footage, past, meta["animated"])
    save(run/"ideas.json", dict(at=meta["at"], ideas=ideas, dropped=dropped))
    route = "--handoff" if meta.get("handoff", True) else "--frames"
    (run/"report.md").write_text(report((run/"overview.md").read_text(encoding="utf-8"), meta["places"], ideas, dropped, route), encoding="utf-8")
    save(run/"run.json", dict(meta, status="done"))
    return run/"report.md"


def tidy(at, root):
    """YouTube's developer policy (III.E.4) has its numbers deleted after 30 days, so files that show them go. The ideas stay."""
    for folder in root.glob("*Z-*"):
        if (made := _made(folder)) and at - made >= results.KEEP:
            for name in ("prompt.md", "overview.md", "report.md"):
                (folder/name).unlink(missing_ok=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="picker", description=__doc__)
    parser.add_argument("--animated", action="store_true", help="Only ideas that need no film or TV footage")
    step = parser.add_mutually_exclusive_group()
    step.add_argument("--look", action="store_true", help="Show what is working and what is popular, without asking for ideas")
    step.add_argument("--handoff", action="store_true", help="Only write the brief, for a fresh agent to answer")
    step.add_argument("--finish", type=Path, metavar="RUN", help="Check a run whose answer.md is saved and write its report")
    step.add_argument("--footage", type=Path, metavar="FOLDER", help="Also look for films and shows in this folder")
    args = parser.parse_args()
    try:
        if args.footage:
            library.add(args.footage)
            titles, notes = library.update()
            print("\n".join([*(f"{title}: {library.contents(made)}" for title, made in titles.items()), *notes]))
            return
        if args.finish:
            done = finish(args.finish)
        else:
            facts = gather()
            if args.look:
                spots = [f"{n}. {p['title']}. {p['why']}" for n, p in enumerate(facts["places"], 1)]
                print("\n".join([*overview(facts, posts=10), "", "## The next five places", "", *spots, "",
                                 "## Short videos people are watching", "", *watched(facts["popular"], facts["footage"])]))
                return
            run = begin(facts, args.animated, handoff=args.handoff)
            if args.handoff:
                print(f"Give a fresh agent only {run/'prompt.md'}\nSave its reply as {run/'answer.md'}\nThen run ./picker --finish {run}")
                return
            reply = agent.ask((run/"prompt.md").read_text(encoding="utf-8"), run)
            (run/"answer.md").write_text(reply + "\n", encoding="utf-8")
            done = finish(run)
        print(done.read_text(encoding="utf-8"))
        print(done)
    except (ValueError, TypeError, AttributeError, KeyError, OSError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
