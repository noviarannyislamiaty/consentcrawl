import json
import subprocess
import sys
from pathlib import Path

import pytest

from consentcrawl.cli import main
from consentcrawl.mcp_server import TOOLS, DocsServer

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def srv(demo):
    return DocsServer(demo.out_dir)


def call(srv, name, args=None, mid=1):
    return srv.handle({"jsonrpc": "2.0", "id": mid, "method": "tools/call",
                       "params": {"name": name, "arguments": args or {}}})["result"]


def test_initialize_and_list(srv):
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["serverInfo"]["name"] == "consentcrawl"
    r = srv.handle({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
    assert r["result"]["protocolVersion"] == "2025-11-25"
    names = [t["name"] for t in srv.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]]
    assert names == [t["name"] for t in TOOLS] == ["search_docs", "get_page", "list_pages", "recent_changes",
                                                   "consent_report"]


def test_search_and_page(srv):
    r = call(srv, "search_docs", {"query": "webhook events", "k": 2})
    assert not r["isError"]
    hit = r["structuredContent"]["results"][0]
    assert hit["cite_url"].startswith("https://docs.orbitnotes.example/docs/api/webhooks/")
    page = call(srv, "get_page", {"url": "https://docs.orbitnotes.example/docs/sync/#conflicts"})["structuredContent"]
    assert page["markdown"].index("How sync works") < page["markdown"].index("Conflicts")


def test_lists_changes_consent(srv):
    skipped = call(srv, "list_pages", {"status": "skipped"})["structuredContent"]
    assert skipped["count"] == 3
    ch = call(srv, "recent_changes", {"limit": 100})["structuredContent"]
    assert ch["total"] == 10
    rep = call(srv, "consent_report", {"url": "https://docs.orbitnotes.example/docs/partners/"})["structuredContent"]
    assert rep["consent"]["decision"] == "denied" and "Content-Usage header" in rep["detail"]
    summary = call(srv, "consent_report")["structuredContent"]
    assert summary["robots"]["content_signal"]["ai-input"] == "yes"


def test_tool_errors(srv):
    assert call(srv, "search_docs", {"query": ""})["isError"]
    assert call(srv, "get_page", {"url": "https://nope.example/"})["isError"]
    assert call(srv, "nope")["isError"]
    assert srv.handle({"jsonrpc": "2.0", "id": 9, "method": "bogus"})["error"]["code"] == -32601
    assert srv.handle({"id": 9})["error"]["code"] == -32600
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_stdio_subprocess(demo):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "search_docs", "arguments": {"query": "personal access token"}}}]
    stdin = "\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"
    p = subprocess.run([sys.executable, "-m", "consentcrawl", "serve-mcp", "--out", str(demo.out_dir)],
                       input=stdin, capture_output=True, text=True, cwd=ROOT, timeout=60)
    lines = [json.loads(line) for line in p.stdout.splitlines()]
    assert [m.get("id") for m in lines] == [1, 2, None]
    assert lines[1]["result"]["structuredContent"]["results"][0]["title"] == "API authentication"
    assert lines[2]["error"]["code"] == -32700


def test_cli_demo_and_ask(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path / "d")]) == 0
    out = capsys.readouterr().out
    assert "75.9% need no new embedding" in out and "consent withdrawn" in out
    assert main(["ask", "install on linux", "--out", str(tmp_path / "d"), "-k", "1"]) == 0
    assert "flatpak" in capsys.readouterr().out


def test_cli_rejects_fast_interval(capsys):
    assert main(["crawl", "https://docs.orbitnotes.example/docs/", "--interval", "0.1"]) == 2
