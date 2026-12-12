import json

import pytest
from conftest import FakeResponse, ScriptedTransport

from consentcrawl.crawler import CrawlConfig, Crawler
from consentcrawl.demo import FIXTURES, HOST, START, crawl_version
from consentcrawl.http import PoliteClient
from consentcrawl.store import Store
from consentcrawl.transport import DirectoryTransport


def by_status(result):
    out = {}
    for o in result.outcomes:
        out.setdefault(o.status, set()).add(o.url.replace(HOST, ""))
    return out


def test_first_crawl(demo):
    r = demo.first
    s = by_status(r)
    assert s["indexed"] == {"/docs/", "/docs/install/", "/docs/sync/", "/docs/api/authentication/",
                            "/docs/api/notes/", "/docs/faq/", "/docs/changelog/", "/docs/migrate-v2/",
                            "/docs/beta/ai-summaries/"}
    assert s["skipped"] == {"/docs/partners/", "/docs/internal-roadmap/"}
    assert r.stats["upserts"] == r.stats["chunks_total"] == 27
    assert all(c.reason == "added" for c in r.changes)


def test_out_of_scope_and_disallowed_never_fetched(demo):
    seen = {o.url for o in demo.first.outcomes} | {o.url for o in demo.second.outcomes}
    assert not any("/blog/" in u or "/private/" in u for u in seen)


def test_second_crawl_delta(demo):
    r = demo.second
    s = by_status(r)
    assert s["unchanged"] == {"/docs/", "/docs/sync/", "/docs/api/authentication/", "/docs/faq/"}
    assert s["gone"] == {"/docs/migrate-v2/"}
    assert "/docs/beta/ai-summaries/" in s["skipped"]
    st = r.stats
    assert (st["added"], st["changed"], st["deletes"], st["consent_withdrawn"]) == (5, 2, 3, 2)
    assert st["chunks_total"] == 29
    assert st["chunks_untouched"] == 22
    assert st["embeddings_avoided_pct"] == pytest.approx(75.9)
    assert st["http_not_modified"] == 4


def test_change_reasons(demo):
    reasons = {(c.op, c.reason.split(":")[0], c.url.replace(HOST, "")) for c in demo.second.changes}
    assert ("delete", "consent withdrawn", "/docs/beta/ai-summaries/") in reasons
    assert ("delete", "page gone (HTTP 404)", "/docs/migrate-v2/") in reasons
    assert ("upsert", "changed", "/docs/install/") in reasons
    assert ("upsert", "added", "/docs/api/webhooks/") in reasons
    changed = [c for c in demo.second.changes if c.reason == "changed"]
    assert any("3.3" in c.chunk.text for c in changed)


def test_consent_metadata_on_chunks(demo):
    from consentcrawl.outputs import read_jsonl
    for rec in read_jsonl(demo.out_dir / "chunks.jsonl"):
        assert rec["metadata"]["consent"] == "allowed/explicit"
        assert rec["metadata"]["consent_signals"]["content-signal"] == "ai-input=yes"
        assert "/beta/" not in rec["metadata"]["source"]


