"""Atomic catalog writes and a verified, reusable private file library."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone

from . import network
from .model import DiscoveryError


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        try:
            f.write(text)
            f.close()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def save(path, data):
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(262144), b""):
            h.update(block)
    return h.hexdigest()


def ffmpeg():
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError) as exc:
        raise DiscoveryError("Install requirements.txt or provide ffmpeg on PATH") from exc


def _run(args):
    try:
        proc = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-nostats",
                               "-xerror", "-threads", "2", "-protocol_whitelist", "file"] + args,
                              capture_output=True, timeout=120, text=True, errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DiscoveryError("Could not finish FFmpeg verification") from exc
    if proc.returncode:
        raise DiscoveryError("FFmpeg could not fully decode the video or build a preview")
    return proc


def prepare_preview(source, target, expected_seconds=None):
    # Force a single-file video demuxer. Never let a downloaded manifest open URLs.
    with source.open("rb") as f:
        header = f.read(12)
    if header.startswith(b"OggS"):
        demuxer, ext = "ogg", ".ogv"
    elif header.startswith(b"\x1a\x45\xdf\xa3"):
        demuxer, ext = "matroska", ".webm"
    elif header[4:8] == b"ftyp":
        demuxer, ext = "mov", ".mp4"
    else:
        raise DiscoveryError("Expected an Ogg, WebM or MP4 video container")
    result = _run(["-f", demuxer, "-i", str(source), "-map", "0:v:0", "-an", "-sn",
                   "-map_metadata", "-1", "-vf", "scale=w='min(iw,960)':h='min(ih,720)':"
                   "force_original_aspect_ratio=decrease:force_divisible_by=2",
                   "-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "2",
                   "-preset", "veryfast", "-crf", "21", "-movflags", "+faststart",
                   "-fs", "80000000", "-t", "601", str(target)])
    if re.search(r"Stream #\S+.*Audio:", result.stderr):
        raise DiscoveryError("Audio track conflicts with silent-only import policy")
    if not target.exists() or target.stat().st_size >= 80000000:
        raise DiscoveryError("Preview exceeded the 80 MB output limit")
    # Verify the browser-compatible preview by decoding it to the end.
    check = _run(["-progress", "pipe:1", "-f", "mov", "-i", str(target),
                  "-map", "0:v:0", "-f", "null", "-"])
    times = re.findall(r"^out_time_us=(\d+)", check.stdout, re.M)
    seconds = int(times[-1]) / 1_000_000 if times else 0
    if not 0 < seconds <= 600:
        raise DiscoveryError("Video is empty or longer than the ten-minute pilot limit")
    if expected_seconds and abs(seconds - expected_seconds) > max(0.35, expected_seconds * 0.02):
        raise DiscoveryError("Decoded duration disagrees with the catalog")
    return ext, round(seconds, 3)


class Library:
    def __init__(self, root, max_bytes):
        self.root = Path(root)
        self.remaining = max_bytes
        self.downloaded = 0
        self.files = self.root / "media"
        self.files.mkdir(parents=True, exist_ok=True)

    def key(self, candidate):
        return hashlib.sha256(candidate.media_url.encode()).hexdigest()

    def receipt(self, candidate):
        return self.root / "receipts" / (self.key(candidate) + ".json")

    def existing(self, candidate):
        if candidate.rights != "open" or candidate.silent is not True:
            return None
        path = self.receipt(candidate)
        if not path.exists():
            return None
        key = self.key(candidate)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (data["url"] != candidate.media_url or
                    data["original_path"] not in {"media/" + key + ".original" + x for x in (".webm", ".ogv", ".mp4")}
                    or data["local_path"] != "media/" + key + ".mp4"):
                return None
            for filename, checksum in (("local_path", "preview_sha256"), ("original_path", "sha256")):
                if digest(self.root / data[filename]) != data[checksum]:
                    return None
            if candidate.size_bytes and candidate.size_bytes != data["size_bytes"]:
                return None
            return data
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _download(self, candidate, destination):
        hosts = network.MEDIA_HOSTS.get(candidate.provider, set())
        started = time.monotonic()
        with network.request(candidate.media_url, hosts, timeout=25) as response:
            size = response.headers.get("Content-Length")
            if size is not None and not size.isdecimal():
                raise DiscoveryError("Invalid media length")
            if size and int(size) > self.remaining:
                raise DiscoveryError("File exceeds remaining download allowance")
            if candidate.size_bytes and size and int(size) != candidate.size_bytes:
                raise DiscoveryError("File size changed since discovery")
            if response.headers.get_content_type().startswith("text/"):
                raise DiscoveryError("Source returned a text page instead of a video")
            with destination.open("wb") as f:
                while True:
                    if time.monotonic() - started > 120:
                        raise DiscoveryError("Download exceeded two minutes")
                    chunk = response.read(min(self.remaining + 1, 131072))
                    if not chunk:
                        break
                    self.remaining -= len(chunk)
                    self.downloaded += len(chunk)
                    if self.remaining < 0:
                        raise DiscoveryError("Download allowance exhausted")
                    f.write(chunk)
        length = destination.stat().st_size
        if not length or any(n and int(n) != length for n in (size, candidate.size_bytes)):
            raise DiscoveryError("Downloaded file is empty or incomplete")
        return length

    def acquire(self, candidate):
        if candidate.rights != "open" or candidate.silent is not True:
            raise DiscoveryError("Only confirmed silent, open footage can be acquired automatically")
        if self.remaining <= 0 or (candidate.size_bytes or 0) > self.remaining:
            raise DiscoveryError("File exceeds remaining download allowance")
        if (candidate.duration or 0) > 600:
            raise DiscoveryError("Video exceeds the ten-minute pilot limit")
        key = self.key(candidate)
        with tempfile.TemporaryDirectory(dir=self.files) as tmp:
            raw = Path(tmp) / "source"
            preview = Path(tmp) / "preview.mp4"
            size = self._download(candidate, raw)
            ext, seconds = prepare_preview(raw, preview, candidate.duration)
            result = {
                "imported_at": now(), "url": candidate.media_url, "page_url": candidate.page_url,
                "provider": candidate.provider, "title": candidate.title, "credit": candidate.credit,
                "license": candidate.license, "license_url": candidate.license_url,
                "note": candidate.note, "duration": seconds, "size_bytes": size,
                "sha256": digest(raw), "preview_sha256": digest(preview),
                "original_path": "media/" + key + ".original" + ext,
                "local_path": "media/" + key + ".mp4",
            }
            os.replace(raw, self.root / result["original_path"])
            os.replace(preview, self.root / result["local_path"])
            save(self.receipt(candidate), result)
            return result
