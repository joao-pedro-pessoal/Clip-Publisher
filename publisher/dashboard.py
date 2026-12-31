"""Authenticated loopback-only review dashboard, separate from the public site."""
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .inbox import ROOT
from .queue import Conflict

STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": (STATIC / "index.html", "text/html; charset=utf-8"),
    "/app.js": (STATIC / "app.js", "text/javascript; charset=utf-8"),
    "/style.css": (STATIC / "style.css", "text/css; charset=utf-8"),
    "/logo.svg": (ROOT / "web/logo.svg", "image/svg+xml"),
}


def byte_range(header, size):
    match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", header)
    if not match or not any(match.groups()):
        raise ValueError
    start, end = match.groups()
    if not start:
        return max(0, size - int(end)), size - 1
    return int(start), min(int(end), size - 1) if end else size - 1


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep private filenames and request data out of logs.

    def end_headers(self):
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                         "object-src 'none'; form-action 'none'")
        super().end_headers()

    def reply(self, status, data=b"", mime="application/json; charset=utf-8", **headers):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.reply(403)
            return False
        actual = self.headers.get("Authorization", "").encode("latin-1")
        if not hmac.compare_digest(actual, self.server.auth):
            self.reply(401, WWW_Authenticate='Basic realm="Clip Publisher", charset="UTF-8"')
            return False
        return True

    def video(self, sha):
        try:
            path = self.server.queue.media_path(sha)
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError
            source = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb")
        except OSError:
            return self.reply(404)
        with source:
            if hashlib.file_digest(source, "sha256").hexdigest() != sha:
                return self.reply(409)
            size = os.fstat(source.fileno()).st_size
            start, end = 0, size - 1
            partial = "Range" in self.headers
            if partial:
                try:
                    start, end = byte_range(self.headers["Range"], size)
                    if start > end:
                        raise ValueError
                except ValueError:
                    return self.reply(416, Content_Range=f"bytes */{size}")
            self.send_response(206 if partial else 200)
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            source.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = source.read(min(remaining, 64 * 1024))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)

    def do_GET(self):
        if not self.authorized():
            return
        if self.path in ASSETS:
            path, mime = ASSETS[self.path]
            return self.reply(200, path.read_bytes(), mime)
        if self.path == "/api/queue":
            return self.update()
        match = re.fullmatch("/video/([a-f0-9]{64})", self.path)
        if match:
            return self.video(match[1])
        self.reply(404)

    def do_POST(self):
        if not self.authorized():
            return
        if self.path != "/api/review":
            return self.reply(404)
        if (self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("Content-Type") != "application/json"):
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError
            obj = json.loads(self.rfile.read(size))
            if (not isinstance(obj, dict)
                    or set(obj) != {"sha256", "platform", "revision", "action"}
                    or type(obj["revision"]) is not int
                    or not all(isinstance(obj[k], str) for k in ("sha256", "platform", "action"))):
                raise ValueError
        except ValueError:
            return self.reply(400)
        self.update(obj)

    def update(self, obj=None):
        queue = self.server.queue
        try:
            queue.scan(if_changed=obj is None)
            if obj:
                queue.change(obj["sha256"], obj["platform"], obj["revision"], obj["action"])
            self.reply(200, queue.items())
        except Conflict as exc:
            self.reply(409, {"error": str(exc)})
        except (OSError, sqlite3.Error):
            self.reply(503, {"error": "Não foi possível ler a inbox ou a fila."})


def dashboard(queue, password, port=8765):
    if len(password) < 16:
        raise ValueError("Usa uma palavra-passe de pelo menos 16 caracteres.")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.auth = b"Basic " + base64.b64encode(f"review:{password}".encode())
    server.queue = queue
    return server
