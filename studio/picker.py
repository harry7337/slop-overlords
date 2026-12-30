"""Pick the day's story from viewer questions and creator ideas, then check its footage.

Run with python -m studio.picker. Ranking uses Apple's on-device model and costs nothing.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import urlencode
from uuid import uuid4

from scout.__main__ import report as write_report
from scout.engine import Scout, validate
from scout.storage import digest, now, save
from . import headlines, questions


SOURCE = Path(__file__).with_name("TopicModel.swift")
CACHE = Path(__file__).resolve().parent.parent / ".cache"
WORKERS = 3
SHORTLIST = 8
REPEAT_DAYS = 14
GROUNDED = 0.6
ADULT = re.compile(r"\b(porn\w*|hentai|xxx|nsfw|erotic\w*|nud(?:e|ity)|sex (?:scene|tape)s?|sexually explicit)\b", re.I)
# Tags that describe the kind of question instead of naming the film or show.
GENERAL_TAGS = {
    "analysis", "plot-explanation", "character", "dialogue", "ending", "title", "reference", "realism",
    "casting", "production", "props", "effects", "film-techniques", "music", "soundtrack", "trope",
    "horror", "comedy", "time-travel", "adaptation", "book", "comics", "animation", "anime", "credits",
    "marvel-cinematic-universe", "dc-extended-universe", "historical-accuracy", "symbolism", "science",
    "easter-eggs", "cinematography", "language", "terminology", "sequels", "continuity", "costume",
}


# --- Checks that do not depend on the model -------------------------------------------------

def words(text):
    text = re.sub(r"['’]s\b", "", text.casefold())
    return [w for w in re.findall(r"[^\W_]+", text) if len(w) > 3]


def grounded(text, source):
    """Share of the meaningful words in text that also appear in the source."""
    found = words(text)
    stems = {w[:5] for w in words(source)}
    return sum(w[:5] in stems for w in found) / len(found) if found else 0.0


def quoted(evidence, source):
    """True when the evidence follows the source's wording. Allows for a changed word or two."""
    def runs(text):
        found = re.findall(r"[^\W_]+", text.casefold())
        return [tuple(found[i:i + 3]) for i in range(len(found) - 2)]
    wanted, available = runs(evidence), set(runs(source))
    return len(wanted) >= 2 and sum(r in available for r in wanted) / len(wanted) >= 0.65


def viewer_quote(lead, evidence):
    """Quote the viewer's own sentence closest to the evidence, never the model's version of it."""
    wanted = {w[:5] for w in words(evidence)}
    sentences = []
    for part in re.split(r"(?:(?<=[.!?…])(?<!\b[DM]r\.)(?<!\bMrs\.)|(?<=[.!?…][\"”]))\s+", lead["text"] or lead["title"]):
        # Keep a line of dialogue together.
        if sentences and (sentences[-1].count('"') % 2 or sentences[-1].count("“") > sentences[-1].count("”")):
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    best = max(sentences, key=lambda x: len(wanted & {w[:5] for w in words(x)}))
    return best if len(best) <= 220 else best[:219].rstrip() + "…"


def _work(lead, named):
    """Trust the question's own tags over the model for the name of the film or show."""
    named = named.strip(" \"'“”:.,")
    tags = [t for t in lead["tags"] if t not in GENERAL_TAGS]
    said = {w for w in re.findall(r"[^\W_]+", named.casefold()) if not w.isdigit()}
    for tag in reversed(tags):  # Extra words mean the model copied the question instead of the name.
        if said - {"the", "of", "and", "a"} and said <= set(tag.split("-")):
            return named
    if tags:
        return tags[-1].replace("-", " ").title()
    return named if len(named) > 2 and named.casefold() in lead["title"].casefold() else ""


