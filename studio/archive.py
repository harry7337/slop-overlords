"""Private B2 catalogue and short-lived footage for Spotter and Crafter."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import time

from scout.storage import digest
from .b2 import Bucket, ROOT, require

HOME = ROOT / ".studio" / "b2"
RESERVE = 2 * 1024**3


def read(file):
    require(file.is_file() and not file.is_symlink(), "Missing or unsafe archive record.")
    return json.loads(file.read_text(encoding="utf-8"))


def catalog(home):
    rows = {}
    for file in sorted((home / "verified").glob("*.json")):
        row = read(file)
        key = row["title"], row["code"]
        require(key not in rows and re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                and row["version"] and row["size"] > 0 and row["verified"]
                and Path(row["path"]).suffix.lower() in (".mp4", ".mkv"), "Invalid or duplicate archive entry.")
        rows[key] = row
    return rows


def merge(titles, records):
    """Preserve the media list format. Only the local resolver sees the archive."""
    for (title, code), row in records.items():
        made = titles.setdefault(title, dict(title=title, names={}, files={}, subtitles={}))
        existing = made["files"].get(code)
        require(existing in (None, row["path"]), "Conflicting local and archived footage. Check the library.")
        made["files"][code] = row["path"]
        made["names"][code] = row["label"]
        if row.get("subtitle") and Path(row["subtitle"]).is_file():
            made["subtitles"][code] = row["subtitle"]
    for made in titles.values():
        made["names"] = dict(sorted(made["names"].items()))


@contextmanager
def lock(path, *, wait=True):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(path.parent.resolve() == path.parent.absolute(), "Unsafe lock directory.")
    with os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield


def source_lock(home, path):
    from hashlib import sha256
    return home / "locks" / (sha256(str(path).encode()).hexdigest() + ".lock")


def prune(home):
    """Abandoned handoffs expire after four hours. Do not touch a file in use."""
    for path in (home / "cache").glob("*"):
        if not re.fullmatch(r"[a-f0-9]{64}\.(?:mkv|mp4)(?:\.part)?", path.name):
            continue
        try:
            with lock(home / "locks" / (path.name[:64] + ".cache"), wait=False):
                if path.is_file() and not path.is_symlink() and time.time() - path.stat().st_mtime > 4*3600:
                    path.unlink()
        except (BlockingIOError, FileNotFoundError):
            continue


@contextmanager
def restored(row, home, *, handoff=False):
    """Only remove our own cache, never the original or a user-supplied path."""
    sha = row["sha256"]
    ext = Path(row["path"]).suffix.lower()
    require(re.fullmatch(r"[a-f0-9]{64}", sha) and ext in (".mp4", ".mkv"), "Invalid cache identity.")
    folder = home / "cache"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(folder.resolve() == folder.absolute(), "Unsafe cache directory.")
    video = folder / (sha + ext)
    part = folder / (video.name + ".part")
    with lock(home / "locks" / (sha + ".cache")):
        require(not video.is_symlink() and not part.is_symlink(), "Unsafe cache link.")
        part.unlink(missing_ok=True)
        keep = False
        try:
            if video.exists() and (video.stat().st_size != row["size"] or digest(video) != sha):
                video.unlink()
            if not video.exists():
                require(shutil.disk_usage(folder).free >= row["size"] + RESERVE, "Not enough free space for this source.")
                with part.open("xb") as stream:
                    Bucket().fetch(row, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                require(part.stat().st_size == row["size"] and digest(part) == sha, "Invalid temporary footage.")
                part.replace(video)
            os.utime(video, None)
            yield video, sha
            keep = handoff
        finally:
            part.unlink(missing_ok=True)
            if not keep:
                video.unlink(missing_ok=True)
