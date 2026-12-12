"""Serve a folder as if it were a website, in memory or over real HTTP.

Used by the demo, the tests and ``consentcrawl serve-fixture``. A folder maps
URL paths to files (``/docs/`` -> ``docs/index.html``). An optional
``_headers.json`` adds response headers per path, for example
``{"/docs/partners/": {"Content-Usage": "ai-use=n"}}``. ETags are content
hashes, so conditional requests behave like a real server.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

LAST_MODIFIED = "Fri, 11 Dec 2026 06:00:00 GMT"


@dataclass
class SimpleResponse:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    text: str = ""
    url: str = ""


class SiteFolder:
    def __init__(self, root: str | Path, rewrite: dict[str, str] | None = None) -> None:
        self.root = Path(root)
        self.rewrite = rewrite or {}
        hfile = self.root / "_headers.json"
        self.extra = json.loads(hfile.read_text(encoding="utf-8")) if hfile.exists() else {}

    def resolve(self, path: str) -> Path | None:
        path = unquote(path or "/")
        rel = path.lstrip("/")
        candidate = self.root / rel
        if path.endswith("/") or candidate.is_dir():
            candidate = candidate / "index.html"
        try:
            candidate.resolve().relative_to(self.root.resolve())
        except ValueError:
            return None  # path traversal
        return candidate if candidate.is_file() and candidate.name != "_headers.json" else None

    def respond(self, path: str, request_headers: dict | None = None) -> tuple[int, dict[str, str], bytes]:
        req = {k.lower(): v for k, v in (request_headers or {}).items()}
        f = self.resolve(path)
        if f is None:
            return 404, {"Content-Type": "text/plain"}, b"not found"
        body = f.read_bytes()
        for old, new in self.rewrite.items():  # e.g. point the sitemap at the local server
            body = body.replace(old.encode(), new.encode())
        etag = '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("xml"):
            ctype += "; charset=utf-8"
        headers = {"Content-Type": ctype, "ETag": etag, "Last-Modified": LAST_MODIFIED,
                   **self.extra.get(path, {})}
        if req.get("if-none-match") == etag:
            return 304, headers, b""
        return 200, headers, body


class DirectoryTransport:
    """An in-memory transport: ``{"https://docs.example": folder}``."""

    def __init__(self, sites: dict[str, str | Path]) -> None:
        self.sites = {base.rstrip("/"): SiteFolder(p) for base, p in sites.items()}
        self.log: list[tuple[str, int]] = []

    def get(self, url: str, headers: dict | None = None, timeout: float = 30) -> SimpleResponse:
        parts = urlsplit(url)
        site = self.sites.get(f"{parts.scheme}://{parts.netloc}")
        if site is None:
            raise ConnectionError(f"unknown host {parts.netloc}")
        status, hdrs, body = site.respond(parts.path or "/", headers)
        self.log.append((url, status))
        return SimpleResponse(status, hdrs, body.decode("utf-8", "replace"), url)


def serve_folder(root: str | Path, host: str = "127.0.0.1", port: int = 8008,
                 original_host: str | None = None) -> ThreadingHTTPServer:
    """Start a real HTTP server for ``root`` in a background thread and return it.

    ``original_host`` (such as ``https://docs.orbitnotes.example``) is rewritten
    to the local address in every body, so sitemap and llms.txt links work.
    """
    site = SiteFolder(root, {original_host: f"http://{host}:{port}"} if original_host else None)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            status, headers, body = site.respond(urlsplit(self.path).path, dict(self.headers))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:  # keep test output quiet
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
