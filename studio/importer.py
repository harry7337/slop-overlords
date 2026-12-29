"""Turn a ranked Scout snapshot into editable scenes without changing the library."""
import hashlib
import json
import re
import shutil
import tempfile
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from uuid import uuid4

from scout.model import DiscoveryError
from scout.network import MEDIA_HOSTS, check_url
from scout.storage import digest
from . import excerpts


DESTINATIONS = {"YouTube Shorts": "youtube", "Instagram Reels": "instagram", "TikTok": "tiktok"}


def _validate(report):
    names = report["destinations"]
    if (not isinstance(names, list) or not names or names == ["Instagram Reels"] or len(set(names)) != len(names)
            or any(name not in DESTINATIONS for name in names)):
        raise ValueError("Check the destinations in the Scout report.")
    seen = set()
    if not isinstance(report["topics"], list):
        raise ValueError("Expected a ranked list of Scout topics.")
    for topic in report["topics"]:
        if (any(not isinstance(topic[k], str) or not topic[k].strip()
                for k in ("id", "title", "work", "reason"))
                or topic["id"] in seen or topic["status"] not in ("ready", "blocked")
                or not isinstance(topic["needs"], list)):
            raise ValueError("Check topic IDs, status and details in the Scout report.")
        seen.add(topic["id"])
        for need in topic["needs"]:
            if (not isinstance(need["label"], str) or need["kind"] not in ("scene", "context")
                    or type(need["required"]) is not bool or type(need["covered"]) is not bool
                    or not isinstance(need["sources"], list)
                    or not all(isinstance(s, dict) for s in need["sources"])):
                raise ValueError("Check the shot details in the Scout report.")
        required = [n for n in topic["needs"] if n["required"]]
        if (not required or type(topic["required"]) is not int or type(topic["covered"]) is not int
                or topic["required"] != len(required)
                or topic["covered"] != sum(n["covered"] for n in required)):
            raise ValueError("Required shot counts disagree with the Scout report.")


def read_report(path: Path) -> dict:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        _validate(report)
        return report
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read a complete Scout report.") from exc


def _file(root, ref):
    path = root / ref
    # All references are generated or checked against Scout's canonical names.
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unsafe file in the media library.")
    return path


def _times(source):
    duration = source["duration"]
    start = 0 if source.get("start") is None else source["start"]
    end = duration if source.get("end") is None else source["end"]
    if (any(type(v) not in (int, float) for v in (start, end, duration))
            or not 0 <= start < end <= duration <= 600):
        raise ValueError("Invalid source trim or duration.")
    # Decimal preserves the report's intended half-millisecond boundaries.
    times = [int((Decimal(str(v)) * 1000).to_integral_value(rounding=ROUND_HALF_UP))
             for v in (start, end, duration)]
    if times[0] >= times[1]:
        raise ValueError("Trim is empty after conversion to milliseconds.")
    return times


def _references(source, receipt, key):
    if (source["status"] != "imported" or source["eligible"] is not True
            or source["rights"] != "open" or source.get("silent") is not True
            or source.get("issue") or source["provider"] != "commons"):
        raise ValueError("Expected eligible, silent, imported footage.")
    check_url(source["media_url"], MEDIA_HOSTS["commons"])
    fields = ("provider", "page_url", "title", "license", "license_url", "credit", "note",
              "sha256", "original_path", "local_path", "size_bytes", "duration", "imported_at")
    if (receipt["url"] != source["media_url"] or any(source[k] != receipt[k] for k in fields)
            or type(receipt["size_bytes"]) is not int or receipt["size_bytes"] < 1
            or not all(re.fullmatch("[0-9a-f]{64}", receipt[k]) for k in ("sha256", "preview_sha256"))):
        raise ValueError("Source evidence disagrees with its Scout receipt.")
    originals = {"media/" + key + ".original" + ext for ext in (".mp4", ".ogv", ".webm")}
    if source["original_path"] not in originals or source["local_path"] != "media/" + key + ".mp4":
        raise ValueError("Unsafe or mismatched media path in the Scout report.")
    return ("assets/" + receipt["sha256"] + ".original" + Path(source["original_path"]).suffix,
            "assets/" + receipt["preview_sha256"] + ".preview.mp4")


def _check(path, checksum, size=None):
    length = path.stat().st_size
    if not length or (size is not None and length != size) or digest(path) != checksum:
        raise ValueError("Media size or checksum differs from the Scout receipt.")


