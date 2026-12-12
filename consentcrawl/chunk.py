"""Heading-aware chunks with stable ids.

A chunk is one section of a page (or a slice of a long section), prefixed with
its breadcrumb so it still makes sense when retrieved alone. Its id depends on
the page URL, the heading path and the slice number, never on the text, so an
edited paragraph becomes an *update* of the same id rather than a delete plus
an insert. ``content_hash`` is what changes when the text changes.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field

from .extract import Page

MAX_CHARS = 1600   # about 400 tokens
MIN_CHARS = 1


@dataclass
class Chunk:
    id: str
    url: str
    cite_url: str
    title: str
    breadcrumb: list[str]
    text: str
    content_hash: str
    tokens: int
    part: int
    metadata: dict = field(default_factory=dict)

    @property
    def page_content(self) -> str:
        crumb = " > ".join(self.breadcrumb) if self.breadcrumb else self.title
        return f"{crumb}\n\n{self.text}"

    def to_record(self) -> dict:
        meta = {"chunk_id": self.id, "source": self.url, "cite_url": self.cite_url,
                "title": self.title, "breadcrumb": self.breadcrumb, "part": self.part,
                "tokens": self.tokens, "content_hash": self.content_hash, **self.metadata}
        return {"id": self.id, "page_content": self.page_content, "metadata": meta}

    @classmethod
    def from_record(cls, rec: dict) -> "Chunk":
        m = dict(rec["metadata"])
        core = {k: m.pop(k) for k in ("chunk_id", "source", "cite_url", "title", "breadcrumb",
                                      "part", "tokens", "content_hash")}
        crumb = " > ".join(core["breadcrumb"]) if core["breadcrumb"] else core["title"]
        text = rec["page_content"][len(crumb) + 2:] if rec["page_content"].startswith(crumb) else rec["page_content"]
        return cls(core["chunk_id"], core["source"], core["cite_url"], core["title"], core["breadcrumb"],
                   text, core["content_hash"], core["tokens"], core["part"], m)

    def as_dict(self) -> dict:
        return asdict(self)


def estimate_tokens(text: str) -> int:
    """Rough count (about 4 characters per token for English prose and code)."""
    return max(1, round(len(text) / 4))


def _sha(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def split_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Split on blank lines, never inside a fenced code block."""
    if len(text) <= max_chars:
        return [text]
    blocks, buf, fence = [], [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            fence = not fence
        if not line.strip() and not fence:
            if buf:
                blocks.append("\n".join(buf))
                buf = []
        else:
            buf.append(line)
    if buf:
        blocks.append("\n".join(buf))
    out, cur = [], ""
    for b in blocks:
        if cur and len(cur) + len(b) + 2 > max_chars:
            out.append(cur)
            cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        out.append(cur)
    return out


def chunk_page(page: Page, url: str, extra: dict | None = None, max_chars: int = MAX_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    for s in page.sections:
        body = s.markdown.strip()
        if not body:
            continue
        path = s.path or [page.title]
        if path[0] != page.title and s.level != 1:
            path = [page.title, *path]
        cite = f"{url}#{s.anchor}" if s.anchor else url
        for i, piece in enumerate(split_text(body, max_chars)):
            if len(piece) < MIN_CHARS:
                continue
            cid = _sha(url, "/".join(path), str(i))[:16]
            text = re.sub(r"\n{3,}", "\n\n", piece).strip()
            chunks.append(Chunk(cid, url, cite, page.title, list(path), text,
                                _sha(text)[:16], estimate_tokens(text), i, dict(extra or {})))
    # Two sections with the same heading path: make ids unique, deterministically.
    seen: dict[str, int] = {}
    for pos, c in enumerate(chunks):
        c.metadata["position"] = pos
        if c.id in seen:
            seen[c.id] += 1
            c.id = _sha(c.id, str(seen[c.id]))[:16]
        else:
            seen[c.id] = 0
    return chunks
