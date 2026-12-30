"""Draft an animated story from a topic, with every line tied to the sentences it came from.

  .venv/bin/python -m studio.draft new "Emu War" --source https://…   collect sources and write a brief
  .venv/bin/python -m studio.draft add emu-war https://…              read one more page for it
  .venv/bin/python -m studio.draft build emu-war                      check script.json and stage the scenes
  .venv/bin/python -m studio.draft render emu-war                     make the private review cut

The script itself comes from a writer who reads brief.md and saves script.json beside it. Code checks
the numbers, names and quotations. It can't tell whether a sentence was understood, so a person still
reads each line against its sources before approving.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import unicodedata

from scout.storage import now, save
from . import agent, animate, shots, sources, story, toon
from .store import Conflict
from .vertical import _digest


ROOT = Path(__file__).resolve().parents[1] / "library" / "stories"
GUIDE = Path(__file__).with_name("story_guide.md")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
UNITS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10*n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
LOCK = threading.RLock()  # Several studio windows can be open. Only one may save or render at a time.
SCALES = dict(hundred=100, thousand=1000, million=10**6, billion=10**9)
NAMES = dict(youtube="The YouTube line", tiktok="The TikTok line")
# Capitalised mid-sentence without naming anyone.
PLAIN = {"i", "i'm", "i've", "i'd", "i'll", "ok", "tv", "mr", "mrs", "ms", "sir", "dr"}


# --- Checks against the sources -------------------------------------------------------------

def amounts(text):
    """Every quantity from two up, whether written as digits or words. One is too ordinary to check."""
    text = text.casefold().replace("’", "'")
    found = {float(n.replace(",", "")) for n in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text)}
    total = part = 0
    counting = False
    for word in [*re.findall(r"[a-z]+|[^\sa-z]", text), "."]:
        if word in UNITS or word in TENS:
            part += UNITS.get(word, TENS.get(word, 0))
            counting = True
        elif word in SCALES and counting:
            part = max(part, 1)*SCALES[word]
            if SCALES[word] >= 1000:
                total, part = total+part, 0
        elif counting and word in ("and", "-"):
            continue
        elif counting:
            found.add(float(total+part))
            total, part, counting = 0, 0, False
    for digits, scale in re.findall(r"(\d[\d,.]*)\s+(hundred|thousand|million|billion)\b", text):
        found.discard(float(digits.replace(",", "").rstrip(".")))
        found.add(float(digits.replace(",", "").rstrip("."))*SCALES[scale])
    return {n for n in found if n not in (0, 1)}


def _bare(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", text.casefold())


def names(line, known):
    """Words used as names. A sentence's first word counts only if the sources use it as a name."""
    out = []
    for sentence in re.split(r"(?<=[.!?:])\s+", line):
        for i, word in enumerate(re.findall(r"[^\W\d_][\w'’.-]*", sentence)):
            word = re.sub(r"['’]s?$|[.'’-]+$", "", word)
            if word[:1].isupper() and word.casefold() not in PLAIN and (i or word in known):
                out.append(word)
    return out


def _known(facts):
    """Names in the sources: capitalised mid-sentence and never written in lower case."""
    upper, lower = set(), set()
    for fact in facts.values():
        for i, word in enumerate(re.findall(r"[^\W\d_][\w-]*", fact["text"])):
            if word[:1].islower():
                lower.add(word.casefold())
            elif i:
                upper.add(word)
    return {w for w in upper if w.casefold() not in lower}


def doubts(scene, notes):
    """What a staged scene says or shows that its cited sentences don't. Pairs of where and what."""
    facts = sources.lookup(notes)
    cited = " ".join(facts[u]["text"] for u in scene["uses"] if u in facts)
    heard, known = set(_bare(" ".join([cited, notes["topic"], *(s["title"] for s in notes["sources"])]))), _known(facts)
    out = {}
    for cut, line in scene["lines"].items():
        where = NAMES[cut] if len(set(scene["lines"].values())) > 1 else "The line"
        found = [f"{n:,.10g}" for n in sorted(amounts(line) - amounts(cited))]
        found += [w for w in names(line, known) if not set(_bare(w)) <= heard]
        found += [f"“{q}”" for q in re.findall(r"[“\"]([^”\"]+)[”\"]", line) if " ".join(_bare(q)) not in " ".join(_bare(cited))]
        out[where] = found
    shown = [float(i["count"]) for i in scene["items"] if i["kind"] == "counter"]
    shown += amounts(" . ".join([scene.get("stamp", ""), *(i["text"] for i in scene["items"] if i["kind"] in ("label", "pin", "counter"))]))
    out["The picture"] = [f"{n:,.10g}" for n in dict.fromkeys(shown) if n not in amounts(cited)]
    return [(where, what) for where, found in out.items() for what in dict.fromkeys(found)]


