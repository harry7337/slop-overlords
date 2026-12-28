"""Run the single-creator studio on loopback only."""
import argparse
import getpass
import json
import os
import re
import secrets
import shutil
import sqlite3
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import draft
from .store import Conflict, Store
from .excerpts import MAX_REQUEST

WEB = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html"), "/studio.js": ("studio.js", "text/javascript"),
          "/vertical.js": ("vertical.js", "text/javascript"),
          "/diagram.js": ("diagram.js", "text/javascript"),
          "/studio.css": ("studio.css", "text/css"),
          "/stories": ("story.html", "text/html"), "/story.js": ("story.js", "text/javascript"),
          "/story.css": ("story.css", "text/css"),
          "/rate": ("rate.html", "text/html"), "/rate.js": ("rate.js", "text/javascript"),
          "/rate.css": ("rate.css", "text/css")}


class Server(ThreadingHTTPServer):
    def __init__(self, store, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.store = store
        self.token = secrets.token_urlsafe(32)
        self.host = "127.0.0.1:%d" % self.server_port


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep private paths out of HTTP logs.

    def headers_for(self, status, mime, size):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; media-src blob:; img-src 'self' blob:; base-uri 'none'; "
                         "object-src 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()

    def reply(self, data, status=200):
        body = json.dumps(data).encode()
        self.headers_for(status, "application/json", len(body))
        self.wfile.write(body)

    def video(self, path, mime="video/mp4"):
        with path.open("rb") as media:
            self.headers_for(200, mime, os.fstat(media.fileno()).st_size)
            shutil.copyfileobj(media, self.wfile)

    def story(self, data):
        """One change to, or picture from, an animated story. Each names the version it was looking at."""
        action, keys = data.pop("action", None), {"story", "version"}
        if action == "new" and data.keys() == {"topic", "links"}:
            if not isinstance(data["topic"], str) or not isinstance(data["links"], list) or not all(
                    isinstance(link, str) for link in data["links"]):
                raise ValueError("Send a topic and a list of links.")
            return self.reply({"story": draft.new(data["topic"], data["links"])}, 201)
        extra = {"line": {"scene_id", "cut", "text"}, "still": {"scene_id", "cut", "share"}, "cut": {"cut"},
                 "render": set(), "approve": set()}.get(action)
        if extra is None or data.keys() != keys | extra or not isinstance(data["version"], str):
            raise ValueError("Unexpected or missing story fields.")
        slug, version = data["story"], data["version"]
        if action == "still":
            return self.video(draft.still(slug, version, data["scene_id"], data["cut"], data["share"]), "image/png")
        if action == "cut":
            return self.video(draft.media(slug, version, data["cut"]))
        if action == "line":
            draft.reword(slug, version, data["scene_id"], data["cut"], data["text"])
        elif action == "render":
            draft.render(slug, version)
        else:
            draft.approve(slug, version, getpass.getuser())
        return self.reply(draft.view(slug))

    def dispatch(self):
        if (self.headers.get("Host") != self.server.host
                or self.headers.get("Origin", "http://" + self.server.host) != "http://" + self.server.host):
            return self.reply({"error": "Use the local studio address."}, 403)
        if self.command == "GET" and self.path in STATIC:
            name, mime = STATIC[self.path]
            body = (WEB / name).read_bytes()
            self.headers_for(200, mime, len(body))
            return self.wfile.write(body)
        auth = self.headers.get("Authorization", "")
        if not secrets.compare_digest(auth.encode(), ("Bearer " + self.server.token).encode()):
            return self.reply({"error": "Open the private link printed by the studio command."}, 401)

        store = self.server.store
        if self.command == "GET":
            if self.path == "/api":
                return self.reply(store.shortlist())
            if self.path == "/api/evaluation":
                return self.reply(store.evaluation.view())
            if self.path == "/api/stories":
                return self.reply(draft.listing())
            if self.path.startswith("/api/stories/"):
                return self.reply(draft.view(self.path[len("/api/stories/"):]))
            match = re.fullmatch(r"/api/([0-9a-f]{32})(?:/([0-9a-f]{32}))?", self.path)
            if match:
                episode, asset = match.groups()
                if not asset:
                    return self.reply(store.get(episode))
                return self.video(store.preview(episode, asset))
        elif self.command == "POST":
            size = int(self.headers.get("Content-Length", 0))
            limit = MAX_REQUEST if self.path == "/api/excerpt" else 256_000
            if self.headers.get_content_type() != "application/json" or not 0 < size <= limit:
                raise ValueError("Send a small JSON object.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/story":
                return self.story(data)
            if self.path == "/api/excerpt":
                return self.reply(store.attach(data), 201)
            if self.path == "/api/detach":
                return self.reply(store.detach(data))
            if self.path == "/api/choose" and data.keys() == {"evaluation_id", "item_id", "shot"}:
                return self.reply(store.choose(**data), 201)
            if self.path == "/api/unchoose":
                return self.reply(store.unchoose(data))
            if self.path == "/api/create" and data.keys() == {"topic_id"}:
                return self.reply(store.create(data["topic_id"]), 201)
            if self.path == "/api/rate" and data.keys() == {"item_id", "rating"}:
                return self.reply(store.evaluation.rate(**data))
            if not isinstance(data.get("episode_id"), str):
                raise ValueError("Missing episode ID.")
            if self.path == "/api/narrated" and data.keys() == {"episode_id", "revision"}:
                return self.video(store.narrated(**data))
            if self.path == "/api/vertical" and data.keys() == {"episode_id", "revision", "file"}:
                result = store.portrait(**data)
                return self.video(result) if data["file"] == "video" else self.reply(result)
            if self.path == "/api/review" and data.keys() <= {"episode_id", "session_id", "active_ms", "end"}:
                if "session_id" in data and not isinstance(data["session_id"], str):
                    raise ValueError("Invalid session ID.")
                return self.reply(store.review(**data))
            if self.path == "/api/change":
                keys = {"episode_id", "revision", "approval_id", "action"}
                if data.get("action") == "approve_with_rights":
                    keys.add("confirmed_scenes")
                elif data.get("action") not in ("approve", "prefill", "tone"):
                    keys.add("scene_id")
                if data.get("action") in ("save", "compose", "tone"):
                    keys.add("fields")
                if data.keys() != keys:
                    raise ValueError("Unexpected or missing edit fields.")
                return self.reply(store.change(**data))
        self.reply({"error": "Not found."}, 404)

    def do_GET(self):
        try:
            self.dispatch()
        except Conflict as exc:
            self.reply({"error": str(exc)}, 409)
        except ValueError as exc:
            self.reply({"error": str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (sqlite3.Error, OSError):
            self.reply({"error": "Private storage is unavailable. Check the studio directory and retry."}, 503)

    do_POST = do_GET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="?", default=Path("library/report.json"))
    parser.add_argument("--data", type=Path, default=Path(".studio"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the private editor in the default browser")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        store = Store(args.data.resolve(), args.report.resolve(), getpass.getuser())
        with Server(store, args.port) as server:
            link = f"http://{server.host}/#key={server.token}"
            print(f"Private studio link   {link}", flush=True)
            if args.open:
                webbrowser.open(link)
            server.serve_forever()
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
