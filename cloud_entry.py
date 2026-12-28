"""Optional Cloud Run Jobs entrypoint. Sync only the private Phase 1 library."""

import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from scout.storage import digest


# The job's writable filesystem uses RAM. Keep the pilot deliberately small.
MAX_LIBRARY = 256 * 1024 * 1024
_OBJECT = re.compile(
    r"(?:cache|receipts)/[a-zA-Z0-9_-]+\.json|"
    r"media/[a-f0-9]{64}(?:\.original)?\.(?:webm|ogv|mp4)|report\.(?:json|html)"
)


def destination(uri):
    parts = urlsplit(uri)
    prefix = parts.path.strip("/")
    if (parts.scheme != "gs" or not re.fullmatch(r"[a-z0-9][a-z0-9._-]+", parts.netloc)
            or parts.query or parts.fragment or not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", prefix)):
        raise ValueError("Set SCOUT_GCS_URI to gs://bucket/dedicated-prefix")
    return parts.netloc, prefix + "/"


def restore(bucket, prefix, root):
    versions = {}
    total = 0
    for blob in bucket.list_blobs(prefix=prefix):
        name = blob.name[len(prefix):]
        if not _OBJECT.fullmatch(name):
            continue
        if name in ("report.html", "report.json"):
            # Never mistake an old report for a completed new run.
            versions[name] = (blob.generation, None)
            continue
        total += blob.size
        if total > MAX_LIBRARY:
            raise RuntimeError("Pilot library exceeds 256 MiB. Archive old material before retrying.")
        path = root / name
        path.parent.mkdir(exist_ok=True)
        blob.download_to_filename(str(path), if_generation_match=blob.generation)
        versions[name] = (blob.generation, digest(path))
    return versions


def persist(bucket, prefix, root, versions):
    files = [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]
    if not {"report.html", "report.json"}.issubset(files):
        raise RuntimeError("Incomplete run. Previous cloud report retained.")
    if sum((root / name).stat().st_size for name in files) > MAX_LIBRARY:
        raise RuntimeError("Result exceeds 256 MiB. Previous cloud report retained.")
    # Save files before receipts and the browser report. Never delete unrelated
    # objects or overwrite a newer remote version after an overlapping run.
    for name in sorted(files, key=lambda n: (n == "report.html", n == "report.json", n)):
        if not _OBJECT.fullmatch(name):
            continue
        generation, previous = versions.get(name, (0, None))
        path = root / name
        if digest(path) != previous:
            blob = bucket.blob(prefix + name)
            blob.upload_from_filename(str(path), if_generation_match=generation)


def main():
    name, prefix = destination(os.environ.get("SCOUT_GCS_URI", ""))
    if os.environ.get("CLOUD_RUN_TASK_COUNT", "1") != "1":
        raise RuntimeError("Use one Cloud Run task per library.")
    from google.cloud import storage  # Container-only dependency using service identity.
    bucket = storage.Client().bucket(name)
    with TemporaryDirectory(prefix="scout-") as scratch:
        root = Path(scratch)
        versions = restore(bucket, prefix, root)
        run = subprocess.run([sys.executable, "-m", "scout", "run", "examples/pilot.json",
                              "--output", str(root), "--download", "--max-mb", "40"])
        # A provider failure can coexist with successful, verified imports.
        # Keep that partial snapshot, but still signal the failed job.
        if run.returncode not in (0, 1) or not (root / "report.html").is_file():
            run.check_returncode()
            raise RuntimeError("No report produced")
        persist(bucket, prefix, root, versions)
        print(f"Saved gs://{name}/{prefix}report.html")
        run.check_returncode()


if __name__ == "__main__":
    main()
