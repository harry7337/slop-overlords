"""Test whether the picker finds stories the creator wants to make, without showing its choices.

Run with python -m studio.evaluate. It replays past days and mixes the picker's top ideas with
others drawn at random from the same questions. Rate them all in the studio to see the result.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from math import comb
import os
from pathlib import Path
import random
import sys
import threading
from uuid import uuid4

from scout.storage import now, save
from . import picker, questions


RATINGS = ("make", "maybe", "skip")
PICKS = 3
HIT_DAYS = 0.8
CLEAR = 0.05


def _item(lead):
    """Show both groups the same way. The picker's own wording would give its choices away."""
    text = lead["text"] if len(lead["text"]) <= 320 else lead["text"][:319].rstrip() + "…"
    return dict(work=picker._work(lead, ""), title=lead["title"], text=text, url=lead["url"])


def build(pools, model, rng):
    """Choose picks and random ideas for each day, in date order. Never show a question twice."""
    days, items, used = [], {}, []
    for as_of, leads in pools:
        pool = [lead for lead in leads if lead["lead_id"] not in items
                and not picker.ADULT.search(lead["title"] + " " + lead["text"])]
        if len(pool) < PICKS * 2:
            raise ValueError(f"Only {len(pool)} new questions for {as_of}. Try fewer days.")
        ranked, _ = picker.shortlist(pool, model, used=used)
        picks = [p["topic_id"] for p in ranked[:PICKS]]
        used += ranked[:PICKS]
        others = rng.sample([x["lead_id"] for x in pool if x["lead_id"] not in picks], PICKS)
        items.update({x["lead_id"]: _item(x) for x in pool if x["lead_id"] in picks + others})
        days.append(dict(as_of=as_of.isoformat(), pool=len(pool), picks=picks, random=others))
    order = list(items)
    rng.shuffle(order)
    return dict(schema_version=1, evaluation_id=uuid4().hex, created_at=now(), mode=model.mode,
                days=days, items=items, order=order, ratings={})


def chance(picked, picks, other, others):
    """Probability of at least this many good picks if the picker chose no better than random."""
    good, total = picked + other, picks + others
    return sum(comb(good, k) * comb(total - good, picks - k)
               for k in range(picked, min(good, picks) + 1) if picks - k <= total - good) / comb(total, picks)


def results(record):
    ratings, days = record["ratings"], record["days"]
    picks = [ratings[i] for d in days for i in d["picks"]]
    others = [ratings[i] for d in days for i in d["random"]]
    hits = sum(any(ratings[i] == "make" for i in d["picks"]) for d in days)
    made, lucky = picks.count("make"), others.count("make")
    p = chance(made, len(picks), lucky, len(others)) if picks else 1.0
    steady, better = hits >= HIT_DAYS * len(days), p <= CLEAR
    verdict = ("consistent" if steady and better else "good_ideas_not_from_ranking" if steady
               else "better_but_not_daily" if better else "not_yet")
    return dict(verdict=verdict, days=len(days), days_with_a_story=hits, picks=len(picks), picks_made=made,
                random=len(others), random_made=lucky, chance=round(p, 3),
                chosen=[dict(record["items"][i], as_of=d["as_of"], rating=ratings[i])
                        for d in days for i in d["picks"]])


class Evaluation:
    """One rating round. Roles stay on the server until every idea has a rating."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    def _read(self):
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            raise ValueError("Could not read the saved ratings.") from None
        if (not isinstance(record, dict) or record.get("schema_version") != 1
                or set(record["order"]) != set(record["items"])):
            raise ValueError("Could not read the saved ratings.")
        return record

    def progress(self):
        try:
            record = self._read()
        except ValueError:
            return None  # A damaged round shouldn't block the editor. The rating page explains it.
        return record and dict(rated=len(record["ratings"]), total=len(record["order"]))

    def favourites(self):
        """Return both groups in the original blind order only after all ratings are final."""
        try:
            record = self._read()
            if not record or set(record["ratings"]) != set(record["items"]):
                return []
            return [dict(record["items"][i], item_id=i, evaluation_id=record["evaluation_id"])
                    for i in record["order"] if record["ratings"][i] == "make"]
        except (ValueError, KeyError, TypeError):
            return []

    def view(self):
        record = self._read()
        if record is None:
            raise ValueError("No ideas to rate yet. Run .venv/bin/python -m studio.evaluate first.")
        items = [dict(record["items"][i], item_id=i, rating=record["ratings"].get(i)) for i in record["order"]]
        done = len(record["ratings"]) == len(items)
        return dict(items=items, results=results(record) if done else None)

    def rate(self, item_id, rating):
        with self.lock:
            record = self._read()
            if (record is None or not isinstance(item_id, str) or item_id not in record["items"]
                    or rating not in RATINGS):
                raise ValueError("Unknown idea or rating.")
            if len(record["ratings"]) == len(record["items"]):
                raise ValueError("This round is finished. Its answers can't change after the results are shown.")
            record["ratings"][item_id] = rating
            save(self.path, record)
        return self.view()


def replay_pools(days, folder, today, offline=False):
    """Each past day sees only questions already asked by then, plus that day's older favourites."""
    first = today - timedelta(days=days)
    asked = questions.recent(today - timedelta(days=1), folder, days=days + 6, offline=offline)
    for i in range(days):
        day = first + timedelta(days=i)
        window = ((day - timedelta(days=6)).isoformat(), day.isoformat())
        leads = [x for x in asked if window[0] <= x["date"] <= window[1]]
        yield day, leads + questions.catalogue(day, folder, offline=offline)


def already_shown(output):
    """Questions the creator has already seen as daily picks can't be rated blind."""
    shown = set()
    for path in (output / "runs").glob("*.json"):
        shown.update(p["topic_id"] for p in json.loads(path.read_text(encoding="utf-8"))["pitches"])
    return shown


def main(argv=None):
    parser = argparse.ArgumentParser(prog="studio.evaluate", description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, choices=range(1, 15), default=10, metavar="1-14")
    parser.add_argument("--output", type=Path, default=Path("library/picks"))
    parser.add_argument("--offline", action="store_true", help="Use saved questions only")
    args = parser.parse_args(argv)
    os.umask(0o077)
    path = args.output / "evaluation.json"
    try:
        pools = list(replay_pools(args.days, args.output / "cache" / "questions",
                                  datetime.now(timezone.utc).date(), args.offline))
        shown = already_shown(args.output)
        pools = [(day, [x for x in leads if x["lead_id"] not in shown]) for day, leads in pools]
        record = build(pools, picker.OnDevice(), random.SystemRandom())
        old = Evaluation(path)._read()
        if old and old["ratings"]:  # Keep earlier answers for comparison.
            path.replace(path.with_name("evaluation-" + old["evaluation_id"] + ".json"))
        save(path, record)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("Evaluation: %s" % (exc if isinstance(exc, ValueError) else "Check the output folder."), file=sys.stderr)
        return 1
    print(f"{len(record['order'])} ideas from {args.days} days are ready to rate. Open the studio with:")
    print(f"  .venv/bin/python -m studio {args.output / 'report.json'} --open --port 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