def pitch(lead, reply):
    """Turn a model reply into a pitch, or explain why the idea was left out."""
    source = " ".join([lead["title"], " ".join(lead["tags"]).replace("-", " "), lead["text"]])
    if ADULT.search(source):
        return None, "Adult content is excluded."
    if not isinstance(reply, dict):
        return None, "No usable reply from the on-device model."
    if reply.get("adult") is not False:
        return None, "Adult content is excluded."
    fields = {k: " ".join(str(reply.get(k) or "").split()) for k in ("evidence", "work", "shot", "hook")}
    if not quoted(fields["evidence"], source):
        return None, "The question doesn't describe a moment on screen."
    shot = fields["shot"]
    if "?" in shot or grounded(shot, source) < GROUNDED:
        shot = fields["evidence"]
    if "?" in shot or not 0 < len(shot) <= 140:
        return None, "The question doesn't describe a single clear shot."
    work = _work(lead, fields["work"])
    if not work:
        return None, "No film or show is named."
    hook = fields["hook"]
    if not hook.endswith("?") or len(hook.split()) > 22 or grounded(hook, source) < GROUNDED:
        hook = lead["title"]
    search = "https://www.youtube.com/results?" + urlencode({"search_query": f"{work} {shot}"[:120]})
    return dict(
        topic_id=lead["lead_id"], source="question", work=work, title=lead["title"], shot=shot, hook=hook,
        rationale=f"A viewer wrote: “{viewer_quote(lead, fields['evidence'])}”",
        inspiration_urls=[lead["url"]], timely=False,
        needs=[dict(label=shot, kind="scene",
                    searches=[dict(provider="commons", query=work, limit=3)],
                    links=[dict(type="reference", title=f"Look for this scene · {work}", url=search,
                                note="A search for viewing only. Scout never downloads from it.")])]), None


def creator_pitches(brief):
    """The creator's own ideas use the existing Scout brief, so exact footage searches survive."""
    validate(brief)
    for topic in brief["topics"]:
        shot = next(n["label"] for n in topic["needs"] if n.get("required", True))
        yield dict(topic_id=topic["id"], source="creator", work=topic["work"], title=topic["title"],
                   shot=shot, hook=topic["title"], rationale="From your own ideas list.",
                   inspiration_urls=[], timely=False, needs=topic["needs"])


def same_angle(a, b):
    if a["topic_id"] == b["topic_id"] or set(a.get("inspiration_urls", ())) & set(b.get("inspiration_urls", ())):
        return True
    if not set(words(a["work"])) & set(words(b["work"])):
        return False
    x, y = ({w[:5] for w in words(p["shot"])} for p in (a, b))
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


