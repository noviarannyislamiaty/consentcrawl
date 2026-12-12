"""A polite HTTP client built for repeat crawls.

* At least ``min_interval`` seconds between requests to a host, raised to the
  site's ``Crawl-delay`` when it asks for more.
* Conditional requests: a stored ``ETag``/``Last-Modified`` is sent back, and a
  ``304 Not Modified`` costs the site almost nothing.
* Connection errors and 500/502/504 are retried with exponential backoff.
* ``403``, ``429`` and ``503`` stop the crawl (:class:`Blocked`), keeping any
  ``Retry-After`` the site sent, because the site is asking us to back off.

The transport is injectable: anything with ``get(url, headers=, timeout=)``
that returns an object with ``status_code``, ``headers``, ``text`` and ``url``
(``requests.Session`` fits). Tests use an in-memory transport and a fake clock.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol
from urllib.parse import urlsplit

from . import PRODUCT_TOKEN, USER_AGENT
from .policy import Robots

log = logging.getLogger(__name__)

STOP_STATUSES = {403, 429, 503}
RETRY_STATUSES = {500, 502, 504}


class Blocked(RuntimeError):
    def __init__(self, message: str, retry_after: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class FetchError(RuntimeError):
    pass


class Transport(Protocol):
    def get(self, url: str, headers: dict | None = None, timeout: float = 30): ...


@dataclass
class Fetched:
    url: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    text: str = ""

    @property
    def not_modified(self) -> bool:
        return self.status == 304

    @property
    def is_html(self) -> bool:
        ctype = self.headers.get("content-type", "text/html")
        return "html" in ctype


def _lower(headers) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}


def host_of(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


class PoliteClient:
    def __init__(self, transport: Transport | None = None, *, min_interval: float = 2.0,
                 max_retries: int = 3, backoff: float = 2.0, user_agent: str = USER_AGENT,
                 token: str = PRODUCT_TOKEN, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, timeout: float = 30) -> None:
        if transport is None:
            import requests  # lazy: tests never import it

            transport = requests.Session()
        self.transport = transport
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.backoff = backoff
        self.user_agent = user_agent
        self.token = token
        self.timeout = timeout
        self._sleep, self._clock = sleep, clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, Robots] = {}
        self.stats = {"requests": 0, "not_modified": 0, "retries": 0, "bytes": 0}

    def interval_for(self, host: str) -> float:
        robots = self._robots.get(host)
        delay = robots.crawl_delay() if robots else None
        return max(self.min_interval, delay or 0.0)

    def _throttle(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            wait = self.interval_for(host) - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._clock()

    def robots(self, url: str) -> Robots:
        host = host_of(url)
        if host not in self._robots:
            try:
                resp = self._request(f"{host}/robots.txt", {})
            except (FetchError, Blocked) as exc:
                log.warning("robots.txt unreachable for %s (%s): fetching nothing", host, exc)
                self._robots[host] = Robots.unreachable(self.token)
            else:
                if 400 <= resp.status < 500:
                    self._robots[host] = Robots.missing(self.token)   # RFC 9309: 4xx = allow all
                elif resp.status == 200:
                    self._robots[host] = Robots.parse(resp.text, self.token)
                else:
                    self._robots[host] = Robots.unreachable(self.token)
        return self._robots[host]

    def get(self, url: str, *, etag: str | None = None, last_modified: str | None = None) -> Fetched:
        """Fetch ``url``; the caller is responsible for the consent check first."""
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        return self._request(url, headers)

    def _request(self, url: str, extra: dict) -> Fetched:
        host = host_of(url)
        hdrs = {"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8,*/*;q=0.5", **extra}
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle(host)
            self.stats["requests"] += 1
            try:
                resp = self.transport.get(url, headers=hdrs, timeout=self.timeout)
            except Exception as exc:  # connection reset, timeout, DNS
                last_error = exc
            else:
                status = int(resp.status_code)
                headers = _lower(getattr(resp, "headers", {}))
                if status in STOP_STATUSES:
                    raise Blocked(f"HTTP {status} from {url}; stopping as the site asked",
                                  headers.get("retry-after"))
                if status in RETRY_STATUSES:
                    last_error = FetchError(f"HTTP {status}")
                else:
                    text = "" if status == 304 else (resp.text or "")
                    self.stats["bytes"] += len(text.encode("utf-8"))
                    if status == 304:
                        self.stats["not_modified"] += 1
                    return Fetched(str(getattr(resp, "url", url) or url), status, headers, text)
            if attempt < self.max_retries:
                self.stats["retries"] += 1
                self._sleep(self.backoff * (2 ** attempt))
        raise FetchError(f"giving up on {url}: {last_error}")
