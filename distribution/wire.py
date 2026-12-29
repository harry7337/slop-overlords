"""One HTTPS request. Every answer comes back, whatever its status. No answer at all raises Lost."""
import http.client
import json
import urllib.error
import urllib.request


class Refused(ValueError):
    """The service answered and nothing was posted. Safe to try again after fixing the cause."""


class Lost(OSError):
    """The connection dropped, so the service may or may not have acted."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Never carry a key to another address. YouTube also uses 308 to mean "keep going".


_OPENER = urllib.request.build_opener(_Stay)


def call(method, url, headers=None, body=None, timeout=60):
    if not url.startswith(("https://", "http://127.0.0.1:")):
        raise ValueError("Use HTTPS.")
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        try:
            reply = _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            reply = exc
        with reply:
            return reply.status if hasattr(reply, "status") else reply.code, reply.headers, reply.read()
    except (OSError, http.client.HTTPException) as exc:
        raise Lost(f"No answer from {url.split('/')[2]} ({type(exc).__name__}).") from None


def parsed(body):
    try:
        data = json.loads(body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
