"""Serve only per-run Atlas exports through the local SSH tunnel."""

import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


DIRECTORY = Path(os.environ.get(
    "ATLAS_DIRECTORY", Path.home() / "observatorio-sismico/analytics/notebooks"
)).resolve()
FILENAME = re.compile(r"observatorio-dashboard-[0-9a-f]{32}\.html\Z")


class AtlasHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.serve_file(include_body=True)

    def do_HEAD(self):
        self.serve_file(include_body=False)

    def serve_file(self, include_body):
        name = unquote(urlsplit(self.path).path).lstrip("/")
        if not FILENAME.fullmatch(name):
            self.send_error(404)
            return
        path = DIRECTORY / name
        try:
            with path.open("rb") as source:
                size = path.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store, max-age=0")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if include_body:
                    while chunk := source.read(1024 * 1024):
                        self.wfile.write(chunk)
        except FileNotFoundError:
            self.send_error(404)

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8889), AtlasHandler).serve_forever()
