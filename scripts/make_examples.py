"""Regenerate examples/ from the offline demo (deterministic)."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from consentcrawl.demo import run_demo
from consentcrawl.mcp_server import DocsServer
from consentcrawl.outputs import read_jsonl

EX = Path(__file__).resolve().parents[1] / "examples"


def main() -> None:
    EX.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    d = run_demo(tmp)
    for name in ("report.md", "changes.jsonl", "consent.json", "llms.txt"):
        shutil.copy(tmp / name, EX / name)
    shutil.copy(tmp / "run1" / "report.md", EX / "report_week1.md")
    chunks = read_jsonl(tmp / "chunks.jsonl")
    (EX / "chunks.sample.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks[:5]),
                                            encoding="utf-8")
    srv = DocsServer(tmp)
    calls = [("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "demo", "version": "1"}}),
             ("tools/call", {"name": "search_docs", "arguments": {"query": "how do I update a note", "k": 2}}),
             ("tools/call", {"name": "consent_report", "arguments": {"url": "https://docs.orbitnotes.example/docs/beta/ai-summaries/"}}),
             ("tools/call", {"name": "recent_changes", "arguments": {"limit": 4}})]
    lines = ["# Recorded MCP session (fictional demo site)", ""]
    for i, (method, params) in enumerate(calls, 1):
        req = {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        res = srv.handle(req)["result"]
        res = res.get("structuredContent", res)
        title = method if method != "tools/call" else f"tools/call → {params['name']}"
        lines += [f"## {i}. `{title}`", "", "Request:", "```json", json.dumps(req, indent=1, ensure_ascii=False), "```",
                  "", "Result:", "```json", json.dumps(res, indent=1, ensure_ascii=False), "```", ""]
    (EX / "mcp_session.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"examples written: week 2 = {d.second.stats['upserts']} upserts, {d.second.stats['deletes']} deletes")


if __name__ == "__main__":
    main()
