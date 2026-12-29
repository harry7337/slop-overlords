"""Connected accounts. Secrets live in the macOS Keychain. Only names and IDs are written to disk."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
import subprocess
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from . import wire

SERVICE = "scout-publisher"
CONSENT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
# Upload, and read back the result. Neither scope can delete or edit a video.
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def keep(name, secret):
    """The secret goes in on stdin, so it never appears in the process list."""
    coded = base64.urlsafe_b64encode(secret.encode()).decode()
    subprocess.run(["security", "-i"], input=f"add-generic-password -U -s {SERVICE} -a {name} -w {coded}\n",
                   text=True, capture_output=True, timeout=30)
    if fetch(name) != secret:
        raise ValueError("The macOS Keychain didn't save the key. Unlock it and try again.")


def fetch(name):
    found = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", name, "-w"],
                           text=True, capture_output=True, timeout=30)
    if found.returncode:
        raise ValueError(f"No saved sign-in for {name}. Run ./publisher connect first.")
    return base64.urlsafe_b64decode(found.stdout.strip()).decode()


def _form(url, **fields):
    status, _, body = wire.call("POST", url, {"Content-Type": "application/x-www-form-urlencoded"}, urlencode(fields).encode())
    data = wire.parsed(body)
    if status != 200:
        if data.get("error") == "invalid_grant":
            raise wire.Refused("Google has signed Scout out. Run ./publisher connect youtube again. If this happens every week, "
                               "set the Google app's publishing status to In production.")
        raise wire.Refused(f"Google refused the sign-in ({data.get('error', status)}).")
    return data


def google_token():
    client = json.loads(fetch("youtube"))
    return _form(TOKEN, client_id=client["id"], client_secret=client["secret"], grant_type="refresh_token",
                 refresh_token=client["refresh"])["access_token"]


def google_sign_in(client_file, show=webbrowser.open, wait=300):
    """The creator signs in on Google's own page. Only a one-time code comes back, to this Mac."""
    try:
        client = json.loads(client_file.read_text(encoding="utf-8"))["installed"]
        client_id, client_secret = client["client_id"], client["client_secret"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("Use the JSON file Google gives you for a client of type Desktop app.") from None
    verifier, state, got = secrets.token_urlsafe(64), secrets.token_urlsafe(24), {}

    class Reply(BaseHTTPRequestHandler):
        def do_GET(self):
            answer = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            good = secrets.compare_digest(answer.get("state", ""), state)
            if good:
                got.update(answer)
            self.send_response(200 if good else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"You can close this tab and go back to Scout." if good else b"This link isn't from Scout.")

        def log_message(self, *args):
            pass  # The address holds the one-time code.

    with HTTPServer(("127.0.0.1", 0), Reply) as server:
        back, server.timeout = f"http://127.0.0.1:{server.server_port}", 1
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        show(CONSENT + "?" + urlencode(dict(client_id=client_id, redirect_uri=back, response_type="code", scope=SCOPES, state=state,
                                            code_challenge=challenge, code_challenge_method="S256", access_type="offline", prompt="consent")))
        end = time.monotonic() + wait
        while not got and time.monotonic() < end:
            server.handle_request()
    if "code" not in got:
        raise ValueError("Google didn't confirm the sign-in. Run the command again.")
    data = _form(TOKEN, client_id=client_id, client_secret=client_secret, code=got["code"], code_verifier=verifier,
                 grant_type="authorization_code", redirect_uri=back)
    if not set(SCOPES.split()) <= set(data.get("scope", "").split()) or not data.get("refresh_token"):
        raise ValueError("Tick both YouTube permissions on Google's page, then run the command again.")
    keep("youtube", json.dumps(dict(id=client_id, secret=client_secret, refresh=data["refresh_token"])))
    return data["access_token"]
