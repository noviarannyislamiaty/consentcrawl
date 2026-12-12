"""Crawl state in SQLite: what each page looked like last time, chunk by chunk."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .chunk import Chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
  url TEXT PRIMARY KEY, title TEXT, etag TEXT, last_modified TEXT, page_hash TEXT,
  lastmod TEXT, consent TEXT, status TEXT, fetched_at TEXT, run_id INTEGER, description TEXT, links TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, url TEXT NOT NULL, content_hash TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_url ON chunks(url);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, start_url TEXT, started_at TEXT, finished_at TEXT, stats TEXT
);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # runs
    def start_run(self, start_url: str, started_at: str) -> int:
        cur = self.db.execute("INSERT INTO runs(start_url, started_at) VALUES (?, ?)", (start_url, started_at))
        self.db.commit()
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, finished_at: str, stats: dict) -> None:
        self.db.execute("UPDATE runs SET finished_at=?, stats=? WHERE id=?", (finished_at, json.dumps(stats), run_id))
        self.db.commit()

    def run_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]

    # pages
    def page(self, url: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM pages WHERE url=?", (url,)).fetchone()

    def pages(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM pages ORDER BY url").fetchall()

    def upsert_page(self, url: str, **fields) -> None:
        cols = ["url", *fields]
        vals = [url, *[json.dumps(v) if isinstance(v, (dict, list)) else v for v in fields.values()]]
        sets = ", ".join(f"{c}=excluded.{c}" for c in fields)
        self.db.execute(f"INSERT INTO pages({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
                        f"ON CONFLICT(url) DO UPDATE SET {sets}", vals)

    def delete_page(self, url: str) -> None:
        self.db.execute("DELETE FROM pages WHERE url=?", (url,))

    # chunks
    def chunks_for(self, url: str) -> dict[str, Chunk]:
        rows = self.db.execute("SELECT body FROM chunks WHERE url=?", (url,)).fetchall()
        return {c.id: c for c in (Chunk(**json.loads(r["body"])) for r in rows)}

    def all_chunks(self) -> list[Chunk]:
        rows = self.db.execute("SELECT body FROM chunks").fetchall()
        chunks = [Chunk(**json.loads(r["body"])) for r in rows]
        return sorted(chunks, key=lambda c: (c.url, c.metadata.get("position", 0), c.id))

    def put_chunk(self, c: Chunk) -> None:
        self.db.execute("INSERT INTO chunks(id, url, content_hash, body) VALUES (?,?,?,?) "
                        "ON CONFLICT(id) DO UPDATE SET url=excluded.url, content_hash=excluded.content_hash, "
                        "body=excluded.body", (c.id, c.url, c.content_hash, json.dumps(c.as_dict(), ensure_ascii=False)))

    def delete_chunk(self, chunk_id: str) -> None:
        self.db.execute("DELETE FROM chunks WHERE id=?", (chunk_id,))

    def commit(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.close()
