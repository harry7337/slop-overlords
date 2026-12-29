"""Append-only episode snapshots with optimistic concurrency and local review records."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone

from scout.engine import Scout
from . import editor, evaluate, excerpts, heart, importer, picker, roughcut, story, vertical
from .editor import uid


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root, report_path, reviewer):
        self.root = root
        self.library = report_path.parent
        self.report = importer.read_report(report_path)
        self.picker = picker.load(report_path, self.report)
        self.evaluation = evaluate.Evaluation(self.library / "evaluation.json")
        self.reviewer = reviewer
        self.run_id = uid()
        self.preview_lock = threading.Lock()
        self.clip_lock = threading.Lock()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS revisions(
                    episode_id TEXT, revision INTEGER, body TEXT, PRIMARY KEY(episode_id, revision));
                CREATE TABLE IF NOT EXISTS approvals(
                    episode_id TEXT, revision INTEGER, body TEXT, PRIMARY KEY(episode_id, revision));
                CREATE TABLE IF NOT EXISTS excerpts(
                    shot_key TEXT PRIMARY KEY, checksum TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS selections(
                    evaluation_id TEXT, item_id TEXT, body TEXT, PRIMARY KEY(evaluation_id, item_id));
                CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, body TEXT);
                CREATE TABLE IF NOT EXISTS usage(
                    attempt_id TEXT, unit TEXT, body TEXT, PRIMARY KEY(attempt_id, unit));
                CREATE TABLE IF NOT EXISTS sessions(
                    session_id TEXT PRIMARY KEY, episode_id TEXT, revision INTEGER, active_ms INTEGER);
            """)
            for topic in self.report["topics"]:
                self.event(db, "topic_screened", topic_id=topic["id"],
                           status=topic["status"], reason=topic["reason"])
                for need in topic["needs"]:
                    if need["required"] and not need["covered"]:
                        self.event(db, "shot_missing", topic_id=topic["id"], reason=need["label"])

    @contextmanager
    def transaction(self, write=True):
        db = sqlite3.connect(self.root / "studio.sqlite3", timeout=10)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    def event(self, db, kind, **details):
        row = dict(event_id=uid(), producer="studio", event_type=kind, run_id=self.run_id,
                   occurred_at=now(), **details)
        db.execute("INSERT INTO events VALUES (?,?)", (row["event_id"], json.dumps(row)))

    def usage(self, db, episode, operation, quantity, unit):
        row = dict(attempt_id=uid(), provider="local", operation=operation, quantity=quantity,
                   unit=unit, occurred_at=now(), estimated_usd="0", billed_usd="0",
                   episode_id=episode["episode_id"], revision=episode["revision"], run_id=self.run_id)
        db.execute("INSERT INTO usage VALUES (?,?,?)", (row["attempt_id"], unit, json.dumps(row)))

    def choose(self, evaluation_id, item_id, shot):
        """Turn an idea from a finished rating round into a reference-only Scout topic."""
        item = next((x for x in self.evaluation.favourites()
                     if x["item_id"] == item_id and x["evaluation_id"] == evaluation_id), None)
        if not item or any(t["id"] == item_id for t in self.report["topics"]):
            raise ValueError("Choose an available story from a finished rating round.")
        if (not isinstance(shot, str) or not 1 <= len(shot.strip()) <= 240
                or picker.ADULT.search(shot) or not editor.valid_url(item["url"])):
            raise ValueError("Describe one non-adult shot in up to 240 characters.")
        link = dict(type="reference", url=item["url"], title="Viewer question", note=item["text"] or item["title"])
        brief = dict(id=item_id, title=item["title"], work=item["work"] or "Viewer question",
                     needs=[dict(label=shot.strip(), kind="scene", links=[link])])
        topic = Scout(self.root, offline=True).run({"topics": [brief]})["topics"][0]
        with self.transaction() as db:
            row = db.execute("INSERT OR IGNORE INTO selections VALUES (?,?,?)",
                             (evaluation_id, item_id, json.dumps(topic)))
            if not row.rowcount:
                raise Conflict("This story is already on your shortlist. Reload to see it.")
            self.event(db, "shot_missing", topic_id=item_id, reason=shot.strip())
        return {"topic_id": item_id}

    def unchoose(self, data):
        if data.keys() != excerpts.TARGET:
            raise ValueError("Choose a story from your ratings.")
        with self.transaction() as db:
            report, _ = self._topics(db)
            key = excerpts.target(report, data)
            topic = next(t for t in report["topics"] if t["id"] == data["topic_id"])
            if not topic.get("chosen"):
                raise ValueError("Only stories added from your ratings can be returned.")
            if db.execute("SELECT 1 FROM excerpts WHERE shot_key=?", (key,)).fetchone():
                raise Conflict("Detach the clip before returning this idea.")
            db.execute("DELETE FROM selections WHERE evaluation_id=? AND item_id=?",
                       (topic["evaluation_id"], topic["id"]))
        return {"returned": True}

    def _topics(self, db):
        report = deepcopy(self.report)
        seen = {t["id"] for t in report["topics"]}
        remaining = []
        favourites = self.evaluation.favourites()
        if not favourites:
            return report, remaining
        chosen = dict(db.execute("SELECT item_id,body FROM selections WHERE evaluation_id=? ORDER BY rowid DESC",
                                 (favourites[0]["evaluation_id"],)))
        ids = {item["item_id"] for item in favourites}
        for item_id, body in chosen.items():
            if item_id in ids and item_id not in seen:
                report["topics"].append(dict(json.loads(body), chosen=True, evaluation_id=favourites[0]["evaluation_id"]))
        for item in favourites:
            if item["item_id"] in seen:
                continue
            if item["item_id"] not in chosen:
                remaining.append(item)
        return report, remaining

    def _clip(self, db, key):
        row = db.execute("SELECT checksum,body FROM excerpts WHERE shot_key=?", (key,)).fetchone()
        if not row:
            return None
        receipt = json.loads(row[1])
        if editor.digest(receipt) != row[0] or receipt["shot_key"] != key:
            raise ValueError("The private clip receipt changed.")
        clip = excerpts.visual(receipt)
        importer.verify(self.root, clip)
        return clip

    def attach(self, data):
        if not isinstance(data.get("page_url"), str) or not editor.valid_url(data["page_url"]):
            raise ValueError("Provide an HTTPS evidence URL without credentials.")
        # Keep FFmpeg outside the transaction. Compare again before committing
        # in case a second studio process supplied this shot in the meantime.
        with self.clip_lock:
            with self.transaction(False) as db:
                key = excerpts.target(self._topics(db)[0], data)
                before = db.execute("SELECT checksum FROM excerpts WHERE shot_key=?", (key,)).fetchone()
                try:
                    previous = self._clip(db, key)
                except ValueError:
                    previous = None  # A damaged file needs a fresh verified import.
                if previous:
                    raise Conflict("This shot already has a clip. Reload before changing it.")
            receipt = excerpts.prepare(self.root, data, self.reviewer)
            with self.transaction() as db:
                excerpts.target(self._topics(db)[0], data)
                if db.execute("SELECT checksum FROM excerpts WHERE shot_key=?", (key,)).fetchone() != before:
                    raise Conflict("Another window changed this clip. Reload the shortlist.")
                db.execute("INSERT OR REPLACE INTO excerpts VALUES (?,?,?)",
                           (key, editor.digest(receipt), json.dumps(receipt)))
                self.event(db, "excerpt_attached", topic_id=data["topic_id"], shot_key=key,
                           asset_id=receipt["asset_id"], cost_usd=receipt["cost_usd"])
        return {"asset_id": receipt["asset_id"]}

    def detach(self, data):
        if data.keys() != excerpts.TARGET | {"asset_id"}:
            raise ValueError("Choose one attached clip.")
        with self.transaction() as db:
            key = excerpts.target(self._topics(db)[0], data)
            row = db.execute("SELECT body FROM excerpts WHERE shot_key=?", (key,)).fetchone()
            if not row or json.loads(row[0])["asset_id"] != data["asset_id"]:
                raise Conflict("The clip changed. Reload the shortlist.")
            db.execute("DELETE FROM excerpts WHERE shot_key=?", (key,))
            self.event(db, "excerpt_detached", topic_id=data["topic_id"], shot_key=key,
                       asset_id=data["asset_id"])
        return {"detached": True}

    def _coverage(self, db, topic_id=None):
        """Overlay only locally verified receipts. Keep Scout and the picker immutable."""
        report, remaining = self._topics(db)
        clips = {}
        for topic in report["topics"]:
            if topic_id is not None and topic["id"] != topic_id:
                continue
            for index, need in enumerate(topic["needs"]):
                if not need["required"] or need["covered"]:
                    continue
                key = need["shot_key"] = excerpts.shot_key(topic, index)
                try:
                    clip = self._clip(db, key)
                except ValueError:
                    need.setdefault("errors", []).append("Private clip failed verification. Import it again.")
                    continue
                if clip:
                    clips[key] = clip
                    need["sources"].append(clip["source"])
                    need["covered"] = True
                    topic["covered"] += 1
            if not any(n.get("shot_key") in clips for n in topic["needs"]):
                continue
            if topic["covered"] != topic["required"]:
                missing = [n["label"] for n in topic["needs"] if n["required"] and not n["covered"]]
                topic["reason"] = "Missing verified footage for " + " · ".join(missing)
            else:
                topic.update(status="ready", reason="All shots covered. Review the clips and usage terms.")
        return report, clips, remaining

    def shortlist(self):
        with self.transaction(False) as db:
            report, _, remaining = self._coverage(db)
            rows = db.execute("""
                SELECT body FROM revisions JOIN
                    (SELECT episode_id, MAX(revision) revision FROM revisions GROUP BY episode_id)
                    USING (episode_id, revision) ORDER BY revisions.rowid DESC
            """)
            episodes = [{k: e[k] for k in ("episode_id", "title", "work", "revision", "topic_id")}
                        for (body,) in rows for e in [json.loads(body)]]
        picks = self.picker
        if picks:
            ready = {t["id"] for t in report["topics"] if t["status"] == "ready"}
            best = next((p["topic_id"] for p in picks["pitches"] if p["topic_id"] in ready), None)
            picks = dict(picks, ready_topic_id=best)
        return {"report": report, "episodes": episodes, "picker": picks,
                "evaluation": self.evaluation.progress(), "favourites": remaining}

    def append(self, db, episode):
        db.execute("INSERT INTO revisions VALUES (?,?,?)",
                   (episode["episode_id"], episode["revision"], json.dumps(episode)))

    def create(self, topic_id):
        with self.transaction(False) as db:
            report, clips, _ = self._coverage(db, topic_id)
        episode = importer.draft(report, topic_id, self.library, self.root, private=clips)
        episode.update(episode_id=uid(), revision=1, state="draft", created_at=now(),
                       tone=story.suggest(episode["topic"]))
        story.prefill(episode)
        files = set()
        for scene in episode["scenes"]:
            for visual in scene["alternatives"]:
                files.update((visual["private_ref"], visual["preview_ref"]))
        with self.transaction() as db:
            self.append(db, episode)
            self.usage(db, episode, "media_snapshot", sum((self.root / f).stat().st_size
                                                         for f in files), "bytes")
        return self.view(episode, None)

    def latest(self, db, episode_id):
        row = db.execute("""
            SELECT r.body, a.body FROM revisions r LEFT JOIN approvals a USING(episode_id, revision)
            WHERE episode_id=? ORDER BY revision DESC LIMIT 1
        """, (episode_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown episode.")
        return json.loads(row[0]), json.loads(row[1]) if row[1] else None

    def view(self, episode, approval):
        errors = editor.problems(episode, self.root, allow_pending=True)
        pending = editor.pending_rights(episode)
        if approval and not pending and not errors and approval["subject_sha256"] == editor.subject(episode):
            episode["state"] = "editorial_approved"
        defaults = {v["asset_id"]: story.usage_defaults(v["source"])
                    for scene in episode["scenes"] for v in scene["alternatives"]}
        return dict(episode, approval=approval, problems=errors, pending_rights=pending,
                    usage_defaults=defaults, draft_voice="Kokoro Heart", tone=story.tone(episode),
                    tones={key: t["name"] for key, t in story.TONES.items()})

    def get(self, episode_id):
        with self.transaction(False) as db:
            return self.view(*self.latest(db, episode_id))

    def preview(self, episode_id, asset_id):
        with self.transaction(False) as db:
            episode, _ = self.latest(db, episode_id)
        for scene in episode["scenes"]:
            for visual in scene["alternatives"]:
                if visual["asset_id"] == asset_id:
                    importer.verify(self.root, visual)
                    return self.root / visual["preview_ref"]
        raise ValueError("Unknown preview.")

    def narrated(self, episode_id, revision):
        def current():
            with self.transaction(False) as db:
                episode, _ = self.latest(db, episode_id)
            if type(revision) is not int or revision != episode["revision"]:
                raise Conflict("The script changed. Reload to watch the current draft.")
            return episode

        # Serialize local encodes without holding a database lock during speech synthesis.
        with self.preview_lock:
            episode = current()
            tracks = []
            for scene in episode["scenes"]:
                visual = scene["visual"]
                importer.verify(self.root, visual)
                tracks.append([visual["receipt"]["preview_sha256"], scene["source_in_ms"],
                               scene["source_out_ms"], scene["narration"], visual.get("sound_ref")])
            key = editor.digest([heart.cache_key(story.pace(episode)), episode_id, tracks])
            folder = self.root / "reviews"
            if folder.is_symlink():
                raise ValueError("Unsafe review folder.")
            folder.mkdir(mode=0o700, exist_ok=True)
            path = folder / (key + ".mp4")
            if path.is_symlink():
                raise ValueError("Unsafe review path.")
            if not path.is_file():
                roughcut.build(self.root, episode, path)
                with self.transaction() as db:
                    self.usage(db, episode, "draft_voice", sum(len(s["narration"])
                               for s in episode["scenes"]), "characters")
            current()
            return path

    def portrait(self, episode_id, revision, file):
        if file not in ("timeline", "video"):
            raise ValueError("Choose the vertical timeline or video.")
        def current():
            with self.transaction(False) as db:
                episode, _ = self.latest(db, episode_id)
            if type(revision) is not int or revision != episode["revision"]:
                raise Conflict("The draft changed. Reload to edit the current cut.")
            return episode

        with self.preview_lock:
            episode = current()
            folder = self.root / "reviews" / "vertical"
            if folder.parent.is_symlink() or folder.is_symlink():
                raise ValueError("Unsafe vertical review folder.")
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            timeline, audio, characters = vertical.plan(self.root, episode, folder)
            if characters:
                with self.transaction() as db:
                    self.usage(db, episode, "vertical_voice", characters, "characters")
            result = (vertical.render(self.root, episode, timeline, audio, folder)
                      if file == "video" else timeline)
            current()
            return result

    def change(self, episode_id, revision, approval_id, action, scene_id=None, fields=None,
               confirmed_scenes=None):
        if action == "compose":
            # Obtain measured limits without running speech in a write transaction.
            timeline = self.portrait(episode_id, revision, "timeline")
            row = next((s for s in timeline["scenes"] if s["scene_id"] == scene_id), None)
            if not row:
                raise ValueError("Unknown scene.")
            vertical.validate(fields, row["duration_ms"], row["shot_ms"])
        with self.transaction() as db:
            episode, approval = self.latest(db, episode_id)
            if (type(revision) is not int or revision != episode["revision"]
                    or approval_id != (approval and approval["approval_id"])):
                raise Conflict("Another tab changed this episode. Reload before editing.")
            if action in ("approve", "approve_with_rights"):
                if approval:
                    raise Conflict("This revision was already approved.")
                if action == "approve_with_rights":
                    editor.confirm_rights(episode, confirmed_scenes, self.reviewer)
                    episode["revision"] += 1
                    revision = episode["revision"]
                    self.append(db, episode)
                if editor.problems(episode, self.root):
                    raise ValueError("Resolve all scene checks before editorial approval.")
                approval = dict(approval_id=uid(), stage="editorial", episode_id=episode_id,
                                revision=revision, subject_sha256=editor.subject(episode),
                                reviewer_id=self.reviewer, approved_at=now())
                db.execute("INSERT INTO approvals VALUES (?,?,?)",
                           (episode_id, revision, json.dumps(approval)))
                self.event(db, "approved", episode_id=episode_id, revision=revision,
                           stage="editorial", approval_id=approval["approval_id"])
            elif action == "compose":
                scene = next(s for s in episode["scenes"] if s["scene_id"] == scene_id)
                if scene.get("proposal"):
                    raise ValueError("Resolve the suggested line before editing the vertical cut.")
                old = scene.get("vertical", vertical.DEFAULT)
                if any(fields[k] != old[k] for k in ("framing", "pan_x", "pan_y", "marks")):
                    scene["usage_decision_id"] = None
                    if scene["usage"]:
                        scene["usage"].update(usage_decision_id=None, reviewer_id=None, allowed_destinations=[])
                scene["vertical"] = fields
                episode["revision"] += 1
                self.append(db, episode)
                approval = None
            elif action == "tone":
                if not isinstance(fields, dict) or fields.keys() != {"tone"}:
                    raise ValueError("Choose one of the listed tones.")
                story.retone(episode, fields["tone"])
                episode["revision"] += 1
                self.append(db, episode)
                approval = None
            elif action == "prefill":
                if approval or revision != 1 or any(s["narration"] or s["claims"] or s["usage"]
                                                    or s["proposal"] for s in episode["scenes"]):
                    raise ValueError("Only untouched blank drafts can be filled automatically.")
                story.prefill(episode)
                episode["revision"] += 1
                self.append(db, episode)
            else:
                scene = editor.edit(episode, scene_id, action, fields, self.reviewer, self.root)
                episode["revision"] += 1
                self.append(db, episode)
                approval = None
                if action == "propose":
                    self.usage(db, episode, "propose_line", len(scene["proposal"]), "characters")
        return self.view(episode, approval)

    def review(self, episode_id, session_id=None, active_ms=0, end=False):
        """Only count activity reported by the focused editor, never time between requests."""
        with self.transaction() as db:
            episode, _ = self.latest(db, episode_id)
            revision = episode["revision"]
            if session_id is None:
                session_id = uid()
                db.execute("INSERT INTO sessions VALUES (?,?,?,0)", (session_id, episode_id, revision))
                self.event(db, "review_started", stage="editorial", session_id=session_id,
                           episode_id=episode_id, revision=revision)
            else:
                if type(active_ms) is not int or not 0 <= active_ms < 2**53 or type(end) is not bool:
                    raise ValueError("Invalid activity measurement.")
                row = db.execute("SELECT active_ms FROM sessions WHERE session_id=? AND episode_id=?",
                                 (session_id, episode_id)).fetchone()
                if not row:
                    raise ValueError("Unknown review session.")
                active_ms = max(row[0], active_ms)
                if end:
                    db.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
                    self.event(db, "review_ended", stage="editorial", session_id=session_id,
                               episode_id=episode_id, revision=revision, active_ms=active_ms)
                else:
                    db.execute("UPDATE sessions SET active_ms=? WHERE session_id=?", (active_ms, session_id))
        return {"session_id": session_id}
