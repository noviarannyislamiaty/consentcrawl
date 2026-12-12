"""Command line: ``consentcrawl <command>``."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from . import __version__

DEFAULT_OUT = "data/out"


def _summary(label: str, stats: dict) -> str:
    return (f"{label}: {stats['pages_seen']} pages seen, {stats['indexed']} indexed, {stats['unchanged']} unchanged, "
            f"{stats['skipped']} skipped, {stats['gone']} gone | {stats['chunks_total']} chunks | "
            f"{stats['upserts']} upserts ({stats['added']} added, {stats['changed']} changed), "
            f"{stats['deletes']} deletes ({stats['consent_withdrawn']} consent withdrawn) | "
            f"{stats['embeddings_avoided_pct']}% need no new embedding")


def cmd_crawl(a) -> int:
    from .crawler import CrawlConfig, Crawler
    from .http import PoliteClient
    from .outputs import write_outputs
    from .store import Store

    if a.interval < 1:
        print("--interval must be at least 1 second", file=sys.stderr)
        return 2
    out = Path(a.out)
    store = Store(out / "state.sqlite")
    client = PoliteClient(min_interval=a.interval)
    cfg = CrawlConfig(a.url, max_pages=a.max_pages, require_explicit=a.require_explicit,
                      honor_noindex=not a.ignore_noindex, use_sitemap=not a.no_sitemap,
                      use_llms_txt=not a.no_llms_txt)
    result = Crawler(client, store, cfg).run()
    paths = write_outputs(result, store, out)
    store.close()
    print(_summary(f"run {result.run_id}", result.stats))
    if result.stopped:
        print(f"stopped early: {result.stopped}")
    print(f"wrote {', '.join(str(p) for p in paths.values())}")
    return 0 if not result.stopped else 3


def cmd_demo(a) -> int:
    from .demo import run_demo

    d = run_demo(a.out, require_explicit=a.require_explicit)
    print(_summary("week 1 (first crawl)", d.first.stats))
    print(_summary("week 2 (re-crawl)  ", d.second.stats))
    print("\nweek 2 change set:")
    for ch in d.second.changes:
        what = " > ".join(ch.chunk.breadcrumb) if ch.chunk else ch.url
        print(f"  {ch.op:6} {ch.reason[:70]:70}  {what}")
    print(f"\noutputs in {d.out_dir}/ (week 1 in {d.out_dir}/run1/)")
    return 0


def cmd_ask(a) -> int:
    from .mcp_server import DocsServer

    srv = DocsServer(a.out)
    res = srv.search_docs({"query": a.question, "k": a.k})["results"]
    if not res:
        print("no matching passage")
        return 1
    for r in res:
        print(f"[{r['score']:.2f}] {r['section']}\n{r['text']}\n  -> {r['cite_url']}\n")
    return 0


def cmd_serve_mcp(a) -> int:
    from .mcp_server import DocsServer

    DocsServer(a.out).serve()
    return 0


def cmd_policy(a) -> int:
    from .http import PoliteClient
    from .policy import decide

    client = PoliteClient(min_interval=1)
    robots = client.robots(a.url)
    consent = decide(a.url, robots, require_explicit=a.require_explicit)
    print(json.dumps({"url": a.url, "robots_status": robots.status, **consent.to_dict(),
                      "note": "page-level signals (meta noai, headers) are checked during a crawl"}, indent=1))
    return 0 if consent.ok else 1


def cmd_serve_fixture(a) -> int:
    from .demo import FIXTURES, HOST
    from .transport import serve_folder

    server = serve_folder(FIXTURES / f"orbit_{a.version}", port=a.port, original_host=HOST)
    print(f"serving fictional site {a.version} on http://127.0.0.1:{a.port}/docs/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="consentcrawl", description="Consent-aware, delta-syncing docs crawler for RAG")
    p.add_argument("--version", action="version", version=f"consentcrawl {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("crawl", help="crawl a documentation site (re-run to get only the changes)")
    s.add_argument("url")
    s.add_argument("--out", default=DEFAULT_OUT)
    s.add_argument("--max-pages", type=int, default=200)
    s.add_argument("--interval", type=float, default=2.0, help="seconds between requests (min 1; Crawl-delay wins if larger)")
    s.add_argument("--require-explicit", action="store_true", help="index only pages that explicitly allow AI input")
    s.add_argument("--ignore-noindex", action="store_true", help="index pages marked noindex (noai is always honoured)")
    s.add_argument("--no-sitemap", action="store_true")
    s.add_argument("--no-llms-txt", action="store_true")
    s.set_defaults(fn=cmd_crawl)

    s = sub.add_parser("demo", help="crawl the bundled fictional site twice, offline")
    s.add_argument("--out", default="data/demo")
    s.add_argument("--require-explicit", action="store_true")
    s.set_defaults(fn=cmd_demo)

    s = sub.add_parser("ask", help="search a crawl's chunks")
    s.add_argument("question")
    s.add_argument("--out", default="data/demo")
    s.add_argument("-k", type=int, default=3)
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("serve-mcp", help="run the MCP server on stdio")
    s.add_argument("--out", default="data/demo")
    s.set_defaults(fn=cmd_serve_mcp)

    s = sub.add_parser("policy", help="show the consent decision for one URL (reads robots.txt only)")
    s.add_argument("url")
    s.add_argument("--require-explicit", action="store_true")
    s.set_defaults(fn=cmd_policy)

    s = sub.add_parser("serve-fixture", help="serve the fictional demo site over real HTTP")
    s.add_argument("--version", dest="version", choices=["v1", "v2"], default="v1")
    s.add_argument("--port", type=int, default=8008)
    s.set_defaults(fn=cmd_serve_fixture)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    return args.fn(args)
