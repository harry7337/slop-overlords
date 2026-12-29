"""Server-owned editing rules and editorial approval subject."""
import hashlib
import json
from urllib.parse import urlsplit
from uuid import uuid4

from . import importer, story

CREATIVE = ("theory", "interpretation")
USAGE_FIELDS = ("basis", "purpose", "evidence", "credits", "constraints")


def uid():
    return uuid4().hex


def digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def subject(episode):
    """Exclude unselected material and raw Scout floats from the signed-off data."""
    scenes = []
    for scene in episode["scenes"]:
        visual = scene["visual"]
        scenes.append({
            **{key: scene[key] for key in ("scene_id", "need_index", "narration", "claims",
                                           "source_in_ms", "source_out_ms", "usage_decision_id", "usage")},
            "asset_id": visual["asset_id"], "sha256": visual["sha256"],
            "preview_sha256": visual["receipt"]["preview_sha256"],
            "source_evidence_sha256": digest([visual["source"], visual["receipt"]]),
            **({"vertical": scene["vertical"]} if "vertical" in scene else {}),
        })
    return digest({"episode_id": episode["episode_id"], "revision": episode["revision"],
                   "destinations": episode["destinations"], "scenes": scenes,
                   **({"tone": episode["tone"]} if "tone" in episode else {})})


def asset(scene, asset_id):
    for visual in scene["alternatives"]:
        if visual["asset_id"] == asset_id:
            return visual
    raise ValueError("Select a verified clip for this shot.")


def valid_url(url):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None
                and parsed.port != 0 and url.isprintable()
                and not any(c.isspace() or c == "\\" for c in url))
    except ValueError:
        return False


def supported(claim, line):
    if claim["text"] != line:
        return False
    if claim["kind"] in CREATIVE:
        return True
    return (claim["kind"] in ("observation", "fact") and claim["review_status"] == "verified"
            and claim["sources"] and all(valid_url(s["url"]) and s["note"] for s in claim["sources"]))


def pending_rights(episode):
    return [s["scene_id"] for s in episode["scenes"] if not s["usage_decision_id"]]


def confirm_rights(episode, confirmed, reviewer):
    """Apply the creator's explicit confirmation to the displayed selections only."""
    if not confirmed or confirmed != pending_rights(episode):
        raise ValueError("Review and confirm the listed clips first.")
    for scene in episode["scenes"]:
        if scene["scene_id"] in confirmed:
            usage = scene["usage"]
            if not usage or usage["expires_at"] is not None:
                raise ValueError("Check the usage terms for each clip.")
            scene["usage_decision_id"] = uid()
            usage.update(usage_decision_id=scene["usage_decision_id"], reviewer_id=reviewer,
                         allowed_destinations=episode["destinations"])


def problems(episode, root, *, allow_pending=False):
    errors = {}
    needs = episode["topic"]["needs"]
    covered = set()
    for scene in episode["scenes"]:
        issues = []
        visual = scene["visual"]
        index = scene["need_index"]
        source = visual["source"]
        if (index in covered or source not in needs[index]["sources"]
                or source.get("eligible") is not True or source.get("status") != "imported"
                or visual not in scene["alternatives"]):
            issues.append("Choose verified footage for this shot.")
        else:
            covered.add(index)
            try:
                importer.verify(root, visual)
            except ValueError as exc:
                issues.append(str(exc))
        if not 0 <= scene["source_in_ms"] < scene["source_out_ms"] <= visual["duration_ms"]:
            issues.append("Check the clip boundaries.")
        if scene["proposal"]:
            issues.append("Accept or discard the proposed line.")
        if not scene["narration"] and visual.get("sound_ref"):
            if scene["claims"]:
                issues.append("Remove claims from original sound.")
        elif not scene["narration"]:
            issues.append("Add narration or try another line.")
        elif not scene["claims"] or not all(supported(c, scene["narration"]) for c in scene["claims"]):
            issues.append("Check the source for this factual line or write it as a theory.")
        usage = scene["usage"]
        if (not usage or usage["usage_decision_id"] != scene["usage_decision_id"]
                or usage["sha256"] != visual["sha256"]
                or usage["expires_at"] is not None or not all(usage[key] for key in USAGE_FIELDS)):
            issues.append("Complete the clip terms.")
        elif not scene["usage_decision_id"]:
            if not allow_pending:
                issues.append("Confirm the clip rights.")
        elif not usage["reviewer_id"] or usage["allowed_destinations"] != episode["destinations"]:
            issues.append("Check the clip permissions.")
        if issues:
            errors[scene["scene_id"]] = issues
    if any(n["required"] and i not in covered for i, n in enumerate(needs)):
        errors["episode"] = ["A required shot is missing."]
    return errors


