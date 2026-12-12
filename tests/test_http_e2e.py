"""End to end over real HTTP: requests -> local server -> crawler."""
import socket

import pytest

requests = pytest.importorskip("requests")

from consentcrawl.crawler import CrawlConfig, Crawler  # noqa: E402
from consentcrawl.demo import FIXTURES, HOST  # noqa: E402
from consentcrawl.http import PoliteClient  # noqa: E402
from consentcrawl.store import Store  # noqa: E402
from consentcrawl.transport import serve_folder  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_real_http_crawl_and_recrawl():
    port = free_port()
    server = serve_folder(FIXTURES / "orbit_v1", port=port, original_host=HOST)
    try:
        session = requests.Session()
        session.trust_env = False  # talk to localhost directly, never through a proxy
        base = f"http://127.0.0.1:{port}"
        store = Store()
        cfg = CrawlConfig(f"{base}/docs/")
        first = Crawler(PoliteClient(session, min_interval=0, sleep=lambda s: None), store, cfg).run()
        assert first.stats["indexed"] == 9      # same as the in-memory demo
        assert first.stats["skipped"] == 2      # Content-Usage header + noai meta, over the wire
        second = Crawler(PoliteClient(session, min_interval=0, sleep=lambda s: None), store, cfg).run()
        assert second.stats["upserts"] == 0
        assert second.stats["http_not_modified"] == second.stats["unchanged"] == 9
    finally:
        server.shutdown()