def check(scene, notes):
    """Problems a writer must fix or explain before the story is staged."""
    facts, note = sources.lookup(notes), scene.get("note")
    out = [f"there is no source sentence {u}." for u in scene["uses"] if u not in facts]
    if not scene["uses"] and not note:
        out.append("cite source sentences in uses, or say in note why the line needs none.")
    if not note:
        out += [f"{where} has {what}, which isn't in the cited sentences. Cite the right one or explain it in note."
                for where, what in doubts(scene, notes)]
    return out


# --- Staging --------------------------------------------------------------------------------

def compose(script, notes):
    """Turn a script into the story file that studio/animate.py renders, or list everything wrong with it."""
    if not isinstance(script, dict) or not isinstance(script.get("scenes"), list) or not script["scenes"]:
        raise ValueError("A script needs a title, a tone and a list of scenes.")
    problems, scenes = [], []
    for n, scene in enumerate(script["scenes"], 1):
        lines = {c: scene[c] for c in animate.CUTS if scene.get(c)}
        if scene.get("line"):  # One line for the one cut both platforms share.
            if lines:
                problems.append(f"Scene {n}: give it one line, without a separate {' or '.join(lines)} line.")
            lines = dict.fromkeys(animate.CUTS, scene["line"])
        row = dict(id=scene.get("id", f"scene-{n}"), lines=lines,
                   basis=scene.get("basis", ""), uses=scene.get("uses", []), stage={}, items=[])
        row.update({k: scene[k] for k in ("stamp", "note") if scene.get(k)})
        try:
            row["stage"], row["items"] = shots.stage(scene)
        except KeyError as exc:
            problems.append(f"Scene {n}: {exc.args[0]} is missing.")
        except (ValueError, TypeError) as exc:
            problems.append(f"Scene {n}: {exc}")
        problems += [f"Scene {n}: {p}" for p in check(row, notes)]
        scenes.append(row)
    if len({row["id"] for row in scenes}) < len(scenes):
        problems.append("Give every scene its own id.")
    if problems:
        raise ValueError("\n".join(problems))
    spec = dict(title=script.get("title", notes["topic"]), tone=script.get("tone", "playful"),
                sources=[dict(title=s["title"], url=s["url"]) for s in notes["sources"]], scenes=scenes)
    spec.update({k: script[k] for k in ("charts", "music") if k in script})
    animate.validate(spec)
    return spec


def _look(spec, folder):
    """Speak each cut, check its length and look for crowded pictures."""
    seconds, crowded, wrong = {}, [], []
    for cut, platforms in animate.films(spec).items():
        (low, high), name = animate.CUTS[cut], "shared" if len(platforms) > 1 else cut
        rows = animate.measure(spec, cut, folder)
        seconds.update(dict.fromkeys(platforms, round(sum(r["frames"] for r in rows)/animate.FPS, 1)))
        if not low <= seconds[cut]*1000 <= high:
            each = ", ".join(f"{r['scene']['id']} {r['frames']/animate.FPS:.1f}" for r in rows)
            wrong.append(f"The {name} cut runs {seconds[cut]} s. Keep it between {low//1000} and {high//1000}. Scenes: {each}.")
        for row in rows:
            number = spec["scenes"].index(next(s for s in spec["scenes"] if s["id"] == row["scene"]["id"]))+1
            for problem in shots.crowding(animate.Scene(row["scene"], row["captions"], row["frames"])):
                crowded.append(f"Scene {number}{'' if len(platforms) > 1 else f', {cut}'}: {problem}")
    if wrong:
        raise agent.Unusable("\n".join(wrong))
    return seconds, crowded


# --- One story's private folder -------------------------------------------------------------

