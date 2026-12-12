import json

from consentcrawl.chunk import Chunk
from consentcrawl.outputs import read_jsonl
from consentcrawl.retrieval import BM25, tokenize


def test_output_files(demo):
    out = demo.out_dir
    for name in ("chunks.jsonl", "changes.jsonl", "consent.json", "report.md", "llms.txt", "run1/chunks.jsonl"):
        assert (out / name).exists(), name
    recs = read_jsonl(out / "chunks.jsonl")
    assert len(recs) == 29
    assert set(recs[0]) == {"id", "page_content", "metadata"}
    changes = read_jsonl(out / "changes.jsonl")
    assert {c["op"] for c in changes} == {"upsert", "delete"}
    assert all("page_content" in c for c in changes if c["op"] == "upsert")
    assert all("page_content" not in c for c in changes if c["op"] == "delete")
    ledger = json.loads((out / "consent.json").read_text())
    assert ledger["purpose"].startswith("retrieval")
    assert "Change set" in (out / "report.md").read_text()
    assert (out / "llms.txt").read_text().startswith("# Knowledge crawled from")


def test_chunks_roundtrip_from_file(demo):
    chunks = [Chunk.from_record(r) for r in read_jsonl(demo.out_dir / "chunks.jsonl")]
    assert all(c.page_content.startswith(" > ".join(c.breadcrumb)) for c in chunks)


def test_bm25(demo):
    chunks = [Chunk.from_record(r) for r in read_jsonl(demo.out_dir / "chunks.jsonl")]
    idx = BM25(chunks)
    top = idx.search("how do I update a note", 1)[0][1]
    assert top.cite_url.endswith("#update-note")
    top = idx.search("conflict two devices same paragraph", 1)[0][1]
    assert top.cite_url.endswith("/docs/sync/#conflicts")
    assert idx.search("webhook retries", 1)[0][1].cite_url.endswith("#retries")
    assert idx.search("zzzz qqqq") == []
    assert tokenize("The Notes are synced") == ["note", "synced"]
