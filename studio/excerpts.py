"""Creator-supplied footage. Only the private studio can add a shot receipt."""
import base64
import binascii
import hashlib
import json
import re
import tempfile
from pathlib import Path
from uuid import uuid4

from scout.model import DiscoveryError
from scout.storage import digest, now, prepare_preview
from .picker import ADULT

MAX_BYTES = 40_000_000
SOUND_MS = 25000  # The most original sound one scene may play.
MAX_REQUEST = 4 * ((MAX_BYTES + 2) // 3) + 128_000
TARGET = {"topic_id", "need_index", "shot_key"}
FIELDS = {"title", "page_url", "basis", "credit", "constraints"}
ACTIVE = ["youtube", "tiktok"]
LEGACY = ["youtube", "instagram", "tiktok"]


def shot_key(topic, index):
    # A reused ID or a changed question must never silently reuse a match.
    need = topic["needs"][index]
    identity = [topic["id"], topic["work"], topic["title"], index, need["kind"], need["label"]]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def target(report, data):
    topic = next((t for t in report["topics"] if t["id"] == data.get("topic_id")), None)
    i = data.get("need_index")
    if (not topic or type(i) is not int or not 0 <= i < len(topic["needs"])
            or data.get("shot_key") != shot_key(topic, i)):
        raise ValueError("The requested shot changed. Reload the shortlist.")
    need = topic["needs"][i]
    if not need["required"] or need["covered"]:
        raise ValueError("Choose a missing required shot.")
    return data["shot_key"]


def visual(receipt):
    """Derive all paths and eligibility from the server receipt, never the report."""
    r = receipt
    # Local episode selects have provenance but no import confirmation. They are
    # created by the offline cutter only, never from an upload or shortlist.
    local = (r.get("origin") == "episode" and r.get("confirmed") is False
             and r.get("reviewer") is None and r.get("destinations") == []
             and re.fullmatch("[0-9a-f]{64}", r["episode_sha256"])
             and type(r["in_ms"]) is int and r["in_ms"] >= 0)
    if (r["extension"] not in (".mp4", ".ogv", ".webm")
            or not re.fullmatch("[0-9a-f]{32}", r["asset_id"])
            or not all(re.fullmatch("[0-9a-f]{64}", r[k]) for k in ("sha256", "preview_sha256", "shot_key"))
            or r["expires_at"] is not None
            or not (local or ("origin" not in r and r["confirmed"] is True
                              and r["destinations"] in (ACTIVE, LEGACY)))
            or not 0 < r["size_bytes"] <= MAX_BYTES or not 0 < r["duration_ms"] <= 600000):
        raise ValueError("Invalid private clip receipt.")
    source = dict(provider="private", asset_id=r["asset_id"], title=r["title"], page_url=r["page_url"],
                  license=r["basis"], license_url=r["page_url"], credit=r["credit"], note=r["constraints"],
                  status="imported", eligible=True, rights="creator_review", silent=True, issue="",
                  start=0, end=None, duration=r["duration_ms"] / 1000, sha256=r["sha256"],
                  size_bytes=r["size_bytes"], imported_at=r["imported_at"], cost_usd=r["cost_usd"])
    clip = dict(kind="source", asset_id=r["asset_id"], sha256=r["sha256"], receipt=r, source=source,
                private_ref="assets/" + r["sha256"] + ".original" + r["extension"],
                preview_ref="assets/" + r["preview_sha256"] + ".preview.mp4",
                default_in_ms=0, default_out_ms=r["duration_ms"], duration_ms=r["duration_ms"])
    if "sound_sha256" in r:
        if (not local or not re.fullmatch("[0-9a-f]{64}", r["sound_sha256"])
                or not 1 <= r["duration_ms"] <= SOUND_MS):
            raise ValueError("Invalid local sound receipt.")
        clip["sound_ref"] = "assets/" + r["sound_sha256"] + ".sound.pcm"
    return clip


def prepare(root, data, reviewer):
    if data.keys() != TARGET | FIELDS | {"cost_usd", "confirmed", "file"}:
        raise ValueError("Check the clip and usage fields.")
    if data["confirmed"] is not True:
        raise ValueError("Check the exact shot and confirm its permitted use first.")
    if any(not isinstance(data[k], str) or not 0 < len(data[k].strip()) <= 4000 for k in FIELDS):
        raise ValueError("Complete the clip details using up to 4,000 characters per field.")
    terms = {k: data[k].strip() for k in FIELDS}
    if ADULT.search(terms["title"]):
        raise ValueError("Adult clips are excluded.")
    cost = data["cost_usd"]
    if not isinstance(cost, str) or (cost and not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", cost)):
        raise ValueError("Enter a nonnegative USD amount or leave it blank if unknown.")
    try:
        content = base64.b64decode(data["file"], validate=True)
    except (binascii.Error, TypeError, ValueError):
        raise ValueError("Choose a local video file.") from None
    if not 0 < len(content) <= MAX_BYTES:
        raise ValueError("Choose a nonempty video up to 40 MB.")
    assets = root / "assets"
    if assets.is_symlink():
        raise ValueError("Unsafe private media directory.")
    assets.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        original, preview = Path(folder) / "source", Path(folder) / "preview.mp4"
        original.write_bytes(content)
        try:
            ext, seconds = prepare_preview(original, preview)
        except DiscoveryError as exc:
            raise ValueError(str(exc)) from None
        receipt = dict(**terms, shot_key=data["shot_key"], asset_id=uuid4().hex,
                       cost_usd=float(cost) if cost else None, reviewer=reviewer, confirmed=True,
                       destinations=ACTIVE, expires_at=None,
                       imported_at=now(), extension=ext, size_bytes=len(content),
                       duration_ms=round(seconds * 1000), sha256=digest(original),
                       preview_sha256=digest(preview))
        clip = visual(receipt)
        original.replace(root / clip["private_ref"])
        preview.replace(root / clip["preview_ref"])
    return receipt