def _import(source, library, staging):
    key = hashlib.sha256(source["media_url"].encode()).hexdigest()
    receipt = json.loads(_file(library, "receipts/" + key + ".json").read_text(encoding="utf-8"))
    original, preview = _references(source, receipt, key)
    start, end, duration = _times(source)
    # Hash the actual copies, even if this digest was imported by a previous run.
    raw, mp4 = staging / "original", staging / "preview"
    shutil.copyfile(_file(library, source["original_path"]), raw)
    shutil.copyfile(_file(library, source["local_path"]), mp4)
    _check(raw, receipt["sha256"], receipt["size_bytes"])
    _check(mp4, receipt["preview_sha256"])
    raw.replace(staging / original)
    mp4.replace(staging / preview)
    return dict(kind="source", asset_id=uuid4().hex, sha256=receipt["sha256"],
                private_ref=original, preview_ref=preview, receipt=receipt, source=source,
                duration_ms=duration, default_in_ms=start, default_out_ms=end)


def verify(root: Path, visual: dict) -> None:
    """Recheck the immutable selection and both copies without reopening Scout."""
    try:
        source, receipt = visual["source"], visual["receipt"]
        if source["provider"] == "private":
            if visual != excerpts.visual(receipt):
                raise ValueError("Private clip differs from its receipt.")
            _check(_file(root, visual["private_ref"]), receipt["sha256"], receipt["size_bytes"])
            _check(_file(root, visual["preview_ref"]), receipt["preview_sha256"])
            if "sound_ref" in visual:
                _check(_file(root, visual["sound_ref"]), receipt["sound_sha256"])
            return
        key = hashlib.sha256(source["media_url"].encode()).hexdigest()
        original, preview = _references(source, receipt, key)
        if ("sound_ref" in visual or visual["kind"] != "source" or visual["sha256"] != receipt["sha256"]
                or visual["private_ref"] != original or visual["preview_ref"] != preview):
            raise ValueError("The selected visual does not match its receipt.")
        _check(_file(root, original), receipt["sha256"], receipt["size_bytes"])
        _check(_file(root, preview), receipt["preview_sha256"])
    except (OSError, KeyError, TypeError, AttributeError, DiscoveryError) as exc:
        raise ValueError("Could not verify the selected media and receipt.") from exc


def _scenes(topic, library, staging, private):
    for index, need in enumerate(topic["needs"]):
        choices = []
        problem = "no eligible imported source"
        # A report alone can never supply private footage or its receipt.
        key = excerpts.shot_key(topic, index)
        clip = private.get(key)
        if clip and clip["receipt"]["shot_key"] == key and clip["source"] in need["sources"]:
            verify(staging.parent, clip)
            choices.append(clip)
        for source in need["sources"]:
            if source.get("provider") == "private":
                continue
            if source.get("status") != "imported" or source.get("eligible") is not True:
                continue
            try:
                choices.append(_import(source, library, staging))
            except ValueError as exc:
                problem = str(exc)
            except (OSError, KeyError, TypeError, AttributeError, DiscoveryError):
                problem = "missing or invalid media or receipt"
        if not choices:
            if need["required"]:
                raise ValueError(f"Cannot verify {need['label']} — {problem}")
            continue
        chosen = choices[0]
        yield dict(scene_id=uuid4().hex, need_index=index, label=need["label"],
                   narration="", claims=[], usage_decision_id=None, visual=chosen,
                   source_in_ms=chosen["default_in_ms"], source_out_ms=chosen["default_out_ms"],
                   alternatives=choices)


def draft(report: dict, topic_id: str, library: Path, root: Path, *, private=None) -> dict:
    """Snapshot one ready topic. Never substitute optional footage for a required shot."""
    try:
        _validate(report)
        topic = deepcopy(next((t for t in report["topics"] if t["id"] == topic_id), None))
        if not topic or topic["status"] != "ready" or topic["covered"] != topic["required"]:
            raise ValueError("Only a ready Scout topic with all required shots can be imported.")
        assets = root / "assets"
        if assets.is_symlink():
            raise ValueError("Unsafe private media directory.")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        # A failed required shot must not leave a partial import behind.
        with tempfile.TemporaryDirectory(dir=root) as folder:
            staging = Path(folder)
            (staging / "assets").mkdir()
            scenes = list(_scenes(topic, library, staging, private or {}))
            assets.mkdir(mode=0o700, exist_ok=True)
            for file in (staging / "assets").iterdir():
                file.replace(assets / file.name)
        return dict(topic_id=topic_id, title=topic["title"], work=topic["work"], topic=topic,
                    destinations=[DESTINATIONS[name] for name in report["destinations"] if name != "Instagram Reels"],
                    scenes=scenes)
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError("Check the Scout report and private storage directory.") from exc
