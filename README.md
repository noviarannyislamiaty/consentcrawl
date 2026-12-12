# ConsentCrawl

**A documentation crawler for RAG that asks "may I?" before it indexes, and only re-embeds what changed.**

ConsentCrawl turns a documentation site into clean, cited chunks for a retrieval-augmented generation (RAG) chatbot or AI agent. It does two things most scrapers skip:

1. **It reads the site's AI-use preferences.** It honours `robots.txt` (RFC 9309), Cloudflare's [`Content-Signal`](https://blog.cloudflare.com/content-signals-policy/) (`ai-input=yes|no`), the IETF AIPREF [`Content-Usage`](https://datatracker.ietf.org/doc/html/draft-ietf-aipref-attach) rules and header (`ai-use=y|n`), and page-level `noai` / `X-Robots-Tag`. Every chunk carries a record of why it was allowed in.
2. **It keeps your vector store in sync without re-embedding everything.** Each re-crawl sends conditional requests (`ETag`, `304 Not Modified`), diffs chunks by stable id and writes a change set of `upsert` and `delete` operations. When a site withdraws consent, the affected chunks are deleted from your index on the next run.

```text
$ consentcrawl demo
week 1 (first crawl): 11 pages seen, 9 indexed, 0 unchanged, 2 skipped, 0 gone | 27 chunks | 27 upserts (27 added, 0 changed), 0 deletes (0 consent withdrawn) | 0.0% need no new embedding
week 2 (re-crawl)  : 12 pages seen, 4 indexed, 4 unchanged, 3 skipped, 1 gone | 29 chunks | 7 upserts (5 added, 2 changed), 3 deletes (2 consent withdrawn) | 75.9% need no new embedding
```

The demo crawls a bundled, fictional docs site ("Orbit Notes" on the reserved `.example` domain) twice, offline. Between the two weeks the site edits two sections, adds a page and a section, deletes a page and adds `Content-Usage: /docs/beta/ ai-use=n` to its robots.txt. ConsentCrawl re-embeds 7 chunks instead of 29 and removes the beta page's chunks because the site no longer allows AI use there.

## Why this project

Clients who want a chatbot "trained on our docs" need three things a tutorial scraper rarely gives them: clean text with citations, a knowledge base that stays current without a full rebuild, and proof that the content was collected respectfully. AI-use preferences became machine-readable in 2025 and 2026 (Cloudflare's Content Signals Policy in September 2025, the IETF AIPREF drafts through 2026), and ConsentCrawl treats them as first-class input.

## Features

| Area | What it does |
|---|---|
| Discovery | `llms.txt`, `sitemap.xml` (including sitemap indexes, with `lastmod`), then in-scope links; previously indexed pages are always re-checked |
| Politeness | At least 2 s between requests (raised to `Crawl-delay`), conditional GET, retries with backoff on 500/502/504, stop on 403/429/503 with `Retry-After` kept |
| Consent | robots.txt groups and longest-match rules, `Content-Signal`, path-scoped `Content-Usage`, the `Content-Usage` header, `noai`, `noindex`; "no" always wins; optional `--require-explicit` |
| Extraction | Standard-library HTML parser; picks `<main>`/`<article>`; drops nav, header, footer, sidebars, scripts, hidden elements; keeps code fences with language, tables, lists, links and heading anchors |
| Chunking | One chunk per section with its breadcrumb, long sections split on paragraph boundaries (never inside a code block), stable ids, citation URL `page#anchor` |
| Delta sync | SQLite state; `upsert` for added or changed chunks, `delete` for removed sections, 404/410 pages and withdrawn consent; canonical duplicates skipped |
| Outputs | `chunks.jsonl` (LangChain/LlamaIndex shape), `changes.jsonl`, `consent.json` ledger, `report.md`, generated `llms.txt` |
| Serving | Dependency-free BM25 search and an MCP server (stdio) with 5 tools for Claude Desktop, Claude Code or any MCP client |

```mermaid
flowchart LR
  A[robots.txt<br/>Content-Signal<br/>Content-Usage] --> B[Discover<br/>llms.txt, sitemap, links]
  B --> C[Consent check<br/>per URL]
  C -->|allowed| D[Polite fetch<br/>ETag, 304]
  C -->|denied| X[delete chunks<br/>if indexed before]
  D --> E[Page checks<br/>noai, header]
  E --> F[Extract to Markdown<br/>sections + anchors]
  F --> G[Chunk + diff<br/>stable ids]
  G --> H[(SQLite state)]
  G --> I[changes.jsonl<br/>upsert / delete]
  H --> J[chunks.jsonl, llms.txt,<br/>consent.json, report.md]
  J --> K[BM25 + MCP server]
  I --> L[Your vector store]
```

## Quickstart

```bash
pip install -e ".[dev]"
consentcrawl demo                                  # offline, two crawls of the fictional site
consentcrawl ask "how do I update a note"          # search the result, with citations
pytest -q                                          # 81 tests, no network needed
```

Crawl a real documentation site (only sites you are allowed to crawl):

```bash
consentcrawl crawl https://docs.example.com/guide/ --out data/mydocs --max-pages 300
# run the same command next week: only the changes are written to data/mydocs/changes.jsonl
consentcrawl policy https://docs.example.com/guide/install   # check consent for one URL
```

Useful flags: `--require-explicit` (index only pages whose site says yes to AI input), `--interval 3` (slower), `--ignore-noindex`, `--no-sitemap`, `--no-llms-txt`.

Watch it work over real HTTP against the bundled site:

```bash
consentcrawl serve-fixture --version v1 --port 8008 &
consentcrawl crawl http://127.0.0.1:8008/docs/ --out data/local --interval 1
```

## Keep a vector store in sync

```python
import chromadb
from consentcrawl.sync import apply_changes

collection = chromadb.PersistentClient("db").get_or_create_collection("docs")
apply_changes(
    "data/mydocs/changes.jsonl",
    upsert=lambda ids, texts, metas: collection.upsert(ids=ids, documents=texts, metadatas=metas),
    delete=lambda ids: collection.delete(ids=ids),
)
```

`apply_changes` works with any store that has upsert and delete (Chroma, Qdrant, pgvector, Pinecone). Replaying every run's change set reproduces `chunks.jsonl` exactly; a test checks this.

## Use it from an AI agent (MCP)

```json
{
  "mcpServers": {
    "docs": {"command": "consentcrawl", "args": ["serve-mcp", "--out", "/absolute/path/to/data/mydocs"]}
  }
}
```

or `claude mcp add docs -- consentcrawl serve-mcp --out /absolute/path/to/data/mydocs`.

| Tool | Returns |
|---|---|
| `search_docs` | Passages with `cite_url` (page#anchor), fetch time and consent basis |
| `get_page` | A whole page as Markdown, rebuilt from its chunks |
| `list_pages` | Every page from the last run with its status |
| `recent_changes` | The last run's upserts and deletes with reasons |
| `consent_report` | Why a page is or is not in the knowledge base |

A recorded session is in [`examples/mcp_session.md`](examples/mcp_session.md).

## How consent is decided

ConsentCrawl collects content for retrieval and grounding, which is `ai-input` in Content Signals and `ai-use` in AIPREF. It does not train models.

1. If `robots.txt` disallows the path, the page is never fetched. An unreachable robots.txt (5xx, network failure, 403) means nothing is fetched; a missing one (404) allows everything, as RFC 9309 says.
2. Every applicable statement is collected: `Content-Signal: ai-input=…`, the longest-matching `Content-Usage` rule in robots.txt, the `Content-Usage` response header, `noai` in `<meta name="robots">` or `X-Robots-Tag`, and `noindex` unless `--ignore-noindex`.
3. Any "no" refuses the page. Otherwise any "yes" makes consent explicit. With no statement at all, the page is allowed by default and marked `allowed/default`, or refused with `--require-explicit`.
4. `ai-train=no` and `train-ai=n` do not block retrieval, because retrieval is not training. They are still recorded in the ledger.

The AIPREF parser follows the draft's edge cases (only bare `y`/`n` tokens count, parameters are ignored, the last duplicate wins, an uppercase key makes the field unknown). The drafts are still changing; the parser is small and isolated in `consentcrawl/policy.py` so it is easy to update.

## Output formats

`chunks.jsonl`, one line per chunk:

```json
{
  "id": "4d0861f8d36439c5",
  "page_content": "Orbit Notes documentation\n\nOrbit Notes is a local-first note-taking app. Notes live on your device as Markdown files and sync between devices when you are online.",
  "metadata": {
    "chunk_id": "4d0861f8d36439c5",
    "source": "https://docs.orbitnotes.example/docs/",
    "cite_url": "https://docs.orbitnotes.example/docs/#overview",
    "title": "Orbit Notes documentation",
    "breadcrumb": [
      "Orbit Notes documentation"
    ],
    "part": 0,
    "tokens": 34,
    "content_hash": "01fd67e472ff7fc8",
    "fetched_at": "2026-12-04T06:00:02Z",
    "lastmod": "2026-12-01",
    "lang": "en",
    "consent": "allowed/explicit",
    "consent_signals": {
      "robots": "allow",
      "content-signal": "ai-input=yes"
    },
    "position": 0
  }
}
```

`changes.jsonl` uses the same shape for upserts plus `op` and `reason`; deletes carry only `op`, `id`, `url` and `reason`. See [`examples/`](examples/) for the full demo output.

## Project layout

```
consentcrawl/
  policy.py      robots.txt (RFC 9309), Content-Signal, AIPREF Content-Usage, the consent decision
  http.py        polite client: pacing, Crawl-delay, conditional GET, retries, stop codes
  discovery.py   sitemap, llms.txt, crawl scope
  extract.py     HTML to Markdown sections with anchors (standard library only)
  chunk.py       heading-aware chunks with stable ids
  crawler.py     the crawl loop and the delta logic
  store.py       SQLite state
  outputs.py     chunks.jsonl, changes.jsonl, consent.json, report.md, llms.txt
  sync.py        apply a change set to any vector store
  retrieval.py   BM25 search
  mcp_server.py  MCP server over stdio
  transport.py   serve a folder as a website (demo, tests, local HTTP)
  fixtures/      the fictional Orbit Notes site, week 1 and week 2
tests/           81 tests: unit, crawl scenarios, MCP over stdio, real HTTP on localhost
```

## Testing

All tests run offline in about a second. They cover the robots.txt matching rules, the AIPREF parsing edge cases, every consent combination, retries and stop codes with a fake clock, extraction of messy HTML, chunk id stability, both demo weeks, a third crawl that is all `304`, withdrawn consent for a page nobody links to any more, an MCP session over a real subprocess, and a crawl over real HTTP against a local server.

## Responsible use

Crawl only sites you have the right to crawl, keep the default pacing, and respect the decisions ConsentCrawl records. Site preferences are signals, not a licence: check the site's terms for commercial use. The bundled site and its content are fictional.

## Ringkasan (Bahasa Indonesia)

ConsentCrawl adalah crawler dokumentasi untuk RAG yang menghormati izin pemilik situs dan hanya memperbarui bagian yang berubah. Sebelum mengindeks halaman, ConsentCrawl membaca `robots.txt`, `Content-Signal` dari Cloudflare, aturan `Content-Usage` dari draf IETF AIPREF, serta tanda `noai` di halaman. Setiap chunk menyimpan catatan alasan halaman itu boleh dipakai. Pada crawl berikutnya, ConsentCrawl memakai permintaan bersyarat (`ETag`/`304`), membandingkan chunk berdasarkan id yang stabil, lalu menulis daftar perubahan `upsert`/`delete` untuk basis data vektor. Jika situs mencabut izin, chunk terkait ikut dihapus. Hasilnya bisa dicari lewat BM25 atau dipakai agen AI melalui server MCP. Semua 81 tes berjalan tanpa internet.

## Author

Built by Noviaranny Islamiaty as a portfolio project. MIT licence.
