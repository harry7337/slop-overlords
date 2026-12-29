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
from . import deliver, post, tiktok, youtube

HOURS = (0, 5, 10, 15)
PLATFORMS = ("youtube", "tiktok")
DONE = ("published", "queued", "sending", "held")  # Held means YouTube was full, so only TikTok got the story.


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
    if any(any(job["results"].get(p) not in DONE for p in PLATFORMS)
           for job in state["jobs"]):
        raise ValueError("A previous delivery needs review. Stop this batch.")
    return config, path, state, left


def verify(folder, home, runs, state):
    if folder.resolve().parent != (home / "runs").resolve() or folder.is_symlink():
        raise ValueError("Use the exact publisher run folder.")
    _, cuts = post.posts(folder)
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
    return story


def outcome(platform, record):
    """How a delivery ended. Buffer takes a minute or two to hand a post to TikTok, so wait up to three for its answer."""
    if platform == "youtube" and record["state"] == "failed" and (record.get("note") or "").startswith(youtube.FULL):
        return "held"
    for _ in range(12):
        if platform != "tiktok" or record["state"] != "sending":
            break
        time.sleep(15)
        try:
            record = dict(record, **tiktok.look(record, record["manifest"]))
        except (ValueError, KeyError, TypeError, AttributeError, OSError):  # The post is already with Buffer. The next look may work.
            pass
    return record["state"]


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
            record = deliver.send(*post.approved(folder, p), home=home)
            job["results"][p] = record["state"]
            deliver.save(path, state)
            job["results"][p] = outcome(p, record)
            deliver.save(path, state)
            if job["results"][p] not in DONE:
                raise ValueError(f"{p} returned {job['results'][p]}. Stop and check delivery.")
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
