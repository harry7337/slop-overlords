"""What our own posts did, as YouTube and TikTok report it.

YouTube's developer policy (III.E.4.h) doesn't let a tool turn its counts into scores, ratios or any other new figure. So a count is kept and
shown exactly as reported, and the only thing done with it is to put our own posts in order. YouTube counts are deleted after 30 days.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlencode

from distribution import accounts, deliver, tiktok, wire
from studio import library

STORE = deliver.HOME.parent / "analytics" / "results.sqlite3"
ANIMATED = "Animated stories"
TIMEOUT, KEEP = 15, timedelta(days=30)
COLUMNS = "destination, platform_post_id, checkpoint, source, metric, value, unit, status, observed_at"
KEY = "destination, platform_post_id, checkpoint, source, metric"
BUFFER = dict(views="views", reactions="likes", comments="comments", shares="shares", averageTimeWatched="average_seconds")
QUERY = """query($input: PostsInput!, $after: String) { posts(first: 50, after: $after, input: $input) {
edges { node { id sentAt metricsUpdatedAt metrics { type value } } } pageInfo { hasNextPage endCursor } } }"""


class Denied(ValueError):
    """The service answered, but this account or key may not read the numbers."""


def clock(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def ago(then, at):
    minutes = max(0, round((at-then).total_seconds()/60))
    size, unit = (minutes, "minute") if minutes < 90 else (round(minutes/60), "hour") if minutes < 48*60 else (round(minutes/1440), "day")
    return f"{size} {unit}{'' if size == 1 else 's'} ago"


def read(path):
    try:
        data = deliver.read(path)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# --- What was posted ------------------------------------------------------------------------

def posts(titles, home=deliver.HOME):
    """Every public post, with the title it belongs to, how much of the cut was the show's own sound and who we hear first."""
    out = []
    for path in sorted((home / "deliveries").glob("*.json")):
        row = read(path)
        if row.get("state") != "published" or not row.get("platform_post_id") or not row.get("published_at"):
            continue
        video = Path(row["manifest"]["private_ref"])
        run, task = (read(video.parents[1] / name) for name in ("run.json", "input.json"))
        render = read(video.with_suffix(".json"))
        work, share, opens = task.get("work"), None, None
        if render.get("render_sha256") == row["render_sha256"] and render.get("duration_ms"):  # A later edit has other scenes.
            share = round(100*sum(s["end_ms"]-s["start_ms"] for s in render["scenes"] if s["original"]) / render["duration_ms"])
            opens = "the show" if render["scenes"][0]["original"] else "the narrator"
        out.append(dict(destination=row["destination"], platform_post_id=row["platform_post_id"], provider_post_id=row["provider_post_id"],
                        at=clock(row["published_at"]), story=row["story"].split(" · ")[0], topic=task.get("topic", ""), work=work,
                        title=(library.known(work, titles) or work) if work else ANIMATED,
                        kind=run.get("kind"), sound=run.get("sound"), original=share if work else None,
                        opens=opens if work else None))
    return out


# --- What each platform says ----------------------------------------------------------------

def _ask(method, url, key, body=None):
    headers = {"Authorization": f"Bearer {key}", **({"Content-Type": "application/json"} if body else {})}
    status, _, reply = wire.call(method, url, headers, body, timeout=TIMEOUT)
    data = wire.parsed(reply)
    if status in (401, 403):
        if "quota" in json.dumps(data).lower():
            raise ValueError("Today's allowance is used up.")
        raise Denied("It says this account may not read them.")
    if status != 200 or data.get("errors"):
        raise ValueError(f"It answered {status}.")
    return data


def _youtube(mine):
    """Our own videos, 50 at a time. One that YouTube no longer returns has been removed or hidden."""
    key, found, ids = accounts.google_token(), {}, [p["platform_post_id"] for p in mine]
    for i in range(0, len(ids), 50):
        query = urlencode(dict(part="statistics", id=",".join(ids[i:i+50]), maxResults=50))
        for item in _ask("GET", "https://www.googleapis.com/youtube/v3/videos?" + query, key)["items"]:
            found[item["id"]] = {name: (int(item["statistics"][field]), "ok") for name, field in
                                 (("views", "viewCount"), ("likes", "likeCount"), ("comments", "commentCount")) if field in item["statistics"]}
    return found


def _tiktok(mine):
    """Buffer refreshes TikTok's numbers about once a day and lists the newest post first."""
    account, key = deliver.read(deliver.HOME / "accounts.json")["tiktok"], accounts.fetch("tiktok")
    ours, found, after = {p["provider_post_id"]: p["platform_post_id"] for p in mine}, {}, None
    for _ in range(20):
        asked = dict(input=dict(organizationId=account["organization_id"], filter=dict(channelIds=[account["id"]])), after=after)
        page = _ask("POST", tiktok.API, key, json.dumps(dict(query=QUERY, variables=asked)).encode())["data"]["posts"]
        found.update({ours[e["node"]["id"]]: _reported(e["node"]) for e in page["edges"] if e["node"]["id"] in ours})
        if len(found) == len(ours) or not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    return found


