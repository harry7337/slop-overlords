"""Guard one future Scout batch. Only publish --live can create approvals or uploads."""
import argparse
from datetime import date, datetime
import fcntl
import os
from pathlib import Path
import shutil
import time
from zoneinfo import ZoneInfo

from scout.storage import digest
from studio import qa
from . import cleanup, deliver, post, review, tiktok, youtube

HOURS = (0, 5, 10, 15)
PLATFORMS = ("youtube", "tiktok")
DONE = ("published", "queued", "sending", "held")  # Held means that platform took no more for now, so only the other got the story.
FULL = dict(youtube=youtube.FULL, tiktok=tiktok.FULL)
WAITS = (60, 30, 30, 30, 30)  # TikTok takes over a minute, and Buffer counts every look.


def clock():
    return datetime.now(ZoneInfo("Europe/London"))


def free_gib(home):
    return shutil.disk_usage(home).free / 2**30


def permission(home, now):
    base = post.standing(home)
    path = home / "schedule.json"
    if not base or not path.is_file():
        raise ValueError("Scheduled publishing is off.")
    data = deliver.read(path)
    if data["standing"] != base or not data["words"].strip():
        raise ValueError("Standing permission changed. Check the schedule.")
    if now.date() < date.fromisoformat(data["starts"]):
        raise ValueError("Scheduled publishing has not started yet.")
    if (type(data["per_batch"]) is not int or not 1 <= data["per_batch"] <= 5
            or type(data["daily_limit"]) is not int or not 1 <= data["daily_limit"] <= 20):
        raise ValueError("Check the scheduled limits.")
    accounts = post.accounts(home)
    if data["accounts"] != accounts or not all(accounts.get(p) for p in PLATFORMS):
        raise ValueError("The connected accounts changed or are incomplete.")
    return data


def window(now):
    hour = max(h for h in HOURS if h <= now.hour)
    return f"{now:%Y-%m-%d}-{hour:02}", now.hour - hour


def capacity(home, config):
    return min(config["daily_limit"] - len(post.used_today(p, home)) for p in PLATFORMS)


def grant(config, slot):
    return dict(slot=slot, **{k: config[k] for k in ("given_at", "words", "daily_limit")})


def active(home, approved):
    """The normal publisher must also hold interrupted jobs if the window or permission closed."""
    now = clock()
    slot, elapsed = window(now)
    return elapsed < 4 and approved == grant(permission(home, now), slot)


def start(home):
    now = clock()
    config = permission(home, now)
    slot, elapsed = window(now)
    if elapsed or now.minute >= 45:
        raise ValueError("Missed the start window. Do not backfill.")
    cleanup.automatic(home, refresh=True)
    if capacity(home, config) < 1 or free_gib(home) < 2:
        raise ValueError("Daily limit reached or less than 2 GiB free.")
    folder = home / "batches" / slot
    try:
        folder.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        raise ValueError("This slot was already claimed.") from None
    deliver.save(folder / "batch.json", dict(slot=slot, started_at=now.isoformat(), jobs=[]))
    return slot


def current(home, slot):
    now = clock()
    expected, elapsed = window(now)
    if slot != expected or elapsed >= 4:
        raise ValueError("This is not an active batch.")
    config = permission(home, now)
    path = home / "batches" / slot / "batch.json"
    state = deliver.read(path)
    left = min(config["per_batch"] - len(state["jobs"]), capacity(home, config))
    if state["slot"] != slot or left < 1:
        raise ValueError("Batch or daily limit reached.")
    if any(result not in DONE for job in state["jobs"]
           for result in (*(job["results"].get(p) for p in PLATFORMS), *(cut["state"] for cut in job.get("late", [])))):
        raise ValueError("A previous delivery needs review. Stop this batch.")
    if state["jobs"] and all(state["jobs"][-1]["results"].get(p) == "held" for p in PLATFORMS):
        raise ValueError("YouTube and TikTok are both full. Stop this batch. A later one sends the held cuts.")
    return config, path, state, left


def verify(folder, home, runs, state):
    if folder.resolve().parent != (home / "runs").resolve() or folder.is_symlink():
        raise ValueError("Use the exact publisher run folder.")
    written, cuts = post.posts(folder)
    if set(cuts) != set(PLATFORMS) or len({deliver.story(c["story"]) for c in cuts.values()}) != 1:
        raise ValueError("Supply both cuts of one story.")
    story = deliver.story(cuts["youtube"]["story"])
    if not story or any(j["story"] == story for j in state["jobs"]):
        raise ValueError("Missing or repeated story.")
    start_time = datetime.fromisoformat(state["started_at"]).timestamp()
    seen = {deliver.read(p)["render_sha256"] for p in (home / "deliveries").glob("*.json")}
    for p, record in post.draft(folder, PLATFORMS, dict(mode="now"), home):
        video = Path(record["private_ref"])
        sha = record["render_sha256"]
        if (post.approved(folder, p)[1] or deliver.path_for(record, home).exists() or sha in seen
                or video.stat().st_mtime < start_time or video.is_symlink() or digest(video) != sha):
            raise ValueError("Already used, older or changed cut. Hold the pair.")
        if p == "tiktok" and video.stat().st_size > tiktok.LIMIT:
            raise ValueError("The TikTok cut exceeds the Buffer file limit.")
        if post.reviewed(sha, runs)[0] != "pass":
            raise ValueError(f"{p} needs a full QA pass on the exact file.")
        if review.problem(folder, p, written[p]):
            raise ValueError(review.problem(folder, p, written[p]))
    return story


