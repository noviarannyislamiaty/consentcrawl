"""The crawl loop: discover, check consent, fetch politely, chunk, diff.

Every run compares what it sees with the state of the previous run and emits
a change set for the vector database:

* ``upsert`` for a new chunk or a chunk whose text changed,
* ``delete`` for a chunk whose section disappeared, whose page is gone
  (404/410), or whose page **no longer gives consent** (robots.txt now
  disallows it, a ``Content-Usage``/``Content-Signal`` now says no, or the page
  added ``noai``). Consent that is withdrawn reaches your index too.

Unchanged pages cost one conditional request (``304``) and zero embeddings.
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from .chunk import MAX_CHARS, Chunk, chunk_page
from .discovery import Scope, parse_llms_txt, parse_sitemap
from .extract import normalize_url, parse_html
from .http import Blocked, FetchError, PoliteClient, host_of
from .policy import Consent, decide
from .store import Store

log = logging.getLogger(__name__)


@dataclass
class CrawlConfig:
    start_url: str
    max_pages: int = 200
    require_explicit: bool = False
    honor_noindex: bool = True
    use_sitemap: bool = True
    use_llms_txt: bool = True
    follow_links: bool = True
    max_chars: int = MAX_CHARS


@dataclass
class Change:
    op: str                 # upsert | delete
    chunk_id: str
    url: str
    reason: str             # added | changed | section removed | page gone | consent withdrawn: ...
    chunk: Chunk | None = None

    def to_record(self) -> dict:
        rec = {"op": self.op, "id": self.chunk_id, "url": self.url, "reason": self.reason}
        if self.chunk is not None:
            rec.update(self.chunk.to_record())
            rec["op"], rec["reason"] = self.op, self.reason
        return rec


@dataclass
class PageOutcome:
    url: str
    status: str             # indexed | unchanged | skipped | gone | error
    detail: str = ""
    consent: dict | None = None
    title: str | None = None
    chunks: int = 0


@dataclass
class RunResult:
    run_id: int
    start_url: str
    started_at: str
    finished_at: str = ""
    outcomes: list[PageOutcome] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    stopped: str | None = None
    robots: dict = field(default_factory=dict)
    client_stats: dict = field(default_factory=dict)
    total_chunks: int = 0

    @property
    def stats(self) -> dict:
        count = lambda s: sum(1 for o in self.outcomes if o.status == s)  # noqa: E731
        ups = [c for c in self.changes if c.op == "upsert"]
        dels = [c for c in self.changes if c.op == "delete"]
        unchanged = self.total_chunks - len(ups)
        return {
            "pages_seen": len(self.outcomes), "indexed": count("indexed"), "unchanged": count("unchanged"),
            "skipped": count("skipped"), "gone": count("gone"), "errors": count("error"),
            "chunks_total": self.total_chunks, "upserts": len(ups), "deletes": len(dels),
            "added": sum(1 for c in ups if c.reason == "added"),
            "changed": sum(1 for c in ups if c.reason == "changed"),
            "chunks_untouched": max(0, unchanged),
            "embeddings_avoided_pct": round(100 * max(0, unchanged) / self.total_chunks, 1) if self.total_chunks else 0.0,
            "consent_withdrawn": sum(1 for c in dels if c.reason.startswith("consent withdrawn")),
            "stopped": self.stopped, **{f"http_{k}": v for k, v in self.client_stats.items()},
        }


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Crawler:
    def __init__(self, client: PoliteClient, store: Store, config: CrawlConfig,
                 now: Callable[[], str] = _now) -> None:
        self.client, self.store, self.cfg, self.now = client, store, config, now
        self.scope = Scope(normalize_url(config.start_url))

    # ---------------------------------------------------------- discovery
    def _seeds(self, robots) -> tuple[list[str], dict[str, str], dict[str, str]]:
        start = normalize_url(self.cfg.start_url)
        seeds, lastmods, llms_titles = [start], {}, {}
        host = host_of(start)
        if self.cfg.use_llms_txt:
            for loc in (f"{host}{self.scope.prefix}llms.txt", f"{host}/llms.txt"):
                if not robots.allowed(loc):
                    continue
                try:
                    r = self.client.get(loc)
                except (FetchError, Blocked):
                    break
                if r.status == 200 and "html" not in r.headers.get("content-type", ""):
                    for title, url in parse_llms_txt(r.text, loc):
                        if self.scope.contains(url):
                            seeds.append(url)
                            llms_titles[url] = title
                    break
        if self.cfg.use_sitemap:
            queue = list(robots.sitemaps) or [f"{host}/sitemap.xml"]
            seen = set()
            while queue and len(seen) < 20:
                sm = queue.pop(0)
                if sm in seen or not robots.allowed(sm):
                    continue
                seen.add(sm)
                try:
                    r = self.client.get(sm)
                except (FetchError, Blocked):
                    continue
                if r.status != 200:
                    continue
                pages, nested = parse_sitemap(r.text)
                queue.extend(nested)
                for e in pages:
                    if self.scope.contains(e.url):
                        seeds.append(e.url)
                        if e.lastmod:
                            lastmods[e.url] = e.lastmod
        return list(dict.fromkeys(seeds)), lastmods, llms_titles

    # ---------------------------------------------------------------- run
    def run(self) -> RunResult:
        started = self.now()
        run_id = self.store.start_run(self.cfg.start_url, started)
        result = RunResult(run_id, self.cfg.start_url, started)
        try:
            robots = self.client.robots(self.cfg.start_url)
        except Exception as exc:  # pragma: no cover - client already guards this
            result.stopped = f"robots.txt: {exc}"
            return self._finish(result)
        result.robots = {"status": robots.status, "content_signal": robots.content_signals(),
                         "crawl_delay": robots.crawl_delay(), "sitemaps": robots.sitemaps}

        seeds, lastmods, _ = self._seeds(robots)
        # Re-check every page indexed before, so deletions are noticed even when
        # nothing links to them any more.
        seeds += [row["url"] for row in self.store.pages() if self.scope.contains(row["url"])]
        seeds = list(dict.fromkeys(seeds))
        queue, queued = deque(seeds), set(seeds)
        visited: set[str] = set()
        try:
            while queue and len(visited) < self.cfg.max_pages:
                url = queue.popleft()
                if url in visited:
                    continue
                visited.add(url)
                outcome, links = self._visit(url, robots, lastmods.get(url), result)
                result.outcomes.append(outcome)
                if self.cfg.follow_links:
                    for link in links:
                        if link not in queued and self.scope.contains(link):
                            queued.add(link)
                            queue.append(link)
        except Blocked as exc:
            result.stopped = f"{exc}" + (f" (Retry-After: {exc.retry_after})" if exc.retry_after else "")
            log.warning("crawl stopped: %s", result.stopped)

        # Pages we knew about that robots.txt now forbids, even if no link led there this time.
        if not result.stopped:
            for row in self.store.pages():
                url = row["url"]
                if url in visited or not self.scope.contains(url):
                    continue
                consent = decide(url, robots, require_explicit=self.cfg.require_explicit,
                                 honor_noindex=self.cfg.honor_noindex)
                if not consent.ok:
                    self._withdraw(url, consent, result)
                    result.outcomes.append(PageOutcome(url, "skipped", "; ".join(consent.reasons), consent.to_dict()))
        return self._finish(result)

    def _finish(self, result: RunResult) -> RunResult:
        self.store.commit()
        result.finished_at = self.now()
        result.client_stats = dict(self.client.stats)
        result.total_chunks = len(self.store.all_chunks())
        self.store.finish_run(result.run_id, result.finished_at, result.stats)
        return result

    # -------------------------------------------------------------- pages
    def _withdraw(self, url: str, consent: Consent, result: RunResult) -> None:
        old = self.store.chunks_for(url)
        reason = "consent withdrawn: " + "; ".join(consent.reasons)
        for cid in sorted(old):
            result.changes.append(Change("delete", cid, url, reason))
            self.store.delete_chunk(cid)
        if self.store.page(url) is not None:
            self.store.delete_page(url)

    def _gone(self, url: str, status: int, result: RunResult) -> None:
        for cid in sorted(self.store.chunks_for(url)):
            result.changes.append(Change("delete", cid, url, f"page gone (HTTP {status})"))
            self.store.delete_chunk(cid)
        self.store.delete_page(url)

    def _visit(self, url: str, robots, lastmod: str | None, result: RunResult) -> tuple[PageOutcome, list[str]]:
        pre = decide(url, robots, require_explicit=self.cfg.require_explicit, honor_noindex=self.cfg.honor_noindex)
        if not pre.ok:
            self._withdraw(url, pre, result)
            return PageOutcome(url, "skipped", "; ".join(pre.reasons), pre.to_dict()), []

        prev = self.store.page(url)
        try:
            r = self.client.get(url, etag=prev["etag"] if prev else None,
                                last_modified=prev["last_modified"] if prev else None)
        except FetchError as exc:
            return PageOutcome(url, "error", str(exc)), []

        if r.status in (404, 410):
            self._gone(url, r.status, result)
            return PageOutcome(url, "gone", f"HTTP {r.status}"), []
        if r.not_modified and prev is not None:
            # Same bytes as last time. Robots-level consent was re-checked above;
            # page-level signals live in the unchanged HTML, so they still hold.
            self.store.upsert_page(url, run_id=result.run_id, consent=pre.to_dict(), fetched_at=self.now())
            n = len(self.store.chunks_for(url))
            links = json.loads(prev["links"]) if prev["links"] else []
            return PageOutcome(url, "unchanged", "304 Not Modified", pre.to_dict(), prev["title"], n), links
        if r.status != 200:
            return PageOutcome(url, "error", f"HTTP {r.status}"), []
        if not r.is_html:
            return PageOutcome(url, "skipped", f"not HTML ({r.headers.get('content-type')})"), []

        page = parse_html(r.text, url)
        final = decide(url, robots, headers=r.headers, meta_robots=page.meta_robots,
                       require_explicit=self.cfg.require_explicit, honor_noindex=self.cfg.honor_noindex)
        links = page.links
        if not final.ok:
            self._withdraw(url, final, result)
            return PageOutcome(url, "skipped", "; ".join(final.reasons), final.to_dict(), page.title), links
        if page.canonical and page.canonical != url and self.scope.contains(page.canonical):
            # A duplicate of another page: let the canonical one carry the chunks.
            self._withdraw(url, Consent("denied", "refused", [f"duplicate of {page.canonical}"], {}), result)
            return PageOutcome(url, "skipped", f"canonical is {page.canonical}", final.to_dict(), page.title), \
                links + [page.canonical]

        fetched_at = self.now()
        extra = {"fetched_at": fetched_at, "lastmod": lastmod, "lang": page.lang,
                 "consent": final.decision + "/" + final.basis, "consent_signals": final.signals}
        new = {c.id: c for c in chunk_page(page, url, extra, self.cfg.max_chars)}
        old = self.store.chunks_for(url)
        for cid, c in new.items():
            if cid not in old:
                result.changes.append(Change("upsert", cid, url, "added", c))
                self.store.put_chunk(c)
            elif old[cid].content_hash != c.content_hash:
                result.changes.append(Change("upsert", cid, url, "changed", c))
                self.store.put_chunk(c)
            elif old[cid].metadata.get("consent") != c.metadata.get("consent"):
                self.store.put_chunk(c)  # metadata-only refresh; text unchanged, no re-embedding
        for cid in sorted(set(old) - set(new)):
            result.changes.append(Change("delete", cid, url, "section removed"))
            self.store.delete_chunk(cid)

        self.store.upsert_page(url, title=page.title, etag=r.headers.get("etag"),
                               last_modified=r.headers.get("last-modified"),
                               page_hash=hashlib.sha256(r.text.encode()).hexdigest()[:16], lastmod=lastmod,
                               consent=final.to_dict(), status="indexed", fetched_at=fetched_at,
                               run_id=result.run_id, description=page.description, links=links)
        return PageOutcome(url, "indexed", f"{len(new)} chunks", final.to_dict(), page.title, len(new)), links
