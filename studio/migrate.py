"""Plan or resume a private, verified B2 move. No model, scheduling or publishing calls."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

from scout.storage import digest, ffmpeg, now, save
from . import archive, library
from .archive import HOME, lock, read, source_lock
from .b2 import Bucket, PART, require

PLAN = HOME / "move.json"
STATUS = HOME / "move-status.json"


def key(row):
    return hashlib.sha256(json.dumps([row["title"], row["code"]]).encode()).hexdigest()


def durable(path, data):
    save(path, data)
    with path.open("rb") as stream:
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def register(row):
    target = HOME / "verified" / (key(row) + ".json")
    if target.exists():
        current = read(target)
        require(all(current[k] == row[k] for k in ("path", "title", "code", "sha256", "version", "bucket", "size")),
                "Archive entry already points to another source.")
    else:
        durable(target, row)
    return target


def legacy(bucket):
    """Match prior transfer receipts to their own local media list, including early pilot codes."""
    records = [read(file) for folder in (HOME, HOME / "copy-20261230") for file in folder.glob("*.verified.json")]
    require(records, "Expected the existing private archive.")
    lookup = {r["source"]["path"] for r in records}
    lists = [read(f) for f in library.LISTS.glob("*.json")]
    matches = [d for d in lists if set(d["files"].values()) & lookup]
    require(len(matches) == 1, "Cannot identify the existing archived series.")
    made, rows = matches[0], []
    for record in records:
        source, remote = record["source"], record["remote"]
        code = source["code"]
        require(made["files"].get(code, source["path"]) == source["path"] and record["ranges"] == 3, "Conflicting episode.")
        row = dict(source, title=made["title"], label=made["names"].get(code, code),
                   subtitle=made["subtitles"].get(code), version=remote["fileId"],
                   bucket=remote["bucketId"], verified=record["checked"])
        bucket.check(row, remote)
        rows.append(row)
    require(len({key(r) for r in rows}) == len(rows), "Duplicate legacy references.")
    for row in rows:
        bucket.verify(row)
    for row in rows:
        register(row)
    return len(rows)


def identity(path):
    s = path.lstat()
    require(path.is_absolute() and path.resolve(strict=True) == path and stat.S_ISREG(s.st_mode)
            and path.suffix.lower() in (".mkv", ".mp4"), "Not a regular library video.")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink]


def prepare():
    require(not PLAN.exists(), "Use the existing plan to resume.")
    roots = [Path(p).resolve(strict=True) for p in read(library.SETTINGS)["folders"]]
    titles, notes = library.shelf(roots)
    require(not notes, "Resolve incomplete or ambiguous library entries before planning.")
    rows, paths = [], set()
    for title, made in sorted(titles.items()):
        for code, name in sorted(made["files"].items()):
            path = Path(name)
            require(any(root in path.parents for root in roots) and path not in paths, "Unexpected or repeated source.")
            paths.add(path)
            info = identity(path)
            require(info[2] >= library.LEAST and time.time() - info[3]/1e9 > 60, "Unstable source.")
            rows.append(dict(title=title, code=code, label=made["names"][code], subtitle=made["subtitles"].get(code),
                             path=name, identity=info, size=info[2]))
    require(rows and paths == {p.resolve() for root in roots for p, _ in library._videos(root)}, "Incomplete inventory.")
    rows.sort(key=lambda r: r["size"])
    durable(PLAN, dict(created=now(), rows=rows))
    print(len(rows), "sources,", sum(r["size"] for r in rows), "bytes. Plan SHA-256", digest(PLAN))


def checked(row):
    path = Path(row["path"])
    require(identity(path) == row["identity"], "Local source changed.")
    return path


def hashes(row):
    h, one, parts = hashlib.sha256(), hashlib.sha1(), []
    with checked(row).open("rb") as source:
        for block in iter(lambda: source.read(PART), b""):
            h.update(block)
            one.update(block)
            parts.append(hashlib.sha1(block).hexdigest())
    require(1 <= len(parts) <= 1000, "Unsupported part count.")
    return dict(sha256=h.hexdigest(), sha1=one.hexdigest(), parts=parts)


def inspect_video(row):
    path = checked(row)
    demux = "matroska" if path.suffix.lower() == ".mkv" else "mov"
    proc = subprocess.run([ffmpeg(), "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
                           "-f", demux, "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
                           "-f", "null", "-"], capture_output=True, timeout=1200)
    require(not proc.returncode and not proc.stderr, "Container check failed.")
    checked(row)


def remove(row, receipt, bucket):
    """Delete only the exact planned directory entry after remote and local byte verification."""
    path = checked(row)
    require(read(receipt) == row and row.get("readback_sha256") == row["sha256"], "Missing full verification.")
    require(digest(path) == row["sha256"], "Original differs from verified copy.")
    bucket.verify(row)
    opened = subprocess.run(["/usr/sbin/lsof", "-Fc", "--", str(path)], capture_output=True, timeout=60)
    require(opened.returncode == 1 and not opened.stdout and not opened.stderr, "Source open or usage unknown.")
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        checked(row)
        info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        require([info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink]
                == row["identity"], "Original replaced.")
        os.unlink(path.name, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(fd)


def move(item, bucket, stage):
    marker = HOME / "moves" / (key(item) + ".json")
    receipt = HOME / "verified" / marker.name
    if receipt.exists():
        row = read(receipt)
        require(all(row[k] == v for k, v in item.items()) and row.get("readback_sha256") == row["sha256"],
                "Wrong prior receipt.")
        bucket.verify(row)
        if not os.path.lexists(item["path"]):
            return
    else:
        stage("checking")
        inspect_video(item)
        row = dict(item, bucket=bucket.id, **hashes(item))
        row["name"] = "scout/library/" + row["sha256"] + Path(row["path"]).suffix.lower()
        if marker.exists():
            old = read(marker)
            require(all(old[k] == v for k, v in row.items()), "Changed transfer.")
            row["version"] = old["version"]
        checked(row)
        stage("uploading")
        bucket.upload(row, lambda data: durable(marker, data))
        stage("verifying")
        bucket.fetch(row)
        checked(row)
        row.update(verified=now(), readback_sha256=row["sha256"])
        receipt = register(row)
    stage("retiring")
    with lock(source_lock(HOME, row["path"])):
        remove(row, receipt, bucket)


def run(plan_hash):
    require(digest(PLAN) == plan_hash, "Plan changed.")
    rows = read(PLAN)["rows"]
    require(len(set(key(r) for r in rows)) == len(rows), "Repeated source.")
    state = dict(pid=os.getpid(), total=len(rows), bytes=sum(r["size"] for r in rows),
                 completed=0, completed_bytes=0, failures=[], plan=plan_hash, started=now())

    def stage(name):
        state.update(phase=name, updated=now())
        save(STATUS, state)

    stage("starting")
    try:
        bucket = Bucket()
        pins = {r["bucket"] for r in archive.catalog(HOME).values()}
        require(pins == {bucket.id}, "Unexpected bucket. Import the existing archive first.")
        for index, row in enumerate(rows, 1):
            state["item"] = index
            for attempt in range(4):
                try:
                    move(row, bucket, stage)
                    state["completed"] += 1
                    state["completed_bytes"] += row["size"]
                    stage("verified")
                    print(now(), index, "verified", row["size"], flush=True)
                    break
                except (OSError, http.client.HTTPException, ValueError) as exc:
                    reason = str(exc) if type(exc) is ValueError else type(exc).__name__
                    if reason in ("Source open or usage unknown.", "Container check failed.", "Local source changed."):
                        state["failures"].append(dict(item=index, reason=reason))
                        stage("retained")
                        break
                    if attempt == 3 or (isinstance(exc, ValueError) and "401" not in reason):
                        raise
                    stage("retrying")
                    time.sleep(5 * (2**attempt))
                    bucket = Bucket()
                    require(pins == {bucket.id}, "Bucket changed.")
        stage("needs attention" if state["failures"] else "complete")
    except Exception as exc:
        state["error"] = str(exc) if type(exc) is ValueError else type(exc).__name__
        stage("stopped")
        raise


def release_held(plan_hash):
    """Recheck only verified files previously left open. Never start an upload."""
    state = read(STATUS)
    require(plan_hash == state["plan"] == digest(PLAN), "Wrong plan for retained originals.")
    rows = read(PLAN)["rows"]
    require(state["phase"] in ("needs attention", "complete"), "Resume the interrupted move first.")
    for failure in list(state["failures"]):
        if failure["reason"] != "Source open or usage unknown.":
            continue
        item = rows[failure["item"] - 1]
        receipt = HOME / "verified" / (key(item) + ".json")
        row = read(receipt)
        require(all(row[k] == v for k, v in item.items()), "Receipt differs from the plan.")
        with lock(source_lock(HOME, row["path"])):
            if os.path.lexists(row["path"]):
                try:
                    remove(row, receipt, Bucket())
                except ValueError as exc:
                    if str(exc) == failure["reason"]:
                        continue
                    raise
        state["failures"].remove(failure)
        state["completed"] += 1
        state["completed_bytes"] += row["size"]
        state["updated"] = now()
        if not state["failures"]:
            state["phase"] = "complete"
        save(STATUS, state)
    print("Retained items:", len(state["failures"]))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--import-existing", action="store_true")
    action.add_argument("--plan", action="store_true")
    action.add_argument("--move", metavar="PLAN_SHA256")
    action.add_argument("--release-held", metavar="PLAN_SHA256", help="After the current move, retry verified open files once")
    action.add_argument("--status", action="store_true")
    parser.add_argument("--background", action="store_true", help="Detach a verified --move job on this Mac")
    args = parser.parse_args()
    if args.background and not args.move:
        parser.error("--background requires --move PLAN_SHA256")
    if args.status:
        state = read(STATUS)
        if state["phase"] not in ("complete", "needs attention", "stopped"):
            try:
                with lock(HOME / "lock", wait=False):
                    state["phase"] = "interrupted"
            except BlockingIOError:
                pass
        print(json.dumps(state, indent=2))
        return
    if args.background:
        with lock(HOME / "lock", wait=False):
            require(digest(PLAN) == args.move, "Plan changed.")
        with (HOME / "move.log").open("ab") as log:
            worker = subprocess.Popen(["/usr/bin/caffeinate", "-i", sys.executable, "-u", "-m", "studio.migrate",
                                       "--move", args.move], cwd=HOME.parents[1], stdin=subprocess.DEVNULL,
                                      stdout=log, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
        print("Started background transfer", worker.pid)
        return
    with lock(HOME / "lock", wait=bool(args.release_held)):
        if args.plan:
            prepare()
        elif args.import_existing:
            print(legacy(Bucket()), "archived sources verified and registered.")
        elif args.release_held:
            release_held(args.release_held)
        else:
            run(args.move)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Transfer stopped.", str(exc) if type(exc) is ValueError else type(exc).__name__, file=sys.stderr)
        sys.exit(1)
