"""HTTP transport: a threaded HTTP/1.1 keep-alive server in front of `api.App`.

No routing, validation or domain logic lives here. Every request is handed to
`App.handle(method, target, headers, body)`, which returns `(status, json_object_or_None)`.
The App serialises its own state changes and appends them to the journal (journal.py); the
server makes them durable (group fsync) before any response is sent, and only starts
listening after the App has rebuilt its state, so `/health` answers once ready.
"""
from __future__ import annotations

import json
import os
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from journal import Journal

MAX_BODY = 64 * 1024 * 1024
DATA_DIR = os.environ.get("DATA_DIR", "/data")


def build_app():
    """The application over the journal in DATA_DIR."""
    try:
        from api import App
    except ImportError:                      # api.py not delivered yet: serve /health only
        return HealthOnly()
    return App(Journal(os.path.join(DATA_DIR, "journal.log")))


class HealthOnly:    # pylint: disable=too-few-public-methods
    """Placeholder application used until api.py exists."""

    def handle(self, method, target, headers, body):    # pylint: disable=unused-argument
        if method == "GET" and target.split("?", 1)[0] == "/health":
            return 200, {"status": "ok"}
        return 404, {"error": {"code": "not_found", "message": "no such route"}}


class Handler(BaseHTTPRequestHandler):
    """Reads one request, asks the application, writes the JSON answer."""
    protocol_version = "HTTP/1.1"
    server_version = "exposure"
    sys_version = ""
    app = None

    def log_message(self, *args):            # silence per-request logging
        pass

    def _serve(self):
        headers = {}
        for name, value in self.headers.items():
            headers.setdefault(name.lower(), value)
        try:
            length = int(headers.get("content-length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._send(413, {"error": {"code": "validation_failed", "message": "bad body size"}},
                       close=True)
            return
        body = self.rfile.read(length) if length else b""
        if len(body) != length:
            self.close_connection = True
            return
        try:
            status, payload = self.app.handle(self.command, self.path, headers, body)
            journal = getattr(self.app, "journal", None)
            if journal is not None:
                journal.commit()      # no response leaves before what it reports is on disk
        except Exception as exc:             # pylint: disable=broad-except
            print(f"internal error: {exc!r}", file=sys.stderr, flush=True)
            status, payload = 500, {"error": {"code": "internal_error",
                                              "message": "internal error"}}
        self._send(status, payload)

    def _send(self, status, payload, close=False):
        """JSON for a dict, verbatim HTML for a str, no body for None (204)."""
        page = isinstance(payload, str)
        if page:
            data = payload.encode("utf-8")
        else:
            data = b"" if payload is None else json.dumps(payload, separators=(",", ":")).encode()
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type",
                             "text/html; charset=utf-8" if page else "application/json")
            if page:
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
        else:
            self.send_header("Content-Length", "0")
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if data and self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _serve


class Server(ThreadingHTTPServer):
    """Threaded server with a deep accept queue for 50 simultaneous requests."""
    daemon_threads = True
    request_queue_size = 512
    allow_reuse_address = True


def main():
    port = int(os.environ.get("PORT", "8080"))
    Handler.app = build_app()
    server = Server(("0.0.0.0", port), Handler)
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))     # state is already durable
    print(f"listening on {port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