def mark_timely(pitches, news):
    for p in pitches:
        name = re.split(r"\s*[·(]", p["work"])[0].strip()
        match = len(name) > 3 and next(
            (n for n in news if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", n["title"])), None)
        if match:
            p.update(timely=True, rationale=p["rationale"] + " In the news this week.",
                     inspiration_urls=p["inspiration_urls"] + [match["url"]])


# --- Ranking --------------------------------------------------------------------------------

def compare(pitches, pairs, model):
    """Score each idea by the share of its comparisons it wins, asking in both orders."""
    pairs = pairs + [(b, a) for a, b in pairs]
    answers = model.compare(pairs) if pairs else []
    if len(answers) != len(pairs) or sum(a is None for a in answers) * 4 > len(pairs):
        raise ValueError("The on-device model didn't finish comparing the ideas. Try again.")
    points = {p["topic_id"]: 0.0 for p in pitches}
    # A choice that flips with the order counts as a tie. So does a missing answer.
    for (a, b), answer in zip(pairs, answers):
        points[a["topic_id"]] += {"first": 0.5, None: 0.25}.get(answer, 0)
        points[b["topic_id"]] += {"second": 0.5, None: 0.25}.get(answer, 0)
    return points


def qualify(pitches, model):
    """Give every idea the same few comparisons, then keep the strongest for the full round.

    The creator's own ideas always go through, so one with footage is never lost before Scout checks it.
    """
    if len(pitches) <= SHORTLIST:
        return pitches, []
    # Neighbours come from a stable shuffle, so new and old questions meet each other.
    ring = sorted(pitches, key=lambda p: hashlib.sha256(p["topic_id"].encode()).hexdigest())
    pairs = [(p, ring[(i + step) % len(ring)]) for i, p in enumerate(ring) for step in (1, 2)]
    points = compare(ring, pairs, model)
    ordered = sorted(pitches, key=lambda p: -points[p["topic_id"]])
    own = [p for p in ordered if p["source"] == "creator"][:SHORTLIST]
    others = [p for p in ordered if p["source"] != "creator"][:max(SHORTLIST - len(own), 4)]
    kept = [p for p in ordered if p in own or p in others]
    return kept, [p for p in ordered if p not in kept]


def rank(pitches, model):
    """Compare every remaining pair."""
    points = compare(pitches, [(a, b) for i, a in enumerate(pitches) for b in pitches[i + 1:]], model)
    ordered = sorted(pitches, key=lambda p: (-points[p["topic_id"]], not p["timely"]))
    return [dict(p, editorial_rank=i + 1, wins=points[p["topic_id"]], compared_with=len(pitches) - 1)
            for i, p in enumerate(ordered)]


def shortlist(leads, model, *, own=(), news=(), used=(), pitched=()):
    """Extract, check, deduplicate and rank one day's ideas. Return the ranking and what was left out."""
    kept, skipped = [], []

    def skip(p, reason):
        skipped.append(dict(topic_id=p.get("topic_id") or p["lead_id"], title=p["title"],
                            url=p.get("url") or next(iter(p.get("inspiration_urls", ())), None), reason=reason))

    candidates = list(own)
    for lead, reply in zip(leads, model.pitch(leads) if leads else []):
        p, reason = pitch(lead, reply)
        if p:
            candidates.append(p)
        else:
            skip(lead, reason)
    for p in candidates:
        if ADULT.search(" ".join([p["title"], p["shot"]])):
            skip(p, "Adult content is excluded.")
        elif any(same_angle(p, old) for old in used):
            skip(p, "Used recently.")
        # A creator idea waits on the list for its footage. Other ideas get one turn at the top.
        elif p["source"] != "creator" and any(same_angle(p, old) for old in pitched):
            skip(p, "Already led a recent day.")
        elif any(same_angle(p, other) for other in kept):
            skip(p, "The same angle as another idea today.")
        else:
            kept.append(p)
    mark_timely(kept, news)
    kept, rest = qualify(kept, model)
    for p in rest:
        skip(p, "Other ideas compared better today.")
    return rank(kept, model), skipped


# --- Models ---------------------------------------------------------------------------------

class OnDevice:
    """Apple's local model. Questions never leave this Mac."""
    mode = "on_device"

    def __init__(self, cache=CACHE):
        self.version = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.cache = cache
        self.binary = cache / ("topic-model-" + self.version[:16])
        self.calls = {"pitch": 0, "compare": 0}

    def _build(self):
        if self.binary.is_file():
            return
        self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = self.binary.with_name(self.binary.name + "." + uuid4().hex)
        try:
            subprocess.run(["swiftc", "-O", "-module-cache-path", str(self.cache / "Swift"),
                            str(SOURCE), "-o", str(target)], check=True, capture_output=True, timeout=180)
            target.replace(self.binary)
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Couldn't build the on-device model helper. It needs macOS 26 or later "
                             "with Xcode installed.") from None
        finally:
            target.unlink(missing_ok=True)

    def _batch(self, task, lines):
        try:
            result = subprocess.run([str(self.binary), task], input="".join(line + "\n" for line in lines),
                                    capture_output=True, text=True, timeout=60 + 10 * len(lines))
        except (OSError, subprocess.TimeoutExpired):
            return [None] * len(lines)
        if result.returncode == 2:
            raise ValueError("The on-device model is unavailable. Turn on Apple Intelligence in System Settings.")
        replies = []
        for line in result.stdout.splitlines():
            try:
                replies.append(json.loads(line))
            except ValueError:
                replies.append(None)
        return (replies + [None] * len(lines))[:len(lines)]

    def _ask(self, task, rows):
        lines = [json.dumps(row, ensure_ascii=False) if isinstance(row, dict) else row for row in rows]
        keys = [hashlib.sha256("\0".join([self.version, task, line]).encode()).hexdigest() for line in lines]
        self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.cache / "topic-model.sqlite3", timeout=10)
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS replies(key TEXT PRIMARY KEY, body TEXT)")
            known = {}
            for key in keys:
                row = db.execute("SELECT body FROM replies WHERE key=?", (key,)).fetchone()
                if row:
                    known[key] = json.loads(row[0])
            todo = list({k: line for k, line in zip(keys, lines) if k not in known}.items())
            if todo:
                self._build()
                self.calls[task] += len(todo)
                chunks = [todo[i::WORKERS] for i in range(WORKERS) if todo[i::WORKERS]]
                with ThreadPoolExecutor(WORKERS) as pool:
                    for chunk, replies in zip(chunks, pool.map(
                            lambda c: self._batch(task, [line for _, line in c]), chunks)):
                        known.update({key: reply for (key, _), reply in zip(chunk, replies)})
                with db:  # A refusal or timeout is not saved, so the next run can try again.
                    db.executemany("INSERT OR REPLACE INTO replies VALUES (?,?)",
                                   [(k, json.dumps(known[k])) for k, _ in todo if known.get(k) is not None])
        finally:
            db.close()
        return [known.get(key) for key in keys]

    def pitch(self, leads):
        return self._ask("pitch", [{k: lead[k] for k in ("title", "tags", "text")} for lead in leads])

    def compare(self, pairs):
        def line(p):
            return " ".join(f"{p['work']}: {p['shot']} {p['hook']}".split())
        answers = self._ask("compare", [f"First idea: {line(a)} | Second idea: {line(b)}" for a, b in pairs])
        return [a if a in ("first", "second", "neither") else None for a in answers]


