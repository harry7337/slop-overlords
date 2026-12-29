"""YouTube's official upload API. One upload session can only ever make one video, so a dropped upload is safe to resume."""
import json
import re
import time
from urllib.parse import quote

from . import accounts, wire

API = "https://www.googleapis.com/youtube/v3/"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part="
TRIES = 6
FULL = "YouTube won't take any more videos from this channel for now."


def _why(status, body):
    error = wire.parsed(body).get("error")
    reason = error.get("message") if isinstance(error, dict) else None
    if status == 400 and "exceeded the number of videos" in (reason or ""):  # The channel's own daily cap, not the API's.
        return FULL + " Its daily limit is reached. Try again 24 hours after the earlier uploads."
    return f"YouTube answered {status}. {re.sub('<[^>]+>', '', reason or 'It gave no reason.')}"[:400]


def _get(path, token):
    status, _, body = wire.call("GET", API + path, {"Authorization": f"Bearer {token}"})
    if status != 200:
        raise wire.Refused(_why(status, body))
    return wire.parsed(body).get("items", [])


def account(token=None):
    """The channel this sign-in uploads to."""
    found = _get("channels?part=snippet&mine=true", token or accounts.google_token())
    if len(found) != 1:
        raise wire.Refused("This Google account has no YouTube channel. Create one, then connect again.")
    return dict(id=found[0]["id"], name=found[0]["snippet"]["title"])


def request(post, release):
    """Exactly what YouTube receives with the file. YouTube only accepts translations once it knows the original is English."""
    status = dict(privacyStatus="public" if release["mode"] == "now" else "private", selfDeclaredMadeForKids=False,
                  containsSyntheticMedia=post["ai_label"])
    if release["mode"] == "at":
        status["publishAt"] = release["at"]
    out = dict(snippet=dict(title=post["title"], description=post["text"], categoryId=post["category"], tags=post["hashtags"],
                            defaultLanguage="en", defaultAudioLanguage="en"), status=status)
    if post.get("translations"):
        out["localizations"] = {code: dict(title=t["title"], description=t["text"]) for code, t in post["translations"].items()}
    return out


def ready(manifest):
    """Check the sign-in still points at the approved channel before anything is claimed or sent."""
    token = accounts.google_token()
    if account(token)["id"] != manifest["account"]["id"]:
        raise wire.Refused("Scout is signed in to a different YouTube channel from the one you approved.")
    return token


def _progress(session, size, token):
    """Ask the session how far it got. Returns the finished video, or the next byte to send."""
    status, headers, body = wire.call("PUT", session, {"Authorization": f"Bearer {token}", "Content-Length": "0",
                                                       "Content-Range": f"bytes */{size}"}, b"")
    if status in (200, 201):
        return wire.parsed(body), size
    if status == 308:
        got = re.fullmatch(r"bytes=0-(\d+)", headers.get("Range") or "")
        return None, int(got[1])+1 if got else 0
    if status >= 500:
        raise wire.Lost("YouTube is not answering properly.")
    if status == 404:
        raise wire.Lost("The upload session has expired. Look for the video in YouTube Studio before sending it again.")
    raise wire.Refused(_why(status, body))


