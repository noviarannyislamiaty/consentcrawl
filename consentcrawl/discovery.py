"""Where the pages are: sitemaps, ``llms.txt`` and links, inside a scope."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .extract import normalize_url

LINK = re.compile(r"\[([^\]]+)\]\((\S+?)\)")
SKIP_EXT = re.compile(r"\.(png|jpe?g|gif|svg|webp|ico|pdf|zip|gz|tar|mp4|mp3|woff2?|ttf|css|js|json|xml|txt)$", re.I)


@dataclass
class SitemapEntry:
    url: str
    lastmod: str | None = None


def parse_sitemap(xml_text: str) -> tuple[list[SitemapEntry], list[str]]:
    """Return (pages, nested sitemap urls). Accepts urlset and sitemapindex."""
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return [], []

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    pages, nested = [], []
    for el in root:
        loc = next((c.text.strip() for c in el if local(c.tag) == "loc" and c.text), None)
        if not loc:
            continue
        lastmod = next((c.text.strip() for c in el if local(c.tag) == "lastmod" and c.text), None)
        if local(root.tag) == "sitemapindex":
            nested.append(loc)
        else:
            pages.append(SitemapEntry(normalize_url(loc), lastmod))
    return pages, nested


def parse_llms_txt(text: str, base: str) -> list[tuple[str, str]]:
    """Links listed in an llms.txt file (https://llmstxt.org): [(title, url)]."""
    return [(title.strip(), normalize_url(urljoin(base, href))) for title, href in LINK.findall(text)]


@dataclass
class Scope:
    """Stay on one host and under one path prefix."""

    start: str

    @property
    def host(self) -> str:
        return urlsplit(self.start).netloc.lower()

    @property
    def prefix(self) -> str:
        path = urlsplit(self.start).path or "/"
        return path if path.endswith("/") else path.rsplit("/", 1)[0] + "/"

    def contains(self, url: str) -> bool:
        p = urlsplit(url)
        return (p.scheme in ("http", "https") and p.netloc.lower() == self.host
                and (p.path or "/").startswith(self.prefix) and not SKIP_EXT.search(p.path or ""))
