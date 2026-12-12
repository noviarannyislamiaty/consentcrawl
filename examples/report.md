# ConsentCrawl run 2

Start URL: https://docs.orbitnotes.example/docs/  
Started 2026-12-11T06:00:01Z, finished 2026-12-11T06:00:10Z

## Summary

- Pages seen: **12** (indexed 4, unchanged 4, skipped 3, gone 1, errors 0)
- Chunks in the knowledge base: **29**
- Change set: **7 upserts** (5 added, 2 changed) and **3 deletes** (2 because consent was withdrawn)
- Chunks that need no new embedding: **22** (75.9%)
- HTTP requests: 15, of which 304 Not Modified: 4

## Site-wide signals

- robots.txt: ok
- Content-Signal: ai-input=yes, ai-train=no, search=yes
- Crawl-delay: 1.0

## Pages

| Page | Status | Consent | Detail |
|---|---|---|---|
| https://docs.orbitnotes.example/docs/ | unchanged | allowed/explicit | 304 Not Modified |
| https://docs.orbitnotes.example/docs/api/authentication/ | unchanged | allowed/explicit | 304 Not Modified |
| https://docs.orbitnotes.example/docs/api/notes/ | indexed | allowed/explicit | 5 chunks |
| https://docs.orbitnotes.example/docs/api/webhooks/ | indexed | allowed/explicit | 3 chunks |
| https://docs.orbitnotes.example/docs/beta/ai-summaries/ | skipped | denied/refused | robots.txt Content-Usage ai-use=n |
| https://docs.orbitnotes.example/docs/changelog/ | indexed | allowed/explicit | 3 chunks |
| https://docs.orbitnotes.example/docs/faq/ | unchanged | allowed/explicit | 304 Not Modified |
| https://docs.orbitnotes.example/docs/install/ | indexed | allowed/explicit | 4 chunks |
| https://docs.orbitnotes.example/docs/internal-roadmap/ | skipped | denied/refused | page opts out with noai |
| https://docs.orbitnotes.example/docs/migrate-v2/ | gone | - | HTTP 404 |
| https://docs.orbitnotes.example/docs/partners/ | skipped | denied/refused | Content-Usage header ai-use=n |
| https://docs.orbitnotes.example/docs/sync/ | unchanged | allowed/explicit | 304 Not Modified |

## Change set

| Op | Chunk | Page | Reason |
|---|---|---|---|
| upsert | `2e51ab37b53103a3` | https://docs.orbitnotes.example/docs/install/ | changed |
| upsert | `59562b5849343af2` | https://docs.orbitnotes.example/docs/install/ | changed |
| upsert | `a8f67626359cb544` | https://docs.orbitnotes.example/docs/api/notes/ | added |
| upsert | `2d61666eeb63f23a` | https://docs.orbitnotes.example/docs/api/webhooks/ | added |
| upsert | `a3ef9b7d4621dc6c` | https://docs.orbitnotes.example/docs/api/webhooks/ | added |
| upsert | `f841ac56126e15bf` | https://docs.orbitnotes.example/docs/api/webhooks/ | added |
| delete | `1d0f81463645e7e3` | https://docs.orbitnotes.example/docs/beta/ai-summaries/ | consent withdrawn: robots.txt Content-Usage ai-use=n |
| delete | `e65dafff8517d3b5` | https://docs.orbitnotes.example/docs/beta/ai-summaries/ | consent withdrawn: robots.txt Content-Usage ai-use=n |
| upsert | `ed7744de43ad5dc7` | https://docs.orbitnotes.example/docs/changelog/ | added |
| delete | `6247c01bbf12af0d` | https://docs.orbitnotes.example/docs/migrate-v2/ | page gone (HTTP 404) |