def _reported(node):
    """Buffer fills in 0 for a number it hasn't been given, so no views means no result yet, never a bad one."""
    counts = {m["type"]: m["value"] for m in node["metrics"] or ()}
    if not node["metricsUpdatedAt"] or clock(node["metricsUpdatedAt"]) < clock(node["sentAt"]):
        return dict(views=(None, "pending"))
    if not counts.get("views"):
        return dict(views=(None, "unavailable"))
    return {name: (counts[kind], "ok") for kind, name in BUFFER.items() if counts.get(kind) is not None}


READERS = dict(youtube=_youtube, tiktok=_tiktok)


def _open(store):
    store.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(store, timeout=10)
    db.execute(f"CREATE TABLE IF NOT EXISTS observations({COLUMNS}, PRIMARY KEY({KEY}))")
    return db


def keep(db, rows):
    """One row per post, per day of its life and per metric. A failed or empty answer never replaces that day's real count."""
    db.executemany(f"INSERT INTO observations({COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT({KEY}) DO UPDATE SET value=excluded.value, "
                   "unit=excluded.unit, status=excluded.status, observed_at=excluded.observed_at WHERE excluded.status='ok' OR status!='ok'", rows)


def refresh(rows, store=STORE, at=None):
    """Ask both platforms at once and keep what they say. Returns a plain note for anything that didn't work."""
    at, notes = at or datetime.now(timezone.utc), []
    seen = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    due = {name: [p for p in rows if p["destination"] == name and at - p["at"] < KEEP] for name in READERS}
    with closing(_open(store)) as db, ThreadPoolExecutor(len(due)) as pool:
        asked = {name: pool.submit(READERS[name], mine) for name, mine in due.items() if mine}
        for name, answer in asked.items():
            found, missing = {}, "unavailable"
            try:
                found = answer.result()
            except (wire.Refused, Denied) as exc:
                missing = "permission_denied"
                notes.append(f"{deliver.NAMES[name]} didn't give today's numbers. {exc}")
            except (OSError, ValueError, KeyError, TypeError) as exc:
                missing = "request_failed"
                why = exc if isinstance(exc, (OSError, ValueError)) else "Its answer was not as expected."
                notes.append(f"{deliver.NAMES[name]} didn't give today's numbers. {why}")
            with db:
                if name == "youtube" and missing == "unavailable":  # Its policy asks for numbers to go when the video goes.
                    db.executemany("DELETE FROM observations WHERE destination='youtube' AND platform_post_id=?",
                                   [(p["platform_post_id"],) for p in due[name] if p["platform_post_id"] not in found])
                keep(db, [(name, p["platform_post_id"], (at-p["at"]).days, "api", metric, value,
                           "seconds" if metric.endswith("seconds") else "count", status, seen)
                          for p in due[name] for metric, (value, status) in found.get(p["platform_post_id"], dict(views=(None, missing))).items()])
        with db:
            db.execute("DELETE FROM observations WHERE destination='youtube' AND observed_at<?", ((at-KEEP).strftime("%Y-%m-%dT%H:%M:%SZ"),))
    return notes


# --- What it adds up to ---------------------------------------------------------------------

def week(rows, store=STORE, at=None, days=7):
    """The last seven days of posts on each platform, most watched first. A post without a real count comes last."""
    at, counts, last = at or datetime.now(timezone.utc), {}, {}
    with closing(_open(store)) as db:
        for place, ident, metric, value, status, seen in db.execute(
                "SELECT destination, platform_post_id, metric, value, status, observed_at FROM observations ORDER BY checkpoint"):
            if metric == "views":
                last[place, ident] = status
            if status == "ok":
                counts.setdefault((place, ident), {}).update({metric: value, "seen": clock(seen)})
    out = {}
    for name in READERS:
        mine = [p for p in rows if p["destination"] == name and at - p["at"] < timedelta(days=days)]
        blank = dict(views=None, average_seconds=None, seen=None)
        full = [{**p, **blank, **counts.get((name, p["platform_post_id"]), {}), "status": last.get((name, p["platform_post_id"]), "pending")} for p in mine]
        out[name] = sorted(full, key=lambda p: (p["views"] is None, -(p["views"] or 0), p["at"]))
    return out


def top(week, count=5):
    return {name: [p for p in rows if p["views"]][:count] for name, rows in week.items()}


def quiet(rows, at):
    """TikTok gives no reason when it stops showing posts, so say when it looks that way. Buffer needs time to ask, hence 12 hours."""
    old = sorted((p for p in rows if at - p["at"] > timedelta(hours=12) and p["status"] in ("ok", "unavailable")), key=lambda p: p["at"], reverse=True)
    silent = [p for p in old if not p["views"]]
    newest = next((i for i, p in enumerate(old) if p["views"]), len(old))
    if newest >= 3:
        return f"TikTok shows no views on any of the newest {newest} posts it has reported on. Check the account's status in the TikTok app."
    if len(silent) >= 3:
        kind = "film or TV" if all(p["work"] for p in silent) else "animated" if not any(p["work"] for p in silent) else ""
        same = f", and all {len(silent)} are {kind}" if kind else ""
        return f"TikTok shows no views for {len(silent)} of our {len(old)} posts it has reported on{same}."
    return ""