class Recorded:
    """Saved replies for offline tests and the sample run."""
    mode = "fixture"

    def __init__(self, replies, preference):
        self.replies, self.preference = replies, preference
        self.calls = {"pitch": 0, "compare": 0}

    def pitch(self, leads):
        self.calls["pitch"] += len(leads)
        return [self.replies.get(lead["lead_id"]) for lead in leads]

    def compare(self, pairs):
        self.calls["compare"] += len(pairs)
        place = {ident: i for i, ident in enumerate(self.preference)}
        return ["first" if place.get(a["topic_id"], 999) < place.get(b["topic_id"], 999) else "second"
                for a, b in pairs]


# --- One daily run --------------------------------------------------------------------------

def history(output, studio, as_of):
    """Angles already used or already given a turn before this date."""
    used, pitched = [], []
    since = (as_of - timedelta(days=REPEAT_DAYS)).isoformat()
    for path in sorted((output / "runs").glob("*.json")):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
            if since <= run["as_of"] < as_of.isoformat():
                used += [p for p in run["pitches"] if p["topic_id"] == run["ready_topic_id"]]
                pitched += [p for p in run["pitches"] if p["topic_id"] == run["leading_topic_id"]]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    database = studio / "studio.sqlite3"
    if database.is_file():
        try:
            db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
            try:
                rows = db.execute("SELECT body FROM revisions WHERE revision=1").fetchall()
            finally:
                db.close()
            for (body,) in rows:
                episode = json.loads(body)
                if since <= episode["created_at"][:10] < as_of.isoformat():
                    used.append(dict(topic_id=episode["topic_id"], work=episode["work"],
                                     shot=episode["scenes"][0]["label"]))
        except (sqlite3.Error, ValueError, KeyError, IndexError, TypeError):
            raise ValueError("Could not read saved episodes, so repeats can't be ruled out.") from None
    return used, pitched


def waiting(output):
    """Questions in an unfinished rating round. Showing them here would reveal what the picker prefers."""
    try:
        record = json.loads((output / "evaluation.json").read_text(encoding="utf-8"))
        return set(record["items"]) if len(record["ratings"]) < len(record["items"]) else set()
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("Could not read the saved ratings.") from None


def reuse_media(source, output):
    """Copy verified films already on disk. Scout rechecks every checksum before counting them."""
    if source.resolve() == output.resolve():
        return
    for folder in ("receipts", "media", "cache"):
        for path in (source / folder).glob("*") if (source / folder).is_dir() else ():
            target = output / folder / path.name
            if path.is_file() and not path.is_symlink() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)


def run(output, as_of, leads, model, *, own=(), news=(), errors=(), studio=Path(".studio"),
        offline=False, download=False, max_bytes=40_000_000):
    """Rank the ideas, check their footage and save both. A failure leaves the last run in place."""
    used, pitched = history(output, studio, as_of)
    held = waiting(output)
    pitches, skipped = shortlist([x for x in leads if x["lead_id"] not in held], model, own=own, news=news,
                                 used=used, pitched=pitched)
    skipped += [dict(topic_id=x["lead_id"], title=x["title"], url=x["url"],
                     reason="Held back until you finish rating story ideas.") for x in leads if x["lead_id"] in held]
    if not pitches:
        reasons = Counter(item["reason"] for item in skipped)
        details = [f"{count} × {reason}" for reason, count in reasons.items()]
        if not reasons:
            details.append("No viewer questions or creator ideas were available.")
        raise ValueError("\n".join(["No picks. The last run is unchanged.", *details, *errors]))
    brief = {"topics": [dict(id=p["topic_id"], work=p["work"], title=p["title"], needs=p["needs"])
                        for p in pitches]}
    result = Scout(output, download=download, max_bytes=max_bytes, offline=offline).run(brief)
    ready = {t["id"] for t in result["topics"] if t["status"] == "ready"}
    write_report(output, result)
    record = dict(
        schema_version=1, run_id=uuid4().hex, as_of=as_of.isoformat(), mode=model.mode, created_at=now(),
        report_sha256=digest(output / "report.json"), leading_topic_id=pitches[0]["topic_id"],
        ready_topic_id=next((p["topic_id"] for p in pitches if p["topic_id"] in ready), None),
        pitches=[{k: v for k, v in p.items() if k != "needs"} for p in pitches],
        skipped=skipped, errors=list(errors),
        usage=dict(provider="on_device" if model.mode == "on_device" else "saved", billed_usd="0", **model.calls))
    save(output / "runs" / (record["as_of"] + "-" + record["run_id"] + ".json"), record)
    save(output / "picker.json", record)
    return record, result


