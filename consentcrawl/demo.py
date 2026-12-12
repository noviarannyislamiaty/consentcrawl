"""Crawl the fictional Orbit Notes site twice, offline, to show the delta sync."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .crawler import CrawlConfig, Crawler, RunResult
from .http import PoliteClient
from .outputs import write_outputs
from .store import Store
from .transport import DirectoryTransport

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "https://docs.orbitnotes.example"
START = f"{HOST}/docs/"


@dataclass
class DemoResult:
    first: RunResult
    second: RunResult
    out_dir: Path


class _Clock:
    """Deterministic timestamps so demo output is reproducible."""

    def __init__(self, day: str) -> None:
        self.day, self.n = day, 0

    def __call__(self) -> str:
        self.n += 1
        return f"{self.day}T06:{self.n // 60:02d}:{self.n % 60:02d}Z"


def crawl_version(version: str, store: Store, day: str, require_explicit: bool = False) -> RunResult:
    transport = DirectoryTransport({HOST: FIXTURES / f"orbit_{version}"})
    client = PoliteClient(transport, min_interval=0, sleep=lambda s: None)
    cfg = CrawlConfig(START, require_explicit=require_explicit)
    return Crawler(client, store, cfg, now=_Clock(day)).run()


def run_demo(out_dir: str | Path, require_explicit: bool = False) -> DemoResult:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    db = out / "state.sqlite"
    if db.exists():
        db.unlink()
    store = Store(db)
    first = crawl_version("v1", store, "2026-12-04", require_explicit)
    write_outputs(first, store, out / "run1")
    second = crawl_version("v2", store, "2026-12-11", require_explicit)
    write_outputs(second, store, out)
    store.close()
    return DemoResult(first, second, out)