def _folder(slug, root=None):
    if not isinstance(slug, str) or len(slug) > 80 or not SLUG.fullmatch(slug):
        raise ValueError("Unknown story.")
    return (root or ROOT) / slug


def _read(path, missing):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(missing) from None
    except ValueError as exc:
        raise ValueError(f"{path.name} isn't valid JSON. {exc}.") from None


def _optional(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def brief(notes):
    """Everything a writer needs in one file."""
    text = GUIDE.read_text(encoding="utf-8")
    for name, values in dict(people=sorted(toon.COSTUMES), nations=sorted(toon.FLAGS), slots=shots.SLOTS, sizes=shots.SIZES,
                             things=["emu", "pig", *toon.PROPS], moods=toon.MOODS, poses=toon.POSES, sets=shots.SETS,
                             hats=sorted(c[2] for c in toon.COSTUMES.values()), tones=story.TONES).items():
        text = text.replace("{%s}" % name, ", ".join(values))
    out = [text.replace("{topic}", notes["topic"]), ""]
    for source in notes["sources"]:
        out += [f"### {source['title']}", source["url"], ""]
        out += [f"{source['first']+i}. {s}" for i, s in enumerate(source["sentences"])] + [""]
    return "\n".join(out)


def new(topic, links=(), root=None):
    notes = sources.gather(topic, links)
    ascii_topic = unicodedata.normalize("NFKD", topic).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_topic).strip("-")[:60].strip("-") or _digest(topic)[:12]
    folder = _folder(slug, root)
    if (folder / "sources.json").exists():
        raise ValueError(f"“{slug}” already exists. Open it, or word the topic differently.")
    save(folder / "sources.json", notes)
    (folder / "brief.md").write_text(brief(notes), encoding="utf-8")
    return slug


def add(slug, link, root=None):
    """Read one more page for a story. Its sentences go last, so the numbers already cited stay right."""
    folder = _folder(slug, root)
    with LOCK:
        notes = _read(folder / "sources.json", "Unknown story.")
        if len(notes["sources"]) >= sources.MAX_SOURCES or link in [s["url"] for s in notes["sources"]]:
            raise ValueError(f"That page is already a source, or the story has {sources.MAX_SOURCES} sources.")
        page = sources.web_page(link)
        last = notes["sources"][-1]
        notes["sources"].append(dict(page, first=last["first"]+len(last["sentences"])))
        save(folder / "sources.json", notes)
        (folder / "brief.md").write_text(brief(notes), encoding="utf-8")


def _keep(folder, spec):
    """Save a version. Earlier ones stay in history, and an approval only fits the version it was given to."""
    seconds, crowded = _look(spec, _cache(folder))
    version = _digest(spec)
    save(folder / "history" / f"{version}.json", spec)
    save(folder / "check.json", dict(version=version, seconds=seconds, crowded=crowded))
    save(folder / "story.json", spec)
    return seconds, crowded


def _cache(folder):
    (folder / "cache").mkdir(parents=True, exist_ok=True)
    return folder / "cache"


def build(slug, root=None):
    folder = _folder(slug, root)
    notes = _read(folder / "sources.json", f"No story called “{slug}”. Start one with: studio.draft new")
    script = _read(folder / "script.json", "No script yet. Read brief.md and save script.json beside it.")
    return _keep(folder, compose(script, notes))


def current(slug, version=None, root=None):
    """The saved story, refusing to act on one that has changed since it was read."""
    folder = _folder(slug, root)
    spec = _read(folder / "story.json", "This story has no script yet.")
    if version is not None and version != _digest(spec):
        raise Conflict("This story changed in another window. Reload it.")
    return folder, spec


def render(slug, version=None, root=None):
    with LOCK:
        folder, spec = current(slug, version, root)
        animate.validate(spec)
        (folder / "cuts.json").unlink(missing_ok=True)  # Until every file matches, none is offered.
        animate.produce(spec, folder)
        save(folder / "cuts.json", dict(version=_digest(spec), rendered_at=now()))


def approve(slug, version, by, root=None):
    """The creator's approval of this exact script and its scenes. The finished cut needs its own."""
    with LOCK:
        folder, spec = current(slug, version, root)
        animate.validate(spec)
        if (_optional(folder / "check.json") or {}).get("version") != version:
            raise Conflict("Build this version again before approving it.")
        save(folder / "approval.json", dict(version=version, approved_by=by, approved_at=now()))