def load(report_path, report):
    """Return the picker record made with this exact report. Ignore one left by another run."""
    try:
        record = json.loads(report_path.with_name("picker.json").read_text(encoding="utf-8"))
        topics = {t["id"] for t in report["topics"]}
        if (record["report_sha256"] != digest(report_path)
                or {p["topic_id"] for p in record["pitches"]} != topics):
            return None
        return {k: record[k] for k in ("run_id", "mode", "as_of", "pitches", "skipped",
                                       "leading_topic_id", "ready_topic_id")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def gather(as_of, folder, *, offline=False):
    """Read each public source separately, so one outage still leaves a useful run."""
    leads, news, errors = {}, [], []
    for source in (questions.recent, questions.catalogue):
        try:
            for lead in source(as_of, folder, offline=offline):
                leads.setdefault(lead["lead_id"], lead)
        except ValueError as exc:
            errors.append(str(exc))
    if not offline and as_of == datetime.now(timezone.utc).date():
        try:
            news = headlines.fetch(as_of, limit=100)
        except ValueError as exc:
            errors.append(str(exc))
    return list(leads.values()), news, errors


def main(argv=None):
    parser = argparse.ArgumentParser(prog="studio.picker", description=__doc__.splitlines()[0])
    parser.add_argument("--ideas", type=Path, help="Your own ideas, as a Scout brief")
    parser.add_argument("--output", type=Path, default=Path("library/picks"))
    parser.add_argument("--studio", type=Path, default=Path(".studio"), help="Saved episodes, to avoid repeats")
    parser.add_argument("--reuse", type=Path, default=Path("library"), help="Existing library with verified films")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--offline", action="store_true", help="Use saved questions and footage only")
    parser.add_argument("--download", action="store_true", help="Let Scout import qualifying silent films")
    parser.add_argument("--sample", type=Path, help="Replay a saved example without the model or network")
    args = parser.parse_args(argv)
    if args.offline and args.download:
        parser.error("--offline cannot be combined with --download")
    os.umask(0o077)
    try:
        if args.sample:
            sample = json.loads(args.sample.read_text(encoding="utf-8"))
            as_of, own = date.fromisoformat(sample["as_of"]), list(creator_pitches(sample["ideas"]))
            leads, news, errors = sample["questions"], sample["headlines"], []
            model, args.offline = Recorded(sample["replies"], sample["preference"]), True
        else:
            as_of, model = args.date, OnDevice()
            own = list(creator_pitches(json.loads(args.ideas.read_text(encoding="utf-8")))) if args.ideas else []
            leads, news, errors = gather(as_of, args.output / "cache" / "questions", offline=args.offline)
        reuse_media(args.reuse, args.output)
        record, _ = run(args.output, as_of, leads, model, own=own, news=news, errors=errors,
                        studio=args.studio, offline=args.offline, download=args.download)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print("Topic picker: %s" % (exc if isinstance(exc, ValueError) else "Check the input files and output folder."),
              file=sys.stderr)
        return 1
    for p in record["pitches"]:
        note = " · ".join(n for n, on in (("top pick", p["topic_id"] == record["leading_topic_id"]),
                                          ("footage ready", p["topic_id"] == record["ready_topic_id"])) if on)
        print(f"{p['editorial_rank']}. {p['work']} — {p['hook']}" + (f"  [{note}]" if note else ""))
    for message in record["errors"]:
        print(message, file=sys.stderr)
    print(f"{len(record['skipped'])} ideas left out. Open the results with:")
    print(f"  .venv/bin/python -m studio {args.output / 'report.json'} --open --port 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