FIELDS = {"asset_id", "narration", "kind", "url", "note", "basis", "purpose", "evidence",
          "credits", "constraints", "source_in_ms", "source_out_ms", "verified", "cleared"}


def save(scene, fields, episode, reviewer, root):
    if not isinstance(fields, dict) or fields.keys() != FIELDS:
        raise ValueError("Provide only the editable scene fields.")
    for key, value in fields.items():
        if key in ("verified", "cleared"):
            if type(value) is not bool:
                raise ValueError("Invalid review choice.")
        elif key in ("source_in_ms", "source_out_ms"):
            if type(value) is not int:
                raise ValueError("Use whole milliseconds.")
        elif not isinstance(value, str) or len(value) > 4000:
            raise ValueError("Use text up to 4,000 characters per field.")
        else:
            value.encode("utf-8")  # Reject unpaired surrogates before saving a revision.
            fields[key] = value.strip()
    visual = asset(scene, fields["asset_id"])
    importer.verify(root, visual)
    start, end = fields["source_in_ms"], fields["source_out_ms"]
    if not 0 <= start < end <= visual["duration_ms"]:
        raise ValueError("In must precede out and both must fit within the source.")
    creative = fields["kind"] in CREATIVE
    if not creative and fields["kind"] not in ("observation", "fact"):
        raise ValueError("Unknown claim type.")
    if fields["url"] and not valid_url(fields["url"]):
        raise ValueError("Provide an HTTPS evidence URL without credentials.")
    if not creative and fields["verified"] and not all(fields[k] for k in ("narration", "url", "note")):
        raise ValueError("Write a line and add a source and evidence note before confirming.")
    sources = []
    if fields["url"] or fields["note"]:
        sources.append({"url": fields["url"], "note": fields["note"]})
    status = "verified" if fields["verified"] else "pending"
    claim = {"text": fields["narration"], "kind": fields["kind"], "sources": sources,
             "review_status": "creative" if creative else status}
    usage = {key: fields[key] for key in USAGE_FIELDS}
    if fields["cleared"] and not all(usage.values()):
        raise ValueError("Complete all usage fields before confirming rights.")
    decision_id = uid() if fields["cleared"] else None
    usage.update(usage_decision_id=decision_id, sha256=visual["sha256"], expires_at=None,
                 reviewer_id=reviewer if decision_id else None,
                 allowed_destinations=episode["destinations"] if decision_id else [])
    if "vertical" in scene:
        settings = scene["vertical"]
        if scene["narration"] != fields["narration"] or end-start != scene["source_out_ms"]-scene["source_in_ms"]:
            settings["captions"] = None
        if visual != scene["visual"] or start != scene["source_in_ms"] or end != scene["source_out_ms"]:
            settings["marks"] = []
        if visual != scene["visual"]:
            settings.update(framing="fit", pan_x=500, pan_y=500)
    claims = [] if not fields["narration"] and visual.get("sound_ref") else [claim]
    scene.update(narration=fields["narration"], claims=claims, visual=visual,
                 source_in_ms=start, source_out_ms=end, usage=usage, usage_decision_id=decision_id)


def edit(episode, scene_id, action, fields, reviewer, root):
    scene = next((s for s in episode["scenes"] if s["scene_id"] == scene_id), None)
    if scene is None:
        raise ValueError("Unknown scene.")
    if action in ("accept", "discard"):
        if not scene["proposal"]:
            raise ValueError("No proposal to review.")
        if action == "accept":
            scene["narration"] = scene["proposal"]
            if "vertical" in scene:
                scene["vertical"]["captions"] = None
            # A generated alternative is original speculation. Never transfer a citation.
            scene["claims"] = [dict(text=scene["narration"], kind="theory",
                                    review_status="creative", sources=[])]
            scene["usage_decision_id"] = None
            if scene["usage"]:
                scene["usage"].update(usage_decision_id=None, reviewer_id=None, allowed_destinations=[])
        scene["proposal"] = None
    elif scene["proposal"]:
        raise ValueError("Resolve the proposal first.")
    elif action == "propose":
        scene["proposal"] = story.line(episode, scene, alternate=scene["narration"] == story.line(episode, scene))
    elif action == "save":
        save(scene, fields, episode, reviewer, root)
    else:
        raise ValueError("Unknown edit.")
    return scene