def full(platform, record):
    return (record.get("note") or "").startswith(FULL[platform])


def attempt(platform, folder, home):
    """Buffer can be full before there is anything to record, because even checking the account is a request."""
    try:
        return deliver.send(*post.approved(folder, platform), home=home)
    except tiktok.Full as exc:
        return dict(state="failed", note=str(exc))


def outcome(platform, record, home):
    """How a delivery ended. Buffer takes a minute or two to hand a post to TikTok, so wait up to three for its answer."""
    if record["state"] == "failed" and full(platform, record):
        return "held"
    for wait in WAITS:
        if platform != "tiktok" or record["state"] != "sending" or full(platform, record):
            break
        time.sleep(wait)
        try:
            # Persist Buffer's confirmation so cleanup and later batches see the same result.
            record, = deliver.refresh(home, target=record["manifest"])
        except (ValueError, KeyError, TypeError, AttributeError, OSError):  # The post is already with Buffer. The next look may work.
            pass
    return record["state"]


def late(platform, slot, config, state, home, runs):
    """This platform just took a new story, so offer it the oldest cut it was too full for. At most one goes out.
    The rest of today's new stories keep their places in the daily limit."""
    later = sum(h > int(slot[-2:]) for h in HOURS)
    spare = config["daily_limit"] - config["per_batch"]*(later+1) + len(state["jobs"])
    out = []
    for path in sorted((home / "batches").glob("*/batch.json")):
        batch = state if path.parent.name == slot else deliver.read(path)
        for job in batch["jobs"]:
            if job["results"].get(platform) != "held":
                continue
            about = dict(story=job["story"], platform=platform)
            where = deliver.path_for(dict(story=job["story"], destination=platform), home)
            record = deliver.read(where) if where.is_file() else dict(state="failed")
            sent = record["state"] == "failed"  # Nothing is there yet. Otherwise somebody has already sent or removed it.
            if sent:
                used, folder = post.used_today(platform, home), home / "runs" / job["publisher_run"]
                if job["story"] not in used and len(used) >= spare:
                    continue
                try:
                    post.approve(folder, [platform], dict(mode="now"), None, home, runs, permission=grant(config, slot))
                    why = " ".join(post.holds(folder, platform, home, runs))
                except (ValueError, KeyError, TypeError, OSError) as exc:
                    why = str(exc)
                if why:  # A missing or changed cut never blocks the ones behind it.
                    out.append(dict(about, state="held", note=why))
                    continue
                try:
                    record = attempt(platform, folder, home)
                except (ValueError, OSError) as exc:  # Refused before anything was uploaded.
                    return out + [dict(about, state="held", note=str(exc))]
            job["results"][platform] = outcome(platform, record, home)
            deliver.save(path, batch)
            if sent:
                record = deliver.read(where) if where.is_file() else record  # The link arrives while waiting.
                return out + [dict(about, state=job["results"][platform], link=record.get("permalink"), note=record.get("note"))]
    return out


def publish(slot, folder, home, runs, live=False):
    """Reserve before any external call. An uncertain delivery stays counted and needs review."""
    _, path, _, _ = current(home, slot)
    with (path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config, path, state, _ = current(home, slot)
        story = verify(folder, home, runs, state)
        if not live:
            return dict(story=story, preview=True)
        job = dict(story=story, publisher_run=folder.name, results={})
        state["jobs"].append(job)
        deliver.save(path, state)
        post.approve(folder, PLATFORMS, dict(mode="now"), None, home, runs, permission=grant(config, slot))
        if any(post.holds(folder, p, home, runs) for p in PLATFORMS):
            raise ValueError("Approval, evidence or permission changed. Hold the pair.")
        for p in PLATFORMS:
            if post.holds(folder, p, home, runs):
                raise ValueError("Approval, evidence or permission changed. Stop delivery.")
            record = attempt(p, folder, home)
            job["results"][p] = record["state"]
            deliver.save(path, state)
            job["results"][p] = outcome(p, record, home)
            deliver.save(path, state)
            if job["results"][p] not in DONE:
                raise ValueError(f"{p} returned {job['results'][p]}. Stop and check delivery.")
        job["late"] = []
        for p in PLATFORMS:
            if job["results"][p] == "published":
                job["late"] += late(p, slot, config, state, home, runs)
                deliver.save(path, state)
            for cut in job["late"]:
                if cut["state"] not in DONE:
                    raise ValueError(f"{story} is out. The held {deliver.NAMES[cut['platform']]} cut of {cut['story']} returned {cut['state']}. Stop and check delivery.")
        cleanup.automatic(home)
        return job


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("start")
    commands.add_parser("check").add_argument("slot")
    send = commands.add_parser("publish")
    send.add_argument("slot")
    send.add_argument("run", type=Path)
    send.add_argument("--live", action="store_true")
    args = parser.parse_args()
    home = deliver.HOME
    try:
        if args.action == "start":
            print(start(home))
        elif args.action == "check":
            _, _, _, left = current(home, args.slot)
            if free_gib(home) < 2:
                raise ValueError("Less than 2 GiB free. Stop before rendering.")
            print(f"At most {left} more pairs. {free_gib(home):.2f} GiB free.")
        else:
            print(publish(args.slot, args.run, home, qa.RUNS, args.live))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