def reword(slug, version, scene_id, cut, text, root=None):
    """Change one spoken line, or the line both cuts share. Pictures whose cue words are gone keep their timing."""
    if cut not in (*animate.CUTS, "both") or not isinstance(text, str) or len(text) > 600:
        raise ValueError("Choose a cut and keep the line under 600 characters.")
    with LOCK:
        folder, spec = current(slug, version, root)
        scene = next((s for s in spec["scenes"] if s["id"] == scene_id), None)
        if scene is None:
            raise ValueError("Unknown scene.")
        lines, text = scene["lines"], " ".join(text.split())
        cuts = list(animate.CUTS) if cut == "both" else [cut]
        old = lines.get(cuts[0], "")
        if cut == "both" and lines.get("tiktok") != old:
            raise ValueError("The two cuts have different lines here. Change them one at a time.")
        if text == old:
            return
        if text:
            lines.update(dict.fromkeys(cuts, text))
            items = []
            for item in scene["items"]:
                applies = [c for c in item.get("cuts", animate.CUTS) if c in lines]
                fixed, others = _recue(item, old, text), [c for c in applies if c not in cuts]
                if fixed == item or not set(applies) & set(cuts):
                    items.append(item)
                    continue
                items += [dict(item, cuts=others)] if others else []
                items.append(dict(fixed, cuts=[c for c in applies if c in cuts]) if others or "cuts" in item else fixed)
            scene["items"] = items
        else:  # An empty line drops the scene from that cut.
            for c in cuts:
                lines.pop(c, None)
            if not lines:
                spec["scenes"].remove(scene)
        animate.validate(spec)
        _keep(folder, spec)


def _recue(item, old, new):
    def move(cue):
        if not isinstance(cue, str) or animate._plain(cue) in animate._plain(new):
            return cue
        at = animate._plain(old).find(animate._plain(cue))
        return round(max(at, 0)/max(len(animate._plain(old)), 1), 3)
    out = {k: move(v) if k in ("at", "until", "go", "by", "talk") else v for k, v in item.items()}
    if "then" in out and "at" in out["then"]:
        out["then"] = dict(out["then"], at=move(out["then"]["at"]))
    return out


# --- What the studio shows ------------------------------------------------------------------

def _state(folder):
    spec, check_, approval, cuts = (_optional(folder / f"{n}.json") for n in ("story", "check", "approval", "cuts"))
    version = _digest(spec) if spec else None
    return spec, dict(slug=folder.name, version=version, shared=bool(spec) and len(animate.films(spec)) == 1, seconds=(check_ or {}).get("seconds"),
                      approved=bool(approval and approval["version"] == version and version),
                      rendered=bool(cuts and cuts["version"] == version and version))


def listing(root=None):
    out = []
    for path in sorted((root or ROOT).glob("*/sources.json"), key=lambda p: -p.stat().st_mtime):
        spec, state = _state(path.parent)
        notes = json.loads(path.read_text(encoding="utf-8"))
        out.append(dict(state, topic=notes["topic"], title=spec["title"] if spec else notes["topic"], sources=len(notes["sources"])))
    return out


def concerns(scene, notes):
    """What the creator should look at before approving this scene."""
    facts = sources.lookup(notes)
    cited = {facts[u]["source"] for u in scene.get("uses", []) if u in facts}
    out = [f"{where} has {what}, which isn't in the sources behind this scene." for where, what in doubts(scene, notes)]
    if not cited:
        out.append("No source is cited for this scene.")
    elif len(cited) == 1:
        out.append("This rests on one source.")
    if any(story.HEAVY.search(line) for line in scene["lines"].values()):
        out.append("This touches a heavy subject. Check that the joke is fair.")
    return out


