import pytest
from conftest import FakeResponse, ScriptedTransport

from consentcrawl.http import Blocked, FetchError, PoliteClient

ROBOTS = "https://x.example/robots.txt"


def client(routes, clock, **kw):
    t = ScriptedTransport(routes)
    return PoliteClient(t, sleep=clock.sleep, clock=clock, **kw), t


def test_throttle_between_requests(clock):
    c, t = client({"https://x.example/a": FakeResponse(200, "a")}, clock, min_interval=2)
    c.get("https://x.example/a")
    c.get("https://x.example/a")
    assert clock.sleeps == [2.0]
    assert t.calls[0][1]["User-Agent"].startswith("ConsentCrawl/")


def test_crawl_delay_raises_interval(clock):
    c, _ = client({ROBOTS: FakeResponse(200, "User-agent: *\nCrawl-delay: 7\n"),
                   "https://x.example/a": FakeResponse(200, "a")}, clock, min_interval=2)
    c.robots("https://x.example/a")
    c.get("https://x.example/a")
    assert clock.sleeps == [7.0]


def test_retry_then_success(clock):
    c, _ = client({"https://x.example/a": [ConnectionError("reset"), FakeResponse(502), FakeResponse(200, "ok")]},
                  clock, min_interval=0, backoff=1)
    assert c.get("https://x.example/a").text == "ok"
    assert clock.sleeps == [1.0, 2.0]
    assert c.stats["retries"] == 2


def test_gives_up(clock):
    c, _ = client({"https://x.example/a": FakeResponse(500)}, clock, min_interval=0, max_retries=2, backoff=1)
    with pytest.raises(FetchError):
        c.get("https://x.example/a")


@pytest.mark.parametrize("status", [403, 429, 503])
def test_stop_statuses_keep_retry_after(clock, status):
    c, t = client({"https://x.example/a": FakeResponse(status, headers={"Retry-After": "120"})}, clock, min_interval=0)
    with pytest.raises(Blocked) as exc:
        c.get("https://x.example/a")
    assert exc.value.retry_after == "120"
    assert len(t.calls) == 1   # no hammering


def test_conditional_request_and_304(clock):
    c, t = client({"https://x.example/a": FakeResponse(304, headers={"ETag": '"v1"'})}, clock, min_interval=0)
    r = c.get("https://x.example/a", etag='"v1"', last_modified="Fri, 11 Dec 2026 06:00:00 GMT")
    assert r.not_modified and r.text == ""
    assert t.calls[0][1]["If-None-Match"] == '"v1"'
    assert t.calls[0][1]["If-Modified-Since"].startswith("Fri")
    assert c.stats["not_modified"] == 1


def test_robots_status_handling(clock):
    c, _ = client({ROBOTS: FakeResponse(404)}, clock, min_interval=0)
    assert c.robots("https://x.example/").status == "missing"
    c, _ = client({ROBOTS: FakeResponse(500)}, clock, min_interval=0, max_retries=0)
    assert c.robots("https://x.example/").status == "unreachable"
    c, _ = client({ROBOTS: FakeResponse(403)}, clock, min_interval=0)
    r = c.robots("https://x.example/")
    assert r.status == "unreachable" and not r.allowed("https://x.example/a")


def test_robots_fetched_once_per_host(clock):
    c, t = client({ROBOTS: FakeResponse(200, "User-agent: *\nAllow: /\n")}, clock, min_interval=0)
    c.robots("https://x.example/a")
    c.robots("https://x.example/b")
    assert [u for u, _ in t.calls].count(ROBOTS) == 1
