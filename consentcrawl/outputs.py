"""Files a RAG pipeline can use straight away.

``chunks.jsonl``   every current chunk: ``{"id", "page_content", "metadata"}``
                   (LangChain ``Document`` / LlamaIndex ``TextNode`` shape).
``changes.jsonl``  this run's change set: ``upsert`` records carry the chunk,
                   ``delete`` records carry the id and the reason.
``consent.json``   the consent ledger: every page, its decision and the signals.
``report.md``      a human summary of the run.
``llms.txt``       an index of the crawled knowledge in the llms.txt format.
"""
from __future__ import annotations

import json
from pathlib import Path

from .crawler import RunResult
from .store import Store


def write_jsonl(path: Path, records) -> int:
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_outputs(result: RunResult, store: Store, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {name: out / name for name in ("chunks.jsonl", "changes.jsonl", "consent.json", "report.md", "llms.txt")}
    chunks = store.all_chunks()
    write_jsonl(paths["chunks.jsonl"], (c.to_record() for c in chunks))
    write_jsonl(paths["changes.jsonl"], (c.to_record() for c in result.changes))
    (out / "runs").mkdir(exist_ok=True)
    write_jsonl(out / "runs" / f"run-{result.run_id:04d}.changes.jsonl", (c.to_record() for c in result.changes))

    ledger = {
        "run_id": result.run_id, "start_url": result.start_url, "started_at": result.started_at,
        "finished_at": result.finished_at, "purpose": "retrieval-augmented generation (ai-input / ai-use), not training",
        "robots": result.robots, "stats": result.stats,
        "pages": [{"url": o.url, "status": o.status, "detail": o.detail, "title": o.title,
                   "chunks": o.chunks, "consent": o.consent} for o in result.outcomes],
    }
    paths["consent.json"].write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    paths["report.md"].write_text(render_report(result), encoding="utf-8")
    paths["llms.txt"].write_text(render_llms_txt(result, store), encoding="utf-8")
    return paths


def render_report(r: RunResult) -> str:
    s = r.stats
    lines = [f"# ConsentCrawl run {r.run_id}", "",
             f"Start URL: {r.start_url}  ", f"Started {r.started_at}, finished {r.finished_at}", ""]
    if r.stopped:
        lines += [f"> **Stopped early:** {r.stopped}", ""]
    lines += ["## Summary", "",
              f"- Pages seen: **{s['pages_seen']}** (indexed {s['indexed']}, unchanged {s['unchanged']}, "
              f"skipped {s['skipped']}, gone {s['gone']}, errors {s['errors']})",
              f"- Chunks in the knowledge base: **{s['chunks_total']}**",
              f"- Change set: **{s['upserts']} upserts** ({s['added']} added, {s['changed']} changed) and "
              f"**{s['deletes']} deletes** ({s['consent_withdrawn']} because consent was withdrawn)",
              f"- Chunks that need no new embedding: **{s['chunks_untouched']}** ({s['embeddings_avoided_pct']}%)",
              f"- HTTP requests: {s.get('http_requests', 0)}, of which 304 Not Modified: {s.get('http_not_modified', 0)}",
              "", "## Site-wide signals", "",
              f"- robots.txt: {r.robots.get('status')}",
              f"- Content-Signal: {', '.join(f'{k}={v}' for k, v in sorted(r.robots.get('content_signal', {}).items())) or 'none'}",
              f"- Crawl-delay: {r.robots.get('crawl_delay') or 'none'}", "",
              "## Pages", "", "| Page | Status | Consent | Detail |", "|---|---|---|---|"]
    for o in sorted(r.outcomes, key=lambda o: o.url):
        c = o.consent or {}
        consent = f"{c.get('decision', '-')}/{c.get('basis', '-')}" if c else "-"
        lines.append(f"| {o.url} | {o.status} | {consent} | {o.detail.replace('|', '/')} |")
    if r.changes:
        lines += ["", "## Change set", "", "| Op | Chunk | Page | Reason |", "|---|---|---|---|"]
        for ch in r.changes:
            lines.append(f"| {ch.op} | `{ch.chunk_id}` | {ch.url} | {ch.reason.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def render_llms_txt(r: RunResult, store: Store) -> str:
    rows = store.pages()
    lines = [f"# Knowledge crawled from {r.start_url}", "",
             f"> {len(rows)} pages and {r.stats['chunks_total']} chunks, collected by ConsentCrawl for retrieval "
             f"with consent checks. Last run {r.finished_at}.", "", "## Pages", ""]
    for row in rows:
        desc = f": {row['description']}" if row["description"] else ""
        lines.append(f"- [{row['title']}]({row['url']}){desc}")
    return "\n".join(lines) + "\n"
