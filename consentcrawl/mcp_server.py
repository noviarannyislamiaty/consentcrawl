"""A Model Context Protocol server (stdio, JSON-RPC 2.0) over a crawl's output.

No SDK needed: newline-delimited JSON-RPC on stdin/stdout, as the MCP stdio
transport specifies. Tools:

``search_docs``      BM25 search, every hit with a ``cite_url`` (page#anchor)
``get_page``         the whole page as Markdown, rebuilt from its chunks
``list_pages``       what was crawled and what was skipped, with reasons
``recent_changes``   the last run's upserts and deletes
``consent_report``   why a page is or is not in the knowledge base
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .chunk import Chunk
from .outputs import read_jsonl
from .retrieval import BM25

log = logging.getLogger(__name__)
SUPPORTED_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
INSTRUCTIONS = ("Search documentation that was collected with consent checks for retrieval. Answer only from "
                "returned text and cite each fact with its cite_url. If nothing relevant comes back, say so.")


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


TOOLS = [
    {"name": "search_docs", "title": "Search the docs",
     "description": "Keyword (BM25) search over the crawled documentation. Returns passages with cite_url.",
     "inputSchema": _obj({"query": {"type": "string", "description": "What to look for"},
                          "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5}}, ["query"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "get_page", "title": "Get a page",
     "description": "Return one crawled page as Markdown, rebuilt from its chunks.",
     "inputSchema": _obj({"url": {"type": "string"}}, ["url"]), "annotations": {"readOnlyHint": True}},
    {"name": "list_pages", "title": "List pages",
     "description": "Every page seen in the last run with its status (indexed, unchanged, skipped, gone).",
     "inputSchema": _obj({"status": {"type": "string", "enum": ["indexed", "unchanged", "skipped", "gone", "error"]}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "recent_changes", "title": "Recent changes",
     "description": "The last run's change set: which chunks were added, changed or deleted, and why.",
     "inputSchema": _obj({"limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "consent_report", "title": "Consent report",
     "description": "Why a page is or is not in the knowledge base: robots.txt, Content-Signal, Content-Usage, noai.",
     "inputSchema": _obj({"url": {"type": "string", "description": "Optional page URL; omit for the site summary"}}),
     "annotations": {"readOnlyHint": True}},
]


class ToolError(Exception):
    pass


class DocsServer:
    def __init__(self, out_dir: str | Path) -> None:
        out = Path(out_dir)
        if not (out / "chunks.jsonl").exists():
            raise FileNotFoundError(f"{out}/chunks.jsonl not found; run `consentcrawl crawl` or `consentcrawl demo` first")
        self.chunks = [Chunk.from_record(r) for r in read_jsonl(out / "chunks.jsonl")]
        self.changes = read_jsonl(out / "changes.jsonl")
        ledger = out / "consent.json"
        self.ledger = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {"pages": []}
        self.index = BM25(self.chunks)
        self.handlers = {"search_docs": self.search_docs, "get_page": self.get_page, "list_pages": self.list_pages,
                         "recent_changes": self.recent_changes, "consent_report": self.consent_report}

    # tools
    def search_docs(self, a: dict) -> dict:
        query = str(a.get("query") or "").strip()
        if not query:
            raise ToolError("query is required")
        k = max(1, min(20, int(a.get("k") or 5)))
        hits = self.index.search(query, k)
        return {"query": query, "results": [
            {"score": s, "title": c.title, "section": " > ".join(c.breadcrumb), "text": c.text,
             "cite_url": c.cite_url, "fetched_at": c.metadata.get("fetched_at"),
             "consent": c.metadata.get("consent")} for s, c in hits]}

    def get_page(self, a: dict) -> dict:
        url = str(a.get("url") or "").split("#")[0]
        parts = [c for c in self.chunks if c.url == url or c.url == url.rstrip("/") + "/"]
        if not parts:
            raise ToolError(f"page not in the knowledge base: {url}. Try list_pages or consent_report.")
        parts.sort(key=lambda c: c.metadata.get("position", 0))
        md = "\n\n".join(f"{'#' * min(3, len(c.breadcrumb))} {c.breadcrumb[-1]}\n\n{c.text}" if c.part == 0 else c.text
                         for c in parts)
        return {"url": parts[0].url, "title": parts[0].title, "markdown": md, "chunks": len(parts),
                "consent": parts[0].metadata.get("consent"), "fetched_at": parts[0].metadata.get("fetched_at")}

    def list_pages(self, a: dict) -> dict:
        pages = self.ledger.get("pages", [])
        if a.get("status"):
            pages = [p for p in pages if p["status"] == a["status"]]
        return {"pages": [{k: p.get(k) for k in ("url", "status", "title", "chunks", "detail")} for p in pages],
                "count": len(pages)}

    def recent_changes(self, a: dict) -> dict:
        limit = max(1, min(500, int(a.get("limit") or 50)))
        rows = [{"op": c["op"], "id": c["id"], "url": c["url"], "reason": c["reason"],
                 **({"section": " > ".join(c["metadata"]["breadcrumb"])} if "metadata" in c else {})}
                for c in self.changes[:limit]]
        return {"run_id": self.ledger.get("run_id"), "changes": rows, "total": len(self.changes)}

    def consent_report(self, a: dict) -> dict:
        url = str(a.get("url") or "").split("#")[0]
        if url:
            for p in self.ledger.get("pages", []):
                if p["url"] in (url, url.rstrip("/") + "/"):
                    return {"url": p["url"], "status": p["status"], "detail": p["detail"], "consent": p["consent"]}
            raise ToolError(f"no record of {url} in the last run")
        return {"purpose": self.ledger.get("purpose"), "robots": self.ledger.get("robots"),
                "stats": self.ledger.get("stats"),
                "skipped": [{"url": p["url"], "why": p["detail"]} for p in self.ledger.get("pages", [])
                            if p["status"] == "skipped"]}

    # JSON-RPC
    def handle(self, msg: Any) -> dict | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
        method, mid, params = msg["method"], msg.get("id"), msg.get("params") or {}
        is_notification = "id" not in msg
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                result = {"protocolVersion": asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0],
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "consentcrawl", "title": "ConsentCrawl", "version": __version__},
                          "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call(params.get("name"), params.get("arguments") or {})
            elif method in ("resources/list", "prompts/list"):
                result = {method.split("/")[0]: []}
            elif method.startswith("notifications/"):
                return None
            else:
                return None if is_notification else _error(mid, -32601, f"Method not found: {method}")
        except Exception as exc:  # never crash the stdio loop
            log.exception("internal error")
            return None if is_notification else _error(mid, -32603, f"Internal error: {exc}")
        return None if is_notification else {"jsonrpc": "2.0", "id": mid, "result": result}

    def _call(self, name: str | None, args: dict) -> dict:
        handler = self.handlers.get(name or "")
        if handler is None:
            return _tool_result({"error": f"unknown tool '{name}'"}, True)
        try:
            return _tool_result(handler(args))
        except (ToolError, ValueError, TypeError) as exc:
            return _tool_result({"error": str(exc)}, True)

    def serve(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                reply = _error(None, -32700, "Parse error")
            else:
                reply = self.handle(msg)
            if reply is not None:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()


def _tool_result(obj: dict, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False, indent=1)}],
            "structuredContent": obj, "isError": is_error}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
