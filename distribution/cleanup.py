"""Remove reproducible render caches after both exact cuts are confirmed public."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys

from scout.storage import digest
from . import deliver

# Only direct children of these directories. In particular, never descend into assets or history.
CACHES = {
    "cache": re.compile(r"[a-f0-9]{64}\.(?:mp4|pcm|png)"),
    "reviews/vertical": re.compile(r"[a-f0-9]{64}(?:\.mp4|(?:\.sound-\d+-\d+)?\.pcm)"),
    "reviews": re.compile(r"[a-f0-9]{64}\.mp4"),
}
ROOTS = re.compile(r"crafter-runs/\d{8}T\d{6}Z-[a-f0-9]{8}/cuts|(?:campaign|music-trial)/[a-z0-9-]+")
ERRORS = (KeyError, TypeError, ValueError, AttributeError, OSError)


def confirmed(path, home):
    if path.is_symlink():
        return None
    row = deliver.read(path)
    if (row["state"] != "published" or not row["provider_post_id"]
            or not row["published_at"] or row.get("note")):
        return None
    m = row["manifest"]
    if (path != deliver.path_for(m, home) or row["delivery_id"] != path.stem
            or row["subject_sha256"] != deliver.sealed(m)
            or any(row[k] != m[k] for k in ("story", "destination", "render_sha256"))):
        return None
    video = Path(m["private_ref"])
    if (video.name != m["destination"] + ".mp4" or not video.is_absolute()
            or home.parent not in video.parents
            or not ROOTS.fullmatch(video.parent.relative_to(home.parent).as_posix())
            or video.resolve(strict=True) != video or not video.is_file()
            or video.stat().st_size != row["size_bytes"]):
        return None
    sidecar = video.with_suffix(".json")
    if sidecar.is_symlink() or not sidecar.is_file():
        return None
    render = deliver.read(sidecar)
    if any(render[k] != m[k] for k in ("render_id", "render_sha256")):
        return None
    return video, m["render_sha256"]


def candidates(folder, hashes, cutoff):
    for name, allowed in CACHES.items():
        cache = folder / name
        if not cache.is_dir() or cache.resolve() != cache:
            continue
        for path in cache.iterdir():
            if not allowed.fullmatch(path.name):
                continue
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_mtime_ns > cutoff):
                continue
            # A review may reflect a later, unpublished edit. Only discard exact duplicates.
            if name != "cache" and path.suffix == ".mp4" and digest(path) not in hashes:
                continue
            yield path, info


def remove(path, before):
    """Pin the directory and refuse a replacement between listing and unlink."""
    if path.parent.resolve() != path.parent:
        raise ValueError("Cache directory changed.")
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        after = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
            raise ValueError("Cache file changed.")
        os.unlink(path.name, dir_fd=fd)
    finally:
        os.close(fd)


def sweep(home=deliver.HOME, apply=False):
    """Pair by export folder and story. A status on a similarly titled draft never counts."""
    result = dict(files=0, bytes=0, pairs=0, errors=0)
    if home.is_symlink() or home.parent.is_symlink():
        raise ValueError("Unsafe publisher directory.")
    home = home.resolve()
    if not (home / "deliveries").is_dir():
        return result
    if (home / "deliveries").resolve() != home / "deliveries" or (home / "cleanup").is_symlink():
        raise ValueError("Unsafe publisher directory.")
    with deliver._locked(home):
        for path in sorted((home / "deliveries").glob("*.json")):
            try:
                if path.is_symlink():
                    continue
                row = deliver.read(path)
                if row["destination"] != "youtube" or row["state"] != "published":
                    continue
                other = deliver.path_for(dict(story=row["story"], destination="tiktok"), home)
                if not other.is_file():
                    continue
                short, long = confirmed(path, home), confirmed(other, home)
                if not short or not long or short[0].parent != long[0].parent:
                    continue
                folder = short[0].parent
                hashes = [short[1], long[1]]
                receipt = home / "cleanup" / (deliver.sealed(hashes) + ".json")
                if receipt.exists():
                    continue
                cutoff = max(video.stat().st_mtime_ns for video, _ in (short, long))
                items = list(candidates(folder, hashes, cutoff))
                if not items or any(digest(video) != sha for video, sha in (short, long)):
                    continue
                removed = []
                for file, info in items:
                    if apply:
                        remove(file, info)
                    removed.append(dict(file=str(file.relative_to(folder)), bytes=info.st_size))
                    result["files"] += 1
                    result["bytes"] += info.st_size
                result["pairs"] += 1
                if apply:
                    receipt.parent.mkdir(mode=0o700, exist_ok=True)
                    deliver.save(receipt, dict(at=deliver.now(), deliveries=[path.stem, other.stem],
                                               render_sha256=hashes, removed=removed))
            except ERRORS as exc:
                result["errors"] += 1
                print(f"Cleanup skipped {path.stem} ({type(exc).__name__}).", file=sys.stderr)
    return result


def automatic(home, refresh=False):
    """Maintenance failures never turn a successful upload into an upload retry."""
    try:
        if refresh:
            deliver.refresh(home, pending_only=True)
        result = sweep(home, apply=True)
        if result["files"] or result["errors"]:
            print("Cleanup", json.dumps(result), file=sys.stderr)
    except ERRORS as exc:
        print(f"Cleanup deferred ({type(exc).__name__}). No upload retry needed.", file=sys.stderr)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Delete verified caches. Default is a local preview.")
    args = parser.parse_args()
    result = sweep(apply=args.apply)
    print("Removed" if args.apply else "Would remove", result["files"], "files across", result["pairs"],
          f"pairs ({result['bytes']/2**20:.2f} MiB). Errors: {result['errors']}.")
    return int(bool(result["errors"]))


if __name__ == "__main__":
    sys.exit(main())