def view(slug, root=None):
    folder = _folder(slug, root)
    notes = _read(folder / "sources.json", "Unknown story.")
    spec, state = _state(folder)
    out = dict(state, topic=notes["topic"], sources=[dict(title=s["title"], url=s["url"]) for s in notes["sources"]],
               limits={c: [a/1000, b/1000] for c, (a, b) in animate.CUTS.items()})
    if not spec:
        return dict(out, title=notes["topic"], scenes=[], crowded=[])
    if out["shared"]:
        out["limits"] = dict.fromkeys(animate.CUTS, out["limits"]["tiktok"])
    facts = sources.lookup(notes)
    out.update(title=spec["title"], tone=story.TONES[spec["tone"]]["name"], crowded=_optional(folder / "check.json")["crowded"])
    out["scenes"] = [dict(id=s["id"], lines=s["lines"], basis=s["basis"], note=s.get("note", ""), stamp=s.get("stamp", ""),
                          evidence=[facts[u] for u in s.get("uses", []) if u in facts], concerns=concerns(s, notes),
                          invented=list(dict.fromkeys(" ".join(i["text"].split()) for i in s["items"]
                                                      if i["kind"] in ("bubble", "bang", "paper"))))
                     for s in spec["scenes"]]
    return out


def media(slug, version, cut, root=None):
    """A finished review cut, only while it still matches the saved script."""
    folder, _ = current(slug, version, root)
    path = folder / f"{cut}.mp4"
    if cut not in animate.CUTS or not _state(folder)[1]["rendered"] or not path.is_file():
        raise ValueError("Make the review cuts first.")
    return path


def still(slug, version, scene_id, cut, share, root=None):
    """One frame of a scene as a small PNG, kept until the picture or the drawing code changes."""
    from . import roughcut
    from .vertical import _HEADER
    folder, spec = current(slug, version, root)
    cache = _cache(folder)
    scene = next((s for s in animate.scenes_for(spec, cut) if s["id"] == scene_id), None) if cut in animate.CUTS else None
    if scene is None or type(share) not in (int, float) or not 0 <= share <= 1:
        raise ValueError("Unknown scene.")
    path = cache / (_digest([animate._code(), scene["stage"], scene.get("stamp"), scene["items"], scene["line"], share]) + ".png")
    if not path.is_file():
        pcm = animate._voices([scene["line"]], spec["tone"], cache)[scene["line"]]
        samples = pcm.stat().st_size//2
        frames = -(-samples//animate.STEP)
        drawn = animate.Scene(scene, animate._auto(scene["line"], pcm, samples*1000//animate.heart.RATE), frames).draw(
            share*(frames-1)/animate.FPS)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            work = Path(temp)
            (work / "still.ass").write_text(_HEADER + "".join(
                f"Dialogue: {n},0:00:00.00,0:00:01.00,Mark,,0,0,0,,{text}\n" for n, text in enumerate(drawn)), encoding="utf-8")
            roughcut._run(["-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=0.1", "-vf", "ass=still.ass,crop=1080:1500:0:0,scale=360:-1",
                           "-frames:v", "1", "still.png"], "Couldn't draw this scene.", cwd=work, timeout=60)
            (work / "still.png").replace(path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("new", help="Collect sources for a topic.")
    start.add_argument("topic")
    start.add_argument("--source", action="append", default=[], help="Another page to read. Repeat for more.")
    more = commands.add_parser("add", help="Read another page for a story that has started.")
    more.add_argument("story")
    more.add_argument("source")
    for name, text in (("build", "Check script.json and stage it."), ("render", "Make the private review cut.")):
        commands.add_parser(name, help=text).add_argument("story")
    args = parser.parse_args(argv)
    if args.command == "new":
        slug = new(args.topic, args.source)
        notes = json.loads((ROOT / slug / "sources.json").read_text(encoding="utf-8"))
        for warning in notes.get("warnings", []):
            print(warning, file=sys.stderr)
        for s in notes["sources"]:
            print(f"{len(s['sentences'])} sentences · {s['title']} · {s['url']}")
        print(f"Next: read {ROOT / slug / 'brief.md'} and save script.json beside it.")
    elif args.command == "add":
        add(args.story, args.source)
        print(f"Added. The new sentences are at the end of {ROOT / args.story / 'brief.md'}")
    elif args.command == "build":
        seconds, crowded = build(args.story)
        print(" · ".join(f"{cut} {s} s" for cut, s in seconds.items()))
        print("\n".join(crowded) or "No crowded pictures found.")
    else:
        render(args.story)
        print(f"Saved the cut in {ROOT / args.story}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"Error: {exc}")
