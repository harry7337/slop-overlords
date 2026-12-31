"""Upload one approved post, once. The same approval always produces the same request, with no model involved."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from scout.storage import digest
from . import tiktok, wire, youtube

HOME = Path(__file__).resolve().parents[1] / ".studio" / "publisher"
ROUTES = dict(youtube=youtube, tiktok=tiktok)
NAMES = dict(youtube="YouTube", tiktok="TikTok")
AGAIN = ("failed", "cancelled")  # Only these leave nothing behind on the platform.


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(path, data):
    """Replace the whole file at once, so a crash never leaves half a record."""
    part = path.with_name(f".{path.name}.{uuid4().hex}")
    part.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(part, path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sealed(manifest):
    """The digest an approval binds. Sorted keys, no spare whitespace, no floats."""
    def whole(value):
        if isinstance(value, float):
            raise ValueError("Use whole numbers in a manifest.")
        for item in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
            whole(item)
    whole(manifest)
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def story(title):
    """A cut's title without its platform. A second version of a story must find the first one's record."""
    return re.sub(r"[\W_]+", "-", title.split(" · ")[0].lower()).strip("-")


def path_for(manifest, home=HOME):
    key = f"{story(manifest['story'])}|{manifest['destination']}"
    return home / "deliveries" / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.json"


@contextmanager
def _locked(home):
    folder = home / "deliveries"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def check(manifest, approval, at=None):
    """Reasons this can't go out. Checked again right before every upload."""
    if not approval:
        return ["You haven't approved it yet."]
    if approval.get("revoked_at") or approval.get("subject_sha256") != sealed(manifest):
        return ["The post changed after you approved it. Approve it again."]
    video, out = Path(manifest["private_ref"]), []
    if not video.is_file() or digest(video) != manifest["render_sha256"]:
        out.append("The video file changed after you approved it. Review and approve the new one.")
    release = manifest["release"]
    if release["mode"] == "at" and release["at"] <= (at or now()):
        out.append("The approved time has passed. Approve a new time.")
    return out


def send(manifest, approval, home=HOME, resend=False):
    """Claim the delivery on disk before any upload. A second worker, or a second run, finds the claim and stops."""
    where, route = path_for(manifest, home), ROUTES[manifest["destination"]]
    with _locked(home):
        record = read(where) if where.is_file() else None
        resume = bool(record and record["state"] == "uncertain" and record["subject_sha256"] == sealed(manifest) and not resend)
        if record and record["state"] not in AGAIN and not resume and not (resend and record["state"] == "uncertain"):
            if record["subject_sha256"] != sealed(manifest):
                raise wire.Refused(f"This story already has a {NAMES[manifest['destination']]} post, marked {record['state']}: {record['permalink'] or 'no link yet'}. "
                                   "To replace it, delete that post, then run ./publisher status --all before sending this version.")
            return record
        held = check(manifest, approval)
        if held:
            raise wire.Refused(" ".join(held))
        key = route.ready(manifest)
        attempts = (record or {}).get("attempts", [])
        if not resume:
            record = dict(delivery_id=where.stem, story=manifest["story"], destination=manifest["destination"], account_id=manifest["account"]["id"],
                          route=dict(youtube="youtube-api", tiktok="buffer")[manifest["destination"]], episode_id=manifest["episode_id"],
                          revision=manifest["revision"], render_id=manifest["render_id"], render_sha256=manifest["render_sha256"],
                          size_bytes=Path(manifest["private_ref"]).stat().st_size, subject_sha256=sealed(manifest),
                          final_approval_id=approval["approval_id"], scheduled_at=manifest["release"].get("at"), manifest=manifest,
                          provider_post_id=None, platform_post_id=None, permalink=None, published_at=None)
        attempt = dict(attempt_id=uuid4().hex, started_at=now(), ended_at=None, result=None)
        record.update(state="sending", note=None, attempts=attempts + [attempt])
        save(where, record)

    def keep(**fields):
        record.update(fields)
        save(where, record)

    try:
        try:
            result = route.send(manifest, Path(manifest["private_ref"]), key, record, keep)
        except wire.Refused as exc:
            result = dict(state="uncertain" if resume else "failed", note=str(exc))
        except wire.Lost:
            try:
                result = route.look(record, manifest)
            except (wire.Lost, wire.Refused) as exc:
                result = dict(state="uncertain", note=str(exc))
    except Exception as exc:  # An answer Scout doesn't understand is not proof either way.
        result = dict(state="uncertain", note=f"{NAMES[manifest['destination']]} gave an answer Scout couldn't read ({type(exc).__name__}).")
    except BaseException as exc:
        attempt.update(ended_at=now(), result="uncertain")
        keep(state="uncertain", note=f"Stopped by {type(exc).__name__} partway through.")
        raise
    attempt.update(ended_at=now(), result=result["state"])
    if result["state"] != "uncertain":
        record.pop("session", None)  # The address of a finished upload has no more use.
    keep(**result)
    return record


def settled(manifest, home=HOME):
    """The record of a post that needs no more sending, if there is one."""
    where = path_for(manifest, home)
    record = read(where) if where.is_file() else dict(state="failed")
    return None if record["state"] in (*AGAIN, "uncertain") else record


def refresh(home=HOME, only=None, *, pending_only=False, target=None, again=False):
    """Read every open delivery back from its platform. Nothing is sent.
    Buffer counts each look, so a TikTok post it has confirmed is only read once more with again."""
    out = []
    paths = [path_for(target, home)] if target else sorted((home / "deliveries").glob("*.json"))
    for where in paths:
        with _locked(home):
            record = read(where)
            if only and record["destination"] not in only:
                continue
            if target and record["subject_sha256"] != sealed(target):
                raise ValueError("The delivery changed during the status check.")
            if pending_only and (record["state"] not in ("sending", "queued") or not record.get("provider_post_id")):
                continue
            live = record["destination"] == "tiktok" and record["state"] == "published" and not again
            if record["state"] not in AGAIN and not live:
                started = datetime.strptime(record["attempts"][-1]["started_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                if record["state"] == "sending" and not record.get("provider_post_id") and (datetime.now(timezone.utc)-started).total_seconds() < 1800:
                    out.append(dict(record, note="Another window is uploading this now."))
                    continue
                try:
                    record.update(dict(note=None), **ROUTES[record["destination"]].look(record, record["manifest"]))
                    if record["state"] != "uncertain":
                        record.pop("session", None)
                except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                    if not record.get("provider_post_id"):
                        record["state"] = "uncertain"
                    record["note"] = str(exc)
                save(where, record)
        out.append(record)
    return out
