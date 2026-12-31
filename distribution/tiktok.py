"""TikTok, through Buffer. TikTok's own API turns away tools made for uploading to your own account."""
import base64
from datetime import datetime, timedelta, timezone
import json
import re

from . import accounts, wire

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
LIMIT = 100 * 1024 * 1024
CLOCK = "%Y-%m-%dT%H:%M:%SZ"
FULL = "Buffer's limit is used up."
POST = "id status dueAt sentAt externalLink channelId text error { message } assets { id }"
MISSING = "Buffer shows no such post. Check TikTok too. If it isn't there either, send it again with --resend."


class Missing(wire.Refused):
    pass


class Full(wire.Refused):
    """Buffer takes no more requests for now. It counts every one, over 15 minutes, a day and 30 days."""


def _wait(seconds):
    if not (seconds or "").isdigit():
        return "Try again later."
    return f"Try again after {datetime.now().astimezone() + timedelta(seconds=int(seconds)):%d %B %Y, %H:%M}."


def _ask(key, query, **variables):
    status, headers, body = wire.call("POST", API, {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                                      json.dumps(dict(query=query, variables=variables)).encode())
    data = wire.parsed(body)
    if status >= 500:
        raise wire.Lost("Buffer is not answering properly.")
    if status == 429:
        raise Full(f"{FULL} {_wait(headers.get('Retry-After'))}")
    if status != 200 or data.get("errors") or not isinstance(data.get("data"), dict):
        error = (data.get("errors") or [{}])[0]
        code = (error.get("extensions") or {}).get("code")
        if code == "UNEXPECTED":
            raise wire.Lost("Buffer had a problem of its own.")
        raise (Missing if code == "NOT_FOUND" else wire.Refused)(f"Buffer answered {status}. {error.get('message', 'It gave no reason.')}"[:400])
    return data["data"]


def channels(key):
    """Every TikTok account connected to this Buffer key."""
    found = _ask(key, "query { account { organizations { id } } }")["account"]["organizations"]
    return [row for org in found for row in _channels(key, org["id"])]


def _channels(key, organization):
    rows = _ask(key, "query($input: ChannelsInput!) { channels(input: $input) { id name service isDisconnected isLocked isQueuePaused } }",
                input=dict(organizationId=organization))["channels"]
    return [dict(row, organization_id=organization) for row in rows if row["service"] == "tiktok"]


def account(key, name=None):
    found = [c for c in channels(key) if name in (None, c["name"])]
    if len(found) != 1:
        names = ", ".join(c["name"] for c in found)
        raise wire.Refused(f"Buffer has more than one TikTok account: {names}. Add --account with its name." if found else
                           "Buffer has no matching TikTok account. Connect it on Buffer's Channels page first.")
    return dict(id=found[0]["id"], name=found[0]["name"], organization_id=found[0]["organization_id"])


def request(post, release, account, asset="<uploaded video>"):
    """Exactly what Buffer receives after the file."""
    video = dict(id=asset, metadata=dict(thumbnailOffset=post["cover_ms"]))
    out = dict(channelId=account["id"], text=post["text"], schedulingType="automatic", assets=[dict(video=video)],
               metadata=dict(tiktok=dict(isAiGenerated=post["ai_label"])),
               mode={"draft": "addToQueue", "at": "customScheduled", "now": "shareNow"}[release["mode"]],
               saveToDraft=release["mode"] == "draft")
    if release["mode"] == "at":
        out["dueAt"] = release["at"]
    return out


def ready(manifest):
    key, want = accounts.fetch("tiktok"), manifest["account"]
    found = next((c for c in _channels(key, want["organization_id"]) if c["id"] == want["id"]), None)
    if not found:
        raise wire.Refused(f"The TikTok account you approved, {want['name']}, is no longer in Buffer.")
    if found["isDisconnected"] or found["isLocked"]:
        raise wire.Refused(f"Buffer has lost its connection to {want['name']}. Reconnect it on Buffer's Channels page.")
    if found["isQueuePaused"] and manifest["release"]["mode"] != "draft":
        raise wire.Refused(f"The Buffer queue for {want['name']} is paused. Resume it in Buffer.")
    return key


def _upload(video, key, organization):
    size = video.stat().st_size
    if size > LIMIT:
        raise wire.Refused("The cut is over 100 MB. Export a smaller one.")
    def coded(text):
        return base64.b64encode(text.encode()).decode()
    try:
        with video.open("rb") as file:
            status, _, body = wire.call("POST", UPLOADS, {
                "Authorization": f"Bearer {key}", "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream",
                "Content-Length": str(size), "Upload-Length": str(size),
                "Upload-Metadata": f"filename {coded('cut.mp4')},organizationId {coded(organization)}"}, file, timeout=300)
    except wire.Lost as exc:
        raise wire.Refused(f"{exc} The file didn't finish uploading and nothing was posted.") from None
    asset = wire.parsed(body)
    if status not in (200, 201) or asset.get("status") != "ready" or not asset.get("id"):
        why = "The key needs the assets:write permission." if status == 403 else asset.get("error") or body[:200].decode("utf-8", "replace")
        raise wire.Refused(f"Buffer didn't accept the file ({status}). {why}")
    return asset["id"]


def send(manifest, video, key, record, save):
    if record.get("asset_id"):  # A post may already exist for this file. Never create a second one here.
        return look(record, manifest)
    asset = _upload(video, key, manifest["account"]["organization_id"])
    save(asset_id=asset, asset_at=datetime.now(timezone.utc).strftime(CLOCK))  # Written before the post is asked for.
    made = _ask(key, "mutation($input: CreatePostInput!) { createPost(input: $input) { __typename "
                     "... on PostActionSuccess { post { " + POST + " } } ... on MutationError { message } } }",
                input=request(manifest["post"], manifest["release"], manifest["account"], asset)).get("createPost") or {}
    if made.get("post"):
        return _state(made["post"], manifest)
    if made.get("message") and made["__typename"] not in ("UnexpectedError", "RestProxyError"):
        raise wire.Refused(f"Buffer refused the post. {made['message']}"[:400])
    raise wire.Lost("Buffer's answer didn't say whether the post was made.")


def _state(post, manifest):
    number = re.search(r"/video/(\d+)", post.get("externalLink") or "")
    out = dict(provider_post_id=post["id"], platform_post_id=number[1] if number else None, permalink=post.get("externalLink"),
               state={"draft": "draft", "scheduled": "queued", "needs_approval": "queued", "sending": "sending",
                      "sent": "published", "error": "failed"}.get(post["status"], "uncertain"))
    if out["state"] == "published":
        out["published_at"] = post.get("sentAt")
    if out["state"] == "failed":
        out["note"] = f"TikTok didn't take the post. {(post.get('error') or {}).get('message', 'Buffer gave no reason.')}"[:400]
    elif post.get("text") != manifest["post"]["text"]:
        out["note"] = "Buffer doesn't show the caption and hashtags that were approved. Check the post on TikTok."
    return out


def look(record, manifest, video=None):
    """Read the post back. If the reply was lost, find the post by the file it carries. Buffer has no duplicate check of its own."""
    key = accounts.fetch("tiktok")
    if record.get("provider_post_id"):
        try:
            return _state(_ask(key, "query($input: PostInput!) { post(input: $input) { " + POST + " } }",
                               input=dict(id=record["provider_post_id"]))["post"], manifest)
        except Missing:
            return dict(state="cancelled", note="The post is no longer in Buffer.")
    if not record.get("asset_id"):
        raise wire.Lost(MISSING)
    since = datetime.strptime(record["asset_at"], CLOCK).replace(tzinfo=timezone.utc) - timedelta(minutes=5)
    rows = _ask(key, "query($input: PostsInput!) { posts(first: 50, input: $input) { edges { node { " + POST + " } } } }",
                input=dict(organizationId=manifest["account"]["organization_id"],
                           filter=dict(channelIds=[manifest["account"]["id"]], createdAt=dict(start=since.strftime(CLOCK)))))
    found = [e["node"] for e in rows["posts"]["edges"] if any(a.get("id") == record["asset_id"] for a in e["node"]["assets"])]
    if len(found) != 1:
        raise wire.Lost(MISSING if not found else "Buffer has more than one post with this file. Sort it out in Buffer.")
    return _state(found[0], manifest)