def test_third_crawl_is_all_304(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    crawl_version("v2", store, "2026-12-11")
    r = crawl_version("v2", store, "2026-12-18")
    assert r.stats["upserts"] == 0 and r.stats["deletes"] == 0
    assert r.stats["embeddings_avoided_pct"] == 100.0
    assert r.stats["indexed"] == 0


def test_require_explicit_on_site_without_signals(tmp_path):
    routes = {f"{HOST}/robots.txt": FakeResponse(200, "User-agent: *\nAllow: /\n"),
              f"{HOST}/docs/": FakeResponse(200, "<html><body><main><h1>Hi</h1><p>x</p></main></body></html>",
                                            {"content-type": "text/html"})}
    for strict, expect in ((False, "indexed"), (True, "skipped")):
        client = PoliteClient(ScriptedTransport(dict(routes)), min_interval=0, sleep=lambda s: None)
        cfg = CrawlConfig(START, require_explicit=strict, use_sitemap=False, use_llms_txt=False)
        r = Crawler(client, Store(), cfg).run()
        assert {o.status for o in r.outcomes} == {expect}


def test_blocked_stops_but_keeps_state(tmp_path):
    html = "<html><body><main><h1>A</h1><p>x</p><a href='/docs/b/'>b</a></main></body></html>"
    t = ScriptedTransport({f"{HOST}/robots.txt": FakeResponse(200, "User-agent: *\nAllow: /\n"),
                           f"{HOST}/docs/": FakeResponse(200, html, {"content-type": "text/html"}),
                           f"{HOST}/docs/b/": FakeResponse(429, headers={"Retry-After": "60"})})
    store = Store()
    r = Crawler(PoliteClient(t, min_interval=0, sleep=lambda s: None), store,
                CrawlConfig(START, use_sitemap=False, use_llms_txt=False)).run()
    assert "429" in r.stopped and "Retry-After: 60" in r.stopped
    assert r.stats["chunks_total"] == 1


def test_canonical_duplicate_and_x_robots_tag():
    dup = "<html><head><link rel='canonical' href='/docs/'></head><body><main><h1>A</h1><p>x</p></main></body></html>"
    main = "<html><body><main><h1>A</h1><p>x</p><a href='/docs/copy/'>c</a><a href='/docs/n/'>n</a></main></body></html>"
    t = ScriptedTransport({f"{HOST}/robots.txt": FakeResponse(404),
                           f"{HOST}/docs/": FakeResponse(200, main, {"content-type": "text/html"}),
                           f"{HOST}/docs/copy/": FakeResponse(200, dup, {"content-type": "text/html"}),
                           f"{HOST}/docs/n/": FakeResponse(200, main, {"content-type": "text/html", "X-Robots-Tag": "noai"})})
    r = Crawler(PoliteClient(t, min_interval=0, sleep=lambda s: None), Store(),
                CrawlConfig(START, use_sitemap=False, use_llms_txt=False)).run()
    st = {o.url.replace(HOST, ""): (o.status, o.detail) for o in r.outcomes}
    assert st["/docs/"][0] == "indexed"
    assert st["/docs/copy/"] == ("skipped", f"canonical is {HOST}/docs/")
    assert st["/docs/n/"] == ("skipped", "page opts out with noai")


def test_consent_withdrawn_for_known_page_not_linked_any_more(tmp_path):
    store = Store()
    html = "<html><body><main><h1>A</h1><p>x</p></main></body></html>"
    base = {f"{HOST}/docs/": FakeResponse(200, html, {"content-type": "text/html"}),
            f"{HOST}/docs/old/": FakeResponse(200, html.replace("A", "Old"), {"content-type": "text/html"})}
    t1 = ScriptedTransport({f"{HOST}/robots.txt": FakeResponse(200, "User-agent: *\nAllow: /\n"), **base})
    cfg = CrawlConfig(START, use_sitemap=False, use_llms_txt=False)
    Crawler(PoliteClient(t1, min_interval=0, sleep=lambda s: None), store, cfg).run()  # only /docs/ is reachable
    store.upsert_page(f"{HOST}/docs/old/", title="Old")                                  # pretend we knew it
    t2 = ScriptedTransport({f"{HOST}/robots.txt": FakeResponse(200, "User-agent: *\nDisallow: /docs/old/\n"), **base})
    r = Crawler(PoliteClient(t2, min_interval=0, sleep=lambda s: None), store, cfg).run()
    assert any(o.url.endswith("/docs/old/") and o.status == "skipped" for o in r.outcomes)
    assert all(not u.endswith("/docs/old/") for u, _ in t2.calls)   # never fetched again


def test_robots_unreachable_fetches_nothing():
    t = ScriptedTransport({f"{HOST}/robots.txt": FakeResponse(503)})
    r = Crawler(PoliteClient(t, min_interval=0, sleep=lambda s: None), Store(), CrawlConfig(START)).run()
    assert r.stats["indexed"] == 0
    assert [u for u, _ in t.calls] == [f"{HOST}/robots.txt"]