def send(manifest, video, token, record, save):
    size = video.stat().st_size
    if not record.get("session"):
        want = request(manifest["post"], manifest["release"])
        body = json.dumps(want, ensure_ascii=False).encode()
        try:
            status, headers, reply = wire.call("POST", UPLOAD + ",".join(want), {
                "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}, body)
        except wire.Lost as exc:
            raise wire.Refused(f"{exc} The upload never started.") from None
        if status != 200 or not headers.get("Location", "").startswith("https://"):
            raise wire.Refused(_why(status, reply))
        save(session=headers["Location"])
        at = 0
    else:
        made, at = _progress(record["session"], size, token)
        if made:
            return _made(made, manifest)
    for attempt in range(TRIES):
        status = None
        try:
            with video.open("rb") as file:
                file.seek(at)
                status, _, reply = wire.call("PUT", record["session"], {
                    "Authorization": f"Bearer {token}", "Content-Type": "video/mp4", "Content-Length": str(size-at),
                    "Content-Range": f"bytes {at}-{size-1}/{size}"}, file, timeout=300)
            if status in (200, 201):
                return _made(wire.parsed(reply), manifest)
            if status != 308 and status < 500 and status != 404:
                raise wire.Refused(_why(status, reply))
        except wire.Lost:
            if attempt == TRIES-1:
                raise
        time.sleep(2**attempt)
        try:
            made, at = _progress(record["session"], size, token)
        except wire.Lost:
            if attempt == TRIES-1 or status == 404:
                raise
            continue
        except wire.Refused as exc:
            raise wire.Lost(str(exc)) from None  # The file may have arrived, so this isn't a clean failure.
        if made:
            return _made(made, manifest)
    raise wire.Lost("YouTube kept dropping the upload. Send it again to carry on from where it stopped.")


def _made(video, manifest):
    if not video.get("id"):
        raise wire.Lost("YouTube accepted the file without naming the video. Look in YouTube Studio.")
    got = video.get("status", {}).get("privacyStatus")
    want = request(manifest["post"], manifest["release"])["status"]["privacyStatus"]
    out = _state(dict(video, status=dict(video.get("status", {}), privacyStatus=got or want)), manifest)
    if got and got != want:
        out["note"] = f"You approved {want}, but YouTube made it {got}. Check it in YouTube Studio."
    return out


def _differs(video, manifest):
    """What YouTube shows that isn't what was approved, including translations it dropped."""
    want, got = request(manifest["post"], manifest["release"]), video.get("snippet", {})
    out = [name for name, key in (("title", "title"), ("caption or hashtags", "description")) if key in got and got[key] != want["snippet"][key]]
    shown = video.get("localizations", {})
    out += [f"{code} translation" for code, words in want.get("localizations", {}).items()
            if {k: shown.get(code, {}).get(k) for k in words} != words]
    return out


def _state(video, manifest):
    status, out = video.get("status", {}), dict(provider_post_id=video["id"], platform_post_id=video["id"],
                                                permalink=f"https://www.youtube.com/shorts/{video['id']}")
    if status.get("uploadStatus") in ("failed", "rejected"):
        why = status.get("failureReason") or status.get("rejectionReason") or "no reason given"
        return dict(out, state="manual_required", note=f"YouTube {status['uploadStatus']} the video ({why}). Open YouTube Studio.")
    if status.get("privacyStatus") == "public":
        out.update(state="published", published_at=video.get("snippet", {}).get("publishedAt"))
    else:
        out["state"] = "queued" if status.get("publishAt") else "draft"
    notes, region = [], video.get("contentDetails", {}).get("regionRestriction", {})
    if region.get("blocked"):
        notes.append(f"Blocked in {len(region['blocked'])} countries{', including India' if 'IN' in region['blocked'] else ''}, "
                     "probably by a copyright claim. Open YouTube Studio.")
    if "allowed" in region:
        notes.append(f"Only viewable in {len(region['allowed'])} countries{'' if 'IN' in region['allowed'] else ', and India is not one of them'}. "
                     "Open YouTube Studio.")
    differs = _differs(video, manifest)
    if differs:
        notes.append(f"YouTube doesn't show what was approved: {', '.join(differs)}.")
    if notes:
        out["note"] = " ".join(notes)
    return out


def look(record, manifest, video=None):
    """Read the video back. An unfinished session is asked first, because it knows whether the video exists."""
    token = accounts.google_token()
    if not record.get("provider_post_id"):
        if not record.get("session"):
            raise wire.Lost("There is no upload to look up. Check YouTube Studio.")
        made, at = _progress(record["session"], record["size_bytes"], token)
        if not made:
            return dict(state="uncertain", note=f"{at*100//record['size_bytes']}% uploaded and no video yet. Send it again to carry on.")
        return _made(made, manifest)
    found = _get("videos?part=snippet,status,contentDetails,localizations&id=" + quote(record["provider_post_id"], safe=""), token)
    return _state(found[0], manifest) if found else dict(state="cancelled", note="The video is no longer on YouTube.")
