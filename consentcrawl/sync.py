"""Apply a change set to any vector store in a few lines.

    from consentcrawl.sync import apply_changes
    apply_changes("data/out/changes.jsonl",
                  upsert=lambda ids, texts, metas: collection.upsert(ids=ids, documents=texts, metadatas=metas),
                  delete=lambda ids: collection.delete(ids=ids))

Only new or edited chunks are sent for embedding; deleted sections, vanished
pages and pages whose consent was withdrawn are removed from the store.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Iterable

from .outputs import read_jsonl

Upsert = Callable[[list[str], list[str], list[dict]], object]
Delete = Callable[[list[str]], object]


def _flat(meta: dict) -> dict:
    """Most vector stores accept only str/int/float/bool metadata values."""
    out = {}
    for k, v in meta.items():
        if v is None:
            continue
        out[k] = v if isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False)
    return out


def apply_changes(changes: str | Path | Iterable[dict], upsert: Upsert, delete: Delete,
                  batch_size: int = 64) -> dict[str, int]:
    records = read_jsonl(changes) if isinstance(changes, (str, Path)) else list(changes)
    ups = [r for r in records if r["op"] == "upsert"]
    dels = [r["id"] for r in records if r["op"] == "delete"]
    if dels:
        delete(dels)
    for i in range(0, len(ups), batch_size):
        part = ups[i:i + batch_size]
        upsert([r["id"] for r in part], [r["page_content"] for r in part], [_flat(r["metadata"]) for r in part])
    return {"upserted": len(ups), "deleted": len(dels)}
