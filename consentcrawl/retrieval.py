"""Dependency-free BM25 search over chunks, with citations.

Good enough to demo grounded answers without an embedding model; the same
``chunks.jsonl`` loads into any vector store when you want dense retrieval.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .chunk import Chunk

STOP = set("""a an the of to in on for and or is are be with how do does can i my what when where which
who why it this that from by as at your you me we us our not use using""".split())
TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    out = []
    for t in TOKEN.findall(text.lower()):
        if t in STOP:
            continue
        if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]  # very light stemming: notes -> note
        out.append(t)
    return out


class BM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [tokenize((" ".join(c.breadcrumb) + " ") * 2 + c.text) for c in chunks]
        self.tf = [Counter(d) for d in self.docs]
        self.avgdl = sum(map(len, self.docs)) / max(1, len(self.docs))
        df: Counter = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        q = tokenize(query)
        scored = []
        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            if s > 0:
                scored.append((round(s, 3), self.chunks[i]))
        scored.sort(key=lambda x: (-x[0], x[1].id))
        return scored[:k]
